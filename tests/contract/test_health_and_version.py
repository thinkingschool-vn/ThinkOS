"""The two probes that need no session, and the version behind the sign-in."""
import re

import pytest

from harness import REPO_ROOT

VERSION = re.compile(r"\d+\.\d+\.\d+")


def test_health_is_public(stranger):
    response = stranger.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert isinstance(body["claude_cli_available"], bool)


def test_health_through_a_proxy_shows_no_local_paths(stranger):
    body = stranger.get("/health", headers={"X-Forwarded-For": "203.0.113.7"}).json()
    assert set(body) == {"status", "claude_cli_available"}


def test_version_needs_sign_in(stranger, owner):
    for path in ("/app-version", "/version"):
        assert stranger.get(path).status_code == 401
    app = owner.get("/app-version").json()
    assert VERSION.fullmatch(app["version"])
    assert re.fullmatch(r"[0-9a-f]{8}", app["assets"]["app.js"])
    assert owner.get("/version").json()["current"] == app["version"]


def test_version_is_the_one_in_the_repository(launched, owner):
    assert owner.get("/app-version").json()["version"] == (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip()


def test_every_answer_tells_crawlers_to_stay_away(stranger):
    for path in ("/", "/health", "/settings", "/static/app.js"):
        assert "noindex" in stranger.get(path).headers["x-robots-tag"]


@pytest.mark.parametrize("agent, status", [("GPTBot/1.0", 403), ("curl/8.0", 200)])
def test_declared_crawler_from_outside_is_refused(stranger, agent, status):
    response = stranger.get("/", headers={"User-Agent": agent, "X-Forwarded-For": "203.0.113.7"})
    assert response.status_code == status
