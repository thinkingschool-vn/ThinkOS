"""Every file of dashboard/, asked of the real Python server and of the Rust static files module.

    cd rust && cargo build -p thinkos-server --example static_parity
    THINKOS_STATIC_PARITY_BIN=<path of the example> python -m pytest -q -s tests/contract/test_static_parity.py

Skipped without the variable: it needs a Rust build. The Rust side may leave any request to Python (status 599); what it
does answer must equal Python's answer: status, headers, body. `-s` shows the counts.
"""
from __future__ import annotations

import collections
import gzip
import http.client
import os
import secrets
import subprocess
from pathlib import Path

import pytest

from harness import REPO_ROOT, ServerProcess

BINARY = os.environ.get("THINKOS_STATIC_PARITY_BIN", "").strip()
pytestmark = pytest.mark.skipif(not BINARY, reason="needs THINKOS_STATIC_PARITY_BIN, see the module text")

LEFT_TO_PYTHON = 599
DASHBOARD = REPO_ROOT / "dashboard"
SERVED = {".html", ".txt", ".json", ".svg", ".png", ".jpg", ".webp"}
# A pack may replace these (server/brand_look.py).
REPLACEABLE = {"logo.svg", "tab-icon.png", "icon-192.png", "icon-512.png", "icon-maskable-192.png",
               "icon-maskable-512.png", "manifest.json"}
# When and by whom, not what. Server-Timing is a measurement.
IGNORED = {"date", "server", "server-timing"}
GPTBOT = {"User-Agent": "Mozilla/5.0 (compatible; GPTBot/1.2)", "X-Forwarded-For": "203.0.113.7"}
FOREIGN = {"Host": "dashboard.example"}
OLD, FUTURE = "Mon, 01 Jan 2001 00:00:00 GMT", "Fri, 01 Jan 2100 00:00:00 GMT"
ODD_TARGETS = ("/static/", "/static", "/static/i18n", "/static/no-such-file.json", "/static/../CLAUDE.md",
               "/static/..%2fCLAUDE.md", "/static/%2e%2e/VERSION", "/static//index.html", "/static/./index.html",
               "/static/i18n/../index.html", "/static/index.html%00", "/static/index.html::$DATA", "/static/index.html.",
               "/static/INDEX.html", "/static/C:/Windows/win.ini", "/static/NUL.json", "/static/i18n%2fvi.json")


class Peer:
    """One kept-alive connection. Headers go out exactly as given and come back as a list, so doubles show."""

    def __init__(self, port: int):
        self.port = port
        self.connection = http.client.HTTPConnection("127.0.0.1", port, timeout=60)

    def ask(self, method: str, target: str, headers: dict):
        headers = {"Host": f"127.0.0.1:{self.port}", **headers}
        self.connection.putrequest(method, target, skip_host=True, skip_accept_encoding=True)
        for name, value in headers.items():
            self.connection.putheader(name, value)
        self.connection.endheaders()
        response = self.connection.getresponse()
        return response.status, [(k.lower(), v) for k, v in response.getheaders()], response.read()


def comparable(answer) -> tuple:
    """Compressed bytes may differ between two compressors, and so may their length and framing."""
    status, headers, body = answer
    ignored = set(IGNORED)
    if ("content-encoding", "gzip") in headers:
        body = gzip.decompress(body)
        ignored |= {"content-length", "transfer-encoding"}
    return status, sorted(h for h in headers if h[0] not in ignored), body


def cases(target: str, etag: str, modified: str):
    zipped = {"Accept-Encoding": "gzip, deflate, br"}
    yield "plain", "GET", target, {}
    yield "gzip", "GET", target, zipped
    yield "gzip q=0", "GET", target, {"Accept-Encoding": "gzip;q=0"}
    yield "same etag", "GET", target, {"If-None-Match": etag, **zipped}
    yield "weak etag in a list", "GET", target, {"If-None-Match": f'"x", W/{etag}'}
    yield "other etag, same date", "GET", target, {"If-None-Match": '"x"', "If-Modified-Since": modified}
    yield "same date", "GET", target, {"If-Modified-Since": modified}
    yield "old date", "GET", target, {"If-Modified-Since": OLD}
    yield "future date", "GET", target, {"If-Modified-Since": FUTURE}
    yield "head", "HEAD", target, {}
    yield "head gzip", "HEAD", target, zipped
    yield "head same etag", "HEAD", target, {"If-None-Match": etag}
    yield "version", "GET", target + "?v=1", {}
    yield "version gzip", "GET", target + "?v=1", zipped
    yield "version same etag", "GET", target + "?v=1", {"If-None-Match": etag}
    yield "empty version", "GET", target + "?v=1&v=", {}
    yield "range", "GET", target, {"Range": "bytes=0-9"}
    yield "bot", "GET", target, GPTBOT
    yield "foreign host", "GET", target, FOREIGN


def compare_everything(python: Peer, rust: Peer, password: bool) -> tuple:
    counts, answered, differences = collections.Counter(), set(), []
    for file in sorted(f for f in DASHBOARD.rglob("*") if f.is_file()):
        name = file.relative_to(DASHBOARD).as_posix()
        first = dict(python.ask("GET", f"/static/{name}", {})[1])
        for case, method, target, headers in cases(f"/static/{name}", first["etag"], first.get("last-modified", OLD)):
            theirs = python.ask(method, target, headers)
            ours = rust.ask(method, target, headers)
            if case == "bot":
                assert (theirs[0], ours[0]) == (403, LEFT_TO_PYTHON), name
            if ours[0] == LEFT_TO_PYTHON:
                counts["left to Python"] += 1
                continue
            counts["compared"] += 1
            answered.add((name, case))
            if comparable(ours) != comparable(theirs):
                differences.append((name, case, comparable(ours)[:2], comparable(theirs)[:2]))
    return counts, answered, differences


def expected_answers(password: bool) -> set:
    """Without this a module that never answers would pass."""
    names = [f.relative_to(DASHBOARD).as_posix() for f in DASHBOARD.rglob("*") if f.is_file()]
    never = {"range", "bot"} | (set() if password else {"foreign host"})
    return {(name, case[0]) for name in names if Path(name).suffix in SERVED and name not in REPLACEABLE
            for case in cases("", "", "") if case[0] not in never}


def check(python_port: int, password: bool) -> None:
    command = [BINARY, str(REPO_ROOT), "password" if password else "open"]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        rust = Peer(int(process.stdout.readline()))
        counts, answered, differences = compare_everything(Peer(python_port), rust, password)
        for target in ODD_TARGETS:
            assert rust.ask("GET", target, {})[0] == LEFT_TO_PYTHON, target
        print(f"\npassword set: {password}; {counts['compared']} cases compared, {len(differences)} differ, "
              f"{counts['left to Python']} left to Python")
        assert not differences, differences[:10]
        assert answered == expected_answers(password)
    finally:
        process.stdin.close()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


def test_rust_answers_what_python_answers():
    with pytest.MonkeyPatch.context() as patch:
        # The reference is always the Python server, also in a run that tests another one.
        patch.delenv("THINKOS_CONTRACT_SERVER_CMD", raising=False)
        process = ServerProcess()
        try:
            server = process.start()
            port = int(server.netloc.rsplit(":", 1)[1])
            check(port, password=False)
            with server.client() as client:
                account = {"username": "owner-parity", "password": secrets.token_urlsafe(16)}
                assert client.post("/auth/setup", data=account).status_code == 200
            check(port, password=True)
        finally:
            process.stop()
