"""Application-level outbound guard (Stage A). Loaded automatically when this directory is on
PYTHONPATH and NETGUARD=1. Allows only loopback and Unix sockets; every other connect or DNS lookup
raises PermissionError. It covers this Python process and Python children that inherit PYTHONPATH;
it cannot stop non-Python programs or children started with a clean environment."""

import os
import socket

if os.environ.get("NETGUARD") == "1":
    _LOOPBACK = {"127.0.0.1", "::1", "localhost"}
    _connect, _connect_ex, _getaddrinfo = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo

    def _check(address):
        if isinstance(address, (str, bytes)):  # AF_UNIX path
            return
        host = address[0] if isinstance(address, tuple) else address
        if host not in _LOOPBACK:
            raise PermissionError(f"NETGUARD: outbound connection to {host!r} blocked")

    def connect(self, address):
        _check(address)
        return _connect(self, address)

    def connect_ex(self, address):
        _check(address)
        return _connect_ex(self, address)

    def getaddrinfo(host, *args, **kwargs):
        if host not in _LOOPBACK and host is not None:
            raise PermissionError(f"NETGUARD: DNS lookup of {host!r} blocked")
        return _getaddrinfo(host, *args, **kwargs)

    socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo = connect, connect_ex, getaddrinfo
