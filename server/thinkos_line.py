"""The line to the Rust server: work that Python hands over, one connection each.

    docs/dev/rust/dot-4-dac-ta.md, section 3; the frames are in rust/crates/thinkos-types/src/line.rs

Only thinkos_bridge.py knows the port and the key, and calls `configure`. Under plain `python main.py` nobody does, so
`open_line` always answers None and everything runs in Python as before.

A frame is one line of JSON. The line of an engine turn belongs to the task that opened it: that task reads and writes, so
the contextvars of a chat turn hold in everything done for a frame. The calls of one MCP connection share a line, which
mcp_rust_sessions.py reads for all of them.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import signal
import sys

import httpx

VERSION = 1
MAX_LINE_BYTES = 64 * 1024 * 1024
OPEN_TIMEOUT_S = 10        # the Rust server gives the first line 5 s; its answer takes no time
OFF = "off"                # why a kind is refused that THINKOS_RUST_ENGINE leaves to Python

# The names of the parts in THINKOS_RUST_ENGINE. The Rust server reads that variable too, but not from the .env file.
SWITCH = "THINKOS_RUST_ENGINE"
_PARTS = {"engine": "api", "mcp": "mcp", "process": "process", "clock": "jobs"}
_ALL_ON = ("", "1", "true", "yes", "on")
_ONLY_BY_NAME = ("process",)     # off until it is named, as in rust_engine.rs

_SURROGATE = re.compile("[\ud800-\udfff]")
# serde_json takes an object with this key for a number. Inside a text the quotes are escaped: no match.
_RUST_NUMBER = b'"$serde_json::private::Number":'
_DEFAULT_PORTS = {"http": 80, "https": 443, "socks5": 1080, "socks5h": 1080}

_door = None               # (port, key) of this run
_had_door = False
_off: set = set()          # parts the Rust server was told to leave to Python: asked once
_stopping = False          # this process is about to end


class LineLost(Exception):
    """The connection to the Rust server is gone. What ran over it has been dropped there."""


def configure(port, key: str) -> None:
    global _door, _had_door, _stopping
    _door, _stopping = (int(port), key) if port and key else None, False
    _had_door = _had_door or _door is not None
    _off.clear()


def server_gone() -> bool:
    """The Rust server has ended, so this process is about to stop too."""
    return _had_door and _door is None


async def server_goes(wait: float = 1.0) -> bool:
    """For work that just failed: this process is about to end, so the failure says nothing. A line breaks a moment before
    thinkos_bridge.py hears of the end of the Rust server, so that is waited for, `wait` seconds at most."""
    for _ in range(round(wait / 0.05)):
        if _door is None or _stopping:
            break
        await asyncio.sleep(0.05)
    return _stopping or server_gone()


def stop() -> None:
    """Called the moment this process is told to end. Engines may be ended by the same signal, long before the shutdown
    step of main.py: what fails from now on says nothing about the work."""
    global _stopping
    _stopping = True


def heed_signals() -> None:
    """Have `stop` called when a signal to end arrives, before the handler of uvicorn, which still runs. For `python
    main.py` and `uvicorn main:app`; thinkos_bridge.py has a server of its own that does it. Needs the main thread."""
    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):         # the last one is Ctrl+Break on Windows
        number = getattr(signal, name, None)
        handler = signal.getsignal(number) if number else None
        if callable(handler):
            signal.signal(number, _stop_before(handler))


def _stop_before(handler):
    def heard(number, frame):
        stop()
        return handler(number, frame)
    return heard


def leave() -> None:
    """The Rust server is gone. Nothing may be sent to its port any more."""
    global _door
    stop()
    _door = None


def is_stopping() -> bool:
    return _stopping


def available(kind: str) -> bool:
    """Whether it is worth preparing a job of this kind: `engine`, `mcp`, `process` or `clock`, or the name of its part."""
    part = _PARTS.get(kind, kind)
    return _door is not None and part not in _off and _wanted(part)


def _wanted(part: str) -> bool:
    """Turned on, or not said and on by default. The Rust server still has the last word about a part that is on here. Its
    own variable is in the environment of this process, so a part that is off there is not even asked for."""
    said = os.environ.get(SWITCH, "").strip().lower()
    return said in _ALL_ON and part not in _ONLY_BY_NAME or part in (name.strip() for name in said.split(","))


def net_for(url: str):
    """How httpx would reach this address from here: the proxy, if one applies, and the trusted certificates. The Rust
    server looks at nothing else. None when that cannot be said: then Python does the work.

    Asked of httpx itself, whose rules for proxies and exceptions are its own. It reads the environment, which main.py
    fills from .env, and the system settings of Windows and macOS."""
    try:
        from httpx._config import SSLConfig
        from httpx._utils import URLPattern, get_ca_bundle_from_env, get_environment_proxies
        target = httpx.URL(url)
        # A wrong proxy stops httpx even where another one applies.
        mounts = {URLPattern(pattern): proxy and httpx.Proxy(proxy) for pattern, proxy in get_environment_proxies().items()}
        proxy = next((mounts[pattern] for pattern in sorted(mounts) if pattern.matches(target)), None)
        trusted = os.path.abspath(get_ca_bundle_from_env() or SSLConfig.DEFAULT_CA_BUNDLE_PATH)
        return {"proxy": _proxy(proxy) if proxy else None, "ca_dir" if os.path.isdir(trusted) else "ca_file": trusted}
    except Exception as exc:  # noqa: BLE001 - another httpx, or settings that it refuses. They may hold a password.
        print(f"[thinkos-line] the network settings cannot be passed on ({type(exc).__name__}), Python does it",
              file=sys.stderr)
        return None


def _proxy(proxy) -> dict:
    url = proxy.url
    return {"scheme": url.scheme, "host": url.raw_host.decode("ascii"), "port": url.port or _DEFAULT_PORTS[url.scheme],
            "auth": list(proxy.auth) if proxy.auth else None}


def encode(frame) -> bytes:
    """One line. TypeError or ValueError when JSON cannot hold the frame (an object, NaN), it is too long or the Rust
    server would read something else in it."""
    text = json.dumps(frame, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    if _SURROGATE.search(text):
        # Joins two halves that belong together; one alone becomes U+FFFD.
        text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    line = text.encode("utf-8") + b"\n"
    if len(line) > MAX_LINE_BYTES:
        raise ValueError("the frame is too long")
    if _RUST_NUMBER in line:
        raise ValueError("the frame has a key that the Rust server takes for a number")
    return line


class Connection:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self._reader = reader
        self._writer = writer
        self._draining = asyncio.Lock()     # before Python 3.12 only one task may wait for a full socket
        self._over = asyncio.Event()        # a read has found the end

    @property
    def lost(self) -> bool:
        return self._reader.at_eof() or self._reader.exception() is not None or self._writer.is_closing()

    async def send(self, frame) -> None:
        await self.send_line(encode(frame))

    async def send_line(self, line: bytes) -> None:
        try:
            self._writer.write(line)
            async with self._draining:
                await self._writer.drain()
        except OSError as exc:
            raise LineLost from exc

    def post(self, frame) -> None:
        """Send a short frame without waiting, for a caller that leaves. When the connection is gone, `receive` says so."""
        if not self._writer.is_closing():
            self._writer.write(encode(frame))

    async def receive(self) -> dict:
        """The next frame. Dropping this call half way loses nothing."""
        try:
            line = await self._reader.readline()
            frame = json.loads(line) if line.endswith(b"\n") else None
        except (OSError, ValueError, RecursionError) as exc:   # ValueError: too long, or not JSON
            self._over.set()
            raise LineLost from exc
        if not isinstance(frame, dict):
            self._over.set()
            raise LineLost
        return frame

    def close(self) -> None:
        """At once, without waiting for anything still to be sent: the Rust server drops what runs."""
        self._writer.transport.abort()

    def say_goodbye(self) -> None:
        """Nothing more comes from here. The Rust server ends what runs, every process included, and closes its side."""
        try:
            self._writer.write_eof()
        except (OSError, RuntimeError):     # closed already
            pass

    async def finish(self, limit: float) -> None:
        """Close, and wait at most `limit` seconds until the Rust server has ended what runs."""
        self.say_goodbye()
        try:
            await asyncio.wait_for(self._drained(), limit)
        except (OSError, asyncio.TimeoutError):
            pass
        finally:
            self.close()

    async def _drained(self) -> None:
        try:
            while await self._reader.read(65536):
                pass
        except RuntimeError:                # another task reads: it sees the end
            await self._over.wait()


async def open_line(kind: str, job: dict):
    """A connection whose job the Rust server has taken, or None: then, and only then, Python does the work itself.
    A job with a `url` goes out with the network settings for it."""
    if not available(kind):
        return None
    if "url" in job:
        net = net_for(job["url"])
        if net is None:
            return None
        job = {**job, "net": net}
    try:
        first = encode({"v": VERSION, "key": _door[1], "open": kind, "job": job})
    except (TypeError, ValueError, RecursionError) as exc:
        print(f"[thinkos-line] {kind}: the job does not fit in a frame ({type(exc).__name__}), Python does it",
              file=sys.stderr)
        return None
    try:
        return await asyncio.wait_for(_open(kind, _door[0], first), OPEN_TIMEOUT_S)
    except (OSError, LineLost, asyncio.TimeoutError) as exc:
        print(f"[thinkos-line] {kind}: no answer ({type(exc).__name__}), Python does it", file=sys.stderr)
        return None


async def _open(kind: str, port: int, first: bytes):
    reader, writer = await asyncio.open_connection("127.0.0.1", port, limit=MAX_LINE_BYTES)
    line = Connection(reader, writer)
    try:
        await line.send_line(first)
        answer = await line.receive()
    except BaseException:
        line.close()
        raise
    if answer.get("type") == "ready":
        return line
    line.close()
    if answer.get("why") == OFF:
        _off.add(_PARTS[kind])
    else:
        print(f"[thinkos-line] {kind} refused: {str(answer.get('why'))[:200]}", file=sys.stderr)
    return None
