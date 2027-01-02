"""The light "AI not connected" knows a Grok Build that lost its sign-in, as it knows Claude Code and ChatGPT.

    python tests/run.py grok_light     (no network, no real CLI)

What it may use: the sign-in file `grok` keeps (read, never by starting the CLI) and what a real run already said. The
account list and the Grok home are real here: `usable` always holds account 1, and a stand-in once hid that.
"""
from _paths import ROOT, SERVER  # noqa: F401
import asyncio
import json
import os
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-grok-light-"))

import pytest  # noqa: E402

import config  # noqa: E402
import ai_accounts  # noqa: E402
import connect_health  # noqa: E402
import grok_cli  # noqa: E402
import main  # noqa: E402
import model_routing  # noqa: E402
import plan_accounts  # noqa: E402
import signin_loss  # noqa: E402

GROK = "grok-cli"


TOKEN = {"access_token": "a-token-long-enough"}
ALERTS: list = []


@pytest.fixture(autouse=True)
def grok_is_main(monkeypatch, tmp_path):
    def started(*_a, **_k):
        raise AssertionError("the light must never start grok")
    connect_health._engines.clear()
    connect_health._engine_notified_set(GROK, False)
    for account in (plan_accounts.MAIN, "b", "m"):
        model_routing.clear_rest(GROK, account)
    ALERTS.clear()
    monkeypatch.setattr(connect_health, "on_engine_down", ALERTS.append)
    monkeypatch.setattr(connect_health, "on_probe", None)
    monkeypatch.setattr(connect_health, "chat_route", None)
    settings = {"model": {"main": {"provider": GROK, "model": ""}}}
    monkeypatch.setattr(config, "read_settings", lambda: settings)
    (tmp_path / "grok").mkdir()
    monkeypatch.setenv("GROK_HOME", str(tmp_path / "grok"))
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    monkeypatch.setattr(grok_cli, "find_grok_cli", lambda: "grok")
    monkeypatch.setattr(grok_cli.subprocess, "run", started)
    monkeypatch.setattr(main.inbox, "add", lambda *_a, **_k: None)
    main._SIGNED_OUT.clear()
    main._SIGNED_OUT_TOLD.clear()
    yield settings["model"]
    connect_health._engines.clear()
    main._SIGNED_OUT.clear()
    main._SIGNED_OUT_TOLD.clear()


def signed_in(yes):
    f = grok_cli._grok_home() / "auth.json"
    f.write_text(json.dumps(TOKEN), encoding="utf-8") if yes else f.unlink(missing_ok=True)


def extra(model, account="b", holder="owner"):
    """One more signed-in Grok account on the card."""
    plan_accounts.add(model, GROK, account, account)
    ai_accounts.put(model, GROK, account, holder)
    (plan_accounts.home(GROK, account) / "auth.json").write_text(json.dumps(TOKEN), encoding="utf-8")


def light():
    return connect_health.engines_snapshot().get(GROK)


def turn(monkeypatch, *events, account=""):
    """One real `GrokCLI.query` whose process says `events`."""
    async def lines(self, args, pieces, chan, xoa_tep=None):
        for ev in events:
            for out in self._doi_su_kien(ev, pieces, chan):
                yield out

    async def run():
        g = grok_cli.GrokCLI()
        g.cli_path = "grok"
        if account:
            plan_accounts.use(g, GROK, account)
        return [ev async for ev in g.query("hi")]
    monkeypatch.setattr(grok_cli.GrokCLI, "_mot_lan", lines)
    monkeypatch.setattr(grok_cli, "_help_text", lambda: "")
    return asyncio.run(run())


def test_the_probe_reads_the_sign_in_file():
    signed_in(False)
    connect_health.probe_engines()
    assert light()["ok"] is False and "Grok" in light()["message"]
    signed_in(True)
    connect_health.probe_engines()
    assert light()["ok"] is True


def test_an_extra_account_that_can_run_keeps_it_green(grok_is_main):
    extra(grok_is_main)
    connect_health.probe_engines()
    assert light()["ok"] is True


def test_an_account_a_member_added_says_nothing_about_the_owners(monkeypatch, grok_is_main):
    extra(grok_is_main, "m", holder="lan")
    connect_health.probe_engines()
    assert light()["ok"] is False
    signed_in(True)
    connect_health.engine_reconnected(GROK)
    with ai_accounts.acting_as("lan"):
        main._note_signin_lost(GROK, account="m", text="Grok CLI is not signed in.")
    assert light()["ok"] is True
    main._SIGNED_OUT.clear()
    main._note_signin_lost(GROK, account=plan_accounts.MAIN, text="Grok CLI is not signed in.")
    assert light()["ok"] is False
    turn(monkeypatch, {"_raw": "hello"}, account="m")
    assert light()["ok"] is False
    turn(monkeypatch, {"_raw": "hello"}, account=plan_accounts.MAIN)
    assert light()["ok"] is True


def test_the_probe_alone_sends_nothing_outside():
    connect_health.probe_engines()
    assert light()["ok"] is False and ALERTS == []
    connect_health.engine_refused(GROK)
    assert len(ALERTS) == 1, "a run that was refused still does"


@pytest.mark.parametrize("name, text, red", [
    ("auth.json", "", True), ("auth.json", "{}", True), ("auth.json", '{"accounts": {}, "token": ""}', True),
    ("config.toml", "theme = 1", True), ("settings.json", '{"theme": "dark"}', True),
    ("auth.json", '{"v2": {"blob": "x9x9"}}', False), ("auth.json", "not json", False), ("credentials.enc", "x9x9", False)])
def test_a_file_it_cannot_read_is_not_signed_out(name, text, red):
    (grok_cli._grok_home() / name).write_text(text, encoding="utf-8")
    connect_health.probe_engines()
    assert ((light() or {}).get("ok") is False) is red, light()


def test_not_installed_is_said_as_that(monkeypatch):
    signed_in(True)
    monkeypatch.setattr(grok_cli, "find_grok_cli", lambda: None)
    connect_health.probe_engines()
    assert light()["ok"] is False and ("Chưa cài" in light()["message"] or "not installed" in light()["message"])


CONNECTOR = "WARN mcp server crm: 401 Unauthorized"


def test_a_connector_that_was_refused_is_not_grok(monkeypatch):
    said = turn(monkeypatch, {"_exit": 1, "_err": CONNECTOR + "\nError: rate limited, try again later"})[-1]["content"]
    assert "rate limited" in said and not main._signin_lost_text(GROK, said), said
    both = turn(monkeypatch, {"_exit": 1, "_err": CONNECTOR + "\nError: not authenticated"})[-1]["content"]
    assert main._signin_lost_text(GROK, both), both


@pytest.mark.parametrize("language", ["vi", "en"])
def test_a_refused_run_is_recognised_in_both_languages(monkeypatch, language):
    monkeypatch.setattr(grok_cli.localefmt, "chu", lambda vi, en: vi if language == "vi" else en)
    said = [e for e in turn(monkeypatch, {"_exit": 1, "_err": "Error: not authenticated"}) if e["type"] == "error"]
    assert said and signin_loss.is_signin_error(said[0]["content"]), said


def test_a_refused_run_lights_it_and_a_good_run_puts_it_out(monkeypatch):
    signed_in(True)
    main._note_signin_lost(GROK, text="Grok CLI is not signed in.")
    assert light()["ok"] is False
    connect_health.probe_engines()          # the file is still there: what the run said weighs more
    assert light()["ok"] is False
    assert turn(monkeypatch, {"_raw": "hello"})[-1] == {"type": "final", "content": "hello"}
    assert light()["ok"] is True


def test_a_light_that_cannot_be_worked_out_never_fails_the_turn(monkeypatch):
    def broken(*_a, **_k):
        raise RuntimeError("account store")
    told = []
    monkeypatch.setattr(main.inbox, "add", lambda *_a, **_k: told.append(1))
    monkeypatch.setattr(plan_accounts, "is_owners", broken)
    main._note_signin_lost(GROK, text="Grok CLI is not signed in.")
    assert main._SIGNED_OUT.get(GROK) and told == [1]      # the card rests and the owner is told all the same
    assert turn(monkeypatch, {"_raw": "hello"})[-1] == {"type": "final", "content": "hello"}


def test_a_failed_run_does_not_put_it_out(monkeypatch):
    signed_in(True)
    main._note_signin_lost(GROK, text="Grok CLI is not signed in.")
    turn(monkeypatch, {"_exit": 1, "_err": "rate limited"})
    turn(monkeypatch, {"_raw": "Not authenticated. Run grok login."})
    assert light()["ok"] is False


def test_a_good_run_outweighs_a_missing_file(monkeypatch):
    connect_health.probe_engines()
    turn(monkeypatch, {"_raw": "hello"})
    connect_health.probe_engines()
    assert light()["ok"] is True
    connect_health.engine_reconnected(GROK)     # a sign-out on the card asks the file again
    assert light()["ok"] is False


def test_another_account_of_the_card_takes_over_without_a_light(grok_is_main):
    signed_in(True)
    extra(grok_is_main)
    main._note_signin_lost(GROK, account="main", text="Grok CLI is not signed in.")
    assert light() is None


def test_signing_in_and_out_on_the_card_moves_it_at_once(monkeypatch):
    signed_in(True)
    monkeypatch.setattr(main, "_GROK_MAIN_LOGIN_PENDING", True)
    monkeypatch.setattr(main, "_plan_main_signed_in", lambda _p: None)
    monkeypatch.setattr(grok_cli, "login_owner", lambda: "")
    monkeypatch.setattr(grok_cli, "login_trang_thai", lambda *_a: {"connected": True})
    main._note_signin_lost(GROK, text="Grok CLI is not signed in.")
    main.grok_login_poll()
    assert light()["ok"] is True
    monkeypatch.setattr(grok_cli, "logout", lambda: {"ok": True})
    monkeypatch.setattr(main.ai_accounts, "forget_main", lambda _p: None)
    signed_in(False)
    asyncio.run(main.grok_logout())
    assert light()["ok"] is False


@pytest.mark.parametrize("answer, ok", [({"ok": True, "reply": "ok"}, True),
                                        ({"ok": False, "error": "x", "refused": "signin"}, False),
                                        ({"ok": False, "error": "x", "refused": "plan"}, False),
                                        ({"ok": False, "error": "timeout"}, None)])
def test_the_check_button_is_a_real_run(monkeypatch, tmp_path, answer, ok):
    signed_in(True)
    monkeypatch.setattr(main, "_brain_root", lambda _b: str(tmp_path))
    monkeypatch.setattr(main, "_apply_grok_hub", lambda *_a, **_k: None)
    monkeypatch.setattr(grok_cli, "kiem_tra_nhanh", lambda: dict(answer))
    if ok:
        main._note_signin_lost(GROK, text="Grok CLI is not signed in.")
    asyncio.run(main.grok_check())
    assert (light() or {}).get("ok") is ok


@pytest.mark.parametrize("said, refused", [("Error: not authenticated", "signin"), ("XAI_API_KEY is missing", "signin"),
                                           ("This account has no subscription", "plan"), ("network is down", ""),
                                           (CONNECTOR, ""), ("mcp crm: 403 Forbidden\nError: network is down", "")])
def test_what_the_check_says_was_refused(monkeypatch, said, refused):
    monkeypatch.setattr(grok_cli, "find_grok_cli", lambda: "grok")
    monkeypatch.setattr(grok_cli, "co_co", lambda *_a: False)
    monkeypatch.setattr(grok_cli.subprocess, "run",
                        lambda *_a, **_k: type("R", (), {"returncode": 1, "stderr": said, "stdout": ""})())
    assert grok_cli.kiem_tra_nhanh().get("refused", "") == refused


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
