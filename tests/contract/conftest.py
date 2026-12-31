"""Fixtures: one server for the whole run, its owner account, and clients that are or are not signed in.

THINKOS_CONTRACT_BASE_URL set: the tests use that running server. Unset: they start one and always stop it.
"""
from __future__ import annotations

import os
import secrets
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import golden_data  # noqa: E402
from harness import (NEIGHBOUR, Server, ServerProcess, neighbour_can_call, raw_request,  # noqa: E402
                     websocket_refusal)

SESSION_COOKIE = "javis_session"
WEBSOCKET_PATHS = ("/ws", "/ws/graph", "/ws/voice-live", "/ws/terminal", "/ws/browser")
FOREIGN_ORIGIN = "http://evil.example"
FORM = {"Content-Type": "application/x-www-form-urlencoded"}
LOOPBACK = ("127.0.0.1", "localhost", "::1")
# The sockets that open without starting anything: the terminal starts a shell, the browser panel a browser.
QUIET_WEBSOCKETS = ("/ws", "/ws/graph")
# What a proxy or tunnel adds. Any one of them means the caller is not a program on this machine. Written out on
# purpose: this is bot_shield.FORWARD_HEADERS as it must stay.
FORWARD_HEADERS = ("X-Forwarded-For", "X-Real-IP", "Forwarded", "CF-Connecting-IP", "X-Forwarded-Host",
                   "X-Forwarded-Proto", "Via", "CF-Ray")


@dataclass(frozen=True)
class Account:
    username: str
    password: str


@dataclass(frozen=True)
class FirstRun:
    """What a server without any account answered, taken once: creating the account ends that state for good."""
    account: Account
    was_fresh: bool
    answers: dict = field(default_factory=dict)


def _external_server(base_url: str) -> Server:
    host = urlsplit(base_url).hostname
    if host not in LOOPBACK and os.environ.get("THINKOS_CONTRACT_ALLOW_REMOTE") != "1":
        pytest.exit(f"These tests write data. {host} is not this machine: set THINKOS_CONTRACT_ALLOW_REMOTE=1 if it "
                    "really is a throwaway server.", returncode=2)
    return Server(base_url.rstrip("/"))


@pytest.fixture(scope="session")
def _bare_server():
    """The server before anybody touched it. Tests use `server`, which waits for the first run to be recorded."""
    base_url = os.environ.get("THINKOS_CONTRACT_BASE_URL", "").strip()
    if base_url:
        yield _external_server(base_url)
        return
    process = ServerProcess()
    try:
        yield process.start()
    finally:
        process.stop()


def _network_answers_before_setup(server: Server) -> dict:
    """What a caller that is not on this machine gets from a server without a password: by address, and by header."""
    forwarded = {name: raw_request(server, "GET", "/settings", headers={name: "127.0.0.1"}) for name in FORWARD_HEADERS}
    answers = {
        "settings_forwarded": forwarded,
        "websockets_forwarded": {path: websocket_refusal(server, path, headers={"X-Forwarded-For": "127.0.0.1"})
                                 for path in WEBSOCKET_PATHS},
    }
    if not neighbour_can_call(server):
        return answers
    gets = ("/", "/health", "/auth/status", "/settings", "/sessions", "/files/list", "/reminders")
    posts = ("/settings", "/sessions/new", "/reminders", "/telegram/send-file", "/hub/mcp", "/zalo/push")
    return {
        **answers,
        "neighbour_get": {path: raw_request(server, "GET", path, source=NEIGHBOUR) for path in gets},
        "neighbour_post": {path: raw_request(server, "POST", path, body=b"", source=NEIGHBOUR) for path in posts},
        # Too short on purpose: it shows that the form is reached, and never creates the account.
        "neighbour_setup": raw_request(server, "POST", "/auth/setup", headers=FORM, source=NEIGHBOUR,
                                       body=b"username=stranger&password=short"),
        "neighbour_websockets": {path: websocket_refusal(server, path, source=NEIGHBOUR) for path in WEBSOCKET_PATHS},
    }


@pytest.fixture(scope="session")
def first_run(_bare_server) -> FirstRun:
    server = _bare_server
    account = Account(os.environ.get("THINKOS_CONTRACT_USERNAME", "owner-contract"),
                      os.environ.get("THINKOS_CONTRACT_PASSWORD") or secrets.token_urlsafe(16))
    good = {"username": account.username, "password": account.password}
    with server.client() as client:
        status = client.get("/auth/status")
        if not status.json()["needs_setup"]:
            if not os.environ.get("THINKOS_CONTRACT_PASSWORD"):
                pytest.exit("This server already has an account: set THINKOS_CONTRACT_USERNAME and "
                            "THINKOS_CONTRACT_PASSWORD, or give the tests a fresh server.", returncode=2)
            return FirstRun(account, was_fresh=False)
        rebound = {**FORM, "Origin": FOREIGN_ORIGIN}
        foreign_host = urlsplit(FOREIGN_ORIGIN).netloc
        answers = {
            **_network_answers_before_setup(server),
            "websockets_local": {path: websocket_refusal(server, path) for path in QUIET_WEBSOCKETS},
            "status_before": status,
            "settings_before": client.get("/settings"),
            "settings_foreign_host": raw_request(server, "GET", "/settings", host=foreign_host),
            "health_foreign_host": raw_request(server, "GET", "/health", host=foreign_host),
            "websockets_foreign_origin": {path: websocket_refusal(server, path, origin=FOREIGN_ORIGIN)
                                          for path in WEBSOCKET_PATHS},
            "short_password": client.post("/auth/setup", data={**good, "password": "1234567"}),
            "cross_origin": client.post("/auth/setup", data=good, headers={"Origin": FOREIGN_ORIGIN}),
            # A password that is too short: if the request gets as far as the form it is refused there, so this never
            # creates the account.
            "rebound_host": raw_request(server, "POST", "/auth/setup", host=foreign_host, headers=rebound,
                                        body=b"username=stranger&password=short"),
            "created": client.post("/auth/setup", data=good),
            "status_after": client.get("/auth/status"),
        }
    with server.client() as stranger:
        answers["second_setup"] = stranger.post("/auth/setup", data={"username": "second", "password": "long-enough"})
    return FirstRun(account, was_fresh=True, answers=answers)


@pytest.fixture(scope="session")
def server(_bare_server, first_run) -> Server:
    """The server, with an owner account."""
    return _bare_server


@pytest.fixture(scope="session")
def account(first_run) -> Account:
    return first_run.account


@pytest.fixture(scope="session")
def owner(server, account):
    """A client signed in as the owner for the whole run. Do not sign it out."""
    with server.client() as client:
        response = client.post("/auth/login", data={"username": account.username, "password": account.password})
        assert response.status_code == 200, response.text
        yield client


@pytest.fixture(scope="session")
def owner_cookie(owner) -> dict:
    return {"Cookie": f"{SESSION_COOKIE}={owner.cookies[SESSION_COOKIE]}"}


@pytest.fixture
def stranger(server):
    """A client with no session."""
    with server.client() as client:
        yield client


@dataclass(frozen=True)
class Brain:
    name: str
    path: str


@pytest.fixture(scope="session")
def brain(owner):
    """A brain made for this run, moved to the server's trash at the end."""
    name = f"Não hợp đồng {time.time_ns() % 10**9}"
    response = owner.post("/brains/new", data={"name": name})
    assert response.status_code == 200, response.text
    yield Brain(name, response.json()["path"])
    owner.post("/brains/delete", data={"name": name, "confirm": name})


@pytest.fixture(scope="session")
def golden_client():
    """The owner of a second server that started on the golden data. Skipped for a server we did not start."""
    if os.environ.get("THINKOS_CONTRACT_BASE_URL", "").strip():
        pytest.skip("the golden data must be in place before the server starts: use THINKOS_CONTRACT_SERVER_CMD")
    process = ServerProcess(prepare=golden_data.install)
    try:
        server = process.start()
        with server.client() as client:
            response = client.post("/auth/login", data=golden_data.load_expected()["login"])
            assert response.status_code == 200, response.text
            yield client
    finally:
        process.stop()


@contextmanager
def own_server():
    """A further server with a new owner account, for tests that change how sign-in behaves. Yields (server, account)."""
    if os.environ.get("THINKOS_CONTRACT_BASE_URL", "").strip():
        pytest.skip("changes how sign-in works, so it needs a server of its own: use THINKOS_CONTRACT_SERVER_CMD")
    account = Account("owner-contract", secrets.token_urlsafe(16))
    process = ServerProcess()
    try:
        server = process.start()
        with server.client() as client:
            response = client.post("/auth/setup", data={"username": account.username, "password": account.password})
            assert response.status_code == 200, response.text
        yield server, account
    finally:
        process.stop()


@pytest.fixture
def neighbour(server) -> str:
    """An address of this machine that the server counts as the network."""
    if not neighbour_can_call(server):
        pytest.skip(f"this system or server cannot be called from {NEIGHBOUR}")
    return NEIGHBOUR


@pytest.fixture
def launched(server) -> Server:
    """The server, for tests that look into its state folder."""
    if not server.launched:
        pytest.skip("needs the state folder of a server these tests started")
    return server


@pytest.fixture
def fresh(first_run) -> dict:
    """The recorded answers of the first run."""
    if not first_run.was_fresh:
        pytest.skip("this server already had an account")
    return first_run.answers
