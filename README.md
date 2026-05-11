# AsynapRous HTTP Server And Hybrid P2P Chat

This project implements Assignment 1 for the Computer Network course: a small HTTP framework, a reverse proxy, a tracker/web app, and peer daemons that join a pushed active pool. Chat messages are still sent directly peer-to-peer.

The backend uses only the Python standard library. Browser JavaScript is used only for UI polling and form actions.

## 1. Final Architecture

```mermaid
flowchart LR
    BrowserA["Client 1 Browser"] --> PeerAUI["Peer 1 UI<br/>localhost:5000/peer.html"]
    BrowserB["Client 2 Browser"] --> PeerBUI["Peer 2 UI<br/>localhost:5432/peer.html"]
    BrowserA --> Proxy["Proxy<br/>proxy.local:8080"]
    BrowserB --> Proxy

    Proxy --> Tracker["Tracker/Web App<br/>:9000"]
    Tracker --> Registry["Peer registry<br/>sessions, last_seen, online status"]

    PeerAUI --> PeerA["Peer 1 Server<br/>:5000"]
    PeerBUI --> PeerB["Peer 2 Server<br/>:5432"]

    PeerA -->|login/register/heartbeat| Proxy
    PeerB -->|login/register/heartbeat| Proxy
    Tracker -->|POST /pool-update/| PeerA
    Tracker -->|POST /pool-update/| PeerB
    PeerA -->|POST /send-peer/| PeerB
    PeerB -->|POST /send-peer/| PeerA
```

Final traffic split:

```text
login/logout/heartbeat -> tracker
pool-update -> peer daemons
chat message -> peer-to-peer
peer UI -> local peer daemon only
```

### Proxy

- Entry point: `start_proxy.py`
- Typical address: `proxy.local:8080` or `127.0.0.1:8080`
- Reads `config/proxy.conf`
- Forwards tracker UI/API traffic to the tracker process
- Has no chat UI and stores no chat state

### Tracker

- Entry point: `start_tracker.py`
- Typical address behind proxy: `127.0.0.1:9000`
- Serves tracker UI at `/tracker.html`
- Owns authenticated peer registry:
  - `peer_id`
  - `host`
  - `port`
  - `base_url`
  - global room membership
  - `last_seen`
  - `online`
- Receives peer login/register/logout/heartbeat
- Runs scheduled cleanup every `5s`
- Marks a peer offline when `now - last_seen > 15s`
- Pushes the active pool to online peers with `POST /pool-update/`
- Does not relay chat messages

### Peer

- Entry point: `start_peer.py`
- Each physical client runs its own peer daemon
- Serves peer UI directly:
  - `http://localhost:5000/peer.html`
  - `http://localhost:5432/peer.html`
- Owns local UI state, local messages, login state, and cached active pool
- On login:
  - authenticates through tracker
  - registers its advertised base URL
  - starts heartbeat every `5s`
- Receives tracker-pushed pool updates through `/pool-update/`
- Sends chat messages directly to every active peer except itself

## 2. Communication Modes

Every server process accepts:

```text
--mode threading|callback|coroutine
```

If `--mode` is omitted, the fallback is `threading`.

- `threading`: accepts connections and handles each request in a daemon thread
- `callback`: uses non-blocking sockets with `selectors.DefaultSelector`
- `coroutine`: uses `asyncio.start_server` and stream readers/writers

Use `callback` for the clearest non-blocking demonstration.

## 3. API Summary

### Tracker APIs

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/login/` | Validate credentials and return a session cookie |
| `POST` | `/logout/` | Clear session and optionally mark a peer offline |
| `POST` | `/submit-info/` | Register peer id, host, port, base URL, and default room membership |
| `POST` | `/heartbeat/` | Update a peer's `last_seen` timestamp |
| `GET` | `/get-list/` | Return registry with online/offline status |
| `POST` | `/add-list/` | Compatibility endpoint for room membership updates; the UI uses one global room |

### Peer APIs

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/login/` | Log peer in through tracker, register it, start heartbeat |
| `POST` | `/logout/` | Stop heartbeat, mark peer offline, clear local pool |
| `GET` | `/me/` | Return local peer identity and advertised base URL |
| `GET` | `/channels/` | Return the single global room, `general` |
| `GET` | `/messages/?channel=general` | Return local global-room messages |
| `GET` | `/active-peers/` | Return cached active pool and label current peer as `You` |
| `POST` | `/pool-update/` | Receive tracker-pushed active pool |
| `POST` | `/broadcast-peer/` | Send direct P2P messages to all cached active peers except self |
| `POST` | `/send-peer/` | Receive one direct P2P message |

Default demo users:

| Username | Password |
| --- | --- |
| `admin` | `admin` |
| `client1` | `password` |
| `client2` | `password` |
| `alice` | `password` |
| `bob` | `password` |

## 4. Local Demo

Open four terminals from the project directory.

Terminal 1:

```powershell
python start_tracker.py --server-ip 127.0.0.1 --server-port 9000 --mode callback
```

Terminal 2:

```powershell
python start_proxy.py --server-ip 127.0.0.1 --server-port 8080 --mode callback
```

Terminal 3:

```powershell
python start_peer.py --peer-id client1 --server-ip 127.0.0.1 --server-port 5000 --tracker-url http://127.0.0.1:8080 --username client1 --password password --mode callback
```

Terminal 4:

```powershell
python start_peer.py --peer-id client2 --server-ip 127.0.0.1 --server-port 5432 --tracker-url http://127.0.0.1:8080 --username client2 --password password --mode callback
```

Open:

- Tracker UI: `http://127.0.0.1:8080/tracker.html`
- Peer 1 UI: `http://127.0.0.1:5000/peer.html`
- Peer 2 UI: `http://127.0.0.1:5432/peer.html`

Demo flow:

1. Log into tracker as `admin` / `admin`.
2. Log into peer 1 as `client1` / `password`.
3. Log into peer 2 as `client2` / `password`.
4. Confirm both peers show the same active pool and each marks itself as `You`.
5. Send a message from peer 1.
6. Confirm peer 2 receives it through direct `/send-peer/`.
7. Log out peer 2 and confirm peer 1's active pool removes it.

## 5. Three Physical Devices With Tailscale

Use Tailscale so the three devices behave like they are on the same private LAN.

| Device | Role | Runs |
| --- | --- | --- |
| Device A | Central server | Tracker and proxy |
| Device B | Client 1 | Peer 1 daemon and browser |
| Device C | Client 2 | Peer 2 daemon and browser |

### Tailscale setup

1. Install Tailscale on all devices.
2. Sign in all devices to the same tailnet.
3. Find each device's Tailscale IPv4 address, usually `100.x.y.z`.
4. Optionally use MagicDNS names instead of IP addresses.

Useful references:

- Tailscale install docs: <https://tailscale.com/docs/install>
- Tailscale IP address docs: <https://tailscale.com/kb/1033/ip-and-dns-addresses/>
- MagicDNS docs: <https://tailscale.com/kb/1081/magicdns/>

### Device A: tracker and proxy

If Device A's Tailscale IP is `100.80.1.10`, add this to `config/proxy.conf`:

```nginx
host "100.80.1.10:8080" {
    proxy_pass http://127.0.0.1:9000;
}
```

Run:

```powershell
python start_tracker.py --server-ip 0.0.0.0 --server-port 9000 --mode callback
```

```powershell
python start_proxy.py --server-ip 0.0.0.0 --server-port 8080 --mode callback
```

### Device B: peer 1

Suppose Device B's Tailscale IP is `100.80.1.20`.

```powershell
python start_peer.py --peer-id client1 --server-ip 0.0.0.0 --server-port 5000 --advertise-url http://100.80.1.20:5000 --tracker-url http://100.80.1.10:8080 --username client1 --password password --mode callback
```

Open:

```text
http://localhost:5000/peer.html
```

### Device C: peer 2

Suppose Device C's Tailscale IP is `100.80.1.30`.

```powershell
python start_peer.py --peer-id client2 --server-ip 0.0.0.0 --server-port 5432 --advertise-url http://100.80.1.30:5432 --tracker-url http://100.80.1.10:8080 --username client2 --password password --mode callback
```

Open:

```text
http://localhost:5432/peer.html
```

The tracker displays the address each peer registered through `--advertise-url`, so the tracker should show:

```text
client1 http://100.80.1.20:5000
client2 http://100.80.1.30:5432
```

`--advertise-host <tailscale-ip>` is still supported for the simple LAN case. It is shorthand for `http://<tailscale-ip>:<server-port>`.

## 6. Advertised URL And Hosted Workspaces

The peer must tell the tracker where other processes can call it. For local LAN and Tailscale, `host` plus `port` is enough, but hosted workspaces usually expose a complete HTTPS forwarding URL. The app therefore stores both:

- `host` and `port`: useful for local display and assignment demos
- `base_url`: the actual address used for tracker pool pushes and peer-to-peer messages

Examples:

```powershell
python start_peer.py --peer-id client1 --server-port 5000 --advertise-host 100.80.1.20
```

This registers:

```text
base_url = http://100.80.1.20:5000
```

For GitHub Codespaces or another forwarded HTTPS workspace, use the full forwarded URL:

```powershell
python start_peer.py --peer-id client1 --server-port 5000 --advertise-url https://your-codespace-5000.app.github.dev --tracker-url https://your-tracker-url
```

In that case the tracker and other peers call:

```text
https://your-codespace-5000.app.github.dev/send-peer/
https://your-codespace-5000.app.github.dev/pool-update/
```

## 7. Testing

Syntax check:

```powershell
python -c "import py_compile, pathlib; files=[*pathlib.Path('.').glob('start_*.py'), *pathlib.Path('daemon').glob('*.py'), *pathlib.Path('apps').glob('*.py')]; [py_compile.compile(str(f), doraise=True) for f in files]; print('compiled', len(files), 'files')"
```

Manual checklist:

- Tracker UI loads through proxy.
- Peer UI loads directly from each peer daemon.
- Peer cannot view active pool, send, or receive before login.
- Peer login registers its advertised base URL with tracker and starts heartbeat.
- Tracker shows peer online after login.
- Tracker pushes pool update to all online peers.
- Peer UI shows active pool and marks current peer as `You`.
- Peer broadcast sends to every active peer except self using each peer's `base_url`.
- Peer logout removes it from other peers' active pools.
- Killing a peer without logout marks it offline after about `15s`.
- The same flow works under `threading`, `callback`, and `coroutine`.

Useful checks:

```powershell
curl.exe -i http://127.0.0.1:8080/get-list/ -H "Host: proxy.local:8080" -u admin:admin
```

```powershell
curl.exe -i http://127.0.0.1:5000/active-peers/
```

```powershell
curl.exe -i -X POST http://127.0.0.1:5432/send-peer/ -H "Content-Type: application/json" -d "{\"channel\":\"general\",\"from\":\"manual\",\"text\":\"hello peer2\"}"
```

## 8. Troubleshooting

- `No proxy route for host`: add the exact browser Host header to `config/proxy.conf`.
- Peer registers as `127.0.0.1` on physical devices: pass `--advertise-url http://<tailscale-ip>:<port>` or `--advertise-host <tailscale-ip>`.
- Hosted workspace peer cannot receive messages: pass the full public/forwarded URL through `--advertise-url`.
- Peer cannot receive pool updates or messages: bind with `--server-ip 0.0.0.0`, check firewall, and verify Tailscale reachability.
- Peer stays online after crash for a few seconds: expected; tracker timeout is `15s`.
- Tracker APIs return `401`: log in through tracker UI or use Basic auth.
- Pool is empty after peer login: wait briefly for pushed pool update, then confirm tracker can reach the peer's advertised host and port.

## 9. Limitations

- State is in memory; restarting a process clears sessions, registry, pool cache, and messages.
- Demo users are hard-coded for assignment testing.
- Message and active-peer updates use browser polling, not WebSocket streaming.
- The UI uses one implicit global room, `general`; there is no channel selector.
