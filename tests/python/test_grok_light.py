"""The light "AI not connected" knows a Grok Build that lost its sign-in, as it knows Claude Code and ChatGPT.

    python tests/run.py grok_light     (no network, no real CLI)

What it may use: the sign-in file `grok` keeps (read, never by starting the CLI) and what a real run already said.
"""
from _paths import ROOT, SERVER  # noqa: F401
import asyncio
import os
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-grok-light-"))

import pytest  # noqa: E402

import config  # noqa: E402
import connect_health  # noqa: E402
import grok_cli  # noqa: E402
import main  # noqa: E402
import plan_accounts  # noqa: E402
import signin_loss  # noqa: E402

GROK = "grok-cli"


@pytest.fixture(autouse=True)
def grok_is_main(monkeypatch):
    def started(*_a, **_k):
        raise AssertionError("the light must never start grok")
    connect_health._engines.clear()
    monkeypatch.setattr(connect_health, "on_engine_down", None)
    monkeypatch.setattr(connect_health, "on_probe", None)
    monkeypatch.setattr(connect_health, "chat_route", None)
    monkeypatch.setattr(config, "read_settings", lambda: {"model": {"main": {"provider": GROK, "model": ""}}})
    monkeypatch.setattr(plan_accounts, "usable", lambda *_a, **_k: [])
    monkeypatch.setattr(plan_accounts, "has_extra", lambda *_a, **_k: False)
    monkeypatch.setattr(grok_cli.subprocess, "run", started)
    monkeypatch.setattr(main.inbox, "add", lambda *_a, **_k: None)
    main._SIGNED_OUT.clear()
    main._SIGNED_OUT_TOLD.clear()
    yield
    connect_health._engines.clear()
    main._SIGNED_OUT.clear()
    main._SIGNED_OUT_TOLD.clear()


def signed_in(monkeypatch, yes):
    monkeypatch.setattr(grok_cli, "auth_status", lambda home=None: {"connected": yes, "error": ""})


def light():
    return connect_health.engines_snapshot().get(GROK)


def turn(monkeypatch, *events):
    """One real `GrokCLI.query` whose process says `events`."""
    async def lines(self, args, pieces, chan, xoa_tep=None):
        for ev in events:
            for out in self._doi_su_kien(ev, pieces, chan):
                yield out

    async def run():
        g = grok_cli.GrokCLI()
        g.cli_path = "grok"
        return [ev async for ev in g.query("hi")]
    monkeypatch.setattr(grok_cli.GrokCLI, "_mot_lan", lines)
    monkeypatch.setattr(grok_cli, "_help_text", lambda: "")
    return asyncio.run(run())


def test_the_probe_reads_the_sign_in_file(monkeypatch):
    signed_in(monkeypatch, False)
    connect_health.probe_engines()
    assert light()["ok"] is False and "Grok" in light()["message"]
    signed_in(monkeypatch, True)
    connect_health.probe_engines()
    assert light()["ok"] is True


def test_an_extra_account_that_can_run_keeps_it_green(monkeypatch):
    signed_in(monkeypatch, False)
    monkeypatch.setattr(plan_accounts, "usable", lambda *_a, **_k: [{"id": "b"}])
    connect_health.probe_engines()
    assert light()["ok"] is True


@pytest.mark.parametrize("language", ["vi", "en"])
def test_a_refused_run_is_recognised_in_both_languages(monkeypatch, language):
    monkeypatch.setattr(grok_cli.localefmt, "chu", lambda vi, en: vi if language == "vi" else en)
    said = [e for e in turn(monkeypatch, {"_exit": 1, "_err": "Error: not authenticated"}) if e["type"] == "error"]
    assert said and signin_loss.is_signin_error(said[0]["content"]), said


def test_a_refused_run_lights_it_and_a_good_run_puts_it_out(monkeypatch):
    signed_in(monkeypatch, True)
    main._note_signin_lost(GROK, text="Grok CLI is not signed in.")
    assert light()["ok"] is False
    connect_health.probe_engines()          # the file is still there: what the run said weighs more
    assert light()["ok"] is False
    assert turn(monkeypatch, {"_raw": "hello"})[-1] == {"type": "final", "content": "hello"}
    assert light()["ok"] is True


def test_a_failed_run_does_not_put_it_out(monkeypatch):
    signed_in(monkeypatch, True)
    main._note_signin_lost(GROK, text="Grok CLI is not signed in.")
    turn(monkeypatch, {"_exit": 1, "_err": "rate limited"})
    turn(monkeypatch, {"_raw": "Not authenticated. Run grok login."})
    assert light()["ok"] is False


def test_a_good_run_outweighs_a_file_it_cannot_read(monkeypatch):
    signed_in(monkeypatch, False)
    connect_health.probe_engines()
    turn(monkeypatch, {"_raw": "hello"})
    connect_health.probe_engines()
    assert light()["ok"] is True
    connect_health.engine_reconnected(GROK)     # a sign-out on the card asks the file again
    assert light()["ok"] is False


def test_another_account_of_the_card_takes_over_without_a_light(monkeypatch):
    signed_in(monkeypatch, True)
    monkeypatch.setattr(plan_accounts, "has_extra", lambda *_a, **_k: True)
    monkeypatch.setattr(plan_accounts, "usable", lambda *_a, **_k: [{"id": "b"}])
    main._note_signin_lost(GROK, account="main", text="Grok CLI is not signed in.")
    assert light() is None


def test_signing_in_and_out_on_the_card_moves_it_at_once(monkeypatch):
    signed_in(monkeypatch, True)
    monkeypatch.setattr(main, "_GROK_MAIN_LOGIN_PENDING", True)
    monkeypatch.setattr(main, "_plan_main_signed_in", lambda _p: None)
    monkeypatch.setattr(grok_cli, "login_owner", lambda: "")
    monkeypatch.setattr(grok_cli, "login_trang_thai", lambda *_a: {"connected": True})
    main._note_signin_lost(GROK, text="Grok CLI is not signed in.")
    main.grok_login_poll()
    assert light()["ok"] is True
    monkeypatch.setattr(grok_cli, "logout", lambda: {"ok": True})
    monkeypatch.setattr(main.ai_accounts, "forget_main", lambda _p: None)
    signed_in(monkeypatch, False)
    asyncio.run(main.grok_logout())
    assert light()["ok"] is False


@pytest.mark.parametrize("answer, ok", [({"ok": True, "reply": "ok"}, True),
                                        ({"ok": False, "error": "x", "refused": "signin"}, False),
                                        ({"ok": False, "error": "x", "refused": "plan"}, False),
                                        ({"ok": False, "error": "timeout"}, None)])
def test_the_check_button_is_a_real_run(monkeypatch, tmp_path, answer, ok):
    signed_in(monkeypatch, True)
    monkeypatch.setattr(main, "_brain_root", lambda _b: str(tmp_path))
    monkeypatch.setattr(main, "_apply_grok_hub", lambda *_a, **_k: None)
    monkeypatch.setattr(grok_cli, "kiem_tra_nhanh", lambda: dict(answer))
    if ok:
        main._note_signin_lost(GROK, text="Grok CLI is not signed in.")
    asyncio.run(main.grok_check())
    assert (light() or {}).get("ok") is ok


@pytest.mark.parametrize("said, refused", [("Error: not authenticated", "signin"), ("XAI_API_KEY is missing", "signin"),
                                           ("This account has no subscription", "plan"), ("network is down", "")])
def test_what_the_check_says_was_refused(monkeypatch, said, refused):
    monkeypatch.setattr(grok_cli, "find_grok_cli", lambda: "grok")
    monkeypatch.setattr(grok_cli, "co_co", lambda *_a: False)
    monkeypatch.setattr(grok_cli.subprocess, "run",
                        lambda *_a, **_k: type("R", (), {"returncode": 1, "stderr": said, "stdout": ""})())
    assert grok_cli.kiem_tra_nhanh().get("refused", "") == refused


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
