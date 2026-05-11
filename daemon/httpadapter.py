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

"""HTTP adapter that connects sockets to AsynapRous route handlers."""

import asyncio
import inspect

from .request import Request
from .response import Response


class HttpAdapter:
    """Receive raw HTTP requests, dispatch routes, and build responses."""

    def __init__(self, ip, port, conn, connaddr, routes):
        self.ip = ip
        self.port = port
        self.conn = conn
        self.connaddr = connaddr
        self.routes = routes or {}
        self.request = Request()
        self.response = Response()

    @staticmethod
    def request_is_complete(data):
        """Return True when the HTTP headers and declared body are present."""

        if b"\r\n\r\n" not in data:
            return False
        header, _, body = data.partition(b"\r\n\r\n")
        content_length = 0
        for line in header.decode("iso-8859-1", errors="replace").split("\r\n")[1:]:
            if line.lower().startswith("content-length:"):
                try:
                    content_length = int(line.split(":", 1)[1].strip())
                except ValueError:
                    content_length = 0
                break
        return len(body) >= content_length

    @staticmethod
    def read_http_request(conn):
        """Read one HTTP request from a blocking socket."""

        chunks = []
        data = b""
        while True:
            chunk = conn.recv(4096)
            if not chunk:
                break
            chunks.append(chunk)
            data = b"".join(chunks)
            if HttpAdapter.request_is_complete(data):
                break
        return data

    @staticmethod
    async def read_http_request_async(reader):
        """Read one HTTP request from an asyncio StreamReader."""

        data = b""
        while True:
            chunk = await reader.read(4096)
            if not chunk:
                break
            data += chunk
            if HttpAdapter.request_is_complete(data):
                break
        return data

    def handle_client(self, conn, addr, routes):
        """Handle a blocking socket client."""

        self.conn = conn
        self.connaddr = addr
        try:
            raw_request = self.read_http_request(conn)
            response = self.process_request(raw_request, routes)
            conn.sendall(response)
        finally:
            conn.close()

    async def handle_client_coroutine(self, reader, writer, routes=None):
        """Handle an asyncio client."""

        raw_request = await self.read_http_request_async(reader)
        response = await self.process_request_async(raw_request, routes or self.routes)
        writer.write(response)
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    def process_request(self, raw_request, routes=None):
        """Build a raw HTTP response for a raw HTTP request."""

        req = Request().prepare(raw_request, routes or self.routes)
        if not req.method:
            return Response.json({"error": "Bad request"}, status=400)

        if req.hook:
            try:
                result = self.invoke_handler(req.hook, req)
                if inspect.isawaitable(result):
                    result = asyncio.run(result)
                return Response.from_handler_result(result)
            except Exception as exc:
                print("[HttpAdapter] route error: {}".format(exc))
                return Response.json({"error": "Internal server error"}, status=500)

        return Response().build_response(req)

    async def process_request_async(self, raw_request, routes=None):
        """Async version of ``process_request`` for coroutine mode."""

        req = Request().prepare(raw_request, routes or self.routes)
        if not req.method:
            return Response.json({"error": "Bad request"}, status=400)

        if req.hook:
            try:
                result = self.invoke_handler(req.hook, req)
                if inspect.isawaitable(result):
                    result = await result
                return Response.from_handler_result(result)
            except Exception as exc:
                print("[HttpAdapter] async route error: {}".format(exc))
                return Response.json({"error": "Internal server error"}, status=500)

        return Response().build_response(req)

    def invoke_handler(self, hook, req):
        """Call a route handler while supporting old and new signatures."""

        signature = inspect.signature(hook)
        params = list(signature.parameters.values())
        accepts_request = any(param.name == "request" for param in params)
        positional = [
            param for param in params
            if param.kind in (param.POSITIONAL_ONLY, param.POSITIONAL_OR_KEYWORD)
        ]

        if accepts_request or len(positional) >= 3:
            return hook(req.headers, req.body, req)
        if len(positional) == 2:
            return hook(req.headers, req.body)
        if len(positional) == 1:
            return hook(req)
        return hook()

    def build_proxy_headers(self, proxy):
        """Return headers that could be added to proxied requests."""

        return {}
