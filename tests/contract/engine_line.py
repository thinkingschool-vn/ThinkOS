"""Python's engine with its loops in the Rust server, for engine_parity.py.

The Rust server starts a Python side and hands it the key and the port of the line (docs/dev/rust/dot-4-dac-ta.md,
section 3). Here that Python side is a stub which passes both on to this process, so the real Rust program runs unchanged
and the engine under test runs in this process, next to the fake provider. A relay in between counts the connections: a
comparison in which Rust never took part would otherwise look like a perfect one.
"""
from __future__ import annotations

import json
import os
import shlex
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import standstill
from harness import SERVER_DIR, free_port

READY_S = 30
CONNECT_ATTEMPTS = 20
HELLO_VARIABLE = "THINKOS_PARITY_HELLO"

_STUB = '''
import http.server, json, os, sys, threading
hello = sys.stdin.readline()
class Quiet(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"{}")
    def log_message(self, *args): pass
web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
threading.Thread(target=web.serve_forever, daemon=True).start()
def say(**what): print("THINKOS-BRIDGE " + json.dumps({"v": 1, **what}), flush=True)
say(port=web.server_address[1]); say(ready=True, state_dir=os.environ["JAVIS_STATE_DIR"])
path = os.environ["THINKOS_PARITY_HELLO"]
open(path + ".new", "w").write(hello); os.replace(path + ".new", path)
sys.stdin.read()
'''


class LineMissing(Exception):
    """This build of the Rust server or of server/ has no line yet."""


def _thinkos_line():
    if str(SERVER_DIR) not in sys.path:
        sys.path.insert(0, str(SERVER_DIR))
    try:
        import thinkos_line
    except ImportError as problem:
        raise LineMissing("server/thinkos_line.py does not exist") from problem
    return thinkos_line


class Relay:
    """Passes connections on and counts them. `cut_at`: bytes from Rust; the connection ends when they come by."""

    def __init__(self, target: int, key: str):
        self.connections, self.cut_at, self._target, self._key = 0, None, target, key
        self._listener = None
        self.listen_anew()

    def listen_anew(self) -> None:
        """Another port, see engine_parity.BATCH."""
        self.close()
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port = self._listener.getsockname()[1]
        threading.Thread(target=self._accept, args=(self._listener,), daemon=True).start()

    def use(self, on: bool) -> None:
        """From now on the engine of this process hands its turns to Rust, or keeps them."""
        _thinkos_line().configure(self.port if on else None, self._key)

    def step_aside(self) -> None:
        """This process talks to Rust itself: a line that closes one direction first does not survive the relay."""
        _thinkos_line().configure(self._target, self._key)

    def _accept(self, listener: socket.socket) -> None:
        while True:
            try:
                near, _ = listener.accept()
            except OSError:
                return
            self.connections += 1
            far = self._reach_rust()
            for end in (near, far):
                end.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            threading.Thread(target=self._pump, args=(near, far, False), daemon=True).start()
            threading.Thread(target=self._pump, args=(far, near, True), daemon=True).start()

    def _reach_rust(self) -> socket.socket:
        """Windows may pick a port of this machine that a connection of a moment ago still holds: then pick another."""
        for left in reversed(range(CONNECT_ATTEMPTS)):
            try:
                return socket.create_connection(("127.0.0.1", self._target))
            except OSError:
                if not left:
                    raise
                time.sleep(0.05)
        raise AssertionError

    def _pump(self, source: socket.socket, sink: socket.socket, from_rust: bool) -> None:
        seen = b""
        try:
            while data := source.recv(65536):
                seen = (seen + data)[-65536 - 200:]
                if from_rust and self.cut_at and self.cut_at in seen:
                    break
                sink.sendall(data)
        except OSError:
            pass
        for end in (source, sink):
            try:
                end.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def close(self) -> None:
        if self._listener is not None:
            self._listener.close()


def _without(parts: list, *flags) -> list:
    """The command without these options and their values: this file sets them itself."""
    out, skip = [], False
    for part in parts:
        if skip:
            skip = False
        elif part in flags:
            skip = True
        elif not part.startswith(tuple(f"{flag}=" for flag in flags)):
            out.append(part)
    return out


class RustLine:
    """`command`: THINKOS_CONTRACT_SERVER_CMD, with {port}."""

    def __init__(self, command: str):
        self._folder = tempfile.TemporaryDirectory(prefix="thinkos-line-", ignore_cleanup_errors=True)
        root = Path(self._folder.name)
        (root / "server").mkdir()
        (root / "dashboard").mkdir()
        (root / "server" / "thinkos_bridge.py").write_text(_STUB, encoding="utf-8")
        self._hello, self._log_path, self.relay = root / "hello.json", root / "rust.log", None
        parts = [p.strip('"') for p in shlex.split(command, posix=os.name != "nt")]
        environment = {"THINKOS_RUST_ENGINE": "api", **os.environ, HELLO_VARIABLE: str(self._hello)}
        parts = _without([p.replace("{port}", str(free_port())) for p in parts], "--app-root", "--python")
        self._log = open(self._log_path, "wb")
        self._process = subprocess.Popen(
            [*parts, "--app-root", str(root), "--python", sys.executable], cwd=root, stdin=subprocess.DEVNULL,
            stdout=self._log, stderr=subprocess.STDOUT, env=environment)
        standstill.at_end(self.__exit__)

    def __enter__(self) -> Relay:
        try:
            hello = self._wait_for_hello()
            if not hello.get("line_port"):
                raise LineMissing("the Rust server names no line_port in its hello")
            _thinkos_line()
            self.relay = Relay(hello["line_port"], hello["key"])
            return self.relay
        except BaseException:
            self.__exit__()
            raise

    def _wait_for_hello(self) -> dict:
        deadline = time.monotonic() + READY_S
        while time.monotonic() < deadline:
            if self._hello.exists():
                return json.loads(self._hello.read_text())
            if self._process.poll() is not None:
                break
            time.sleep(0.05)
        raise RuntimeError("the Rust server did not start:\n" + self._log_path.read_text("utf-8", "replace")[-2000:])

    def __exit__(self, *_exc) -> None:
        if self.relay is not None:
            self.relay.close()
        if os.name == "nt":     # the stub too, which a killed server cannot stop on Windows in time
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self._process.pid)], capture_output=True)
        self._process.kill()
        self._process.wait(timeout=10)
        self._log.close()
        self._folder.cleanup()
