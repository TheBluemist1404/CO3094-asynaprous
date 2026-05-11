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

"""HTTP request parsing for the AsynapRous daemon."""

from urllib.parse import parse_qs, urlsplit

from .dictionary import CaseInsensitiveDict


class Request:
    """Mutable HTTP request object prepared from raw HTTP bytes."""

    def __init__(self):
        self.method = None
        self.target = None
        self.url = None
        self.path = None
        self.query_string = ""
        self.query = {}
        self.version = None
        self.headers = CaseInsensitiveDict()
        self.cookies = {}
        self.body = ""
        self.body_bytes = b""
        self._raw_headers = ""
        self._raw_body = ""
        self.routes = {}
        self.hook = None

    def extract_request_line(self, header_text):
        """Return method, request target, and HTTP version."""

        try:
            first_line = header_text.splitlines()[0]
            method, target, version = first_line.split()
            return method.upper(), target, version
        except (IndexError, ValueError):
            return None, None, None

    def prepare_headers(self, header_text):
        """Parse HTTP header lines into a case-insensitive dictionary."""

        headers = CaseInsensitiveDict()
        for line in header_text.split("\r\n")[1:]:
            if ":" not in line:
                continue
            key, value = line.split(":", 1)
            headers[key.strip()] = value.strip()
        return headers

    def fetch_headers_body(self, request):
        """Split a raw HTTP message into header and body sections."""

        if isinstance(request, bytes):
            header_bytes, sep, body_bytes = request.partition(b"\r\n\r\n")
            return (
                header_bytes.decode("iso-8859-1", errors="replace"),
                body_bytes if sep else b"",
            )

        header_text, sep, body_text = request.partition("\r\n\r\n")
        return header_text, body_text.encode("utf-8") if sep else b""

    def prepare(self, request, routes=None):
        """Prepare this request from a raw HTTP message."""

        routes = routes or {}
        self.routes = routes
        self._raw_headers, self.body_bytes = self.fetch_headers_body(request)
        self.method, self.target, self.version = self.extract_request_line(self._raw_headers)
        self.headers = self.prepare_headers(self._raw_headers)

        if not self.method:
            return self

        parsed = urlsplit(self.target)
        self.url = self.target
        self.path = parsed.path or "/"
        self.query_string = parsed.query
        self.query = {
            key: values[-1] if len(values) == 1 else values
            for key, values in parse_qs(parsed.query, keep_blank_values=True).items()
        }
        self.body = self.body_bytes.decode("utf-8", errors="replace")
        self._raw_body = self.body
        self.cookies = self.parse_cookies(self.headers.get("cookie", ""))
        self.hook = self.match_route(routes)
        return self

    def match_route(self, routes):
        """Find a registered route, tolerating trailing slash differences."""

        if not routes:
            return None

        candidates = [self.path]
        if self.path != "/" and self.path.endswith("/"):
            candidates.append(self.path.rstrip("/"))
        elif self.path != "/":
            candidates.append(self.path + "/")

        for path in candidates:
            hook = routes.get((self.method, path))
            if hook:
                self.path = path
                return hook
        return None

    def parse_cookies(self, cookie_header):
        """Parse a Cookie header into a dictionary."""

        cookies = {}
        for pair in cookie_header.split(";"):
            if "=" not in pair:
                continue
            key, value = pair.strip().split("=", 1)
            cookies[key] = value
        return cookies

    def prepare_body(self, data, files=None, json=None):
        self.body = data or ""
        self.prepare_content_length(self.body)
        return

    def prepare_content_length(self, body):
        encoded = (body or "").encode("utf-8")
        self.headers["Content-Length"] = str(len(encoded))
        return

    def prepare_auth(self, auth, url=""):
        self.headers["Authorization"] = auth
        return

    def prepare_cookies(self, cookies):
        self.headers["Cookie"] = cookies
