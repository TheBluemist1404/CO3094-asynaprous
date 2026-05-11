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

"""Backend server with threading, callback, and coroutine modes."""

import asyncio
import inspect
import selectors
import socket
import threading
from dataclasses import dataclass

from .httpadapter import HttpAdapter

VALID_MODES = {"threading", "callback", "coroutine"}
mode_async = "threading"


def normalize_mode(mode):
    """Return a supported mode, falling back to threading."""

    if mode in VALID_MODES:
        return mode
    print("[Backend] Unsupported mode '{}', fallback to threading".format(mode))
    return "threading"


def print_routes(routes):
    if not routes:
        return
    print("[Backend] route settings")
    for key, value in routes.items():
        marker = "**ASYNC** " if inspect.iscoroutinefunction(value) else ""
        print("   + ('{}', '{}'): {}{}".format(key[0], key[1], marker, value))


def handle_client(ip, port, conn, addr, routes):
    """Handle a single client connection."""

    daemon = HttpAdapter(ip, port, conn, addr, routes)
    daemon.handle_client(conn, addr, routes)


def run_threading_backend(ip, port, routes):
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((ip, port))
    server.listen(50)
    print("[Backend] Listening on {}:{} with threading mode".format(ip, port))
    print_routes(routes)

    while True:
        conn, addr = server.accept()
        client_thread = threading.Thread(
            target=handle_client,
            args=(ip, port, conn, addr, routes),
            daemon=True,
        )
        client_thread.start()


@dataclass
class ConnectionState:
    addr: tuple
    inb: bytes = b""
    outb: bytes = b""


def run_callback_backend(ip, port, routes):
    selector = selectors.DefaultSelector()
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((ip, port))
    server.listen(50)
    server.setblocking(False)
    selector.register(server, selectors.EVENT_READ, data=None)
    print("[Backend] Listening on {}:{} with callback mode".format(ip, port))
    print_routes(routes)

    while True:
        for key, mask in selector.select(timeout=None):
            if key.data is None:
                conn, addr = server.accept()
                conn.setblocking(False)
                selector.register(conn, selectors.EVENT_READ, ConnectionState(addr))
                continue

            conn = key.fileobj
            state = key.data
            try:
                if mask & selectors.EVENT_READ:
                    chunk = conn.recv(4096)
                    if chunk:
                        state.inb += chunk
                        if HttpAdapter.request_is_complete(state.inb):
                            adapter = HttpAdapter(ip, port, conn, state.addr, routes)
                            state.outb = adapter.process_request(state.inb, routes)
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
                print("[Backend] callback connection error: {}".format(exc))
                selector.unregister(conn)
                conn.close()


async def run_coroutine_backend(ip, port, routes):
    async def handle(reader, writer):
        addr = writer.get_extra_info("peername")
        adapter = HttpAdapter(ip, port, None, addr, routes)
        await adapter.handle_client_coroutine(reader, writer, routes)

    server = await asyncio.start_server(handle, ip, port)
    print("[Backend] Listening on {}:{} with coroutine mode".format(ip, port))
    print_routes(routes)
    async with server:
        await server.serve_forever()


def run_backend(ip, port, routes=None, mode="threading"):
    """Start the backend server in the selected mode."""

    global mode_async
    routes = routes or {}
    mode_async = normalize_mode(mode or "threading")

    if mode_async == "coroutine":
        asyncio.run(run_coroutine_backend(ip, port, routes))
    elif mode_async == "callback":
        run_callback_backend(ip, port, routes)
    else:
        run_threading_backend(ip, port, routes)


def create_backend(ip, port, routes=None, mode="threading"):
    """Entry point for creating and running the backend server."""

    run_backend(ip, port, routes or {}, mode)
