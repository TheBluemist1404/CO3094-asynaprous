# reverse_proxy.py
#
# Copyright (C) 2026 pdnguyen of HCMC University of Technology VNU-HCM.
# All rights reserved.
# This file is part of the CO3093/CO3094 course,
# and is released under the "MIT License Agreement". Please see the LICENSE
# file that should have been included as part of this package.
#
# AsynapRous release
#
# The authors hereby grant to Licensee personal permission to use
# and modify the Licensed Source Code for the sole purpose of studying
# while attending the course
#

"""Launch the reverse proxy process."""

import argparse
import re

from daemon import create_proxy

PROXY_PORT = 8080


def parse_virtual_hosts(config_file):
    """Parse host blocks from ``config/proxy.conf``."""

    with open(config_file, "r", encoding="utf-8") as file:
        config_text = file.read()

    host_blocks = re.findall(r'host\s+"([^"]+)"\s*\{(.*?)\}', config_text, re.DOTALL)
    routes = {}

    for host, block in host_blocks:
        proxy_passes = re.findall(r'proxy_pass\s+http://([^\s;]+);', block)
        policy_match = re.search(r'dist_policy\s+([\w-]+)', block)
        policy = policy_match.group(1) if policy_match else "round-robin"

        if len(proxy_passes) == 1:
            routes[host] = (proxy_passes[0], policy)
        else:
            routes[host] = (proxy_passes, policy)

    for key, value in routes.items():
        print("[ProxyConfig] {} -> {}".format(key, value))
    return routes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="Proxy", description="", epilog="Proxy daemon")
    parser.add_argument("--server-ip", default="0.0.0.0")
    parser.add_argument("--server-port", type=int, default=PROXY_PORT)
    parser.add_argument("--config", default="config/proxy.conf")
    parser.add_argument(
        "--mode",
        choices=["threading", "callback", "coroutine"],
        default="threading",
        help="Communication mode. Default is threading.",
    )

    args = parser.parse_args()
    routes = parse_virtual_hosts(args.config)
    create_proxy(args.server_ip, args.server_port, routes, mode=args.mode)
