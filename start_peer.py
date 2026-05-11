"""Launch one peer daemon process."""

import argparse

from apps import create_peer

PEER_PORT = 5000


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        prog="Peer",
        description="Start a peer HTTP/P2P daemon",
    )
    parser.add_argument("--peer-id", required=True)
    parser.add_argument("--server-ip", default="0.0.0.0")
    parser.add_argument("--server-port", type=int, default=PEER_PORT)
    parser.add_argument(
        "--advertise-host",
        default=None,
        help="Reachable host/IP this peer registers with the tracker.",
    )
    parser.add_argument(
        "--advertise-url",
        default=None,
        help="Full reachable base URL this peer registers with the tracker.",
    )
    parser.add_argument("--tracker-url", default="http://127.0.0.1:8080")
    parser.add_argument("--username", default=None)
    parser.add_argument("--password", default="password")
    parser.add_argument(
        "--mode",
        choices=["threading", "callback", "coroutine"],
        default="threading",
        help="Communication mode. Default is threading.",
    )

    args = parser.parse_args()
    username = args.username or args.peer_id
    create_peer(
        args.server_ip,
        args.server_port,
        args.mode,
        args.peer_id,
        args.tracker_url,
        username,
        args.password,
        args.advertise_host,
        args.advertise_url,
    )
