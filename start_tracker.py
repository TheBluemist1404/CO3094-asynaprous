"""Launch the tracker/web app process."""

import argparse

from apps import create_tracker

TRACKER_PORT = 9000


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        prog="Tracker",
        description="Start the tracker/web application process",
    )
    parser.add_argument("--server-ip", default="0.0.0.0")
    parser.add_argument("--server-port", type=int, default=TRACKER_PORT)
    parser.add_argument(
        "--mode",
        choices=["threading", "callback", "coroutine"],
        default="threading",
        help="Communication mode. Default is threading.",
    )

    args = parser.parse_args()
    create_tracker(args.server_ip, args.server_port, mode=args.mode)
