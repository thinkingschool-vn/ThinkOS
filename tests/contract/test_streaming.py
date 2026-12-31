"""Answers that arrive in pieces, uploads, and sockets that live and end: what a proxy breaks when it gathers bytes."""
import hashlib
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect as ws_connect

from conftest import SESSION_COOKIE

WAIT_S = 15
LARGE_UPLOAD = 20 * 1024 * 1024
POLICY_VIOLATION = 1008


class SlowSource:
    """Stands in for a local Ollama: the server passes the progress lines of a model download on as they come. This
    side decides when the next line comes, so a gathered answer shows without any guess about timing."""

    def __init__(self):
        self.more = threading.Event()      # set: send the second line and finish
        self.finishing = threading.Event()  # set here when the second line goes out, asked for or after WAIT_S
        self.hung_up = threading.Event()   # set here once the server has closed its connection
        self._http = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._http.daemon_threads = True
        self.address = f"http://127.0.0.1:{self._http.server_address[1]}"
        threading.Thread(target=self._http.serve_forever, daemon=True).start()

    def close(self):
        self.more.set()
        self._http.shutdown()
        self._http.server_close()

    def _handler(self):
        source = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):   # the check that something answers at this address
                self._start("application/json")
                self.wfile.write(b'{"models": []}')

            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self._start("application/x-ndjson")
                self._line("first")
                deadline = time.monotonic() + WAIT_S
                try:
                    while not source.more.wait(0.05) and time.monotonic() < deadline:
                        self.wfile.write(b"\n")   # ignored by the server, fails here once it has gone
                    source.finishing.set()
                    self._line("second")
                except OSError:
                    source.hung_up.set()

            def _start(self, content_type):
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.end_headers()

            def _line(self, status):
                self.wfile.write(json.dumps({"status": status}).encode() + b"\n")

        return Handler


@pytest.fixture
def slow_source(owner):
    source = SlowSource()
    before = owner.get("/ollama-local/status").json().get("endpoint") or ""
    try:
        answer = owner.post("/ollama-local/endpoint", data={"endpoint": source.address})
        assert answer.json()["reachable"] is True, answer.text
        yield source
    finally:
        owner.post("/ollama-local/endpoint", data={"endpoint": before})
        source.close()


def _events(response):
    """The `data:` lines of an event stream, each as soon as it is here."""
    return (json.loads(line[len("data: "):]) for line in response.iter_lines() if line.startswith("data: "))


def _pull(owner):
    return owner.stream("POST", "/ollama-local/pull", data={"model": "contract-no-such-model"})


def test_an_event_stream_arrives_piece_by_piece(owner, slow_source):
    with _pull(owner) as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        assert "content-length" not in response.headers
        events = _events(response)
        # The second line does not exist yet: a proxy that waits for the whole answer delivers this one too late.
        assert next(events) == {"status": "first"}
        assert not slow_source.finishing.is_set()
        slow_source.more.set()
        assert [event["status"] for event in events] == ["second", "__done__"]


def test_a_caller_that_hangs_up_stops_the_work_behind_it(owner, slow_source):
    with _pull(owner) as response:
        assert next(_events(response)) == {"status": "first"}
        assert not slow_source.hung_up.is_set() and not slow_source.finishing.is_set()
    assert slow_source.hung_up.wait(WAIT_S)


def test_batched_reads_come_as_one_event_each(owner):
    paths = ["/auth/status", "/settings", "/brains", "/sessions", "/skills", "/agents"]
    with owner.stream("POST", "/batch", json={"paths": [*paths, "/auth/logout", "/batch"]}) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        events = list(_events(response))
    assert sorted(event["p"] for event in events) == sorted(paths)
    assert {event["s"] for event in events} == {200}
    status = next(event for event in events if event["p"] == "/auth/status")
    assert json.loads(status["b"])["authed"] is True


@pytest.mark.parametrize("size", [1000, LARGE_UPLOAD], ids=["small", "20 MB"])
def test_an_upload_comes_back_byte_for_byte(owner, size):
    content = os.urandom(size)
    answer = owner.post("/upload", files={"file": ("contract-upload.bin", content, "application/octet-stream")})
    assert answer.request.headers["content-length"]   # declared, not chunked
    assert answer.status_code == 200, answer.text
    stored = answer.json()
    assert (stored["ok"], stored["size"]) == (True, size)
    back = owner.get("/upload/raw", params={"name": stored["name"]})
    assert int(back.headers["content-length"]) == size
    assert hashlib.sha256(back.content).digest() == hashlib.sha256(content).digest()


def _receive_until(socket, kind):
    """The first message of this type. The chat socket greets first."""
    deadline = time.monotonic() + WAIT_S
    while time.monotonic() < deadline:
        message = json.loads(socket.recv(timeout=WAIT_S))
        if message.get("type") == kind:
            return message
    raise AssertionError(f"no {kind!r} message within {WAIT_S} s")


def test_a_websocket_talks_and_ends_with_its_session(server, account, owner_cookie):
    url = "ws" + server.base_url[len("http"):] + "/ws"
    with server.client() as client:
        data = {"username": account.username, "password": account.password}
        assert client.post("/auth/login", data=data).status_code == 200
        cookie = {"Cookie": f"{SESSION_COOKIE}={client.cookies[SESSION_COOKIE]}"}
        with (ws_connect(url, additional_headers=cookie, open_timeout=WAIT_S) as ending,
              ws_connect(url, additional_headers=owner_cookie, open_timeout=WAIT_S) as staying):
            for socket in (ending, staying):
                socket.send(json.dumps({"action": "ping"}))
                assert _receive_until(socket, "pong") == {"type": "pong"}
            assert client.post("/auth/logout").status_code == 200
            with pytest.raises(ConnectionClosed) as closed:
                while True:
                    ending.recv(timeout=WAIT_S)
            assert closed.value.rcvd.code == POLICY_VIOLATION
            # Another session of the same owner is not touched.
            staying.send(json.dumps({"action": "ping"}))
            _receive_until(staying, "pong")
