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

"""Case-insensitive mapping helpers used by the HTTP daemon."""

from collections.abc import MutableMapping


class CaseInsensitiveDict(MutableMapping):
    """Dictionary that stores string keys case-insensitively."""

    def __init__(self, *args, **kwargs):
        self.store = {}
        self.update(dict(*args, **kwargs))

    def __getitem__(self, key):
        return self.store[key.lower()]

    def __setitem__(self, key, value):
        self.store[key.lower()] = value

    def __delitem__(self, key):
        del self.store[key.lower()]

    def __iter__(self):
        return iter(self.store)

    def __len__(self):
        return len(self.store)

    def get(self, key, default=None):
        return self.store.get(key.lower(), default)

    def copy(self):
        return CaseInsensitiveDict(self.store.copy())
