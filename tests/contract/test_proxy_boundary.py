"""Who counts as "this machine", and what a server in front of the application must not blur.

Some routes answer a program on this machine without a session. The server decides that from the address of the
connection and from the headers a proxy or tunnel adds. With the Rust server in front, Python sees Rust's connection
instead of the caller's, so every way to pass for a local caller is tried here. All of it holds for the Python server
alone too.
"""
import json
import os
import socket
from dataclasses import dataclass, field

import httpx
import pytest

import process_ports
from bridge_forgery import KEY, MADE_UP_KEY, PEER, SIGN_IN, forged_headers, stored_auth, verdict
from conftest import FORWARD_HEADERS, QUIET_WEBSOCKETS, SESSION_COOKIE, WEBSOCKET_PATHS, own_server
from harness import NEIGHBOUR, neighbour_can_call, raw_exchange, raw_request, websocket_refusal

JSON_BODY = ("application/json", b"{}")
FORM_BODY = ("application/x-www-form-urlencoded", b"id=no-such-reminder")
SIGNED_OUT = {"error": "unauthorized", "auth_required": True, "setup_required": False}
BAD_REQUEST = 400
MAX_WRONG = 8


@dataclass(frozen=True)
class Probe:
    """One call to a local-only route that does nothing even when it is let in."""
    method: str
    path: str
    local_status: int
    refused_status: int
    refused_body: dict
    body: tuple | None = None
    local_body: dict = field(default_factory=dict)   # what the answer to a local caller contains

    def __str__(self):
        return f"{self.method}{self.path}"


# The first group is let through by the sign-in gate for a tool on this machine. An empty reminder, an unknown id and a
# Telegram bot that is not running: each is answered "ok: false".
TOOL_ROUTES = (
    Probe("GET", "/reminders", 200, 401, SIGNED_OUT, local_body={"pending": []}),
    Probe("POST", "/reminders", 200, 401, SIGNED_OUT, JSON_BODY, {"ok": False}),
    Probe("POST", "/reminders/cancel", 200, 401, SIGNED_OUT, FORM_BODY, {"ok": False}),
    Probe("POST", "/reminders/update", 200, 401, SIGNED_OUT, FORM_BODY, {"ok": False}),
    Probe("POST", "/telegram/send-file", 200, 401, SIGNED_OUT, JSON_BODY, {"ok": False}),
)
# These check the caller themselves and then want a token. Without one, 401 means "you are on this machine".
TOKEN_ROUTES = (
    Probe("POST", "/hub/mcp", 401, 403, {"error": "forbidden", "detail": "the hub only answers this machine"},
          JSON_BODY, {"error": "unauthorized"}),
    Probe("POST", "/hub/inbox-copy", 401, 403, {"error": "forbidden"}, JSON_BODY, {"error": "unauthorized"}),
    Probe("POST", "/zalo/push", 401, 403, {"ok": False}, JSON_BODY, {"ok": False}),
)
PROBES = TOOL_ROUTES + TOKEN_ROUTES

every_route = pytest.mark.parametrize("probe", PROBES, ids=str)
every_tool_route = pytest.mark.parametrize("probe", TOOL_ROUTES, ids=str)


def _call(server, probe, *headers, source=None, target=None, version="HTTP/1.1", host=True):
    """`probe` written by hand, header lines exactly as given. `host`: True for the right one, None for no Host line."""
    content_type, body = probe.body or (None, b"")
    lines = [f"{probe.method} {target or probe.path} {version}"]
    if host:
        lines.append(f"Host: {server.netloc if host is True else host}")
    lines += headers
    if content_type:
        lines += [f"Content-Type: {content_type}", f"Content-Length: {len(body)}"]
    return raw_exchange(server, "\r\n".join([*lines, "", ""]).encode("latin-1") + body, source)


def _assert_refused(answer, probe, *, or_bad_request=False):
    if or_bad_request and answer.status == BAD_REQUEST:
        return
    assert (answer.status, json.loads(answer.body)) == (probe.refused_status, probe.refused_body)


def _assert_let_in(answer, probe):
    assert answer.status == probe.local_status
    assert json.loads(answer.body).items() >= probe.local_body.items()


# ---- plain callers ----

@every_route
def test_a_program_on_this_machine_is_let_in(server, probe):
    _assert_let_in(_call(server, probe), probe)


@every_route
def test_a_caller_at_another_address_is_refused(server, neighbour, probe):
    _assert_refused(_call(server, probe, source=neighbour), probe)


@pytest.mark.parametrize("header", FORWARD_HEADERS)
@every_route
def test_a_forwarding_header_is_refused_even_when_it_names_this_machine(server, probe, header):
    _assert_refused(_call(server, probe, f"{header}: 127.0.0.1"), probe)


def test_the_hub_token_does_not_help_from_another_address(launched, neighbour):
    token = (launched.state_dir / ".hub_token").read_text(encoding="utf-8").strip()
    bearer = f"Authorization: Bearer {token}"
    hub, copy, _ = TOKEN_ROUTES
    assert _call(launched, hub, bearer).status == 200
    assert _call(launched, copy, bearer).status == 404   # let in, and there is no such brain
    for probe in (hub, copy):
        _assert_refused(_call(launched, probe, bearer, source=neighbour), probe)
        for header in FORWARD_HEADERS:
            _assert_refused(_call(launched, probe, bearer, f"{header}: 127.0.0.1"), probe)


# ---- disguises: the header or the address is there, written so that a proxy might lose it ----

HIDDEN_HEADER = {
    "odd letter case": ("x-FoRwArDeD-fOr: 127.0.0.1",),
    "sent twice": ("X-Forwarded-For: 127.0.0.1", "X-Forwarded-For: 127.0.0.1"),
    "empty": ("X-Forwarded-For:",),
    "empty, then a value": ("Via:", "Via: 1.1 tunnel"),
    "several at once": tuple(f"{name}: 127.0.0.1" for name in FORWARD_HEADERS),
}
# "Connection" names headers for this hop only, and a proxy must drop those. Dropping these would hide the caller. The
# Rust server answers 400 instead, Python ignores the list.
DROPPED_HEADER = {
    "Connection names it": ("Connection: X-Forwarded-For", "X-Forwarded-For: 127.0.0.1"),
    "Connection names it in a list": ("Connection: keep-alive, x-real-ip", "X-Real-IP: 127.0.0.1"),
    "Connection sent twice": ("Connection: keep-alive", "Connection: VIA", "Via: 1.1 tunnel"),
}


@pytest.mark.parametrize("trick", HIDDEN_HEADER)
@every_route
def test_a_disguised_forwarding_header_still_counts(server, probe, trick):
    _assert_refused(_call(server, probe, *HIDDEN_HEADER[trick]), probe)


@pytest.mark.parametrize("trick", DROPPED_HEADER)
@every_route
def test_a_forwarding_header_cannot_be_dropped_through_connection(server, probe, trick):
    _assert_refused(_call(server, probe, *DROPPED_HEADER[trick]), probe, or_bad_request=True)


@pytest.mark.parametrize("version", ["HTTP/1.0", "HTTP/1.1"])
@pytest.mark.parametrize("absolute", [False, True], ids=["path", "absolute-form"])
@every_route
def test_the_form_of_the_request_does_not_change_who_is_calling(server, neighbour, probe, absolute, version):
    call = {"target": f"http://{server.netloc}{probe.path}" if absolute else probe.path, "version": version}
    _assert_let_in(_call(server, probe, **call), probe)
    _assert_refused(_call(server, probe, source=neighbour, **call), probe)
    _assert_refused(_call(server, probe, "X-Forwarded-For: 127.0.0.1", **call), probe)


@pytest.mark.parametrize("header", ["X-Forwarded-For: 127.0.0.1", "X-Real-IP: 127.0.0.1", "Forwarded: for=127.0.0.1",
                                    "Connection: Host"])
@every_route
def test_a_caller_at_another_address_cannot_talk_its_way_in(server, neighbour, probe, header):
    _assert_refused(_call(server, probe, header, source=neighbour), probe, or_bad_request=header.startswith("Conn"))


@every_route
def test_an_encoded_path_is_the_same_route(server, neighbour, probe):
    encoded = f"/%{ord(probe.path[1]):02x}{probe.path[2:]}"
    _assert_let_in(_call(server, probe, target=encoded), probe)
    _assert_refused(_call(server, probe, target=encoded, source=neighbour), probe)
    _assert_refused(_call(server, probe, "X-Forwarded-For: 127.0.0.1", target=encoded), probe)


@pytest.mark.parametrize("prefix", ["/", "/.", "/%2e", "/static/.."])
@every_route
def test_a_path_that_would_need_tidying_is_not_the_route(server, neighbour, probe, prefix):
    """Nobody tidies "//reminders" into "/reminders": it is an unknown path behind the sign-in, local caller or not.
    Under /static/, which is public, it is a file that does not exist (and that nobody can POST to)."""
    missing_file = 404 if probe.method == "GET" else 405
    expected = missing_file if prefix.startswith("/static") else 401
    for source in (None, neighbour):
        assert _call(server, probe, target=prefix + probe.path, source=source).status == expected


# ---- the Host header: a page that points its own name at 127.0.0.1 is not a local tool ----

FOREIGN_HOST = {
    "foreign Host": {"host": "evil.example"},
    # A proxy that follows the target instead of the Host line, or fills in a missing Host, would turn these local.
    "foreign Host behind a local target": {"host": "evil.example", "absolute": True},
    "no Host": {"host": None},
    "no Host, HTTP/1.0": {"host": None, "version": "HTTP/1.0"},
    "foreign Host dropped through Connection": {"host": "evil.example", "headers": ("Connection: Host",)},
}


@pytest.mark.parametrize("trick", FOREIGN_HOST)
@every_tool_route
def test_a_foreign_or_missing_host_is_not_a_local_tool(server, probe, trick):
    call = dict(FOREIGN_HOST[trick])
    target = f"http://{server.netloc}{probe.path}" if call.pop("absolute", False) else None
    _assert_refused(_call(server, probe, *call.pop("headers", ()), target=target, **call), probe, or_bad_request=True)


@pytest.mark.parametrize("header", ["Origin: http://127.0.0.1", "Sec-Fetch-Site: same-origin"])
@every_tool_route
def test_a_browser_cannot_hide_through_connection(server, probe, header):
    name = header.partition(":")[0]
    _assert_refused(_call(server, probe, header, f"Connection: {name}"), probe, or_bad_request=True)


# ---- other answers that depend on where the caller is ----

def test_only_this_machine_sees_local_paths_and_counts_as_this_device(server, neighbour):
    for path, shown in (("/health", "cwd"), ("/auth/status", "this_device")):
        here = json.loads(raw_request(server, "GET", path).body)
        there = json.loads(raw_request(server, "GET", path, source=neighbour).body)
        forwarded = json.loads(raw_request(server, "GET", path, headers={"X-Forwarded-For": "127.0.0.1"}).body)
        assert [bool(answer.get(shown)) for answer in (here, there, forwarded)] == [True, False, False]


def test_a_declared_bot_is_let_in_only_from_this_machine(server, neighbour):
    bot = {"User-Agent": "Mozilla/5.0 (compatible; GPTBot/1.2)"}
    assert raw_request(server, "GET", "/auth/status", headers=bot).status == 200
    assert raw_request(server, "GET", "/auth/status", headers=bot, source=neighbour).status == 403
    assert raw_request(server, "GET", "/auth/status", headers={**bot, "Via": "1.1 tunnel"}).status == 403


def test_the_owner_is_the_owner_from_any_address(server, neighbour, owner_cookie):
    """The refusals above are about callers without a session."""
    assert raw_request(server, "GET", "/settings", headers=owner_cookie, source=neighbour).status == 200
    assert raw_request(server, "GET", "/reminders", headers=owner_cookie, source=neighbour).status == 200
    assert websocket_refusal(server, "/ws", headers=owner_cookie, source=neighbour) is None
    assert websocket_refusal(server, "/ws", source=neighbour) == 403


# ---- before there is a password (recorded once by the `first_run` fixture) ----

SETUP_FIRST = {**SIGNED_OUT, "setup_required": True}


def _recorded(fresh, name):
    return fresh.get(name) or pytest.skip(f"the first run could not be recorded from {NEIGHBOUR}")


@pytest.mark.first_run
def test_without_a_password_the_network_gets_the_setup_page_only(fresh):
    answers = _recorded(fresh, "neighbour_get")
    assert {path for path, answer in answers.items() if answer.status == 200} == {"/", "/health", "/auth/status"}
    status = json.loads(answers["/auth/status"].body)
    assert (status["needs_setup"], status["authed"], status["this_device"]) == (True, False, False)
    for path in ("/settings", "/sessions", "/files/list", "/reminders"):
        assert (answers[path].status, json.loads(answers[path].body)) == (401, SETUP_FIRST)


@pytest.mark.first_run
def test_without_a_password_the_network_changes_nothing(fresh):
    answers = _recorded(fresh, "neighbour_post")
    assert {path: answer.status for path, answer in answers.items()} == {
        "/settings": 401, "/sessions/new": 401, "/reminders": 401, "/telegram/send-file": 401,
        "/hub/mcp": 403, "/zalo/push": 403}


@pytest.mark.first_run
def test_without_a_password_the_network_can_reach_the_account_form(fresh):
    """By design: a new server is set up from a browser on another machine. The recorded password was too short."""
    answer = _recorded(fresh, "neighbour_setup")
    assert (answer.status, json.loads(answer.body)["ok"]) == (400, False)
    assert "set-cookie" not in answer.headers


@pytest.mark.first_run
@pytest.mark.parametrize("path", WEBSOCKET_PATHS)
def test_without_a_password_no_websocket_opens_to_the_network(fresh, path):
    assert fresh["websockets_forwarded"][path] == 403
    assert _recorded(fresh, "neighbour_websockets")[path] == 403


@pytest.mark.first_run
@pytest.mark.parametrize("path", QUIET_WEBSOCKETS)
def test_without_a_password_a_websocket_opens_on_this_machine(fresh, path):
    assert fresh["websockets_local"][path] is None


@pytest.mark.first_run
@pytest.mark.parametrize("header", FORWARD_HEADERS)
def test_without_a_password_a_forwarded_caller_is_the_network(fresh, header):
    assert fresh["settings_before"].status_code == 200
    answer = fresh["settings_forwarded"][header]
    assert (answer.status, json.loads(answer.body)) == (401, SETUP_FIRST)


@pytest.mark.first_run
def test_health_hides_local_paths_from_the_network_before_setup(fresh):
    assert "cwd" not in _recorded(fresh, "neighbour_get")["/health"].text


# ---- forged bridge headers ----

FORGERIES = {
    "all three": (f"{KEY}: {MADE_UP_KEY}", f"{PEER}: 127.0.0.1 50000", f"{SIGN_IN}: {{}}"),
    "local peer": (f"{PEER}: 127.0.0.1 50000",),
    "remote peer": (f"{PEER}: 203.0.113.7 50000",),
    "odd letter case": (f"X-ThinkOS-Key: {MADE_UP_KEY}", "X-THINKOS-PEER: 127.0.0.1 50000"),
    "sent twice": (f"{PEER}: 127.0.0.1 1", f"{PEER}: 127.0.0.1 2", f"{KEY}: {MADE_UP_KEY}", f"{KEY}: {MADE_UP_KEY}"),
    "empty": (f"{KEY}:", f"{PEER}:", f"{SIGN_IN}:"),
    "unknown name": ("x-thinkos-anything: 1",),
}


@pytest.mark.parametrize("forgery", FORGERIES)
def test_forged_bridge_headers_change_nothing(server, neighbour, owner_cookie, forgery):
    cookie = f"Cookie: {owner_cookie['Cookie']}"
    pages = [Probe("GET", path, 0, 0, {}) for path in ("/settings", "/auth/status", "/health", "/static/app.js")]
    calls = [(probe, source, ()) for probe in (*PROBES, *pages) for source in (None, neighbour)]
    calls += [(pages[0], source, (cookie,)) for source in (None, neighbour)]
    for probe, source, headers in calls:
        plain = _call(server, probe, *headers, source=source)
        forged = _call(server, probe, *headers, *FORGERIES[forgery], source=source)
        assert (forged.status, forged.body) == (plain.status, plain.body), (str(probe), source)


def test_forged_bridge_headers_do_not_open_a_websocket(server, neighbour):
    for path in WEBSOCKET_PATHS:
        for source in (None, neighbour):
            assert websocket_refusal(server, path, headers=forged_headers("{}"), source=source) == 403


def test_a_forged_verdict_does_not_sign_in(launched, account):
    wrong = "wrong-password"
    says_right = forged_headers(verdict(stored_auth(launched.state_dir), wrong))
    data = {"username": account.username, "password": wrong}
    with launched.client() as client:
        plain = client.post("/auth/login", data=data)
        for headers in (says_right, {SIGN_IN: says_right[SIGN_IN]}):
            forged = client.post("/auth/login", data=data, headers=headers)
            assert forged.status_code == plain.status_code == 401
            assert forged.json() == plain.json()
            assert "set-cookie" not in forged.headers
        # The other way round: a verdict cannot keep the owner out. This also clears the count of wrong passwords.
        says_wrong = verdict(stored_auth(launched.state_dir), account.password, password_ok=False)
        right = client.post("/auth/login", data={**data, "password": account.password},
                            headers=forged_headers(says_wrong))
        assert right.status_code == 200
        assert client.cookies[SESSION_COOKIE]


# ---- the lock after too many wrong passwords ----

def test_wrong_passwords_lock_the_address_they_came_from_only():
    with own_server() as (server, account):
        if not neighbour_can_call(server):
            pytest.skip(f"this system cannot call from {NEIGHBOUR}")
        right = {"username": account.username, "password": account.password}
        with server.client() as here, server.client(transport=httpx.HTTPTransport(local_address=NEIGHBOUR)) as there:
            tries = [there.post("/auth/login", data={**right, "password": f"bad-{n}"}) for n in range(MAX_WRONG)]
            assert [answer.status_code for answer in tries] == [401] * MAX_WRONG
            assert there.post("/auth/login", data=right).status_code == 429
            assert here.post("/auth/login", data=right).status_code == 200
            # The owner's sign-in from here does not unlock the other address either.
            assert there.post("/auth/login", data=right).status_code == 429


# ---- the Python server behind the Rust one ----

def answer_to(port: int, sent: bytes) -> bytes:
    """All that the port says to these bytes until it closes the connection."""
    with socket.create_connection(("127.0.0.1", port), 10) as connection:
        said = b""
        try:
            connection.sendall(sent)
            while more := connection.recv(4096):
                said += more
        except ConnectionError:   # closed with our bytes still unread
            pass
        return said


def test_the_internal_port_refuses_everybody_without_the_key(server):
    if not os.environ.get("THINKOS_CONTRACT_SERVER_CMD", "").strip() or server.pid is None:
        pytest.skip("the server is Python itself: there is no internal port")
    with server.client() as client:
        if client.get("/healthz").status_code != 200:   # answered by the Rust server alone
            pytest.skip("THINKOS_CONTRACT_SERVER_CMD starts Python itself: there is no internal port")
    if not process_ports.supported():
        pytest.skip("no way to list the ports of a process on this system")
    public = httpx.URL(server.base_url).port
    ports = process_ports.listening_ports(server.pid)
    assert public in ports
    internal = ports - {public}
    # The line over which Python hands work to Rust is no HTTP port (dot-4-dac-ta.md, section 3): without the key it says
    # nothing, whatever it is sent. An HTTP server always answers this.
    hello = json.dumps({"v": 1, "key": "0" * 64, "open": "mcp", "job": {}}).encode() + b"\n"
    lines = {port for port in internal if answer_to(port, hello) == b""}
    assert len(lines) <= 1
    for port in lines:
        assert answer_to(port, b"GET /health HTTP/1.1\r\nHost: a\r\n\r\n") == b""
        assert answer_to(port, hello.replace(b"0" * 64, b"")) == b""
    internal -= lines
    assert internal, "the Rust server runs, but no port of its Python process was found"
    for port in internal:
        behind = type(server)(f"http://127.0.0.1:{port}")
        for headers in ({}, forged_headers("{}"), {PEER: "127.0.0.1 50000"}, {KEY: ""}):
            for method, path in (("GET", "/health"), ("GET", "/"), ("POST", "/hub/mcp"), ("GET", "/static/app.js")):
                assert raw_request(behind, method, path, headers=headers).status == 403, (port, method, path)
            assert websocket_refusal(behind, "/ws", headers=headers) == 403


def test_the_public_port_is_found_from_the_process_tree(server):
    """Keeps the search used above honest on the Python server, where the test itself is skipped."""
    if server.pid is None or not process_ports.supported():
        pytest.skip("needs a server these tests started, on Windows or Linux")
    assert httpx.URL(server.base_url).port in process_ports.listening_ports(server.pid)
