#
# Copyright (C) 2026 pdnguyen of HCMC University of Technology VNU-HCM.
# All rights reserved.
# This file is part of the CO3093/CO3094 course.
#
# AsynApRous release
#
# The authors hereby grant to Licensee personal permission to use
# and modify the Licensed Source Code for the sole purpose of studying
# while attending the course
#

"""HTTP response builders for static files, JSON, and errors."""

import datetime
import json
import mimetypes
from pathlib import Path

from .dictionary import CaseInsensitiveDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WWW_DIR = PROJECT_ROOT / "www"
STATIC_DIR = PROJECT_ROOT / "static"

REASONS = {
    200: "OK",
    201: "Created",
    204: "No Content",
    302: "Found",
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    500: "Internal Server Error",
    502: "Bad Gateway",
}


class Response:
    """Build raw HTTP/1.1 response bytes."""

    def __init__(self, request=None):
        self.status_code = None
        self.headers = CaseInsensitiveDict()
        self.url = None
        self.encoding = "utf-8"
        self.history = []
        self.reason = None
        self.cookies = CaseInsensitiveDict()
        self.elapsed = datetime.timedelta(0)
        self.request = request
        self._content = b""
        self._header = b""

    def get_mime_type(self, path):
        mime_type, _ = mimetypes.guess_type(path)
        return mime_type or "application/octet-stream"

    def build_content(self, path, base_dir):
        filepath = (base_dir / path.lstrip("/")).resolve()
        try:
            filepath.relative_to(base_dir.resolve())
        except ValueError:
            return -1, b""

        try:
            return filepath.stat().st_size, filepath.read_bytes()
        except OSError:
            return -1, b""

    def build_response_header(self, request):
        return self.make_response(self._content, self.status_code, self.headers)

    def build_notfound(self):
        return self.make_response(
            b"404 Not Found",
            status=404,
            headers={"Content-Type": "text/plain; charset=utf-8"},
        )

    def build_response(self, request, envelop_content=None):
        """Return a static-file response unless ``envelop_content`` is given."""

        if envelop_content is not None:
            return self.from_handler_result(envelop_content)

        path = request.path or "/"
        if path == "/":
            path = "/index.html"

        if path.startswith(("/css/", "/js/", "/images/")):
            base_dir = STATIC_DIR
        else:
            base_dir = WWW_DIR

        length, content = self.build_content(path, base_dir)
        if length < 0:
            return self.build_notfound()

        return self.make_response(
            content,
            status=200,
            headers={"Content-Type": self.get_mime_type(path)},
        )

    @classmethod
    def json(cls, data, status=200, headers=None):
        body = json.dumps(data).encode("utf-8")
        merged = {"Content-Type": "application/json; charset=utf-8"}
        if headers:
            merged.update(headers)
        return cls.make_response(body, status=status, headers=merged)

    @classmethod
    def unauthorized(cls, message="Authentication required"):
        return cls.json(
            {"error": message},
            status=401,
            headers={"WWW-Authenticate": 'Basic realm="AsynapRous"'},
        )

    @classmethod
    def from_handler_result(cls, result):
        """Convert a route handler return value into raw HTTP response bytes."""

        status = 200
        headers = {}
        body = result

        if isinstance(result, tuple):
            if len(result) == 3:
                body, status, headers = result
            elif len(result) == 2:
                body, status = result

        if isinstance(body, bytes):
            content = body
            headers.setdefault("Content-Type", "application/octet-stream")
        elif isinstance(body, str):
            content = body.encode("utf-8")
            headers.setdefault("Content-Type", "text/plain; charset=utf-8")
        elif body is None:
            content = b""
        else:
            content = json.dumps(body).encode("utf-8")
            headers.setdefault("Content-Type", "application/json; charset=utf-8")

        return cls.make_response(content, status=status, headers=headers)

    @classmethod
    def make_response(cls, body=b"", status=200, headers=None):
        reason = REASONS.get(status, "OK")
        headers = headers or {}
        body = body or b""

        lines = [
            "HTTP/1.1 {} {}".format(status, reason),
            "Date: {}".format(datetime.datetime.utcnow().strftime("%a, %d %b %Y %H:%M:%S GMT")),
            "Server: AsynapRous",
            "Content-Length: {}".format(len(body)),
            "Connection: close",
        ]

        for key, value in headers.items():
            if value is None:
                continue
            if isinstance(value, (list, tuple)):
                for item in value:
                    lines.append("{}: {}".format(key, item))
            else:
                lines.append("{}: {}".format(key, value))

        return ("\r\n".join(lines) + "\r\n\r\n").encode("iso-8859-1") + body
