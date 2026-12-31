"""Sign-in, sign-out, the session cookie, and the lock after too many wrong passwords."""
import secrets
from http.cookies import SimpleCookie

import pytest

from conftest import SESSION_COOKIE

THIRTY_DAYS = str(30 * 24 * 3600)
MAX_WRONG = 8


def _session_cookie(response):
    jar = SimpleCookie()
    for value in response.headers.get_list("set-cookie"):
        jar.load(value)
    return jar[SESSION_COOKIE]


def _sign_in(client, account, headers=None, **extra):
    data = {"username": account.username, "password": account.password, **extra}
    return client.post("/auth/login", data=data, headers=headers)


def test_right_password_opens_a_session(stranger, account):
    assert stranger.get("/settings").status_code == 401
    response = _sign_in(stranger, account)
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert stranger.get("/settings").status_code == 200
    status = stranger.get("/auth/status").json()
    assert (status["authed"], status["user"], status["username"]) == (True, "owner", account.username)


def test_session_cookie_flags(stranger, account):
    cookie = _session_cookie(_sign_in(stranger, account))
    assert cookie["httponly"] is True
    assert cookie["samesite"].lower() == "lax"
    assert cookie["path"] == "/"
    assert cookie["max-age"] == THIRTY_DAYS
    assert cookie["domain"] == ""
    # Plain http on this machine: a Secure cookie would never come back. JAVIS_SECURE_COOKIE=1 turns it on.
    assert not cookie["secure"]
    assert len(cookie.value) >= 32


def test_not_remembered_session_ends_with_the_browser(stranger, account):
    cookie = _session_cookie(_sign_in(stranger, account, remember="0"))
    assert cookie["max-age"] == "" and cookie["expires"] == ""


def test_every_sign_in_gets_its_own_token(server, account):
    with server.client() as one, server.client() as two:
        assert _session_cookie(_sign_in(one, account)).value != _session_cookie(_sign_in(two, account)).value


def test_wrong_password_and_unknown_name_look_the_same(stranger, account):
    wrong = stranger.post("/auth/login", data={"username": account.username, "password": "wrong-password"})
    unknown = stranger.post("/auth/login", data={"username": "nobody-here", "password": account.password})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["ok"] is False
    assert "set-cookie" not in wrong.headers and "set-cookie" not in unknown.headers
    assert _sign_in(stranger, account).status_code == 200   # also clears the count of wrong passwords


def test_name_ignores_case_and_outer_spaces(stranger, account):
    response = stranger.post("/auth/login", data={"username": f" {account.username.upper()} ",
                                                  "password": f" {account.password} "})
    assert response.status_code == 200


def test_missing_fields_are_a_client_error(stranger):
    assert stranger.post("/auth/login", data={}).status_code == 422


def test_sign_out_ends_the_session_on_the_server(server, account):
    with server.client() as client:
        _sign_in(client, account)
        old = {"Cookie": f"{SESSION_COOKIE}={client.cookies[SESSION_COOKIE]}"}
        response = client.post("/auth/logout")
        assert response.status_code == 200
        gone = _session_cookie(response)
        assert gone.value == "" and gone["max-age"] == "0"
    with server.client() as thief:
        assert thief.get("/settings", headers=old).status_code == 401


def test_made_up_session_is_refused(stranger):
    for value in ("", "x", secrets.token_urlsafe(32)):
        assert stranger.get("/settings", headers={"Cookie": f"{SESSION_COOKIE}={value}"}).status_code == 401


def test_too_many_wrong_passwords_lock_that_visitor_only(server, account):
    """The visitor is read from X-Forwarded-For, because the request comes from this machine as from a local proxy."""
    locked, other = ({"X-Forwarded-For": f"198.18.{secrets.randbelow(256)}.{last}"} for last in (10, 20))
    with server.client() as client:
        wrong = [client.post("/auth/login", headers=locked, data={"username": account.username, "password": f"bad-{n}"})
                 for n in range(MAX_WRONG)]
        assert [r.status_code for r in wrong] == [401] * MAX_WRONG
        assert _sign_in(client, account, headers=locked).status_code == 429
        assert _sign_in(client, account, headers=other).status_code == 200


@pytest.mark.parametrize("language, words", [("vi", "Sai tài khoản"), ("en", "Wrong username")])
def test_messages_follow_the_language_cookie(stranger, account, language, words):
    response = stranger.post("/auth/login", data={"username": account.username, "password": "wrong-password"},
                             headers={"Cookie": f"javis_lang={language}"})
    assert words in response.json()["error"]
    assert _sign_in(stranger, account).status_code == 200
