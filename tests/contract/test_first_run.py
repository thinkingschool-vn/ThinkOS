"""A server nobody has set up yet, and the creation of the owner account (recorded once by the `first_run` fixture)."""
import pytest

from conftest import SESSION_COOKIE, WEBSOCKET_PATHS
from known_issues import known_issue

pytestmark = pytest.mark.first_run


def test_status_asks_for_setup(fresh):
    body = fresh["status_before"].json()
    assert body["needs_setup"] is True
    assert body["setup_locked"] is False


def test_local_caller_is_the_owner_until_an_account_exists(fresh):
    """By design on a loopback install: no password yet, so the person at the machine is let in."""
    assert fresh["status_before"].json()["authed"] is True
    assert fresh["settings_before"].status_code == 200


def test_foreign_host_name_is_refused_before_setup(fresh):
    answer = fresh["settings_foreign_host"]
    assert answer.status == 401
    assert '"setup_required":true' in answer.text


@pytest.mark.parametrize("path", WEBSOCKET_PATHS)
def test_websocket_from_another_site_is_refused_before_setup(fresh, path):
    assert fresh["websockets_foreign_origin"][path] == 403


def test_short_password_is_refused(fresh):
    assert fresh["short_password"].status_code == 400
    assert fresh["short_password"].json()["ok"] is False
    assert "set-cookie" not in fresh["short_password"].headers


def test_setup_from_another_site_is_refused(fresh):
    assert fresh["cross_origin"].status_code == 403
    assert fresh["cross_origin"].json()["blocked"] == "web_security"


def test_setup_creates_the_account_and_signs_in(fresh, account):
    assert fresh["created"].status_code == 200
    assert fresh["created"].json() == {"ok": True}
    assert SESSION_COOKIE in fresh["created"].headers["set-cookie"]
    after = fresh["status_after"].json()
    assert (after["needs_setup"], after["authed"], after["username"]) == (False, True, account.username)


def test_second_setup_is_refused(fresh):
    assert fresh["second_setup"].status_code == 400
    assert "set-cookie" not in fresh["second_setup"].headers


@known_issue("DNS rebinding: a page on another host name that points at 127.0.0.1 reaches the account form of a fresh "
             "local install, because a foreign Host counts as a network request and that switches the Host check off")
def test_setup_through_a_foreign_host_name_is_refused(fresh):
    assert fresh["rebound_host"].status in (401, 403, 421)


@known_issue("Same cause: before setup, GET /health under a foreign Host name shows local folder paths")
def test_health_hides_local_paths_from_a_foreign_host_name(fresh):
    assert "cwd" not in fresh["health_foreign_host"].text
