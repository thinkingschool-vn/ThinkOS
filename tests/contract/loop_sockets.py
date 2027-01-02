"""The pair of sockets that every new event loop makes for itself, without the wait that can last for ever.

Windows has no such pair, so Python connects to a port of its own: it starts the connection, does not look whether it
fails, and waits without a limit until it arrives. Windows may pick two ports whose last connection ended a moment ago
and refuse the new one (error 10048). That happens when a run has used thousands of ports, and then asyncio.run never
comes back: no timeout inside the loop can help, as the loop does not exist yet.
"""
from __future__ import annotations

import os
import socket

ATTEMPTS = 20


def socketpair(family=socket.AF_INET, type=socket.SOCK_STREAM, proto=0) -> tuple:
    """As socket.socketpair, but a connection that fails is an error at once, and then other ports are tried."""
    for left in reversed(range(ATTEMPTS)):
        try:
            return _pair()
        except OSError:
            if not left:
                raise
    raise AssertionError


def _pair() -> tuple:
    with socket.create_server(("127.0.0.1", 0)) as listener:
        near = socket.create_connection(listener.getsockname())
        try:
            far, _ = listener.accept()
        except OSError:
            near.close()
            raise
    if far.getpeername() != near.getsockname():
        near.close()
        far.close()
        raise ConnectionError("another program connected")
    return far, near


def install() -> None:
    if os.name == "nt":
        socket.socketpair = socketpair
