"""server/open_app.py: what the Desktop and Start menu shortcuts of Windows run. Every server and browser is a stand-in.

    python tests/run.py open_app

It took over from a script for Windows Script Host that antivirus programs deleted by mistake. What must not change: a server
that runs is never started again, a second click only opens the window, and no console window appears.
"""
import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from _fake_rust import program, put
from _paths import ROOT, SERVER

import file_lock
import open_app

WINDOWS = os.name == "nt"


class Site:
    """A program on a port of this machine. `pages`: what it answers, None for 503."""

    def __init__(self, **pages):
        self.pages = pages
        site = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = site.pages.get(self.path.strip("/"))
                self.send_response(503 if body is None else 200)
                self.end_headers()
                self.wfile.write((body or "").encode())

            def log_message(self, *_):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


OK = json.dumps({"status": "ok"})


@pytest.fixture
def site():
    sites = []

    def make(**pages):
        sites.append(Site(**pages))
        return sites[-1]

    yield make
    for one in sites:
        one.close()


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Server:
    """Stands for the started process. `code`: None while it runs."""

    def __init__(self, code=None):
        self.code = code

    def poll(self):
        return self.code


@pytest.fixture
def did(monkeypatch, tmp_path):
    """What open_app did, in order, with everything outside it replaced."""
    steps = []
    (tmp_path / "server").mkdir()
    monkeypatch.setattr(open_app, "ROOT", tmp_path)
    monkeypatch.setattr(open_app, "SERVER", tmp_path / "server")
    monkeypatch.setattr(open_app, "TURN", tmp_path / "server" / "open-app.lock")
    monkeypatch.setattr(open_app, "PAUSE_S", 0.02)
    monkeypatch.setattr(open_app, "BOOT_S", 0.3)
    monkeypatch.setattr(open_app, "START_S", 0.3)
    monkeypatch.setattr(open_app, "FREE_S", 0.1)
    monkeypatch.setattr(open_app, "_stop_leftovers", lambda: steps.append("stop"))
    monkeypatch.setattr(open_app, "_start_server", lambda: steps.append("start") or Server())
    monkeypatch.setattr(open_app, "_show", lambda url: steps.append(url))
    monkeypatch.setattr(open_app, "_tell", lambda text: steps.append("told: " + text))
    for name in ("JAVIS_PORT", "JAVIS_STATE_DIR"):
        monkeypatch.delenv(name, raising=False)
    return steps


def use(monkeypatch, port):
    monkeypatch.setenv("JAVIS_PORT", str(port))
    return f"http://127.0.0.1:{port}"


# ---- a server that runs ----

def test_a_running_server_only_gets_a_window(did, site, monkeypatch):
    url = use(monkeypatch, site(health=OK).port)
    assert open_app.main() == 0
    assert open_app.main() == 0
    assert did == [url, url]


def test_the_rust_server_that_waits_for_python_is_not_started_again(did, site, monkeypatch):
    here = site(healthz=OK)
    url = use(monkeypatch, here.port)
    threading.Timer(0.1, lambda: here.pages.update(health=OK)).start()
    assert open_app.main() == 0
    assert did == [url]


def test_the_window_opens_on_the_rust_server_even_when_python_stays_away(did, site, monkeypatch):
    """It answers by itself, and starting it again would end it."""
    url = use(monkeypatch, site(healthz=OK).port)
    assert open_app.main() == 0
    assert did == [url]


def hold(path):
    """Another process that holds the lock on `path`, as a server or a second click does."""
    code = ("import sys, time; sys.path.insert(0, sys.argv[1]); import file_lock\n"
            "print(file_lock.take(sys.argv[2]).state, flush=True); time.sleep(60)")
    other = subprocess.Popen([sys.executable, "-c", code, str(SERVER), str(path)], stdout=subprocess.PIPE, text=True)
    assert other.stdout.readline().strip() == file_lock.TAKEN
    return other


def test_a_slow_server_that_is_still_starting_is_waited_for(did, site, monkeypatch):
    """It holds its data folder long before it answers, as when the icon is clicked right after signing in to Windows."""
    here = site()
    url = use(monkeypatch, here.port)
    monkeypatch.setattr(open_app, "BOOT_S", 20)
    other = hold(open_app.SERVER / "server.lock")
    try:
        threading.Timer(0.3, lambda: here.pages.update(health=OK)).start()
        assert open_app.main() == 0
    finally:
        other.kill()
        other.wait()
    assert did == [url]


def test_a_second_click_while_the_first_one_starts_the_server_does_nothing(did, monkeypatch):
    use(monkeypatch, free_port())
    other = hold(open_app.TURN)
    try:
        assert open_app.main() == 0
    finally:
        other.kill()
        other.wait()
    assert did == []


# ---- no server ----

def test_a_server_that_is_down_is_started_and_waited_for(did, monkeypatch):
    port = free_port()
    url = use(monkeypatch, port)
    answers = []
    monkeypatch.setattr(open_app, "_answers", lambda _port, path: path == "/health" and "start" in did
                        and (answers.append(1) or len(answers) > 3))
    assert open_app.main() == 0
    assert did == ["stop", "start", url]
    assert len(answers) > 3


def test_a_server_that_ends_at_once_is_told_without_a_dead_window(did, monkeypatch):
    use(monkeypatch, free_port())
    monkeypatch.setattr(open_app, "START_S", 60)
    monkeypatch.setattr(open_app, "_start_server", lambda: did.append("start") or Server(3))
    assert open_app.main() == 1
    assert did[:2] == ["stop", "start"] and len(did) == 3
    assert did[2].startswith("told: ") and "javis.log" in did[2]


def test_a_server_that_never_answers_is_told(did, monkeypatch):
    use(monkeypatch, free_port())
    assert open_app.main() == 1
    assert did[:2] == ["stop", "start"] and did[2].startswith("told: ") and "javis.log" in did[2]


@pytest.mark.parametrize("pages", [{}, {"health": "<html>hello</html>", "healthz": "<html>hello</html>"}, {"health": "[1]"}])
def test_a_port_that_another_program_uses_is_told_and_nothing_is_started(did, site, monkeypatch, pages):
    port = site(**pages).port
    use(monkeypatch, port)
    assert open_app.main() == 1
    assert did[0] == "stop" and len(did) == 2
    assert str(port) in did[1] and "JAVIS_PORT" in did[1]


def test_after_a_failure_the_next_click_may_try_again(did, monkeypatch):
    """The message stays on the screen until it is closed, and must not keep the turn meanwhile."""
    use(monkeypatch, free_port())
    monkeypatch.setattr(file_lock, "release", lambda path, real=file_lock.release: (did.append(path.name), real(path)))
    assert open_app.main() == 1
    assert did[:3] == ["stop", "start", "open-app.lock"] and did[3].startswith("told: ")


def test_an_unexpected_error_is_told_too(did, monkeypatch):
    """pythonw has no console: an error nobody is told about looks like an icon that does nothing."""
    monkeypatch.setenv("JAVIS_PORT", "not a number")
    assert open_app.main() == 1
    assert did[0].startswith("told: ") and "not a number" in did[0]


# ---- port ----

@pytest.mark.parametrize("environment, env_file, port", [
    ("", {}, 7787), ("", {"JAVIS_PORT": "8123"}, 8123), ("9123", {"JAVIS_PORT": "8123"}, 9123)])
def test_the_port_is_the_one_the_server_uses(monkeypatch, environment, env_file, port):
    monkeypatch.setenv("JAVIS_PORT", environment)
    monkeypatch.setattr(open_app.env_file, "read", lambda: env_file)
    assert open_app._port() == port


# ---- the window ----

@pytest.fixture
def machine(monkeypatch, tmp_path):
    opened = []
    for name in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData"):
        monkeypatch.setenv(name, str(tmp_path / name))
    monkeypatch.setattr(open_app.subprocess, "Popen", lambda command, **_: opened.append(command))
    monkeypatch.setattr(os, "startfile", lambda url: opened.append(url), raising=False)
    return tmp_path, opened


EDGE_X86 = ("ProgramFiles(x86)", "Microsoft/Edge/Application/msedge.exe")
EDGE = ("ProgramFiles", "Microsoft/Edge/Application/msedge.exe")
CHROME = ("ProgramFiles", "Google/Chrome/Application/chrome.exe")
CHROME_OF_USER = ("LocalAppData", "Google/Chrome/Application/chrome.exe")


def test_edge_then_chrome_then_the_default_browser(machine):
    folder, opened = machine
    paths = [folder / base / rest for base, rest in (EDGE_X86, EDGE, CHROME, CHROME_OF_USER)]
    for path in paths:
        put(path, b"")
    for path in paths:
        open_app._show("http://127.0.0.1:1")
        command = opened.pop()
        assert os.path.samefile(command[0], path) and command[1:] == ["--app=http://127.0.0.1:1"]
        path.unlink()
    open_app._show("http://127.0.0.1:1")
    assert opened == ["http://127.0.0.1:1"]


def test_without_any_browser_the_address_is_told(machine, monkeypatch):
    def nothing(_url):
        raise OSError("no program for this")
    monkeypatch.setattr(os, "startfile", nothing, raising=False)
    with pytest.raises(open_app.Problem, match="http://127.0.0.1:1"):
        open_app._show("http://127.0.0.1:1")


# ---- the log ----

def test_the_last_five_logs_are_kept(monkeypatch, tmp_path):
    monkeypatch.setattr(open_app, "SERVER", tmp_path)
    for name, content in (("javis.log", "now"), *((f"javis-{n}.log", str(n)) for n in range(1, 6))):
        (tmp_path / name).write_text(content)
    open_app._keep_old_logs()
    assert {p.name: p.read_text() for p in tmp_path.iterdir()} == {
        "javis-1.log": "now", "javis-2.log": "1", "javis-3.log": "2", "javis-4.log": "3", "javis-5.log": "4"}
    (tmp_path / "javis-3.log").unlink()
    open_app._keep_old_logs()      # no javis.log: a start that failed early must not push the real ones out
    assert (tmp_path / "javis-1.log").read_text() == "now"


# ---- what the old script had and this one must not ----

def test_the_old_entry_point_only_calls_the_launcher():
    """Shortcuts made before this release still point at open-javis.vbs."""
    code = [line for line in (ROOT / "open-javis.vbs").read_text("ascii").splitlines()
            if line.strip() and not line.startswith("'")]
    assert len(code) <= 5, code
    assert r".venv\Scripts\pythonw.exe server\open_app.py" in code[-1]
    text = "\n".join(code).lower()
    assert not [word for word in ("http", "xml", "cmd", "powershell", ", 0", "sleep", "chr(", "start-javis") if word in text]


# ---- the real thing, on Windows ----

MAIN = """
import http.server, json, os
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'{"status": "ok"}')
    def log_message(self, *_): pass
with open(os.environ["SEEN"] + ".starts", "a") as out:
    out.write("x")
import ctypes
print("console window:", bool(ctypes.windll.user32.IsWindowVisible(ctypes.windll.kernel32.GetConsoleWindow())), flush=True)
http.server.ThreadingHTTPServer(("127.0.0.1", int(os.environ["JAVIS_PORT"])), Handler).serve_forever()
"""


@pytest.mark.skipif(not WINDOWS, reason="the shortcut of Windows")
@pytest.mark.parametrize("old_shortcut", [False, True])
def test_two_clicks_start_one_server_and_open_two_windows(tmp_path, old_shortcut):
    """In a folder with a space and Vietnamese letters, with a stand-in for Edge."""
    root = tmp_path / "Thư mục của tôi"
    server = root / "server"
    server.mkdir(parents=True)
    for name in ("open_app.py", "launch.py", "env_file.py", "file_lock.py", "rust_binary.py", "state_folder.py", "winproc.py"):
        shutil.copy(SERVER / name, server / name)
    for name in ("open-javis.vbs", "stop-javis.ps1"):
        shutil.copy(ROOT / name, root / name)
    (server / "main.py").write_text(MAIN, "utf-8")
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(root / ".venv")], check=True)
    port, seen = free_port(), tmp_path / "window.json"
    put(tmp_path / "x86" / EDGE[1], program(seen, None))
    env = {name: value for name, value in os.environ.items() if not name.startswith(("THINKOS_", "JAVIS_"))}
    env.update({"JAVIS_PORT": str(port), "SEEN": str(tmp_path / "server"), "ProgramFiles(x86)": str(tmp_path / "x86")})
    windows = Path(f"{seen}.starts")
    command = (["wscript.exe", "//B", "//nologo", str(root / "open-javis.vbs")] if old_shortcut
               else [str(root / ".venv" / "Scripts" / "pythonw.exe"), str(server / "open_app.py")])
    try:
        for clicks in (1, 2):
            subprocess.run(command, cwd=tmp_path, env=env, check=True, timeout=90)
            until = time.monotonic() + 60
            while time.monotonic() < until and not (windows.exists() and len(windows.read_text()) >= clicks):
                time.sleep(0.2)
            assert windows.read_text() == "x" * clicks, (server / "javis.log").read_text("utf-8", "replace")
        assert json.loads(seen.read_text("utf-8"))["argv"] == [f"--app=http://127.0.0.1:{port}"]
        assert (tmp_path / "server.starts").read_text() == "x"
        assert "console window: False" in (server / "javis.log").read_text("utf-8")
        assert not (server / "stopped-on-purpose").exists()
    finally:
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(root / "stop-javis.ps1")],
                       env=env, capture_output=True, timeout=90)
    with socket.socket() as probe:
        assert probe.connect_ex(("127.0.0.1", port)) != 0      # the stop script finds the server that this launcher started


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
