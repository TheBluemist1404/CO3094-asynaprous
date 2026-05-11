#
# Copyright (C) 2026 pdnguyen of HCMC University of Technology VNU-HCM.
# All rights reserved.
# This file is part of the CO3093/CO3094 course.
#
# AsynapRous release
#
# The authors hereby grant to Licensee personal permission to use
# and modify the Licensed Source Code for the sole purpose of studying
# while attending the course
#

"""Reverse proxy with threading, callback, and coroutine modes."""

import asyncio
import selectors
import socket
import threading
from dataclasses import dataclass

from .httpadapter import HttpAdapter
from .response import Response

VALID_MODES = {"threading", "callback", "coroutine"}
ROUND_ROBIN_INDEX = {}


def normalize_mode(mode):
    if mode in VALID_MODES:
        return mode
    print("[Proxy] Unsupported mode '{}', fallback to threading".format(mode))
    return "threading"


def extract_hostname(raw_request):
    """Read the Host header from a raw HTTP request."""

    header = raw_request.partition(b"\r\n\r\n")[0]
    for line in header.decode("iso-8859-1", errors="replace").split("\r\n")[1:]:
        if line.lower().startswith("host:"):
            return line.split(":", 1)[1].strip()
    return ""


def split_host_port(target):
    """Split a host:port target string into host and integer port."""

    if ":" not in target:
        return target, 80
    host, port = target.rsplit(":", 1)
    return host, int(port)


def forward_request(host, port, request):
    """Forward raw HTTP bytes to one backend and return raw response bytes."""

    try:
        with socket.create_connection((host, port), timeout=5) as backend:
            backend.sendall(request)
            response = b""
            while True:
                chunk = backend.recv(4096)
                if not chunk:
                    break
                response += chunk
            return response
    except OSError as exc:
        print("[Proxy] backend {}:{} error: {}".format(host, port, exc))
        return Response.json({"error": "Bad gateway"}, status=502)


def resolve_routing_policy(hostname, routes):
    """Resolve a request hostname to a backend target."""

    route = routes.get(hostname)
    if route is None and ":" in hostname:
        route = routes.get(hostname.split(":", 1)[0])
    if route is None:
        return None, None

    proxy_map, policy = route
    if isinstance(proxy_map, str):
        return split_host_port(proxy_map)

    if not proxy_map:
        return None, None

    if policy == "round-robin":
        index = ROUND_ROBIN_INDEX.get(hostname, 0) % len(proxy_map)
        ROUND_ROBIN_INDEX[hostname] = index + 1
        return split_host_port(proxy_map[index])

    return split_host_port(proxy_map[0])


def proxy_response(raw_request, routes):
    """Resolve and forward a raw request through the configured proxy routes."""

    hostname = extract_hostname(raw_request)
    resolved_host, resolved_port = resolve_routing_policy(hostname, routes)
    if not resolved_host:
        return Response.json(
            {"error": "No proxy route for host '{}'".format(hostname)},
            status=404,
        )

    print("[Proxy] {} -> {}:{}".format(hostname, resolved_host, resolved_port))
    return forward_request(resolved_host, resolved_port, raw_request)


def handle_client(ip, port, conn, addr, routes):
    """Handle a blocking proxy client."""

    try:
        raw_request = HttpAdapter.read_http_request(conn)
        conn.sendall(proxy_response(raw_request, routes))
    finally:
        conn.close()


def run_threading_proxy(ip, port, routes):
    proxy = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    proxy.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    proxy.bind((ip, port))
    proxy.listen(50)
    print("[Proxy] Listening on {}:{} with threading mode".format(ip, port))

    while True:
        conn, addr = proxy.accept()
        client_thread = threading.Thread(
            target=handle_client,
            args=(ip, port, conn, addr, routes),
            daemon=True,
        )
        client_thread.start()


@dataclass
class ProxyState:
    addr: tuple
    inb: bytes = b""
    outb: bytes = b""


def run_callback_proxy(ip, port, routes):
    selector = selectors.DefaultSelector()
    proxy = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    proxy.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    proxy.bind((ip, port))
    proxy.listen(50)
    proxy.setblocking(False)
    selector.register(proxy, selectors.EVENT_READ, data=None)
    print("[Proxy] Listening on {}:{} with callback mode".format(ip, port))

    while True:
        for key, mask in selector.select(timeout=None):
            if key.data is None:
                conn, addr = proxy.accept()
                conn.setblocking(False)
                selector.register(conn, selectors.EVENT_READ, ProxyState(addr))
                continue

            conn = key.fileobj
            state = key.data
            try:
                if mask & selectors.EVENT_READ:
                    chunk = conn.recv(4096)
                    if chunk:
                        state.inb += chunk
                        if HttpAdapter.request_is_complete(state.inb):
                            state.outb = proxy_response(state.inb, routes)
                            selector.modify(conn, selectors.EVENT_WRITE, state)
                    else:
                        selector.unregister(conn)
                        conn.close()

                if mask & selectors.EVENT_WRITE:
                    if state.outb:
                        sent = conn.send(state.outb)
                        state.outb = state.outb[sent:]
                    if not state.outb:
                        selector.unregister(conn)
                        conn.close()
            except (BlockingIOError, InterruptedError):
                continue
            except OSError as exc:
                print("[Proxy] callback connection error: {}".format(exc))
                selector.unregister(conn)
                conn.close()


async def run_coroutine_proxy(ip, port, routes):
    async def handle(reader, writer):
        raw_request = await HttpAdapter.read_http_request_async(reader)
        response = await asyncio.to_thread(proxy_response, raw_request, routes)
        writer.write(response)
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(handle, ip, port)
    print("[Proxy] Listening on {}:{} with coroutine mode".format(ip, port))
    async with server:
        await server.serve_forever()


def run_proxy(ip, port, routes, mode="threading"):
    """Start the proxy server."""

    mode = normalize_mode(mode or "threading")
    if mode == "coroutine":
        asyncio.run(run_coroutine_proxy(ip, port, routes))
    elif mode == "callback":
        run_callback_proxy(ip, port, routes)
    else:
        run_threading_proxy(ip, port, routes)


def create_proxy(ip, port, routes, mode="threading"):
    """Entry point for launching the proxy server."""

    run_proxy(ip, port, routes, mode=mode)
