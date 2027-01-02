"""update.sh and bin/javis-stop.sh wait for the old server, end it hard when it does not stop, and find it by the number in
server.lock when its port is closed already (bin/stop-lib.sh).

The real scripts run in bash, in a folder of their own. The servers are shell loops; lsof, ps and git are small programs
that read a table. No number that is not in that table is ever sent a signal by these tests."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from _paths import ROOT

BASH = shutil.which("bash")
if os.name == "nt":         # the bash of Git: the one in System32 starts Linux
    BASH = next((str(path) for path in (Path(r"C:\Program Files\Git\bin\bash.exe"),) if path.exists()), None)
pytestmark = pytest.mark.skipif(not BASH, reason="needs bash")

# One line for each process: pid|cwd|command|port it listens on.
LSOF = r'''#!/bin/bash
pid=""; port=""
while [ $# -gt 0 ]; do
  case "$1" in -p) pid="$2"; shift;; -iTCP:*) port="${1#-iTCP:}";; esac
  shift
done
while IFS='|' read -r p cwd command listens; do
  if [ -n "$pid" ] && [ "$p" = "$pid" ]; then printf 'p%s\nn%s\n' "$p" "$cwd"; fi
  if [ -n "$port" ] && [ "$listens" = "$port" ]; then echo "$p"; fi
done < "$T/table"
'''
# Cuts the command to the width of a window, as the one of macOS does, unless it is asked twice not to.
PS = r'''#!/bin/bash
width=79; for given in "$@"; do case "$given" in -ww) width=100000;; esac; pid="$given"; done
while IFS='|' read -r p cwd command listens; do
  if [ "$p" = "$pid" ]; then echo "${command:0:$width}"; fi
done < "$T/table"
'''
# The python of the folder: notes which of the old processes were alive when the new server was started.
PYTHON = r'''#!/bin/bash
case "$*" in launch.py*) ;; *) exit 0;; esac
alive=""
while IFS='|' read -r p rest; do if kill -0 "$p" 2>/dev/null; then alive="$alive $p"; fi; done < "$T/table"
echo "started, alive:$alive" > "$T/started"
'''
PLAY = r'''
set -u
T="$(pwd -P)"; export T PATH="$T/fake:/usr/bin:/bin" JAVIS_PORT=7999 THINKOS_STOP_WAIT_S=2 THINKOS_UPDATE_REPO=some/where
HERE="$T/app"
server() {      # NAME CWD COMMAND PORT stubborn|gentle
  if [ "$5" = stubborn ]; then bash -c 'trap "" TERM; while :; do sleep 0.1; done' & else sleep 60 & fi
  echo "$!|$2|$3|$4" >> "$T/table"; eval "$1=$!"
}
alive() { if kill -0 "$1" 2>/dev/null; then echo "$2 alive"; else echo "$2 gone"; fi; }
: > "$T/table"
UVICORN="$HERE/.venv/bin/python -m uvicorn main:app"
__BODY__
echo "code $?"
'''
AFTER = r'''
for name in $NAMES; do alive "${!name}" "$name"; done
sleep 0.5; cat "$T/started" 2>/dev/null
for name in $NAMES; do kill -KILL "${!name}" 2>/dev/null; done
'''
STOP, UPDATE = 'bash "$HERE/bin/javis-stop.sh"', 'bash "$HERE/update.sh" native'


@pytest.fixture
def play(tmp_path):
    app, fake = tmp_path / "app", tmp_path / "fake"
    for folder in (app / "bin", app / "server", app / ".venv" / "bin", fake):
        folder.mkdir(parents=True)
    for name in ("update.sh", "bin/javis-stop.sh", "bin/stop-lib.sh", "bin/rust-lib.sh"):
        shutil.copy(ROOT / name, app / name)
    nothing = "#!/bin/bash\nexit 0\n"
    programs = {fake / "lsof": LSOF, fake / "ps": PS, fake / "git": nothing, fake / "npm": nothing,
                fake / "uname": "#!/bin/bash\necho Linux\n", app / ".venv" / "bin" / "python": PYTHON,
                fake / "systemctl": nothing}
    for path, text in programs.items():
        path.write_text(text, "utf-8", newline="\n")
        path.chmod(0o755)

    def run(body, script):
        (tmp_path / "play.sh").write_text(PLAY.replace("__BODY__", body + "\n" + script) + AFTER, "utf-8", newline="\n")
        with open(tmp_path / "out", "wb") as out:       # no pipe: the servers of the play would hold it open
            subprocess.run([BASH, "play.sh"], cwd=tmp_path, stdin=subprocess.DEVNULL, stdout=out, stderr=out, timeout=90)
        return (tmp_path / "out").read_text("utf-8")
    return run


@pytest.mark.parametrize("script", [STOP, UPDATE], ids=["stop", "update"])
@pytest.mark.parametrize("kind, hard", [("gentle", False), ("stubborn", True)])
def test_the_old_server_is_gone_before_a_new_one_starts(play, script, kind, hard):
    said = play(f'NAMES=OLD; server OLD "$HERE/server" "$UVICORN" 7999 {kind}', script)
    assert "OLD gone" in said and "code 0" in said, said
    assert ("Still there after" in said) == hard, said
    assert script == STOP or "started, alive:\n" in said, said


@pytest.mark.parametrize("script", [STOP, UPDATE], ids=["stop", "update"])
def test_a_server_whose_port_is_closed_is_found_by_its_lock(play, script):
    said = play('NAMES=OLD; server OLD "$HERE/server" "$UVICORN" - stubborn; echo "$OLD" > "$HERE/server/server.lock"', script)
    assert "OLD gone" in said and "code 0" in said, said
    assert script == STOP or "started, alive:\n" in said, said


@pytest.mark.parametrize("script", [STOP, UPDATE], ids=["stop", "update"])
def test_a_server_with_a_long_command_is_found(play, script):
    """The path of a Python from Homebrew alone is longer than a window is wide."""
    python = "/opt/homebrew/Cellar/python@3.12/3.12.7/Frameworks/Python.framework/Versions/3.12/Resources/Python.app/Contents/MacOS/Python"
    said = play(f'NAMES=OLD; server OLD "$HERE/server" "{python} -m uvicorn main:app --host 127.0.0.1 --port 7999" - gentle\n'
                'echo "$OLD" > "$HERE/server/server.lock"', script)
    assert "OLD gone" in said and "code 0" in said, said


def test_a_start_by_the_launcher_is_found_by_its_pid_file(play):
    said = play('NAMES=OLD; server OLD "$HERE/server" "$UVICORN" - gentle; echo "$OLD" > "$HERE/server/javis.pid"', STOP)
    assert "OLD gone" in said and "ThinkOS stopped." in said, said


@pytest.mark.parametrize("script", [STOP, UPDATE], ids=["stop", "update"])
def test_other_programs_get_no_signal(play, script):
    """The number in the lock belongs to an editor by now, another ThinkOS listens on the port, a third is named in the
    pid file, and the Python of a Rust server is left to that server."""
    said = play('NAMES="EDITOR OTHER THIRD"\n'
                'server EDITOR "$HERE/server" "vim notes" - gentle; echo "$EDITOR" > "$HERE/server/server.lock"\n'
                'server OTHER /else/server "/else/.venv/bin/python -m uvicorn main:app" 7999 gentle\n'
                'server THIRD /third/server "python -m uvicorn main:app" - gentle; echo "$THIRD" > "$HERE/server/javis.pid"',
                script)
    assert "EDITOR alive" in said and "OTHER alive" in said and "THIRD alive" in said, said
    assert "belongs to another program" in said and "Stopping ThinkOS" not in said, said


@pytest.mark.parametrize("text", ["", "not a number", "0", "1", "-1", "12 34; rm"])
def test_a_lock_file_without_a_number_stops_nothing(play, text):
    said = play(f"NAMES=; printf '%s' '{text}' > \"$HERE/server/server.lock\"", STOP)
    assert "code 0" in said and "Stopping ThinkOS" not in said, said


def test_a_server_that_cannot_be_ended_stops_the_update(play):
    """Of another account, for one: no signal reaches it, and a new server would only give up after a minute."""
    said = play('NAMES=OLD; server OLD "$HERE/server" "$UVICORN" 7999 gentle\n'
                'echo \'thinkos_signal() { [ "$1" = 0 ] && kill -0 "$2" 2>/dev/null; }\' >> "$HERE/bin/stop-lib.sh"', UPDATE)
    assert "OLD alive" in said and "code 1" in said and "Could not end PID" in said and "started, alive" not in said, said


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such processes")
def test_a_server_that_ended_and_was_not_collected_is_gone(tmp_path):
    """It stays on the process list until the program that started it asks. The updater starts a new version and, when
    that is not healthy, stops it again; it then waited a quarter of a minute and said that it could not."""
    server = tmp_path / "server"
    server.mkdir()
    (server / "launch.py").write_text("import time; time.sleep(60)", "utf-8")
    (server / "lsof").write_text("#!/bin/sh\n[ \"$2\" = -p ] && echo \"n$FOLDER\"\n", "utf-8")
    (server / "lsof").chmod(0o755)
    child = subprocess.Popen([sys.executable, "launch.py"], cwd=server)
    (server / "server.lock").write_text(str(child.pid), "utf-8")
    env = {**os.environ, "PATH": f"{server}:{os.environ['PATH']}", "FOLDER": str(server), "THINKOS_STOP_WAIT_S": "3"}
    try:
        done = subprocess.run([BASH, "-c", '. "$1"; thinkos_stop "$2" 1', "x", str(ROOT / "bin/stop-lib.sh"), str(tmp_path)],
                              env=env, capture_output=True, text=True, timeout=60)
    finally:
        child.kill()
        child.wait()
    assert done.returncode == 0 and "Stopping ThinkOS" in done.stdout and "Still there" not in done.stdout, done.stdout


@pytest.mark.parametrize("name", ["install.sh", "javis.service"])
def test_systemd_tells_only_the_server_to_stop(name):
    """By default it signals the AI engines too, and their work is then cut for nothing."""
    assert "\nKillMode=mixed\n" in (ROOT / name).read_text("utf-8")


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
