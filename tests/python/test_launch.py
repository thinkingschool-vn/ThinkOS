"""What server/launch.py runs (docs/dev/rust/dot-6-dac-ta.md, sections 2 and 7). Every server here is a stand-in."""
import hashlib
import http.server
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time

import pytest

from _fake_rust import Install, program, put
from _paths import ROOT

import launch
import rust_binary

WINDOWS = os.name == "nt"
SETTINGS = ("JAVIS_HOST", "JAVIS_PORT", "JAVIS_REQUIRE_LOGIN", "JAVIS_STATE_DIR", "FORWARDED_ALLOW_IPS", "RUST_LOG")
CLEAN = {name: value for name, value in os.environ.items() if name not in SETTINGS and not name.startswith("THINKOS_")}


@pytest.fixture
def install(tmp_path):
    return Install(tmp_path / "my app")


def start(install, *args, env_file="", **env):
    (install.root / ".env").write_text(env_file, "utf-8")
    return subprocess.run([sys.executable, f"{install.root}{os.sep}server/launch.py", *args], cwd=install.root,
                          env={**CLEAN, "PYTHONDONTWRITEBYTECODE": "1", **env}, capture_output=True, text=True,
                          encoding="utf-8", timeout=60)


def with_rust(install, **how):
    build = rust_binary.build_id(install.root)
    return put(install.binary(build), program(install.seen, build, **how))


def flags(argv):
    return dict(zip(argv[::2], argv[1::2], strict=True))


def python_command(install, host="127.0.0.1", port="7787"):
    """The command line of the releases before this one: older stop scripts look for it."""
    if WINDOWS:
        return [f"{install.root}\\server/main.py"]
    return ["-m", "uvicorn", "main:app", "--host", host, "--port", port]


# ---- Python ----

@pytest.mark.parametrize("env_file", ["", "THINKOS_SERVER=\n", "THINKOS_SERVER=python\n"])
def test_python_runs_as_before_and_nothing_is_said(install, env_file):
    with_rust(install)
    done = start(install, env_file=env_file)
    seen = install.started()
    assert (seen["kind"], seen["argv"]) == ("python", python_command(install))
    assert (done.returncode, done.stderr, done.stdout) == (0, "", "")
    assert os.path.samefile(seen["cwd"], install.root if WINDOWS else install.root / "server")


def test_a_start_in_python_hands_on_no_setting_of_the_env_file(install):
    """main.py reads .env itself, and an early JAVIS_HOST would look like a choice of the one who started it."""
    start(install, env_file="JAVIS_HOST=0.0.0.0\nJAVIS_PORT=8123\nTOKEN=secret\n", THINKOS_RUST_OFF="of another one")
    seen = install.started()
    assert not {"JAVIS_HOST", "JAVIS_PORT", "TOKEN", "THINKOS_RUST_OFF"} & set(seen["env"])
    assert seen["argv"] == python_command(install, "0.0.0.0", "8123")


def test_an_unknown_choice_runs_python_and_says_so(install):
    with_rust(install)
    done = start(install, THINKOS_SERVER="rsut")
    assert install.started()["kind"] == "python"
    assert done.stderr.count("\n") == 1 and "rsut" in done.stderr


def test_the_exit_code_of_the_server_is_the_exit_code(tmp_path):
    assert start(Install(tmp_path / "python", python_code=75)).returncode == 75
    install = Install(tmp_path / "rust")
    with_rust(install, code=75)
    done = start(install, THINKOS_SERVER="rust")
    assert (done.returncode, install.started()["kind"]) == (75, "rust")   # and no second server after it
    assert install.rust_starts() == 1


def test_an_env_file_that_cannot_be_read_does_not_stop_the_start(install):
    (install.root / ".env").mkdir()
    done = subprocess.run([sys.executable, str(install.root / "server" / "launch.py")], cwd=install.root, env=CLEAN,
                          capture_output=True, timeout=60)
    assert done.returncode == 0 and install.started()["kind"] == "python"


# ---- host and port ----

def test_given_values_win_over_the_environment_which_wins_over_the_env_file(install):
    with_rust(install)
    file = "THINKOS_SERVER=rust\nJAVIS_HOST=10.0.0.1\nJAVIS_PORT=8001\n"
    for args, env, expected in [((), {}, ("10.0.0.1", "8001")),
                                ((), {"JAVIS_PORT": "8002"}, ("10.0.0.1", "8002")),
                                ((), {"JAVIS_PORT": " ", "JAVIS_HOST": ""}, ("10.0.0.1", "8001")),
                                (("--host", "127.0.0.1", "--port=8003"), {"JAVIS_PORT": "8002"}, ("127.0.0.1", "8003"))]:
        start(install, *args, env_file=file, **env)
        seen = flags(install.started()["argv"])
        assert (seen["--host"], seen["--port"]) == expected


def test_given_values_reach_python(install):
    start(install, "--host", "127.0.0.2", "--port", "8004", env_file="JAVIS_PORT=8001\n")
    seen = install.started()
    assert seen["argv"] == python_command(install, "127.0.0.2", "8004")
    if WINDOWS:   # main.py takes them from the environment only
        assert (seen["env"]["JAVIS_HOST"], seen["env"]["JAVIS_PORT"]) == ("127.0.0.2", "8004")


@pytest.mark.parametrize("env_file, login", [
    ("JAVIS_HOST=0.0.0.0\n", "1"), ("JAVIS_HOST=0.0.0.0\nJAVIS_REQUIRE_LOGIN=0\n", None), ("JAVIS_HOST=localhost\n", None)])
def test_sign_in_stays_on_when_only_this_start_is_local(install, env_file, login):
    """A public JAVIS_HOST asks for sign-in (config.require_login), also when a proxy on this machine is in front."""
    with_rust(install)
    for choice in ("rust", "python"):
        start(install, "--host", "127.0.0.1", env_file=env_file, THINKOS_SERVER=choice)
        seen = install.started()
        assert (seen["kind"], seen["env"].get("JAVIS_REQUIRE_LOGIN")) == (choice, login)


# ---- Rust ----

def test_rust_gets_everything_it_needs(install):
    path = with_rust(install)
    done = start(install, env_file="""# settings
export THINKOS_SERVER="rust"   # try it
JAVIS_PORT='8123'  # a comment
THINKOS_RUST_ENGINE=api,mcp
THINKOS_RUST_READS="0"
FORWARDED_ALLOW_IPS=10.0.0.9
TOKEN=secret
""", THINKOS_RUST_READS="1")
    seen = install.started()
    assert seen["kind"] == "rust", done.stderr
    given = flags(seen["argv"])
    assert given == {"--host": "127.0.0.1", "--port": "8123", "--app-root": given["--app-root"], "--python": sys.executable}
    assert os.path.samefile(given["--app-root"], install.root)
    env = seen["env"]
    assert (env["THINKOS_RUST_ENGINE"], env["THINKOS_RUST_READS"], env["FORWARDED_ALLOW_IPS"]) == ("api,mcp", "1", "10.0.0.9")
    assert "TOKEN" not in env
    assert os.path.samefile(seen["cwd"], install.root if WINDOWS else install.root / "server")
    assert path.exists() and done.stderr.count("\n") == 1 and "thinkos-server" in done.stderr


def test_the_state_folder_of_the_env_file_is_handed_on(install, tmp_path):
    with_rust(install)
    start(install, env_file=f"THINKOS_SERVER=rust\nJAVIS_STATE_DIR={tmp_path / 'data'}\n")
    assert install.started()["env"]["JAVIS_STATE_DIR"] == str(tmp_path / "data")


@pytest.mark.parametrize("case, said", [("missing", "not here"), ("broken", "does not run"), ("other build", "another build")])
def test_python_runs_when_rust_cannot(install, case, said):
    build = rust_binary.build_id(install.root)
    if case != "missing":
        put(install.binary(build), b"broken" if case == "broken" else program(install.seen, "0" * 12))
    done = start(install, env_file="THINKOS_SERVER=rust\n")
    seen = install.started()
    assert (seen["kind"], seen["argv"], done.returncode) == ("python", python_command(install), 0)
    assert said in done.stderr, done.stderr
    assert said in seen["env"]["THINKOS_RUST_OFF"]
    assert WINDOWS or "update.sh" in seen["env"]["THINKOS_RUST_OFF"]


def test_a_start_keeps_the_program_before_this_one_and_clears_older_ones(install):
    with_rust(install)
    for build, age in (("a" * 12, 10), ("b" * 12, 1000)):
        folder = put(install.binary(build), b"x").parent
        os.utime(folder, (time.time() - age,) * 2)
    start(install, THINKOS_SERVER="rust")
    assert sorted(p.name for p in (install.root / "rust-bin").iterdir()) == sorted([rust_binary.build_id(install.root), "a" * 12])


# ---- the download ----

@pytest.fixture
def offered(install):
    """The program of `install` on a web server of this machine, listed in prebuilt.json."""
    build = rust_binary.build_id(install.root)
    content = program(install.seen, build)

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("content-length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def listed(sha256=hashlib.sha256(content).hexdigest()):
        install.prebuilt(build, {rust_binary.platform_key(): {
            "url": f"http://127.0.0.1:{server.server_address[1]}/x", "sha256": sha256}})
        return install.binary(build)

    yield listed
    server.shutdown()
    server.server_close()


def test_a_start_downloads_beside_python_and_the_next_one_uses_it(install, offered):
    path = offered()
    main = install.root / "server" / ("main.py" if WINDOWS else "uvicorn.py")
    main.write_text("import time\ntime.sleep(3)\n" + main.read_text("utf-8"), "utf-8")   # a server that stays up
    done = start(install, THINKOS_SERVER="rust")
    assert install.started()["kind"] == "python"
    end = time.monotonic() + 20
    while not path.exists() and time.monotonic() < end:
        time.sleep(0.1)
    assert path.exists(), done.stderr
    start(install, THINKOS_SERVER="rust")
    assert install.started()["kind"] == "rust"


def test_python_alone_downloads_nothing(install, offered):
    offered()
    start(install)
    assert start(install, "--fetch").returncode == 0
    assert not (install.root / "rust-bin").exists()


def test_fetch_waits_for_the_download_and_starts_nothing(install, offered):
    path = offered()
    done = start(install, "--fetch", env_file="THINKOS_SERVER=rust\n")
    assert done.returncode == 0 and path.exists(), done.stderr
    assert not install.seen.exists()


def test_fetch_says_when_there_is_no_program_to_use(install, offered):
    path = offered(sha256="0" * 64)
    done = start(install, "--fetch", THINKOS_SERVER="rust")
    assert done.returncode == 1 and not path.exists() and "SHA-256" in done.stderr


# ---- what the launcher does while the server runs ----

def waiting(install, flags=0):
    """A start whose server stays up. Gives the launcher, and the command and pid of the server."""
    main = install.root / "server" / ("main.py" if WINDOWS else "uvicorn.py")
    main.write_text(main.read_text("utf-8").replace("sys.exit(", "import time; json.dump(os.getpid(), open("
                    f"{str(install.root / 'pid')!r}, 'w')); time.sleep(60); sys.exit("), "utf-8")
    launcher = subprocess.Popen([sys.executable, str(install.root / "server" / "launch.py")], cwd=install.root,
                                env=CLEAN, creationflags=flags)
    end = time.monotonic() + 20
    while time.monotonic() < end:
        try:
            return launcher, json.loads((install.root / "pid").read_text())
        except (OSError, ValueError):
            time.sleep(0.05)
    launcher.kill()
    raise AssertionError("the server did not start")


@pytest.mark.skipif(WINDOWS, reason="a program cannot take the place of another on Windows")
def test_the_server_takes_the_place_of_the_launcher(install):
    launcher, pid = waiting(install)
    try:
        assert pid == launcher.pid
        launcher.send_signal(signal.SIGTERM)
        assert launcher.wait(10) == -signal.SIGTERM
    finally:
        launcher.kill()
        launcher.wait()


@pytest.mark.skipif(not WINDOWS, reason="the launcher is replaced elsewhere")
def test_the_launcher_ends_when_the_server_is_ended_and_starts_no_other(install):
    launcher, pid = waiting(install)
    install.seen.unlink()
    os.kill(pid, signal.SIGTERM)   # TerminateProcess, as the stop script does
    assert launcher.wait(10) != 0
    time.sleep(0.5)
    assert not install.seen.exists()


@pytest.mark.skipif(not WINDOWS, reason="the launcher is replaced elsewhere")
def test_ctrl_break_in_the_window_of_setup_ends_the_server_and_the_launcher_reports_it(install):
    launcher, _pid = waiting(install, flags=subprocess.CREATE_NEW_PROCESS_GROUP)
    try:
        launcher.send_signal(signal.CTRL_BREAK_EVENT)
        assert launcher.wait(10) == 0xC000013A   # how the server ended: the launcher itself ignored the key
    finally:
        launcher.kill()
        launcher.wait()


@pytest.mark.skipif(not WINDOWS, reason="exit codes above 31 bits exist on Windows only")
def test_a_windows_crash_code_is_passed_on(tmp_path):
    assert launch.exit_code(0xC0000005) == 0xC0000005 - 2 ** 32
    assert launch.exit_code(75) == 75


# ---- who calls it ----

def text(name):
    return (ROOT / name).read_text("utf-8")


@pytest.mark.parametrize("name, call", [
    ("start-javis.vbs", '.venv\\Scripts\\python.exe """ & root & "\\server/launch.py""'),
    ("setup.bat", 'python "%~dp0server/launch.py"'),
    ("install.ps1", 'server/launch.py'),
    ("server/open_app.py", r'f"{ROOT}\\server/launch.py"'),
    ("bin/javis-start.sh", '"${APP_DIR}/server/launch.py" --host 127.0.0.1 --port "${PORT}"'),
    ("bin/javis-autostart.sh", "<string>${APP_DIR}/server/launch.py</string>")])
def test_every_start_script_goes_through_the_launcher(name, call):
    script = text(name)
    code = "\n".join(line for line in script.splitlines() if not line.lstrip().startswith(("#", "'", "REM")))
    assert call in code
    assert "main.py" not in code and "main:app" not in code


# The shortcuts of Windows do the same in server/open_app.py: test_open_app.py.
@pytest.mark.parametrize("name", ["ThinkOS.bat", "bin/javis-start.sh"])
def test_open_scripts_ask_healthz_and_then_health(name):
    """While the Rust server starts Python again, /health says 503. Starting ThinkOS once more would end it."""
    code = "\n".join(line for line in text(name).splitlines() if not line.lstrip().startswith(("#", "'", "REM")))
    asked = re.findall(r"/health(?:z\b|\b)", code)
    first = asked.index("/healthz")
    assert asked[first + 1] == "/health"


# curl of the test: /healthz answers when the file `front` is there, /health when `ready` is, or from the third time on.
CURL = """#!/bin/sh
for url; do :; done
echo "$url" >> "$FAKE/asked"
case "$url" in
  */healthz) test -f "$FAKE/front" ;;
  */health) test -f "$FAKE/ready" || { test -f "$FAKE/front" && test "$(grep -c '/health$' "$FAKE/asked")" -ge 3; } ;;
  *) exit 22 ;;
esac
"""


@pytest.mark.skipif(WINDOWS, reason="the start script of macOS, run with a stand-in for curl and open")
@pytest.mark.parametrize("running", [True, False])
def test_the_mac_start_script_starts_no_second_server(install, tmp_path, running):
    fake = tmp_path / "fake"
    for name, script in (("curl", CURL), ("open", '#!/bin/sh\necho "$@" >> "$FAKE/opened"\n')):
        put(fake / name, script.encode())
    put(install.root / ".venv" / "bin" / "python", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n'.encode())
    put(install.root / "bin" / "javis-start.sh", text("bin/javis-start.sh").encode())
    if running:
        (fake / "front").touch()
    else:
        fake_server = install.root / "server" / "uvicorn.py"
        fake_server.write_text(f"open({str(fake / 'ready')!r}, 'w').close()\n" + fake_server.read_text("utf-8"), "utf-8")
    subprocess.run(["bash", str(install.root / "bin" / "javis-start.sh")], timeout=60, check=True,
                   env={**CLEAN, "HOME": str(tmp_path), "FAKE": str(fake), "PATH": f"{fake}:{os.environ['PATH']}"})
    assert install.seen.exists() != running
    assert (fake / "opened").read_text().strip() == "http://127.0.0.1:7787"
    if running:
        assert (fake / "asked").read_text().split()[-1].endswith("/health")   # it waited for Python, then opened
    else:
        assert install.started()["argv"] == python_command(install)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
