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

"""Small utility functions for the HTTP daemon."""

from urllib.parse import unquote, urlparse


def get_auth_from_url(url):
    """Extract ``(username, password)`` from a URL."""

    parsed = urlparse(url)
    try:
        return unquote(parsed.username or ""), unquote(parsed.password or "")
    except (AttributeError, TypeError):
        return "", ""
