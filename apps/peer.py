"""Peer daemon with local UI APIs and direct P2P messaging APIs."""

import base64
import json
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlparse

from daemon import AsynapRous

app = AsynapRous()

HEARTBEAT_INTERVAL = 5

STATE_LOCK = threading.RLock()
STATE = {
    "peer_id": "peer",
    "host": "127.0.0.1",
    "port": 5000,
    "base_url": "http://127.0.0.1:5000",
    "tracker_url": "http://127.0.0.1:8080",
    "username": "client1",
    "password": "password",
    "logged_in": False,
    "channels": {"general": []},
}
ACTIVE_POOL = []
HEARTBEAT_STOP = threading.Event()
HEARTBEAT_THREAD = None


def parse_payload(headers, body):
    content_type = headers.get("content-type", "")
    if "application/json" in content_type:
        try:
            return json.loads(body or "{}")
        except json.JSONDecodeError:
            return {}

    form = parse_qs(body or "", keep_blank_values=True)
    return {key: values[-1] for key, values in form.items()}


def normalize_base_url(value):
    """Return a clean peer base URL, accepting host:port as shorthand."""

    if not value:
        return ""
    base_url = str(value).strip().rstrip("/")
    if "://" not in base_url:
        base_url = "http://" + base_url
    return base_url


def advertised_identity(ip, port, advertise_host=None, advertise_url=None):
    """Resolve the peer address advertised to the tracker."""

    host = advertise_host or ("127.0.0.1" if ip == "0.0.0.0" else ip)
    base_url = normalize_base_url(advertise_url)
    if base_url:
        parsed = urlparse(base_url)
        host = advertise_host or parsed.hostname or host
        return host, base_url
    return host, "http://{}:{}".format(host, port)


def state_snapshot():
    """Return a shallow copy of peer identity and auth state."""

    with STATE_LOCK:
        return {
            "peer_id": STATE["peer_id"],
            "host": STATE["host"],
            "port": STATE["port"],
            "base_url": STATE["base_url"],
            "tracker_url": STATE["tracker_url"],
            "username": STATE["username"],
            "password": STATE["password"],
            "logged_in": STATE["logged_in"],
            "channels": list(STATE["channels"].keys()),
        }


def basic_auth_header():
    state = state_snapshot()
    raw = "{}:{}".format(state["username"], state["password"]).encode("utf-8")
    return "Basic {}".format(base64.b64encode(raw).decode("ascii"))


def json_request(url, payload=None, method="GET", auth=False, timeout=5):
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if auth:
        headers["Authorization"] = basic_auth_header()

    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read().decode("utf-8")
    return json.loads(body or "{}")


def tracker_url(path):
    return state_snapshot()["tracker_url"].rstrip("/") + path


def require_login():
    if state_snapshot()["logged_in"]:
        return None
    return ({"error": "Peer must log in before communicating"}, 403, {})


def local_self_peer():
    state = state_snapshot()
    return {
        "peer_id": state["peer_id"],
        "host": state["host"],
        "port": state["port"],
        "base_url": state["base_url"],
        "channels": state["channels"],
        "online": state["logged_in"],
        "status": "online" if state["logged_in"] else "offline",
    }


def set_active_pool(peers):
    """Cache the latest tracker-pushed pool, ensuring this peer is present."""

    state = state_snapshot()
    normalized = []
    has_self = False
    for peer in peers or []:
        item = peer.copy()
        item.pop("is_self", None)
        has_self = has_self or item.get("peer_id") == state["peer_id"]
        normalized.append(item)

    if state["logged_in"] and not has_self:
        normalized.append(local_self_peer())

    normalized.sort(key=lambda item: item.get("peer_id", ""))
    with STATE_LOCK:
        ACTIVE_POOL[:] = normalized


def clear_active_pool():
    with STATE_LOCK:
        ACTIVE_POOL[:] = []


def cached_active_pool():
    """Return cached active peers with self labels for UI/API callers."""

    state = state_snapshot()
    if not state["logged_in"]:
        return []

    with STATE_LOCK:
        peers = [peer.copy() for peer in ACTIVE_POOL]

    if not any(peer.get("peer_id") == state["peer_id"] for peer in peers):
        peers.append(local_self_peer())

    for peer in peers:
        peer["is_self"] = peer.get("peer_id") == state["peer_id"]
    return sorted(peers, key=lambda item: item.get("peer_id", ""))


def register_with_tracker():
    state = state_snapshot()
    if not state["logged_in"]:
        return {"ok": False, "error": "Peer is not logged in"}

    payload = {
        "peer_id": state["peer_id"],
        "host": state["host"],
        "port": state["port"],
        "base_url": state["base_url"],
        "channels": state["channels"],
    }
    try:
        result = json_request(tracker_url("/submit-info/"), payload, method="POST", auth=True)
        if result.get("ok"):
            set_active_pool(result.get("peers", []))
        return result
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        print("[Peer] tracker registration failed: {}".format(exc))
        return {"ok": False, "error": str(exc)}


def send_heartbeat_once():
    """Send one heartbeat to tracker."""

    state = state_snapshot()
    if not state["logged_in"]:
        return {"ok": False, "error": "Peer is not logged in"}
    payload = {"peer_id": state["peer_id"]}
    return json_request(tracker_url("/heartbeat/"), payload, method="POST", auth=True, timeout=3)


def heartbeat_loop():
    """Periodically tell tracker this peer is still alive."""

    while not HEARTBEAT_STOP.wait(HEARTBEAT_INTERVAL):
        try:
            send_heartbeat_once()
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            print("[Peer] heartbeat failed: {}".format(exc))


def start_heartbeat():
    """Start a daemon heartbeat thread after login."""

    global HEARTBEAT_THREAD
    stop_heartbeat()
    HEARTBEAT_STOP.clear()
    HEARTBEAT_THREAD = threading.Thread(target=heartbeat_loop, daemon=True)
    HEARTBEAT_THREAD.start()


def stop_heartbeat():
    """Signal the heartbeat thread to stop."""

    HEARTBEAT_STOP.set()


def send_to_peer(peer, payload):
    base_url = normalize_base_url(peer.get("base_url"))
    if base_url:
        url = base_url + "/send-peer/"
    else:
        url = "http://{}:{}/send-peer/".format(peer["host"], peer["port"])
    return json_request(url, payload, method="POST", timeout=5)


def append_message(channel, message):
    with STATE_LOCK:
        STATE["channels"].setdefault(channel, [])
        STATE["channels"][channel].append(message)


def channel_messages(channel):
    with STATE_LOCK:
        return list(STATE["channels"].get(channel, []))


def build_message(channel, text, sender, direction):
    messages = channel_messages(channel)
    return {
        "id": "{}-{}".format(int(time.time() * 1000), len(messages)),
        "channel": channel,
        "from": sender,
        "text": text,
        "direction": direction,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


@app.route("/", methods=["GET"])
def home(headers, body, request):
    return ("", 302, {"Location": "/peer.html"})


@app.route("/me/", methods=["GET"])
def me(headers, body, request):
    state = state_snapshot()
    return {
        "peer_id": state["peer_id"],
        "host": state["host"],
        "port": state["port"],
        "base_url": state["base_url"],
        "tracker_url": state["tracker_url"],
        "username": state["username"],
        "logged_in": state["logged_in"],
    }


@app.route("/auth-status/", methods=["GET"])
def auth_status(headers, body, request):
    state = state_snapshot()
    return {
        "ok": True,
        "logged_in": state["logged_in"],
        "username": state["username"] if state["logged_in"] else "",
        "peer_id": state["peer_id"],
    }


@app.route("/login/", methods=["POST"])
def login(headers, body, request):
    payload = parse_payload(headers, body)
    username = payload.get("username") or state_snapshot()["username"]
    password = payload.get("password") or state_snapshot()["password"]

    with STATE_LOCK:
        STATE["username"] = username
        STATE["password"] = password

    try:
        json_request(
            tracker_url("/login/"),
            {"username": username, "password": password},
            method="POST",
        )
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return ({"error": "Tracker login failed: {}".format(exc)}, 401, {})

    with STATE_LOCK:
        STATE["logged_in"] = True

    registration = register_with_tracker()
    if not registration.get("ok"):
        with STATE_LOCK:
            STATE["logged_in"] = False
        clear_active_pool()
        return (registration, 502, {})

    try:
        send_heartbeat_once()
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        print("[Peer] initial heartbeat failed: {}".format(exc))
    start_heartbeat()
    return {"ok": True, "peer_id": state_snapshot()["peer_id"], "username": username}


@app.route("/logout/", methods=["POST"])
def logout(headers, body, request):
    state = state_snapshot()
    if state["logged_in"]:
        try:
            json_request(
                tracker_url("/logout/"),
                {"peer_id": state["peer_id"]},
                method="POST",
                auth=True,
            )
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            print("[Peer] tracker logout failed: {}".format(exc))

    stop_heartbeat()
    with STATE_LOCK:
        STATE["logged_in"] = False
    clear_active_pool()
    return {"ok": True}


@app.route("/channels/", methods=["GET"])
def channels(headers, body, request):
    return {"ok": True, "channels": state_snapshot()["channels"]}


@app.route("/messages/", methods=["GET"])
def messages(headers, body, request):
    channel = request.query.get("channel", "general")
    return {"ok": True, "channel": channel, "messages": channel_messages(channel)}


@app.route("/active-peers/", methods=["GET"])
def active_peers(headers, body, request):
    denied = require_login()
    if denied:
        return denied
    return {"ok": True, "peers": cached_active_pool()}


@app.route("/pool-update/", methods=["POST"])
def pool_update(headers, body, request):
    denied = require_login()
    if denied:
        return denied

    payload = parse_payload(headers, body)
    set_active_pool(payload.get("peers", []))
    return {"ok": True, "peer_id": state_snapshot()["peer_id"]}


@app.route("/broadcast-peer/", methods=["POST"])
def broadcast_peer(headers, body, request):
    denied = require_login()
    if denied:
        return denied

    payload = parse_payload(headers, body)
    channel = payload.get("channel", "general") or "general"
    text = payload.get("text") or payload.get("message") or ""
    if not text.strip():
        return ({"error": "message text is required"}, 400, {})

    state = state_snapshot()
    local_message = build_message(channel, text, state["peer_id"], "out")
    append_message(channel, local_message)

    delivered = []
    failed = []
    outbound = {
        "channel": channel,
        "text": text,
        "from": state["peer_id"],
    }
    for peer in cached_active_pool():
        if peer.get("is_self"):
            continue
        peer_id = peer.get("peer_id")
        try:
            send_to_peer(peer, outbound)
            delivered.append(peer_id)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            failed.append({"peer_id": peer_id, "error": str(exc)})

    return {"ok": True, "message": local_message, "delivered": delivered, "failed": failed}


@app.route("/send-peer/", methods=["POST"])
def send_peer(headers, body, request):
    denied = require_login()
    if denied:
        return denied

    payload = parse_payload(headers, body)
    channel = payload.get("channel", "general") or "general"
    text = payload.get("text") or payload.get("message") or ""
    sender = payload.get("from") or payload.get("peer_id") or "unknown"
    if not text.strip():
        return ({"error": "message text is required"}, 400, {})

    message = build_message(channel, text, sender, "in")
    append_message(channel, message)
    return {"ok": True, "message": message}


def create_peer(
    ip,
    port,
    mode,
    peer_id,
    tracker,
    username,
    password,
    advertise_host=None,
    advertise_url=None,
):
    """Configure and run this peer daemon."""

    host, base_url = advertised_identity(ip, port, advertise_host, advertise_url)
    with STATE_LOCK:
        STATE["peer_id"] = peer_id
        STATE["host"] = host
        STATE["port"] = port
        STATE["base_url"] = base_url
        STATE["tracker_url"] = tracker
        STATE["username"] = username
        STATE["password"] = password
        STATE["logged_in"] = False
        STATE["channels"].setdefault("general", [])
    clear_active_pool()
    app.prepare_address(ip, port)
    app.run(mode=mode)
