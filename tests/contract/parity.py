"""Ask two servers the same thing and say where the answers differ. Used by test_read_parity.py and bench_reads.py."""
from __future__ import annotations

import gzip
import hashlib
import http.client
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

# When, by whom and how long, not what. The length is that of the compressed bytes, which two compressors may differ in.
IGNORED_HEADERS = {"date", "server", "server-timing", "content-length"}
# Stands in a request header for the ETag this same server gave for this same address.
OWN_ETAG = "{etag}"
_TIMEOUT_S = 60
_CONNECT_ATTEMPTS, _WINDOWS_PORT_IN_USE = 10, 10048
_QUIET_S, _QUIET_DEADLINE_S = 0.6, 20


@dataclass(frozen=True)
class Ask:
    """One request. `who` names an entry of the callers a test hands to `ask_all`."""
    target: str
    who: str = "owner"
    method: str = "GET"
    headers: dict = field(default_factory=dict)
    body: bytes | None = None
    source: str | None = None

    def __str__(self) -> str:
        extra = " ".join(f"{k}={v!r}" for k, v in self.headers.items())
        return f"{self.method} {self.target[:160]} [{self.who}{' from ' + self.source if self.source else ''}] {extra}"


@dataclass(frozen=True)
class Answer:
    status: int
    headers: tuple      # (lower case name, value) in the order they came, doubles included
    body: bytes

    def header(self, name: str) -> str | None:
        return next((value for key, value in self.headers if key == name), None)

    @property
    def plain(self) -> bytes:
        return gzip.decompress(self.body) if self.header("content-encoding") == "gzip" else self.body


class Peer:
    """A server, over connections that are kept: one for each address the calls come from."""

    def __init__(self, base_url: str, callers: dict):
        self._url = urlsplit(base_url)
        self._callers = callers
        self._connections = {}
        self._etags = {}

    def __enter__(self) -> "Peer":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def close(self) -> None:
        for connection in self._connections.values():
            connection.close()
        self._connections = {}

    def _connection(self, source: str | None) -> http.client.HTTPConnection:
        if source not in self._connections:
            connection = http.client.HTTPConnection(self._url.hostname, self._url.port, timeout=_TIMEOUT_S,
                                                    source_address=(source, 0) if source else None)
            _connect(connection)
            self._connections[source] = connection
        return self._connections[source]

    def ask(self, ask: Ask) -> Answer:
        """An ETag is remembered, so ask for an address plainly before asking for it with OWN_ETAG."""
        connection = self._connection(ask.source)
        connection.putrequest(ask.method, ask.target, skip_host=True, skip_accept_encoding=True)
        # The same Host for both servers: their ports differ, and nothing in an answer may come from that.
        headers = {"Host": "127.0.0.1", **self._callers[ask.who], **ask.headers}
        for name, value in headers.items():
            connection.putheader(name, value.replace(OWN_ETAG, self._etags.get(ask.target, "no etag yet")))
        if ask.body is not None:
            connection.putheader("Content-Length", str(len(ask.body)))
        connection.endheaders(ask.body)
        response = connection.getresponse()
        answer = Answer(response.status, tuple((k.lower(), v) for k, v in response.getheaders()), response.read())
        if answer.status >= 500:    # Python closes the connection after it, and does not say so
            self._connections.pop(ask.source).close()
        if answer.header("etag"):
            self._etags.setdefault(ask.target, answer.header("etag"))
        return answer

    def get(self, target: str, **headers) -> Answer:
        return self.ask(Ask(target, headers=headers))

    def json(self, target: str):
        answer = self.get(target)
        assert answer.status == 200, (target, answer.status, answer.plain[:300])
        return json.loads(answer.plain)

    def post(self, target: str, body: bytes, kind: str = "application/x-www-form-urlencoded") -> dict:
        answer = self.ask(Ask(target, method="POST", headers={"Content-Type": kind}, body=body))
        assert answer.status == 200, (target, answer.status, answer.plain[:300])
        return json.loads(answer.plain)


def _connect(connection: http.client.HTTPConnection) -> None:
    """Windows may pick a port of this machine that a connection of a moment ago still holds: then pick another."""
    for left in reversed(range(_CONNECT_ATTEMPTS)):
        try:
            return connection.connect()
        except OSError as problem:
            connection.close()
            if left == 0 or getattr(problem, "winerror", None) != _WINDOWS_PORT_IN_USE:
                raise
            time.sleep(0.1)


def ask_all(base_url: str, callers: dict, asks) -> list:
    with Peer(base_url, callers) as peer:
        return [comparable(ask, peer.ask(ask), peer) for ask in asks]


def comparable(ask: Ask, answer: Answer, peer: Peer) -> tuple:
    """(status, headers, body) without what may differ between two servers that say the same."""
    own = peer._etags.get(ask.target)
    headers = []
    for name, value in answer.headers:
        if name in IGNORED_HEADERS:
            continue
        if name == "etag":
            well_formed = len(value) > 2 and value[0] == value[-1] == '"'
            value = ("the same" if value == own else "another") + ("" if well_formed else f", malformed {value}")
        headers.append((name, value))
    body = answer.plain
    if ask.target == "/batch" and answer.status == 200:
        body = b"\n\n".join(sorted(body.split(b"\n\n")))     # each read is sent when it is done, so in any order
    return answer.status, tuple(sorted(headers)), body


def difference(ours: tuple, theirs: tuple) -> str | None:
    """What differs between two results of `comparable`, in a line or two. None when they are equal."""
    if ours == theirs:
        return None
    if ours[0] != theirs[0]:
        return f"status {ours[0]} instead of {theirs[0]}: {ours[2][:200]!r} / {theirs[2][:200]!r}"
    if ours[1] != theirs[1]:
        return f"headers: only ours {_only(ours[1], theirs[1])}, only theirs {_only(theirs[1], ours[1])}"
    at = next((i for i, (a, b) in enumerate(zip(ours[2], theirs[2])) if a != b), min(len(ours[2]), len(theirs[2])))
    start = max(0, at - 60)
    return (f"body at byte {at} of {len(ours[2])}/{len(theirs[2])}: {_show(ours[2][start:at + 60])} instead of "
            f"{_show(theirs[2][start:at + 60])}")


def _only(these: tuple, those: tuple) -> list:
    left = list(these)
    for item in those:
        if item in left:
            left.remove(item)
    return left


def _show(part: bytes) -> str:
    return repr(part.decode("utf-8", errors="backslashreplace"))


def differences(asks, ours: list, theirs: list) -> list:
    assert len(asks) == len(ours) == len(theirs)
    found = ((ask, difference(a, b)) for ask, a, b in zip(asks, ours, theirs))
    return [f"{ask}\n    {what}" for ask, what in found if what]


def tree(*folders: Path) -> dict:
    """{path: what would change if somebody touched it} of everything below the folders. Links are not followed."""
    found = {}
    for folder in folders:
        stack = [folder]
        while stack:
            with os.scandir(stack.pop()) as entries:
                for entry in entries:
                    name = Path(entry.path).relative_to(folder.parent).as_posix()
                    linked = entry.is_symlink() or getattr(entry, "is_junction", lambda: False)()
                    if entry.is_dir(follow_symlinks=False) and not linked:
                        found[name] = "folder"
                        stack.append(Path(entry.path))
                    else:
                        found[name] = _mark(entry)
    return found


def _mark(entry: os.DirEntry) -> tuple | str:
    try:
        # Of a file that is held open Windows may tell an old size and time: read the chats themselves.
        if entry.name in ("conversations.db", "conversations.db-wal"):
            return hashlib.sha256(Path(entry.path).read_bytes()).hexdigest()
        info = os.stat(entry.path, follow_symlinks=False)
        return info.st_size, info.st_mtime_ns
    except FileNotFoundError:
        return "gone"


def changed(before: dict, after: dict) -> set:
    return {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}


def quiet_tree(*folders: Path) -> dict:
    """The tree once the work a server does by itself at its start is over."""
    deadline = time.monotonic() + _QUIET_DEADLINE_S
    last = tree(*folders)
    while time.monotonic() < deadline:
        time.sleep(_QUIET_S)
        now = tree(*folders)
        if now == last:
            break
        last = now
    return last
