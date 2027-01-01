"""No start leaves a machine without a server because Rust was asked for (docs/dev/rust/dot-6-dac-ta.md, section 2)."""
import os
import re
import signal
import subprocess
import sys
import time

import pytest

from _fake_rust import program, put
from _paths import ROOT
from test_launch import CLEAN, WINDOWS, install, python_command, start, with_rust  # noqa: F401 - install is a fixture

import launch
import rust_binary


def test_python_runs_after_rust_ended_by_itself_twice(install):
    with_rust(install, code=1)
    done = start(install, THINKOS_SERVER="rust")
    seen = install.started()
    assert (seen["kind"], seen["argv"], done.returncode) == ("python", python_command(install), 0), done.stderr
    assert install.rust_starts() == 2
    assert "ended by itself twice" in done.stderr and "tự dừng hai lần" in seen["env"]["THINKOS_RUST_OFF"]


def test_a_rust_server_that_ran_for_a_while_is_not_followed_by_another(install, monkeypatch):
    path = with_rust(install, code=3)
    monkeypatch.setattr(launch, "EARLY_S", 0)
    monkeypatch.setattr(launch, "SERVER", install.root / "server")
    handlers = {name: signal.getsignal(getattr(signal, name)) for name in ("SIGINT", "SIGBREAK", "SIGTERM", "SIGHUP")
                if hasattr(signal, name)}
    try:
        assert launch._run_rust([str(path)], dict(os.environ)) == (3, "")
    finally:
        for name, handler in handlers.items():
            signal.signal(getattr(signal, name), handler)
    assert install.rust_starts() == 1


@pytest.mark.parametrize("chosen, used", [
    ("api,mpc", "api"), (" API , new , mcp", "api,mcp"), ("apo", "0"), ("api,jobs", "api,jobs"), ("off", "off"), ("1,api", "api")])
def test_rust_starts_whatever_the_list_of_its_parts_says(install, chosen, used):
    """It refuses a name it does not know, and then nothing at all would listen."""
    with_rust(install)
    for file, env in ((f"THINKOS_RUST_ENGINE={chosen}\n", {}), ("", {"THINKOS_RUST_ENGINE": chosen})):
        done = start(install, env_file=file, THINKOS_SERVER="rust", **env)
        assert install.started()["env"]["THINKOS_RUST_ENGINE"] == used
        assert ("THINKOS_RUST_ENGINE" in done.stderr) == (chosen != used), done.stderr


def test_the_launcher_knows_the_parts_that_rust_knows():
    source = (ROOT / "rust/crates/thinkos-config/src/rust_engine.rs").read_text("utf-8")
    parse = source[source.index("fn parse"):source.index("impl Default")]
    named = re.findall(r'"(\w*)"', parse)
    assert sorted(named) == sorted({*launch.ENGINE_PARTS, *launch.ENGINE_WORDS})


def test_a_start_takes_the_word_of_the_stop_script_back_in_both_folders(install, tmp_path):
    """stop-javis.ps1 leaves it in the folder that .env names. The watchdog would never help a server that fails."""
    marks = [folder / "stopped-on-purpose" for folder in (install.root / "server", tmp_path / "data")]
    for data_here_too in (False, True):
        for mark in marks:
            put(mark, b"")
        if data_here_too:
            (install.root / "server" / "settings.json").write_text("{}", "utf-8")
        start(install, env_file=f"JAVIS_STATE_DIR={tmp_path / 'data'}\n")
        assert not [mark for mark in marks if mark.exists()]


@pytest.mark.skipif(WINDOWS, reason="Windows has no such signals")
@pytest.mark.parametrize("number", ["SIGTERM", "SIGINT"])
def test_the_rust_server_is_told_to_stop_through_the_launcher(install, number):
    note = install.root / "told"
    script = program(install.seen, rust_binary.build_id(install.root)).decode().replace("sys.exit(code)", f"""
import signal
def stop(*_):
    open({str(note)!r}, "w").close()
    sys.exit(0)
signal.signal(signal.SIGTERM, stop)
open({str(install.root / 'up')!r}, "w").close()
time.sleep(60)""")
    put(install.binary(rust_binary.build_id(install.root)), script.encode())
    launcher = subprocess.Popen([sys.executable, str(install.root / "server" / "launch.py")], cwd=install.root,
                                env={**CLEAN, "THINKOS_SERVER": "rust"})
    try:
        end = time.monotonic() + 20
        while not (install.root / "up").exists() and time.monotonic() < end:
            time.sleep(0.05)
        launcher.send_signal(getattr(signal, number))
        assert launcher.wait(10) == 0
        assert note.exists() and install.rust_starts() == 1
    finally:
        launcher.kill()
        launcher.wait()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
