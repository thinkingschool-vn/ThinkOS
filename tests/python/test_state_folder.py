"""JAVIS_STATE_DIR that is only in .env (state_folder.py; docs/dev/rust/dot-6-dac-ta.md, section 6)."""
import datetime
import json
import os
import shutil
import subprocess
import sys

import pytest

from _paths import SERVER

NEEDED = ("state_folder.py", "env_file.py", "server_lock.py", "port_guard.py", "winproc.py", "file_lock.py")


@pytest.fixture
def server(tmp_path):
    folder = tmp_path / "app" / "server"
    folder.mkdir(parents=True)
    for name in NEEDED:
        shutil.copy(SERVER / name, folder / name)
    return folder


def run(server, code, env_file, **env):
    (server.parent / ".env").write_text(env_file, "utf-8")
    clean = {name: value for name, value in os.environ.items() if name != "JAVIS_STATE_DIR"}
    return subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1])\n" + code, str(server)],
                          env={**clean, "PYTHONUTF8": "1", **env}, capture_output=True, text=True, encoding="utf-8",
                          timeout=60)


SETTLE = "import os, state_folder; state_folder.settle(); state_folder.settle(); print(os.environ.get('JAVIS_STATE_DIR'))"


def test_a_new_install_uses_the_folder_in_the_env_file_for_everything(server, tmp_path):
    data = tmp_path / "my data"
    done = run(server, SETTLE, f"JAVIS_STATE_DIR='{data}'   # the data\n")
    assert (done.stdout.strip(), done.stderr) == (str(data), "")


@pytest.mark.parametrize("name", ["settings.json", ".secret_key", "conversations.db", "kanban.sqlite3"])
def test_an_install_with_data_in_the_default_folder_stays_as_it_is_and_says_so(server, tmp_path, name):
    (server / name).write_text("{}", "utf-8")
    data = tmp_path / "data"
    done = run(server, SETTLE, f"JAVIS_STATE_DIR={data}\n")
    assert done.stdout.strip() == "None"
    assert done.stderr.count("\n") == 1, done.stderr
    assert str(data) in done.stderr and str(server) in done.stderr
    assert "đã có dữ liệu" in done.stderr and "already holds data" in done.stderr
    assert not data.exists() and (server / name).read_text("utf-8") == "{}"


def update_record(**more):
    return json.dumps({"phase": "preparing", "result": None, "old_version": "1.0.0", "old_sha": "a",
                       "started_at": datetime.datetime.now().isoformat(timespec="seconds"), **more})


@pytest.mark.parametrize("record, kept", [
    (update_record(), True), (update_record(result="success"), False), (update_record(locked=False), False),
    (update_record(started_at="2026-01-01T00:00:00"), False), ("", False)])
def test_what_the_updater_of_an_older_release_hands_on_changes_no_folder(server, tmp_path, record, kept):
    """Its server had loaded .env by then, so the variable is set. The record it began in server/ tells which folder it used."""
    (server / "settings.json").write_text("{}", "utf-8")
    (server / "update_state.json").write_text(record, "utf-8")
    data = tmp_path / "data"
    done = run(server, SETTLE, f"JAVIS_STATE_DIR='{data}'\n", JAVIS_STATE_DIR=str(data))
    assert done.stdout.strip() == ("None" if kept else str(data))
    assert ("already holds data" in done.stderr) == kept
    other = run(server, SETTLE, f"JAVIS_STATE_DIR='{data}'\n", JAVIS_STATE_DIR=str(tmp_path / "chosen"))
    assert other.stdout.strip() == str(tmp_path / "chosen")     # not from .env: somebody chose it


def test_the_environment_wins_and_says_nothing(server, tmp_path):
    (server / "settings.json").write_text("{}", "utf-8")
    done = run(server, SETTLE, f"JAVIS_STATE_DIR={tmp_path / 'file'}\n", JAVIS_STATE_DIR=str(tmp_path / "env"))
    assert (done.stdout.strip(), done.stderr) == (str(tmp_path / "env"), "")


def test_the_default_folder_written_out_in_the_env_file_is_no_second_folder(server):
    (server / "settings.json").write_text("{}", "utf-8")
    done = run(server, SETTLE, f"JAVIS_STATE_DIR={server}\n")
    assert (done.stdout.strip(), done.stderr) == (str(server), "")


@pytest.mark.parametrize("env_file", ["", "JAVIS_STATE_DIR=\n", "JAVIS_STATE_DIR\n"])
def test_without_a_folder_in_the_env_file_nothing_changes(server, env_file):
    done = run(server, SETTLE, env_file)
    assert (done.stdout.strip(), done.stderr) == ("None", "")


def test_the_lock_is_taken_in_the_folder_that_is_used(server, tmp_path):
    hold = "import server_lock; server_lock.hold(); print(server_lock.state_dir())"
    done = run(server, hold, f"JAVIS_STATE_DIR={tmp_path / 'data'}\n")
    assert done.stdout.strip() == str(tmp_path / "data"), done.stderr
    assert (tmp_path / "data" / "server.lock").exists() and not (server / "server.lock").exists()


def test_the_first_lines_of_main_settle_it_for_a_tool_too(server, tmp_path):
    """test_server_lock.py checks that main.py calls `claim` before its other imports."""
    done = run(server, "import os, server_lock; server_lock.claim(['tool.py']); print(os.environ['JAVIS_STATE_DIR'])",
               f"JAVIS_STATE_DIR={tmp_path / 'data'}\n")
    assert done.stdout.strip() == str(tmp_path / "data"), done.stderr
    assert not (tmp_path / "data").exists()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
