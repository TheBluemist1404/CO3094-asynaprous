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

"""A tiny decorator-based REST routing layer."""

import inspect

from .backend import create_backend


class AsynapRous:
    """Lightweight route registry for HTTP apps."""

    def __init__(self):
        self.routes = {}
        self.ip = None
        self.port = None

    def prepare_address(self, ip, port):
        """Configure the IP address and port for this app."""

        self.ip = ip
        self.port = port

    def route(self, path, methods=None):
        """Register a function as a route handler."""

        methods = methods or ["GET"]

        def decorator(func):
            normalized_paths = [path]
            if path != "/" and path.endswith("/"):
                normalized_paths.append(path.rstrip("/"))
            elif path != "/":
                normalized_paths.append(path + "/")

            for method in methods:
                for route_path in normalized_paths:
                    self.routes[(method.upper(), route_path)] = func

            func._route_path = path
            func._route_methods = methods

            if inspect.iscoroutinefunction(func):
                async def async_wrapper(*args, **kwargs):
                    print("[AsynapRous] async [{}] {}".format(methods, path))
                    return await func(*args, **kwargs)

                return async_wrapper

            def sync_wrapper(*args, **kwargs):
                print("[AsynapRous] sync [{}] {}".format(methods, path))
                return func(*args, **kwargs)

            return sync_wrapper

        return decorator

    def run(self, mode="threading"):
        """Start the app server."""

        if not self.ip or not self.port:
            raise RuntimeError("Call app.prepare_address(ip, port) before app.run().")
        create_backend(self.ip, self.port, self.routes, mode=mode)
