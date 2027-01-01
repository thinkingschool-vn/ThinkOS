"""ThinkOS behind the Rust server: the same main.app, on a private loopback port, for one caller only.

    started by thinkos-server, never by hand. Contract: docs/dev/rust/dot-2-dac-ta.md, sections 2.1 to 2.3,
    and dot-3-dac-ta.md, section 3; dot-4-dac-ta.md, section 3 for the line

- The Rust server writes one line to stdin with a key. Every request must carry it: any program on this machine can
  reach the port, and main.app trusts a caller on 127.0.0.1.
- Each request also names the address that really called. It goes back into the ASGI scope, so main.app decides who is
  local and who is not exactly as if uvicorn had taken the connection itself.
- stdin closing means the Rust server is gone: stop.

`python main.py` and `uvicorn main:app` do not use this file.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import secrets
import socket
import sys
import threading

import uvicorn
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

import sign_in_verdict
import thinkos_line
import thinkos_plans

VERSION = 1
ANNOUNCEMENT_PREFIX = "THINKOS-BRIDGE "
HEADER_PREFIX = b"x-thinkos-"
KEY_HEADER = b"x-thinkos-key"
PEER_HEADER = b"x-thinkos-peer"
SIGN_IN_HEADER = b"x-thinkos-sign-in"
CAN_HEADER = b"x-thinkos-can"

MAX_HELLO_BYTES = 1024
KEEP_ALIVE_S = 75          # longer than the 60 s after which the Rust server drops an idle connection
GRACEFUL_STOP_S = 3        # then open streams and sockets are cut; the Rust server waits 10 s in all
FORCED_STOP_S = 15         # a stop that hangs is ended here: the Rust server may be dead, or not know of the stop

_KEY = re.compile(r"[0-9a-f]{64}")
_PEER = re.compile(rb"([0-9A-Fa-f:.]{2,45}) ([1-9][0-9]{0,4})")


class BridgeError(Exception):
    """The start-up talk with the Rust server went wrong. The text never holds what was received."""


# ---- one request ----

def parse_peer(value: bytes):
    """`<ip> <port>` as the (host, port) uvicorn takes from a socket, None when it is anything else."""
    match = _PEER.fullmatch(value)
    if match is None:
        return None
    port = int(match[2])
    try:
        address = ipaddress.ip_address(match[1].decode("ascii"))
    except ValueError:
        return None
    if port > 65535:
        return None
    # inet_ntop is what getpeername uses; str(address) writes an IPv4-mapped address differently before Python 3.13.
    family = socket.AF_INET if address.version == 4 else socket.AF_INET6
    return socket.inet_ntop(family, address.packed), port


class KeyGate:
    """Lets through only what the Rust server sent, and puts the real caller back into the scope."""

    def __init__(self, app, key: bytes):
        self._app = app
        self._key = key

    async def __call__(self, scope, receive, send):
        kind = scope["type"]
        if kind == "lifespan":
            return await self._app(scope, receive, send)
        if kind not in ("http", "websocket"):
            raise RuntimeError(f"unknown ASGI call: {kind}")
        peer = self._caller(scope["headers"])
        if peer is None:
            return await _refuse(kind, receive, send)
        checks, offers = _values(scope["headers"], SIGN_IN_HEADER), _values(scope["headers"], CAN_HEADER)
        # In place, as uvicorn's own proxy middleware does: its access log reads this same dict.
        scope["client"] = peer
        scope["headers"] = [pair for pair in scope["headers"] if not pair[0].startswith(HEADER_PREFIX)]
        scope[sign_in_verdict.SCOPE_KEY] = sign_in_verdict.parse(checks[0]) if len(checks) == 1 else None
        scope[thinkos_plans.SCOPE_KEY] = thinkos_plans.parse(offers[0]) if len(offers) == 1 else None
        return await self._app(scope, receive, send)

    def _caller(self, headers):
        keys, peers = _values(headers, KEY_HEADER), _values(headers, PEER_HEADER)
        if len(keys) != 1 or len(peers) != 1 or not secrets.compare_digest(keys[0], self._key):
            return None
        return parse_peer(peers[0])


def _values(headers, wanted: bytes) -> list:
    return [value for name, value in headers if name == wanted]


async def _refuse(kind: str, receive, send) -> None:
    if kind == "websocket":
        await receive()
        await send({"type": "websocket.close", "code": 1008})   # before accept: the caller gets a 403
        return
    await send({"type": "http.response.start", "status": 403, "headers": [
        (b"content-type", b"text/plain; charset=utf-8"), (b"content-length", b"9"), (b"connection", b"close")]})
    await send({"type": "http.response.body", "body": b"Forbidden"})


# ---- start and stop ----

def take_stdin() -> int:
    """Move the pipe from the Rust server to a descriptor of our own and leave the null device as stdin.

    Children get stdin by default. With the pipe there, one that reads stdin would wait forever (and on Windows even
    one that only looks at it, while our own read is pending). os.dup gives a descriptor no child inherits."""
    private = os.dup(0)
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)
    return private


def read_hello(pipe: int) -> tuple:
    """(key, port of the line or None) from the one line the Rust server writes first. Reads no byte past that line."""
    line = b""
    while not line.endswith(b"\n"):
        byte = os.read(pipe, 1)
        if not byte or len(line) >= MAX_HELLO_BYTES:
            raise BridgeError("no key on stdin")
        line += byte
    try:
        hello = json.loads(line)
    except (ValueError, RecursionError):
        hello = None
    if not isinstance(hello, dict):
        raise BridgeError("the line on stdin is not a hello")
    if type(hello.get("v")) is not int or hello["v"] != VERSION:
        raise BridgeError(f"the hello on stdin is not version {VERSION}")
    key = hello.get("key")
    if not isinstance(key, str) or _KEY.fullmatch(key) is None:
        raise BridgeError("the key on stdin is not 64 hex digits")
    line_port = hello.get("line_port")
    if line_port is not None and (type(line_port) is not int or not 0 < line_port < 65536):
        raise BridgeError("the line port on stdin is not a port")
    return key.encode("ascii"), line_port


def announce(**said) -> None:
    """One line for the Rust server, in one write so that no other thread's output lands inside it."""
    line = ANNOUNCEMENT_PREFIX + json.dumps({"v": VERSION, **said})
    sys.stdout.flush()
    # The line break in front ends a line that another thread may have half written.
    os.write(1, (("\n" if said.get("ready") else "") + line + "\n").encode("ascii"))


def listen() -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform == "win32":
        # Windows lets another program take a bound port with SO_REUSEADDR, and it would then be sent the key.
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    listener.bind(("127.0.0.1", 0))
    return listener


_held = []   # sockets that stay open until this process ends


def hold(listener: socket.socket) -> None:
    """Keep the port when uvicorn closes its listener, which it does first when it stops. Another program could take a
    free port, and the Rust server would send it the key and the next caller's cookies."""
    _held.append(listener.dup())


def heed_env_file(path: str) -> None:
    """JAVIS_HOST and JAVIS_PORT of .env, which the Rust server does not read: say so when they are ignored.

    An install that listens to the network asks for sign-in even before there is a password (config.require_login). Going
    by this process's JAVIS_HOST that would silently end, so it stays on."""
    from dotenv import dotenv_values
    wanted = dotenv_values(path)
    ignored = [name for name in ("JAVIS_HOST", "JAVIS_PORT") if wanted.get(name) and wanted[name] != os.environ.get(name)]
    if not ignored:
        return
    print(f"[thinkos-bridge] {' and '.join(ignored)} in .env is not used by thinkos-server. Set THINKOS_HOST and "
          "THINKOS_PORT, or pass --host and --port.", file=sys.stderr, flush=True)
    if "JAVIS_HOST" in ignored and wanted["JAVIS_HOST"].strip().lower() not in ("127.0.0.1", "localhost", "::1"):
        if not wanted.get("JAVIS_REQUIRE_LOGIN"):
            os.environ["JAVIS_REQUIRE_LOGIN"] = os.environ.get("JAVIS_REQUIRE_LOGIN") or "1"   # blank is not set


class Server(uvicorn.Server):
    """uvicorn's server, which also says when it is ready and stops when the Rust server is gone."""

    def __init__(self, config: uvicorn.Config, state_dir: str, gone: threading.Event):
        super().__init__(config)
        self._state_dir = state_dir
        self._gone = gone

    async def startup(self, sockets=None) -> None:
        await super().startup(sockets=sockets)
        if self.started and not self._gone.is_set():
            announce(ready=True, state_dir=self._state_dir)

    def handle_exit(self, sig, frame) -> None:
        thinkos_line.stop()
        super().handle_exit(sig, frame)

    async def shutdown(self, sockets=None) -> None:
        # Not only when stdin ends: on SIGTERM the Rust server still sends requests here, and the port is held.
        threading.Thread(target=_force_exit, name="thinkos-bridge-stop", daemon=True).start()
        await super().shutdown(sockets=sockets)

    async def on_tick(self, counter: int) -> bool:
        self.should_exit = self.should_exit or self._gone.is_set()
        return await super().on_tick(counter)


def _watch(pipe: int, gone: threading.Event) -> None:
    """Runs in its own thread until the Rust server closes the pipe, on purpose or by dying."""
    try:
        while os.read(pipe, 1024):
            pass
    except OSError:   # Windows can report a broken pipe instead of an end of file
        pass
    # Before anything else: the port of the line is free again, and whoever takes it must not be sent the key.
    thinkos_line.leave()
    gone.set()
    _force_exit()


def _force_exit() -> None:
    threading.Event().wait(FORCED_STOP_S)
    print("[thinkos-bridge] the stop took too long, exiting now", file=sys.stderr, flush=True)
    os._exit(1)


def _load_main(gone: threading.Event):
    import server_lock
    server_lock.hold(stop=gone.is_set)   # before main: the server before this one may still be stopping
    import main   # reads .env and the settings: the whole of ThinkOS
    return main.app, os.path.abspath(main.cfgmod.STATE_DIR)


def server_config(app, key: bytes) -> uvicorn.Config:
    """uvicorn as `python main.py` sets it up, except that the caller's address comes from the Rust server."""
    import ws_compat
    trusted = os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1")   # uvicorn's own default
    return uvicorn.Config(KeyGate(ProxyHeadersMiddleware(app, trusted_hosts=trusted), key), proxy_headers=False,
                          ws_per_message_deflate=ws_compat.wanted(), timeout_keep_alive=KEEP_ALIVE_S,
                          timeout_graceful_shutdown=GRACEFUL_STOP_S)


BEHIND_RUST = "THINKOS_BEHIND_RUST"   # tells main.py that another process holds the public port


def run(load=None) -> int:
    """Serve until told to stop. `load` returns an app and its state folder, None: ThinkOS. Returns the exit code."""
    if sys.stdin is not None and sys.stdin.isatty():
        return _not_by_hand("stdin is a terminal")
    try:
        pipe = take_stdin()
        key, line_port = read_hello(pipe)
    except (BridgeError, OSError) as exc:
        return _not_by_hand(str(exc))
    # stdout is a pipe here, which Python would fill block by block and, on Windows, in the local code page.
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace", line_buffering=True)
    thinkos_line.configure(line_port, key.decode("ascii"))
    gone = threading.Event()
    threading.Thread(target=_watch, args=(pipe, gone), name="thinkos-bridge-stdin", daemon=True).start()
    with listen() as listener:
        hold(listener)
        os.environ[BEHIND_RUST] = "1"
        announce(port=listener.getsockname()[1])
        heed_env_file(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))
        app, state_dir = load() if load else _load_main(gone)
        if gone.is_set():
            return 0
        Server(server_config(app, key), state_dir, gone).run(sockets=[listener])
    return 0


def _not_by_hand(why: str) -> int:
    print(f"[thinkos-bridge] {why}. This file is started by thinkos-server; to run ThinkOS without it use "
          "`python server/main.py`.", file=sys.stderr, flush=True)
    return 2


if __name__ == "__main__":
    sys.exit(run())
