"""Tracker/web application for authentication and active peer pool updates."""

import base64
import json
import secrets
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlparse

from daemon import AsynapRous

app = AsynapRous()

PEERS = {}
SESSIONS = {}
USERS = {
    "admin": "admin",
    "client1": "password",
    "client2": "password",
    "alice": "password",
    "bob": "password",
}

HEARTBEAT_INTERVAL = 5
HEARTBEAT_TIMEOUT = 15
CLEANUP_INTERVAL = 5
POOL_BROADCAST_TIMEOUT = 1.0
POOL_BROADCAST_DELAY = 0.2

TRACKER_LOCK = threading.RLock()
CLEANUP_STARTED = False


def parse_payload(headers, body):
    """Parse JSON or form request bodies."""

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


def base_url_for(host, port, base_url=None):
    """Prefer an explicit base URL, otherwise build one from host and port."""

    normalized = normalize_base_url(base_url)
    if normalized:
        return normalized
    return "http://{}:{}".format(host, port)


def peer_endpoint(peer, path):
    """Build a peer endpoint URL from base_url with host/port fallback."""

    base_url = base_url_for(peer["host"], peer["port"], peer.get("base_url"))
    return base_url + path


def parse_basic_auth(headers):
    """Return Basic auth username and password from request headers."""

    auth_header = headers.get("authorization", "")
    if not auth_header.lower().startswith("basic "):
        return None, None
    try:
        decoded = base64.b64decode(auth_header.split(" ", 1)[1]).decode("utf-8")
        username, password = decoded.split(":", 1)
        return username, password
    except Exception:
        return None, None


def authenticate(request):
    """Return True when a cookie session or Basic auth is valid."""

    session = request.cookies.get("session")
    with TRACKER_LOCK:
        if session and session in SESSIONS:
            return True

    username, password = parse_basic_auth(request.headers)
    return bool(username and USERS.get(username) == password)


def require_auth(request):
    """Return a 401 response tuple when the request is unauthenticated."""

    if authenticate(request):
        return None
    return ({"error": "Authentication required"}, 401, {"WWW-Authenticate": 'Basic realm="AsynapRous"'})


def active_pool_snapshot():
    """Return a copy of the current online peer pool."""

    with TRACKER_LOCK:
        peers = [
            peer.copy() for peer in PEERS.values()
            if peer.get("online")
        ]
    return sorted(peers, key=lambda item: item["peer_id"])


def registry_snapshot(active_only=False):
    """Return a copy of peer registry state for APIs and UI."""

    with TRACKER_LOCK:
        peers = [
            peer.copy() for peer in PEERS.values()
            if not active_only or peer.get("online")
        ]
    return sorted(peers, key=lambda item: item["peer_id"])


def post_json(url, payload, timeout=POOL_BROADCAST_TIMEOUT):
    """Send one JSON request using only the standard library."""

    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read().decode("utf-8")
    return json.loads(body or "{}")


def broadcast_pool():
    """Push the active peer pool to every currently online peer."""

    pool = active_pool_snapshot()
    payload = {"ok": True, "peers": pool, "time": time.time()}

    for peer in pool:
        url = peer_endpoint(peer, "/pool-update/")
        try:
            post_json(url, payload)
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            print("[Tracker] pool update to {} failed: {}".format(peer["peer_id"], exc))


def schedule_pool_broadcast(delay=POOL_BROADCAST_DELAY):
    """Schedule a best-effort pool broadcast outside the active request."""

    timer = threading.Timer(delay, broadcast_pool)
    timer.daemon = True
    timer.start()


def mark_expired_peers():
    """Mark peers offline when their heartbeat has timed out."""

    now = time.time()
    changed = False
    with TRACKER_LOCK:
        for peer in PEERS.values():
            if peer.get("online") and now - peer.get("last_seen", 0) > HEARTBEAT_TIMEOUT:
                peer["online"] = False
                peer["status"] = "offline"
                peer["last_checked"] = now
                peer["last_error"] = "heartbeat timeout"
                changed = True
    if changed:
        schedule_pool_broadcast(delay=0)
    return changed


def cleanup_loop():
    """Periodically expire peers that stopped sending heartbeat."""

    while True:
        mark_expired_peers()
        time.sleep(CLEANUP_INTERVAL)


def ensure_cleanup_loop():
    """Start the tracker cleanup loop once per process."""

    global CLEANUP_STARTED
    with TRACKER_LOCK:
        if CLEANUP_STARTED:
            return
        CLEANUP_STARTED = True
    thread = threading.Thread(target=cleanup_loop, daemon=True)
    thread.start()


@app.route("/", methods=["GET"])
def home(headers, body, request):
    return ("", 302, {"Location": "/tracker.html"})


@app.route("/login/", methods=["POST"])
def login(headers, body, request):
    payload = parse_payload(headers, body)
    username = payload.get("username", "")
    password = payload.get("password", "")

    if USERS.get(username) != password:
        return require_auth(request)

    token = secrets.token_urlsafe(24)
    with TRACKER_LOCK:
        SESSIONS[token] = {"username": username, "created_at": time.time()}
    headers = {"Set-Cookie": "session={}; Path=/; HttpOnly".format(token)}
    return ({"ok": True, "username": username}, 200, headers)


@app.route("/logout/", methods=["POST"])
def logout(headers, body, request):
    denied = require_auth(request)
    if denied:
        return denied

    payload = parse_payload(headers, body)
    peer_id = payload.get("peer_id")
    changed = False

    with TRACKER_LOCK:
        session = request.cookies.get("session")
        if session:
            SESSIONS.pop(session, None)

        if peer_id in PEERS and PEERS[peer_id].get("online"):
            PEERS[peer_id]["online"] = False
            PEERS[peer_id]["status"] = "offline"
            PEERS[peer_id]["last_checked"] = time.time()
            PEERS[peer_id]["last_error"] = "logout"
            changed = True

    if changed:
        schedule_pool_broadcast()

    headers = {"Set-Cookie": "session=; Path=/; Max-Age=0; HttpOnly"}
    return ({"ok": True}, 200, headers)


@app.route("/submit-info/", methods=["POST"])
def submit_info(headers, body, request):
    denied = require_auth(request)
    if denied:
        return denied

    payload = parse_payload(headers, body)
    peer_id = payload.get("peer_id") or payload.get("id")
    requested_base_url = normalize_base_url(payload.get("base_url") or payload.get("url"))
    parsed_base_url = urlparse(requested_base_url) if requested_base_url else None
    host = payload.get("host") or payload.get("ip") or (
        parsed_base_url.hostname if parsed_base_url and parsed_base_url.hostname else "127.0.0.1"
    )
    port = payload.get("port")
    channels = payload.get("channels", ["general"])

    if isinstance(channels, str):
        channels = [item.strip() for item in channels.split(",") if item.strip()]
    if not peer_id:
        return ({"error": "peer_id is required"}, 400, {})
    if not port and parsed_base_url:
        port = parsed_base_url.port or (443 if parsed_base_url.scheme == "https" else 80)
    if not port:
        return ({"error": "port is required when base_url is not provided"}, 400, {})

    try:
        port = int(port)
    except ValueError:
        return ({"error": "port must be an integer"}, 400, {})

    base_url = base_url_for(host, port, requested_base_url)
    now = time.time()
    changed = False
    with TRACKER_LOCK:
        old_peer = PEERS.get(peer_id)
        changed = (
            old_peer is None
            or not old_peer.get("online")
            or old_peer.get("host") != host
            or old_peer.get("port") != port
            or old_peer.get("base_url") != base_url
            or old_peer.get("channels") != (channels or ["general"])
        )
        PEERS[peer_id] = {
            "peer_id": peer_id,
            "host": host,
            "port": port,
            "base_url": base_url,
            "channels": channels or ["general"],
            "last_seen": now,
            "last_checked": now,
            "online": True,
            "status": "online",
            "last_error": "",
        }
        peer = PEERS[peer_id].copy()

    if changed:
        schedule_pool_broadcast()

    return {"ok": True, "peer": peer, "peers": active_pool_snapshot()}


@app.route("/heartbeat/", methods=["POST"])
def heartbeat(headers, body, request):
    denied = require_auth(request)
    if denied:
        return denied

    payload = parse_payload(headers, body)
    peer_id = payload.get("peer_id")
    if not peer_id:
        return ({"error": "peer_id is required"}, 400, {})

    now = time.time()
    changed = False
    with TRACKER_LOCK:
        peer = PEERS.get(peer_id)
        if not peer:
            return ({"error": "Unknown peer"}, 404, {})
        if not peer.get("online"):
            changed = True
        peer["last_seen"] = now
        peer["last_checked"] = now
        peer["online"] = True
        peer["status"] = "online"
        peer["last_error"] = ""

    if changed:
        schedule_pool_broadcast()
    return {"ok": True, "peer_id": peer_id, "time": now}


@app.route("/get-list/", methods=["GET"])
def get_list(headers, body, request):
    denied = require_auth(request)
    if denied:
        return denied
    mark_expired_peers()
    active_only = request.query.get("active_only") in ("1", "true", "yes")
    return {"ok": True, "peers": registry_snapshot(active_only=active_only)}


@app.route("/add-list/", methods=["POST"])
def add_list(headers, body, request):
    denied = require_auth(request)
    if denied:
        return denied

    payload = parse_payload(headers, body)
    peer_id = payload.get("peer_id")
    channels = payload.get("channels", [])
    if isinstance(channels, str):
        channels = [item.strip() for item in channels.split(",") if item.strip()]
    if not channels:
        channels = ["general"]

    changed = False
    with TRACKER_LOCK:
        if peer_id not in PEERS:
            return ({"error": "Unknown peer"}, 404, {})
        changed = PEERS[peer_id].get("channels") != channels
        PEERS[peer_id]["channels"] = channels
        PEERS[peer_id]["last_seen"] = time.time()
        peer = PEERS[peer_id].copy()

    if changed:
        schedule_pool_broadcast()
    return {"ok": True, "peer": peer}


def create_tracker(ip, port, mode="threading"):
    """Prepare and run the tracker app."""

    ensure_cleanup_loop()
    app.prepare_address(ip, port)
    app.run(mode=mode)
