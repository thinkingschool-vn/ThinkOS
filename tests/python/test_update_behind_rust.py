"""Behind the Rust server the Update button hands the updater that server's process, not its own: stopped alone, this
one would be started again. Until wave 6 the button refused there.

    python tests/run.py update_behind_rust      (no network)
"""
from _paths import ROOT  # noqa: F401

import asyncio
import json
import os
import subprocess
import sys
import tempfile
from unittest.mock import AsyncMock

if "main" not in sys.modules:   # run as a script, pytest imports this file a second time
    os.environ["THINKOS_BEHIND_RUST"] = "1"   # as thinkos_bridge.py does before it loads the app
    os.environ["THINKOS_FRONT_PID"] = "4242"   # as the Rust server does
    os.environ["THINKOS_RUST_OFF"] = "no program / không có chương trình"   # as launch.py does
os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="thinkos-update-test-")

import pytest  # noqa: E402

import main  # noqa: E402


@pytest.fixture
def press(monkeypatch):
    """Press the button; returns (the answer, what was started, its environment)."""
    started = []
    monkeypatch.setattr(main.release_channel, "configured", lambda: True)
    monkeypatch.setattr(main, "_is_git_checkout", lambda root: True)
    monkeypatch.setattr(main, "_git_head", lambda root: "b" * 40)
    monkeypatch.setattr(subprocess, "Popen", lambda args, **how: started.append((args, {**how["env"], "started in": how["cwd"]})))

    async def latest(_current):
        return None, None
    monkeypatch.setattr(main, "_latest_remote_version", latest)

    def run(mode, behind, pid="4242", **chosen):
        main._write_update_state({"phase": "idle"})
        monkeypatch.setattr(main, "_deploy_mode", lambda: mode)
        monkeypatch.setattr(main, "_BEHIND_RUST", behind)
        monkeypatch.setattr(main, "_FRONT_PID", pid)
        return asyncio.run(main._update_core(**chosen)), *started.pop()
    return run


def test_what_the_bridge_said_is_heard_and_not_passed_on():
    assert main._BEHIND_RUST is True and "THINKOS_BEHIND_RUST" not in os.environ
    assert main._FRONT_PID == "4242" and "THINKOS_FRONT_PID" not in os.environ


@pytest.mark.parametrize("mode", ["windows", "native"])
def test_the_updater_is_told_to_stop_the_rust_server(press, mode):
    answer, command, environment = press(mode, True)
    assert answer["ok"] is True
    assert command[command.index("--server-pid") + 1] == "4242"
    assert environment["THINKOS_SERVER"] == "rust"      # and it is in front again afterwards


@pytest.mark.parametrize("behind, pid", [(False, ""), (False, "4242"), (True, ""), (True, "x")])
def test_otherwise_it_is_this_process(press, behind, pid):
    _, command, environment = press("native", behind, pid)
    assert command[command.index("--server-pid") + 1] == str(os.getpid())
    assert ("THINKOS_SERVER" in environment) == behind


def test_a_data_folder_read_too_late_from_the_env_file_is_not_passed_on(press, monkeypatch, tmp_path):
    """config.py had taken server/ by then. Passed on, the new server would take the other folder for its settings."""
    monkeypatch.setenv("JAVIS_STATE_DIR", str(main.cfgmod.STATE_DIR))
    assert press("native", False)[2]["JAVIS_STATE_DIR"] == str(main.cfgmod.STATE_DIR)
    monkeypatch.setenv("JAVIS_STATE_DIR", str(tmp_path))
    assert "JAVIS_STATE_DIR" not in press("native", False)[2]


def test_the_button_leaves_the_record_of_the_update_before_to_the_updater(press):
    """Where the last good update started from is what `updater.py --rollback` needs, also when this one fails. The
    updater puts it aside as kept_sha, for the button and for a terminal alike."""
    main._write_update_state({"old_sha": "a" * 40, "old_version": "0.1.0", "result": "success"})
    press("native", False)
    state = main._read_update_state()
    assert (state["phase"], state["old_sha"], state["old_version"]) == ("preparing", "a" * 40, "0.1.0")
    assert main.update_state.version_before(state, "b" * 40) == ("a" * 40, "0.1.0")


def test_the_page_says_what_the_owner_should_know():
    """`python main.py` loads the file twice, so the reason must still be there the second time."""
    main._write_update_state({"notes": {"backup": "left out: x.json", "rust": "said by the launcher already"}})
    assert main.update_status()["notes"] == ["no program / không có chương trình", "left out: x.json"]
    assert os.environ["THINKOS_RUST_OFF"]


@pytest.mark.parametrize("sent, passed_on", [({}, False), ({"no_backup": True}, True), ({"no_backup": "yes"}, False)])
def test_an_update_without_a_backup_only_when_the_owner_says_so(press, monkeypatch, sent, passed_on):
    async def body(_request, _limit):
        return json.dumps(sent).encode()
    monkeypatch.setattr(main, "_read_capped_body", body)
    monkeypatch.setattr(main, "_update_core", core := AsyncMock(return_value={}))
    asyncio.run(main.do_update(None))
    monkeypatch.undo()
    assert core.await_args.kwargs["no_backup"] is passed_on


def test_the_updater_gets_the_choice_and_the_folder_of_the_server(press, monkeypatch, tmp_path):
    """A relative BRAINS_DIR or JAVIS_STATE_DIR counts from the folder this server runs in."""
    monkeypatch.chdir(tmp_path)
    assert "--no-backup" not in press("native", False)[1]
    _, command, environment = press("native", False, no_backup=True)
    assert "--no-backup" in command and environment["started in"] == str(tmp_path)


def test_health_names_the_version_the_process_started_as(monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setattr(main, "_read_version", lambda: "9.9.9")       # the file, after a merge
    here = TestClient(main.app, base_url="http://127.0.0.1", client=("127.0.0.1", 1)).get("/health").json()
    assert here["version"] == main._BOOT_VERSION != "9.9.9" and here["front"] == "rust"
    away = TestClient(main.app, base_url="http://127.0.0.1", client=("203.0.113.9", 1)).get("/health").json()
    assert "version" not in away


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
