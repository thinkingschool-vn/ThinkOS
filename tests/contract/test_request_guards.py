"""What stands in front of the routes: the sign-in gate, the Origin and Host rules, WebSocket handshakes, the hub."""
import os

import pytest

from conftest import FOREIGN_ORIGIN, FORM, WEBSOCKET_PATHS
from harness import raw_request, websocket_refusal

PROTECTED_GETS = ("/settings", "/sessions", "/brains", "/files/list", "/files/read?path=x", "/auth/tokens", "/health/loop",
                  "/openapi.json", "/docs", "/no-such-route", "/staticx", "/healthx", "/ext/none")
# Refused by the gate before the route runs. The bodies are empty on purpose: were a gate missing, nothing would happen.
PROTECTED_POSTS = ("/settings", "/sessions/new", "/brains/new", "/files/write", "/files/delete", "/auth/disable",
                   "/no-such-route")
INITIALIZE = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                         "clientInfo": {"name": "contract", "version": "1"}}}


@pytest.mark.parametrize("path", PROTECTED_GETS)
def test_reads_need_a_session(stranger, path):
    response = stranger.get(path)
    assert response.status_code == 401
    assert response.json() == {"error": "unauthorized", "auth_required": True, "setup_required": False}


@pytest.mark.parametrize("path", PROTECTED_POSTS)
def test_writes_need_a_session(stranger, path):
    assert stranger.post(path).status_code == 401


def test_made_up_api_token_is_refused(stranger):
    assert stranger.get("/settings", headers={"Authorization": "Bearer not-a-token"}).status_code == 401


@pytest.mark.parametrize("sign", [{"X-Forwarded-For": "203.0.113.7"}, {"Origin": "http://127.0.0.1"},
                                  {"Sec-Fetch-Site": "same-origin"}, {"Host": "other.example"}])
def test_reminders_open_without_a_session_only_to_a_tool_on_this_machine(stranger, sign):
    """/reminders answers a local tool that has no cookie. A proxy, a browser page or a foreign Host is not one."""
    assert stranger.get("/reminders").status_code == 200
    assert stranger.get("/reminders", headers=sign).status_code == 401


@pytest.mark.parametrize("origin", [FOREIGN_ORIGIN, "https://evil.example", "http://localhost:1", "null"])
def test_cross_origin_write_is_refused_even_when_signed_in(owner, origin):
    response = owner.post("/sessions/new", data={"channel": "not a channel"}, headers={"Origin": origin})
    assert response.status_code == 403
    assert response.json()["blocked"] == "web_security"


def test_cross_origin_sign_in_and_sign_out_are_refused(owner, stranger, account):
    attack = {"Origin": FOREIGN_ORIGIN}
    data = {"username": account.username, "password": account.password}
    assert stranger.post("/auth/login", data=data, headers=attack).status_code == 403
    assert owner.post("/auth/logout", headers=attack).status_code == 403
    assert owner.get("/settings").status_code == 200


def test_same_origin_write_reaches_the_route(owner, server):
    response = owner.post("/sessions/new", data={"channel": "not a channel"}, headers={"Origin": server.base_url})
    assert response.status_code == 400
    assert "blocked" not in response.json()


def test_no_answer_allows_other_sites_to_read(owner):
    for path in ("/auth/status", "/settings"):
        response = owner.get(path, headers={"Origin": FOREIGN_ORIGIN})
        assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize("suffix", ["/static", "/health", "/auth/login", "?x", "#x", "\\static", "@evil.example"])
def test_malformed_host_never_opens_a_protected_route(server, suffix):
    """PYSEC-2026-161: a "/" in Host changes the path some frameworks report, so the gate must not read it from there."""
    assert raw_request(server, "GET", "/settings", host=server.netloc + suffix).status in (400, 401)


@pytest.mark.parametrize("suffix", ["/static", "\\static", "@evil.example"])
def test_malformed_host_is_a_bad_request_on_a_public_route(server, suffix):
    assert raw_request(server, "GET", "/health", host=server.netloc + suffix).status == 400


def test_foreign_host_name_is_accepted_once_sign_in_is_on(server, owner_cookie):
    """By design: a server behind a domain nobody configured must keep working, the session and Origin rules protect it."""
    assert raw_request(server, "GET", "/settings", host="other.example", headers=owner_cookie).status == 200
    attack = {**owner_cookie, **FORM, "Origin": FOREIGN_ORIGIN}
    assert raw_request(server, "POST", "/sessions/new", host="other.example", headers=attack, body=b"").status == 403


@pytest.mark.parametrize("path", WEBSOCKET_PATHS)
def test_websocket_needs_a_session(server, path):
    assert websocket_refusal(server, path) == 403
    assert websocket_refusal(server, path, headers={"Cookie": "javis_session=made-up"}) == 403


@pytest.mark.parametrize("path", WEBSOCKET_PATHS)
def test_websocket_from_another_site_is_refused_even_when_signed_in(server, owner_cookie, path):
    for origin in (FOREIGN_ORIGIN, "http://localhost:1"):
        assert websocket_refusal(server, path, headers=owner_cookie, origin=origin) == 403


@pytest.mark.parametrize("path", ["/ws", "/ws/graph"])
def test_websocket_opens_for_the_owner(server, owner_cookie, path):
    assert websocket_refusal(server, path, headers=owner_cookie) is None
    assert websocket_refusal(server, path, headers=owner_cookie, origin=server.base_url) is None


@pytest.mark.parametrize("header", [None, "", "Bearer", "Bearer wrong", "Basic d3Jvbmc6d3Jvbmc="])
def test_hub_refuses_a_missing_or_wrong_token(stranger, header):
    response = stranger.post("/hub/mcp", json=INITIALIZE, headers={} if header is None else {"Authorization": header})
    assert response.status_code == 401


def test_hub_does_not_accept_the_dashboard_session(owner):
    assert owner.post("/hub/mcp", json=INITIALIZE).status_code == 401


@pytest.fixture
def hub_token(server) -> str:
    if server.launched:
        return (server.state_dir / ".hub_token").read_text(encoding="utf-8").strip()
    return os.environ.get("THINKOS_CONTRACT_HUB_TOKEN") or pytest.skip("THINKOS_CONTRACT_HUB_TOKEN is not set")


def test_hub_answers_its_own_token_on_this_machine_only(stranger, hub_token):
    headers = {"Authorization": f"Bearer {hub_token}"}
    response = stranger.post("/hub/mcp", json=INITIALIZE, headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert (body["jsonrpc"], body["id"]) == ("2.0", 1)
    assert "tools" in body["result"]["capabilities"]
    # The same token through a proxy or tunnel is refused.
    forwarded = stranger.post("/hub/mcp", json=INITIALIZE, headers={**headers, "X-Forwarded-For": "203.0.113.7"})
    assert forwarded.status_code == 403
