"""The Python side of the Rust server: the key, the caller's address, start and stop (dot-2-dac-ta.md, 2.1 to 2.3).

    python tests/run.py thinkos_bridge      (loopback only)

The tests play the Rust server. All but the last start the bridge around a small app; the last one starts the real one.
"""
from _paths import ROOT, SERVER

import asyncio
import json
import os
import queue
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time

import httpx
import pytest
import uvicorn
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect as ws_connect

import port_guard
import thinkos_bridge as bridge
import thinkos_line

sys.path.insert(0, str(ROOT / "tests" / "contract"))
import harness  # noqa: E402

KEY = secrets.token_hex(32)
PEER = b"203.0.113.7 51234"
PREFIX = "THINKOS-BRIDGE "

# The app behind the bridge in the fast tests. It runs in the bridge process.
STUB = '''
import asyncio, json, os, signal, subprocess, sys, threading
sys.path.insert(0, sys.argv[1])
import thinkos_bridge

thinkos_bridge.FORCED_STOP_S = float(os.environ.get("STUB_FORCED_STOP_S", 15))

CHILD = "import sys; print('READ', len(sys.stdin.read()))"

def child(**how):
    return subprocess.run([sys.executable, "-c", CHILD], timeout=20, **how)

async def answer(send, value):
    body = json.dumps(value).encode()
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
    await send({"type": "http.response.body", "body": body})

async def app(scope, receive, send):
    if scope["type"] == "lifespan":
        while True:
            message = await receive()
            await send({"type": message["type"] + ".complete"})
            if message["type"] == "lifespan.shutdown":
                print("STUB closed", flush=True)
                return
    elif scope["type"] == "websocket":
        await receive()
        await send({"type": "websocket.accept"})
        await send({"type": "websocket.send", "text": json.dumps([scope["client"], sorted(
            k.decode() for k, _ in scope["headers"])])})
        while (await receive())["type"] != "websocket.disconnect":
            pass
    elif scope["path"] == "/child":
        out = await asyncio.to_thread(child, capture_output=True, text=True)
        await answer(send, [out.returncode, out.stdout.strip()])
    elif scope["path"] == "/child-plain":
        out = await asyncio.to_thread(child, close_fds=False)
        await answer(send, out.returncode)
    elif scope["path"] == "/stop-and-hang":
        threading.Thread(target=threading.Event().wait).start()   # keeps the interpreter alive
        signal.raise_signal(signal.SIGTERM)
        await answer(send, "stopping")
    elif scope["path"] == "/endless":
        await send({"type": "http.response.start", "status": 200, "headers": []})
        while True:
            await send({"type": "http.response.body", "body": b"x", "more_body": True})
            await asyncio.sleep(0.05)
    else:
        await answer(send, {
            "client": scope["client"], "scheme": scope["scheme"], "path": scope["path"],
            "headers": [[k.decode("latin1"), v.decode("latin1")] for k, v in scope["headers"]],
            "sign_in": repr(scope.get("thinkos.sign_in")), "environ": dict(os.environ), "argv": sys.argv,
            "loop": type(asyncio.get_running_loop()).__module__})

def load():
    print("STUB loading", flush=True)
    return app, "state folder"

sys.exit(thinkos_bridge.run(load))
'''


class Process:
    """A started bridge, with the pipes the Rust server would hold."""

    def __init__(self, command, env=None, cwd=None):
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, cwd=cwd)
        self.lines, self.output = queue.Queue(), []
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        for raw in self.process.stdout:
            text = raw.decode("utf-8", "replace").rstrip("\r\n")
            self.output.append(text)
            if text.startswith(PREFIX):
                self.lines.put(json.loads(text[len(PREFIX):]))

    def hello(self, line=None):
        self.process.stdin.write(line or json.dumps({"v": 1, "key": KEY}).encode() + b"\n")
        self.process.stdin.flush()

    def announcement(self, timeout=20):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                return self.lines.get(timeout=0.2)
            except queue.Empty:
                assert self.process.poll() is None, self.output
        raise AssertionError(f"no announcement: {self.output[-20:]}")

    def start(self, timeout=20):
        self.hello()
        self.port = self.announcement()["port"]
        self.ready = self.announcement(timeout)
        self.url = f"http://127.0.0.1:{self.port}"
        return self

    def get(self, path, headers=None, **kwargs):
        with httpx.Client(trust_env=False, timeout=30) as client:
            return client.get(self.url + path, headers=signed() if headers is None else headers, **kwargs)

    def end(self, timeout=20):
        """Close stdin and wait. Returns the exit code."""
        self.process.stdin.close()
        code = self.process.wait(timeout)
        self.reader.join(5)
        return code

    def kill(self):
        if self.process.poll() is None:
            if os.name == "nt":   # the launcher of a venv starts the real interpreter as a child
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.process.pid)], capture_output=True)
            else:
                self.process.kill()
            self.process.wait(10)


def signed(peer=PEER, *extra):
    return [(b"x-thinkos-key", KEY.encode()), (b"x-thinkos-peer", peer), *extra]


@pytest.fixture
def start():
    started = []

    def go(command, **kwargs):
        started.append(Process(command, **kwargs))
        return started[-1]
    yield go
    for one in started:
        one.kill()


@pytest.fixture(scope="module")
def stub_file(tmp_path_factory):
    path = tmp_path_factory.mktemp("bridge") / "stub.py"
    path.write_text(STUB, encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def stub(stub_file):
    one = Process([sys.executable, str(stub_file), str(SERVER)])
    try:
        yield one.start()
    finally:
        one.kill()


# ---- the key ----

@pytest.mark.parametrize("line", [
    b"", b"\n", b"{}\n", b"not json\n", b"[1]\n", b"\xff\n",
    json.dumps({"v": 2, "key": KEY}).encode() + b"\n",
    json.dumps({"v": True, "key": KEY}).encode() + b"\n",
    json.dumps({"v": 1, "key": KEY[:-1]}).encode() + b"\n",
    json.dumps({"v": 1, "key": KEY + "0"}).encode() + b"\n",
    json.dumps({"v": 1, "key": "g" * 64}).encode() + b"\n",
    json.dumps({"v": 1, "key": 5}).encode() + b"\n",
    json.dumps({"v": 1, "key": KEY, "line_port": 0}).encode() + b"\n",
    json.dumps({"v": 1, "key": KEY, "line_port": "80"}).encode() + b"\n",
    json.dumps({"v": 1, "key": KEY}).encode(),   # cut off: no line end
    b"x" * 2000 + b"\n",
])
def test_a_wrong_hello_has_no_key(line):
    read_end, write_end = os.pipe()
    try:
        os.write(write_end, line)
        os.close(write_end)
        with pytest.raises(bridge.BridgeError) as caught:
            bridge.read_hello(read_end)
        assert KEY[:-1] not in str(caught.value)
    finally:
        os.close(read_end)


@pytest.mark.parametrize("line_port", [None, 50123])
def test_a_right_hello_leaves_the_rest_of_the_pipe_alone(line_port):
    hello = {"v": 1, "key": KEY, **({"line_port": line_port} if line_port else {})}
    read_end, write_end = os.pipe()
    try:
        os.write(write_end, json.dumps(hello).encode() + b"\nrest")
        assert bridge.read_hello(read_end) == (KEY.encode(), line_port)
        assert os.read(read_end, 10) == b"rest"
    finally:
        os.close(read_end)
        os.close(write_end)


def test_started_by_hand_it_stops_with_a_clear_error():
    done = subprocess.run([sys.executable, str(SERVER / "thinkos_bridge.py")], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 2 and "thinkos-server" in done.stderr and "Traceback" not in done.stderr
    assert done.stdout == ""


# ---- one request, without a server ----

def call(headers, kind="http"):
    """Runs the check around an app that notes its scope. Returns (that scope or None, what was sent back)."""
    seen, sent = [], []

    async def app(scope, receive, send):
        seen.append(scope)

    async def receive():
        return {"type": f"{kind}.connect"}

    async def send(message):
        sent.append(message)

    scope = {"type": kind, "method": "GET", "path": "/", "scheme": "http", "client": ("127.0.0.1", 9),
             "headers": list(headers)}
    asyncio.run(bridge.KeyGate(app, KEY.encode())(scope, receive, send))
    return (seen[0] if seen else None), sent


K, P = (b"x-thinkos-key", KEY.encode()), (b"x-thinkos-peer", PEER)
REFUSED = [
    [], [K], [P], [K, K, P], [K, P, P], [(K[0], b""), P], [(K[0], KEY[:-1].encode()), P],
    [(K[0], KEY.upper().encode() + b" "), P], [(K[0], b"0" * 64), P], [(K[0], b"0" * 64), K, P], [(K[0], b"\xff"), P],
    *([K, (P[0], bad)] for bad in (
        b"", b"203.0.113.7", b"203.0.113.7:51234", b"203.0.113.7  51234", b" 203.0.113.7 51234", b"203.0.113.7 51234 ",
        b"203.0.113.7\t51234", b"203.0.113.7 0", b"203.0.113.7 65536", b"203.0.113.7 -1", b"203.0.113.7 +1",
        b"203.0.113.7 051", b"203.0.113.7 5_1", b"203.0.113.7 \xb2", b"localhost 51234", b"1 51234", b"127.1 51234",
        b"127.0.0.01 51234", b"[::1] 51234", b"fe80::1%1 51234", b"::1 51234 x", b"\xff 51234")),
]


@pytest.mark.parametrize("headers", REFUSED, ids=range(len(REFUSED)))
@pytest.mark.parametrize("kind", ["http", "websocket"])
def test_a_refused_call_never_reaches_the_app(headers, kind):
    seen, sent = call(headers, kind)
    assert seen is None
    if kind == "http":
        assert sent[0]["status"] == 403 and [m["type"] for m in sent] == ["http.response.start", "http.response.body"]
    else:
        assert [m["type"] for m in sent] == ["websocket.close"]


@pytest.mark.parametrize("peer, client", [
    (b"203.0.113.7 51234", ("203.0.113.7", 51234)), (b"127.0.0.1 1", ("127.0.0.1", 1)), (b"::1 65535", ("::1", 65535)),
    (b"2001:DB8:0:0::1 80", ("2001:db8::1", 80)),
    # The form getpeername gives. str(ipaddress...) writes ::ffff:7f00:1 before Python 3.13.
    (b"::ffff:127.0.0.1 80", ("::ffff:127.0.0.1", 80)),
])
def test_the_address_reads_as_uvicorn_would_have_given_it(peer, client):
    seen, _ = call([K, (P[0], peer)])
    assert seen["client"] == client


def test_the_ipv6_form_is_the_one_a_socket_gives():
    try:
        server = socket.create_server(("::1", 0), family=socket.AF_INET6)
    except OSError:
        pytest.skip("no IPv6 here")
    with server, socket.create_connection(server.getsockname()[:2]) as caller:
        accepted, _ = server.accept()
        with accepted:
            host, port = caller.getsockname()[:2]
            seen, _ = call([K, (P[0], f"{host} {port}".encode())])
            assert seen["client"] == accepted.getpeername()[:2]


def test_the_app_sees_no_header_of_the_bridge():
    seen, sent = call([(b"host", b"a"), K, P, (b"x-thinkos-sign-in", b"{}"), (b"x-thinkos-other", b"1"), (b"x-b", b"2")])
    assert seen["headers"] == [(b"host", b"a"), (b"x-b", b"2")] and not sent
    assert seen["thinkos.sign_in"] is None


def test_a_sign_in_check_goes_into_the_scope():
    said = {"v": 1, "auth": "a" * 64, "password_sha256": "b" * 64, "code_sha256": "c" * 64, "password_ok": True,
            "totp_step": 5}
    header = (b"x-thinkos-sign-in", json.dumps(said).encode())
    assert call([K, P, header])[0]["thinkos.sign_in"].totp_step == 5
    assert call([K, P, header, header])[0]["thinkos.sign_in"] is None   # two answers are none


@pytest.mark.parametrize("offers, can", [
    ([b"graph"], "graph"), ([b"sessions.list"], "sessions.list"), ([], None), ([b"graph", b"graph"], None),
    ([b"graph", b"files.search"], None), ([b""], None), ([b"Graph"], None), ([b" graph"], None),
    ([b"graph, files.search"], None), ([b"files.write"], None), ([b"\xff"], None),
])
def test_the_work_the_rust_server_offers_goes_into_the_scope(offers, can):
    seen, _ = call([K, P, *((b"x-thinkos-can", offer) for offer in offers)])
    assert seen["thinkos.can"] == can and seen["headers"] == []


def test_an_unknown_kind_of_call_is_not_passed_on():
    with pytest.raises(RuntimeError):
        call([K, P], "other")


def test_the_port_stays_taken_after_uvicorn_let_go_of_it():
    listener = bridge.listen()
    address = listener.getsockname()
    listener.listen()
    bridge.hold(listener)
    listener.close()
    try:
        with socket.socket() as other, pytest.raises(OSError):
            other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            other.bind(address)
    finally:
        bridge._held.pop().close()


def test_no_line_is_opened_once_the_rust_server_is_gone(monkeypatch):
    """Its port is free then, and the first line of a connection holds the key."""
    def forced():
        raise SystemExit
    monkeypatch.setattr(bridge, "_force_exit", forced)
    thinkos_line.configure(1, "ab" * 32)
    ours, theirs = os.pipe()
    try:
        os.close(theirs)
        with pytest.raises(SystemExit):
            bridge._watch(ours, threading.Event())
        assert not thinkos_line.available("mcp") and thinkos_line.is_stopping()
    finally:
        os.close(ours)
        thinkos_line.configure(None, None)


def test_a_signal_to_stop_is_known_at_once():
    """It may end the engines too, before the shutdown step of main.py: what they answer then is not their work."""
    server = bridge.Server(uvicorn.Config(lambda: None), "state", threading.Event())
    try:
        server.handle_exit(signal.SIGTERM, None)
        assert server.should_exit and thinkos_line.is_stopping()
    finally:
        thinkos_line.configure(None, None)


@pytest.mark.parametrize("env_file, login, warned", [
    ("JAVIS_HOST=0.0.0.0\n", "1", True),
    ("JAVIS_HOST=0.0.0.0\nJAVIS_REQUIRE_LOGIN=0\n", None, True),   # the owner's own choice, read by main.py later
    ("JAVIS_HOST=localhost\n", None, True),
    ("JAVIS_PORT=9\n", None, True),
    ("JAVIS_HOST=127.0.0.1\nJAVIS_PORT=8\n", None, False),
    ("", None, False),
])
def test_a_public_host_in_the_env_file_still_asks_for_sign_in(tmp_path, monkeypatch, capsys, env_file, login, warned):
    (tmp_path / ".env").write_text(env_file, encoding="utf-8")
    monkeypatch.setenv("JAVIS_HOST", "127.0.0.1")
    monkeypatch.setenv("JAVIS_PORT", "8")
    monkeypatch.setenv("JAVIS_REQUIRE_LOGIN", "")   # as Docker passes a variable that is not set
    bridge.heed_env_file(str(tmp_path / ".env"))
    assert (os.environ.get("JAVIS_REQUIRE_LOGIN") or None) == login
    assert ("is not used" in capsys.readouterr().err) == warned


# ---- a real server around the small app ----

def test_the_port_comes_before_the_app_is_loaded(stub):
    marks = [x for x in stub.output if x.startswith((PREFIX, "STUB"))]
    assert '"port"' in marks[0] and marks[1] == "STUB loading" and '"ready"' in marks[2]
    assert stub.ready == {"v": 1, "ready": True, "state_dir": "state folder"}


def test_the_key_is_not_in_the_environment_or_the_command_line(stub):
    seen = stub.get("/").json()
    assert KEY not in json.dumps([seen["environ"], seen["argv"], seen["headers"]])
    assert KEY not in "\n".join(stub.output)


def test_the_app_is_told_that_it_runs_behind_rust(stub):
    assert stub.get("/").json()["environ"]["THINKOS_BEHIND_RUST"] == "1"   # test_update_behind_rust.py has the rest


def test_every_path_is_closed_without_the_key(stub):
    for path in ("/", "/health", "/static/app.js"):
        assert stub.get(path, headers=[]).status_code == 403
        assert stub.get(path, headers=[(b"x-thinkos-key", b"0" * 64), P]).status_code == 403


def test_the_caller_address_and_forwarded_headers(stub):
    ask = lambda peer, *extra: stub.get("/", headers=signed(peer, *extra)).json()  # noqa: E731
    forwarded = [(b"x-forwarded-for", b"198.51.100.4"), (b"x-forwarded-proto", b"https")]
    assert ask(PEER)["client"] == ["203.0.113.7", 51234]
    # As uvicorn does it: believed from a proxy on this machine, not from a stranger. The headers stay either way.
    near, far = ask(b"127.0.0.1 40000", *forwarded), ask(PEER, *forwarded)
    assert (near["client"], near["scheme"]) == (["198.51.100.4", 0], "https")
    assert (far["client"], far["scheme"]) == (["203.0.113.7", 51234], "http")
    assert all("x-forwarded-for" in dict(seen["headers"]) for seen in (near, far))


def test_it_listens_on_loopback_only_and_on_asyncio(stub):
    assert stub.get("/").json()["loop"].startswith("asyncio")
    with pytest.raises(OSError):   # another address of this machine, still loopback
        socket.create_connection(("127.0.0.2", stub.port), timeout=2).close()


@pytest.mark.parametrize("path, expected", [("/child", [0, "READ 0"]), ("/child-plain", 0)])
def test_a_child_reads_end_of_file_at_once(stub, path, expected):
    assert stub.get(path).json() == expected
    if path == "/child-plain":
        assert "READ 0" in stub.output


def test_websockets(stub):
    url = f"ws://127.0.0.1:{stub.port}/ws"
    own = {k.decode(): v.decode() for k, v in signed()}
    with ws_connect(url, additional_headers=own) as ws:
        client, names = json.loads(ws.recv())
        assert client == ["203.0.113.7", 51234] and not [n for n in names if n.startswith("x-thinkos-")]
        assert ws.protocol.extensions == []   # no compression, as with every other way to start (ws_compat)
    for headers in ({}, {**own, "x-thinkos-key": "0" * 64}):
        with pytest.raises(InvalidStatus) as refused:
            ws_connect(url, additional_headers=headers)
        assert refused.value.response.status_code == 403


def test_end_of_file_stops_it_with_connections_open(start, stub_file):
    one = start([sys.executable, str(stub_file), str(SERVER)]).start()
    own = {k.decode(): v.decode() for k, v in signed()}
    with ws_connect(f"ws://127.0.0.1:{one.port}/ws", additional_headers=own) as ws, \
            httpx.stream("GET", one.url + "/endless", headers=signed(), trust_env=False) as endless:
        ws.recv()
        assert next(endless.iter_raw())
        since = time.monotonic()
        assert one.end() == 0
        assert time.monotonic() - since < 9   # the Rust server waits 10 seconds
    assert "STUB closed" in one.output        # the app had its shutdown


def test_end_of_file_while_loading_stops_it_too(start, stub_file):
    one = start([sys.executable, str(stub_file), str(SERVER)])
    one.hello()
    one.announcement()
    assert one.end() == 0


# ---- the port guard ----

def test_a_stop_by_itself_that_hangs_is_ended(start, stub_file, monkeypatch):
    monkeypatch.setenv("STUB_FORCED_STOP_S", "2")
    one = start([sys.executable, str(stub_file), str(SERVER)]).start()
    assert one.get("/stop-and-hang").status_code == 200
    # stdin is still open, as it is while the Rust server does not know.
    assert one.process.wait(15) != 0


def test_the_port_guard_leaves_the_bridge_alone(monkeypatch):
    # JAVIS_PORT is the public port here, and the Rust server holds it.
    monkeypatch.setenv("JAVIS_PORT", "50001")
    path = str(SERVER / "thinkos_bridge.py")
    assert port_guard.server_launch([path]) is None
    assert not port_guard.is_javis_server(f"python {path}", str(SERVER))


# ---- the real app ----

def test_the_real_app_starts_and_stops(start, tmp_path):
    with socket.create_server(("127.0.0.1", 0)) as public:   # what the Rust server would hold
        env = harness.build_env(tmp_path, public.getsockname()[1])
        one = start([sys.executable, str(SERVER / "thinkos_bridge.py")], env=env, cwd=str(tmp_path))
        one.start(timeout=harness.READY_TIMEOUT_S)
        assert os.path.samefile(one.ready["state_dir"], tmp_path / "state")
        assert one.get("/health", headers=[]).status_code == 403
        assert one.get("/health", headers=signed(b"127.0.0.1 40000")).status_code == 200
        since = time.monotonic()
        code = one.end(timeout=30)
        print(f"stopped in {time.monotonic() - since:.1f} s")
        assert code == 0, one.output[-20:]


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
