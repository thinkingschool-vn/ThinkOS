"""The stop scripts end the Rust server before its Python: the other way round it would start the Python again.

On macOS and Linux bin/stop-lib.sh, in the play of test_stop_scripts.py. On Windows the real stop-javis.ps1 against small
servers in a folder of their own: thinkos-server.exe there is the starter of a venv under another name. Every port is a
free one, and only processes of that folder are ever stopped."""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from _paths import ROOT
from test_stop_scripts import STOP, UPDATE, play, pytestmark as needs_bash  # noqa: F401 - play is a fixture

# The table of the play has no parents: this ps also answers `-o ppid=` from a second table.
PLAY_RUST = r'''
cat > "$T/fake/ps" <<'PS'
#!/bin/bash
ask=command; for given in "$@"; do case "$given" in ppid=) ask=parent;; esac; pid="$given"; done
if [ "$ask" = parent ]; then sed -n "s/^$pid //p" "$T/parents" 2>/dev/null; exit 0; fi
while IFS='|' read -r p cwd command listens; do if [ "$p" = "$pid" ]; then echo "$command"; fi; done < "$T/table"
PS
noted() {     # NAME CWD COMMAND PORT: writes its name down when it is told to stop
  N="$1" bash -c 'trap "echo told $N >> \"$T/order\"; exit 0" TERM; while :; do sleep 0.1; done' &
  echo "$!|$2|$3|$4" >> "$T/table"; eval "$1=$!"
}
NAMES="RUST PYTHON"
RUST_COMMAND="$HERE/rust-bin/0123456789ab/thinkos-server --host 127.0.0.1 --port 7999"
BRIDGE="$HERE/.venv/bin/python $HERE/server/thinkos_bridge.py"
'''
ORDER = '; code=$?; cat "$T/order"; (exit $code)'


@needs_bash
@pytest.mark.parametrize("script", [STOP, UPDATE], ids=["stop", "update"])
def test_rust_is_told_first(play, script):  # noqa: F811
    said = play(PLAY_RUST + 'noted RUST "$HERE/server" "$RUST_COMMAND" 7999; noted PYTHON "$HERE/server" "$BRIDGE" -\n'
                'echo "$PYTHON" > "$HERE/server/server.lock"; sleep 1', script + ORDER)
    assert "RUST gone" in said and "PYTHON gone" in said and "code 0" in said, said
    assert said.index("told RUST") < said.index("told PYTHON"), said


@needs_bash
def test_a_rust_server_on_another_port_is_found_through_its_python(play):  # noqa: F811
    said = play(PLAY_RUST + 'noted RUST "$HERE/server" "$RUST_COMMAND" -; noted PYTHON "$HERE/server" "$BRIDGE" -\n'
                'echo "$PYTHON" > "$HERE/server/server.lock"; echo "$PYTHON $RUST" > "$T/parents"; sleep 1', STOP + ORDER)
    assert "RUST gone" in said and said.index("told RUST") < said.index("told PYTHON"), said


@needs_bash
def test_the_rust_server_of_another_folder_is_left_alone(play):  # noqa: F811
    said = play(PLAY_RUST + 'noted RUST /else/server "/else/rust-bin/a/thinkos-server --port 7999" 7999\n'
                'noted PYTHON "$HERE/server" "vim thinkos-server notes" -\n'
                'echo "$PYTHON" > "$HERE/server/server.lock"', STOP)
    assert "RUST alive" in said and "PYTHON alive" in said and "belongs to another program" in said, said


# ---- Windows ----

# Starts its Python and starts it again when it ends, as the real one does.
RUST = r'''
import os, subprocess, sys
root = sys.argv[1]
while True:
    with open(os.path.join(root, "starts"), "a") as note: note.write("x")
    subprocess.Popen([sys.executable, os.path.join(root, "server", "thinkos_bridge.py")], stdin=subprocess.PIPE).wait()
'''
# Ends when its stdin does, unless the folder has a file "stubborn".
BRIDGE = r'''
import os, sys, time
here = os.path.dirname(os.path.abspath(__file__))
open(os.path.join(here, "up"), "w").close()
sys.stdin.read()
if os.path.exists(os.path.join(here, "stubborn")): time.sleep(120)
open(os.path.join(here, "ended-by-itself"), "w").close()
'''
LAUNCH = "import subprocess, sys; sys.exit(subprocess.call(sys.argv[1:]))"
POWERSHELL = os.path.join(os.environ.get("SystemRoot", ""), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
windows_only = pytest.mark.skipif(os.name != "nt", reason="Windows only")


def wait(condition, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.1)
    return False


@pytest.fixture
def install(tmp_path):
    started = []

    def build(name, where="rust-bin/0123456789ab"):
        root = tmp_path / name
        (root / "server").mkdir(parents=True)
        shutil.copy(ROOT / "stop-javis.ps1", root)
        (root / "server" / "thinkos_bridge.py").write_text(BRIDGE, "ascii")
        (root / "server" / "launch.py").write_text(LAUNCH, "ascii")
        (root / "rust.py").write_text(RUST, "ascii")
        folder = root / where
        folder.mkdir(parents=True)
        # The starter of a venv runs the Python that pyvenv.cfg beside it names, and takes it down when it ends.
        shutil.copy(Path(sys.base_prefix, "Lib", "venv", "scripts", "nt", "python.exe"), folder / "thinkos-server.exe")
        (folder / "pyvenv.cfg").write_text(f"home = {sys.base_prefix}\n", "utf-8")
        return root, folder / "thinkos-server.exe"

    def start(root, program, launched=False):
        command = [str(program), str(root / "rust.py"), str(root)]
        if launched:
            command = [sys.base_prefix + r"\python.exe", f"{root}\\server/launch.py", *command]
        started.append(subprocess.Popen(command, stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW))
        assert wait((root / "server" / "up").exists)
        return started[-1]

    build.start = start
    yield build
    for process in started:      # with what they started, when the script under test did not
        subprocess.run([os.path.join(os.environ["SystemRoot"], "System32", "taskkill.exe"), "/F", "/T", "/PID", str(process.pid)],
                       capture_output=True)
        process.wait(10)


def stop(root):
    env = {**os.environ, "JAVIS_PORT": "1", "JAVIS_STATE_DIR": str(root / "server")}
    done = subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(root / "stop-javis.ps1")],
                          env=env, capture_output=True, text=True, timeout=90)
    return done.stdout + done.stderr


@windows_only
@pytest.mark.parametrize("launched", [False, True], ids=["alone", "by the launcher"])
def test_windows_ends_rust_and_lets_its_python_finish(install, launched):
    root, program = install("ThinkOS here")
    process = install.start(root, program, launched)
    said = stop(root)
    assert wait(lambda: process.poll() is not None, 5), said
    assert (root / "server" / "ended-by-itself").exists(), said
    time.sleep(1)
    assert (root / "starts").read_text() == "x", "the Python was started again"
    assert "stopped-on-purpose" in os.listdir(root / "server")


@windows_only
def test_windows_ends_a_python_that_does_not_finish(install, monkeypatch):
    monkeypatch.setenv("THINKOS_STOP_WAIT_S", "2")
    root, program = install("ThinkOS")
    (root / "server" / "stubborn").touch()
    install.start(root, program)
    said = stop(root)
    gone = subprocess.run([POWERSHELL, "-NoProfile", "-Command",
                           f"(Get-CimInstance Win32_Process | ? {{ $_.Name -like 'python*' -and $_.CommandLine -like '*{root}\\*' }}) -eq $null"],
                          capture_output=True, text=True, timeout=60).stdout
    assert "True" in gone, said + gone


@windows_only
def test_windows_leaves_every_other_rust_server_running(install):
    """A folder with a similar name, and an install inside this folder."""
    root, _ = install("ThinkOS")
    others = [install("ThinkOS-2"), install("ThinkOS/inside/ThinkOS")]
    processes = [install.start(*other) for other in others]
    said = stop(root)
    time.sleep(1)
    assert [process.poll() for process in processes] == [None, None], said


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
