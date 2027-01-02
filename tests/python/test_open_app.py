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
REAL_STOP = open_app._stop_leftovers
ICON = ROOT / "packaging" / "windows" / "open-thinkos.pyw"


class Site:
    """A program on a port of this machine. `pages`: what it answers, None for 503."""

    def __init__(self, host="127.0.0.1", **pages):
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

        self.server = http.server.ThreadingHTTPServer((host, 0), Handler)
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
    for name in ("JAVIS_PORT", "JAVIS_HOST", "JAVIS_STATE_DIR", "CLAUDE_CWD"):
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
    monkeypatch.setattr(open_app, "_answers", lambda _address, path: path == "/health" and "start" in did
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


def test_a_server_of_another_folder_is_told_and_nothing_is_stopped(did, site, monkeypatch, tmp_path):
    """Javis OS, or a second ThinkOS, that was given the same port. To this computer /health names its folder."""
    other = tmp_path / "JavisOS"
    port = site(health=json.dumps({"status": "ok", "cwd": str(other)})).port
    use(monkeypatch, port)
    assert open_app.main() == 1
    assert len(did) == 1 and str(port) in did[0] and str(other) in did[0]


@pytest.mark.parametrize("setting", ["", "elsewhere"])
def test_the_folder_that_this_server_names_is_its_own(did, site, monkeypatch, tmp_path, setting):
    """CLAUDE_CWD changes the folder that /health names."""
    monkeypatch.setenv("CLAUDE_CWD", setting and str(tmp_path / setting))
    named = str(tmp_path / setting) if setting else str(tmp_path)
    url = use(monkeypatch, site(health=json.dumps({"status": "ok", "cwd": named.upper() if WINDOWS else named})).port)
    assert open_app.main() == 0
    assert did == [url]


@pytest.fixture
def stop_script(did, monkeypatch, tmp_path, request):
    """The real _stop_leftovers, with a stand-in for PowerShell that leaves the mark of stop-javis.ps1."""
    run, asked = subprocess.run, []
    monkeypatch.setattr(open_app, "_stop_leftovers", REAL_STOP)
    (tmp_path / "data").mkdir()
    monkeypatch.setenv("JAVIS_STATE_DIR", str(tmp_path / "data"))
    mark = tmp_path / "data" / "stopped-on-purpose"

    def stand_in(command, **options):
        asked.append(command)
        mark.write_text("now")
        return run([sys.executable, "-c", f"import time; time.sleep({request.param})"], **options)
    monkeypatch.setattr(open_app.subprocess, "run", stand_in)
    return mark, asked


@pytest.mark.parametrize("stop_script", [0], indirect=True)
def test_a_port_in_use_does_not_silence_the_watchdog(did, site, monkeypatch, stop_script):
    mark, asked = stop_script
    use(monkeypatch, site().port)
    assert open_app.main() == 1
    assert len(asked) == 1 and not mark.exists() and did[-1].startswith("told: ")


@pytest.mark.parametrize("stop_script", [30], indirect=True)
def test_a_stop_script_that_hangs_ends_in_a_message(did, monkeypatch, stop_script):
    """It would block this click for ever, and every later one would wait for this one."""
    mark, _ = stop_script
    use(monkeypatch, free_port())
    monkeypatch.setattr(open_app, "STOP_S", 0.5)
    began = time.monotonic()
    assert open_app.main() == 1
    assert time.monotonic() - began < 20
    assert len(did) == 1 and "stop-javis.bat" in did[0] and not mark.exists()
    assert file_lock.take(open_app.TURN).state == file_lock.TAKEN
    file_lock.release(open_app.TURN)


def test_a_server_that_somebody_else_started_gets_the_time_the_updater_gives():
    import updater
    assert open_app.BOOT_S >= updater.HEALTH_WAIT_S and open_app.START_S >= updater.HEALTH_WAIT_S


def test_after_a_failure_the_next_click_may_try_again(did, monkeypatch):
    """The message stays on the screen until it is closed, and must not keep the turn meanwhile."""
    use(monkeypatch, free_port())
    monkeypatch.setattr(file_lock, "release", lambda path, real=file_lock.release: (did.append(path.name), real(path)))
    assert open_app.main() == 1
    assert did[:3] == ["stop", "start", "open-app.lock"] and did[3].startswith("told: ")


def test_an_unexpected_error_is_told_too(did, monkeypatch):
    """pythonw has no console: an error nobody is told about looks like an icon that does nothing."""
    def breaks():
        raise RuntimeError("something nobody thought of")
    monkeypatch.setattr(open_app, "_address", breaks)
    assert open_app.main() == 1
    assert did[0].startswith("told: ") and "something nobody thought of" in did[0]


# ---- port ----

@pytest.mark.parametrize("environment, env_file, port", [
    ("", {}, 7787), ("", {"JAVIS_PORT": "8123"}, 8123), ("9123", {"JAVIS_PORT": "8123"}, 9123)])
def test_the_port_is_the_one_the_server_uses(monkeypatch, environment, env_file, port):
    monkeypatch.setenv("JAVIS_PORT", environment)
    monkeypatch.setattr(open_app.env_file, "read", lambda: env_file)
    assert open_app._address().port == port


@pytest.mark.parametrize("port", ["abc", "0", "70000", "-1", "77.5"])
def test_a_port_that_is_no_port_is_told_in_plain_words(did, monkeypatch, port):
    monkeypatch.setenv("JAVIS_PORT", port)
    assert open_app.main() == 1
    assert len(did) == 1 and port in did[0] and "JAVIS_PORT" in did[0] and ".env" in did[0] and "Error" not in did[0]


@pytest.mark.parametrize("bound, asked", [
    ("", "127.0.0.1"), ("127.0.0.1", "127.0.0.1"), ("localhost", "127.0.0.1"), ("0.0.0.0", "127.0.0.1"),
    ("192.168.1.20", "192.168.1.20"), ("::", "[::1]"), ("::1", "[::1]")])
def test_the_address_is_the_one_the_server_listens_on(monkeypatch, bound, asked):
    """A server that listens on one address of the network does not answer on 127.0.0.1, and was started again on every click."""
    monkeypatch.setenv("JAVIS_HOST", bound)
    monkeypatch.setenv("JAVIS_PORT", "8123")
    assert open_app._address().url == f"http://{asked}:8123"


def test_a_server_on_another_address_only_gets_a_window(did, monkeypatch):
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.2", 0))
        except OSError:
            pytest.skip("this system has only 127.0.0.1")
    here = Site("127.0.0.2", health=OK)
    try:
        monkeypatch.setenv("JAVIS_HOST", "127.0.0.2")
        use(monkeypatch, here.port)
        assert open_app.main() == 0
    finally:
        here.close()
    assert did == [f"http://127.0.0.2:{here.port}"]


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


# ---- the message ----

def read_and_close_box(process, is_over, seconds=20):
    """The text of the message box of this process, which is then closed. Boxes of other programs are left alone."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.FindWindowExW.restype = wintypes.HWND
    user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetDlgItemTextW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LPWSTR, ctypes.c_int]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    text_item, close = 0xFFFF, 0x0010

    def own_box():
        box, owner = None, wintypes.DWORD()
        while box := user32.FindWindowExW(None, box, "#32770", "ThinkOS"):
            user32.GetWindowThreadProcessId(box, ctypes.byref(owner))
            if owner.value == process:
                return box
        return None

    shown, until = "", time.monotonic() + seconds
    while not is_over() and time.monotonic() < until:
        if box := own_box():
            buffer = ctypes.create_unicode_buffer(2000)
            user32.GetDlgItemTextW(box, text_item, buffer, 2000)
            shown = shown or buffer.value
            if shown:       # the box is there a moment before its text
                user32.PostMessageW(box, close, 0, 0)
        time.sleep(0.1)
    return shown


@pytest.mark.skipif(not WINDOWS, reason="the message box of Windows")
def test_the_message_box_really_appears():
    words = "Cổng 7787 đang bận / is in use"
    telling = threading.Thread(target=open_app._tell, args=(words,), daemon=True)
    telling.start()
    assert read_and_close_box(os.getpid(), lambda: not telling.is_alive()) == words
    assert not telling.is_alive()


@pytest.mark.skipif(not WINDOWS, reason="pythonw of Windows")
@pytest.mark.parametrize("entry", ["Setup", "open_app.py"])
@pytest.mark.parametrize("damage, error", [("launch.py is gone", "launch"), ("open_app.py is cut short", "SyntaxError")])
def test_a_damaged_folder_is_told_by_pythonw(tmp_path, entry, damage, error):
    """An update that was cut short. pythonw shows nothing by itself."""
    if entry == "open_app.py" and error == "SyntaxError":
        pytest.skip("a file that Python cannot read says nothing; only the icon of Setup stands before it")
    server = tmp_path / "server"
    server.mkdir()
    for name in ("open_app.py", "env_file.py", "file_lock.py", "winproc.py"):
        shutil.copy(SERVER / name, server / name)
    if error == "SyntaxError":
        (server / "open_app.py").write_text("def main(:\n")
    # Not the pythonw of the venv: that one only starts this one, and the box would belong to another process.
    pythonw = Path(sys._base_executable).with_name("pythonw.exe")
    script = [str(ICON), str(tmp_path)] if entry == "Setup" else [str(server / "open_app.py")]
    clicked = subprocess.Popen([str(pythonw), *script], cwd=tmp_path)
    try:
        shown = read_and_close_box(clicked.pid, lambda: clicked.poll() is not None)
        assert clicked.wait(10) == 1
    finally:
        clicked.kill()
    assert error in shown and "ThinkOS.bat" in shown and "Cập nhật" in shown and "Update" in shown


# ---- the icon that Setup makes ----

@pytest.fixture
def icon(monkeypatch):
    """packaging/windows/open-thinkos.pyw, which Setup puts beside its own files: (module, what it opened or told)."""
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader("open_thinkos_icon", str(ICON))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    loader.exec_module(module)
    done = []
    monkeypatch.setattr(os, "startfile", lambda path: done.append(Path(path).name), raising=False)
    monkeypatch.setattr(module, "tell", lambda text: done.append("told: " + text))
    monkeypatch.setattr(sys, "path", list(sys.path))
    return module, done


def test_the_icon_follows_the_version_in_the_folder(icon, tmp_path):
    """Setup leaves an existing folder as it is, so that can be older than Setup, be updated, and go back again."""
    module, done = icon
    launcher = tmp_path / "server" / "open_app.py"
    launcher.parent.mkdir()
    (tmp_path / "ThinkOS.bat").write_text("")
    module.main([str(tmp_path)])
    launcher.write_text("import pathlib, sys\nassert __name__ == '__main__' and sys.path[0] == str(pathlib.Path(__file__).parent)\n"
                        "pathlib.Path(__file__).with_name('ran').write_text('x')\n")
    module.main([str(tmp_path)])
    assert (launcher.parent / "ran").exists() and done == ["ThinkOS.bat"]
    launcher.unlink()
    module.main([str(tmp_path)])
    assert done == ["ThinkOS.bat"] * 2


def test_an_older_folder_that_cannot_be_opened_is_told(icon, tmp_path, monkeypatch):
    module, done = icon
    (tmp_path / "ThinkOS.bat").write_text("")

    def refused(_path):
        raise OSError("blocked by a policy")
    monkeypatch.setattr(os, "startfile", refused, raising=False)
    assert module.main([str(tmp_path)]) == 1
    assert len(done) == 1 and "blocked by a policy" in done[0] and "ThinkOS.bat" in done[0]


def test_the_exit_code_of_the_launcher_passes_through(icon, tmp_path):
    module, done = icon
    (tmp_path / "server").mkdir()
    (tmp_path / "server" / "open_app.py").write_text("raise SystemExit(7)")
    with pytest.raises(SystemExit) as ended:
        module.main([str(tmp_path)])
    assert ended.value.code == 7 and done == []


def test_the_icon_says_so_when_thinkos_is_gone(icon, tmp_path):
    module, done = icon
    module.main([str(tmp_path / "nothing here")])
    assert len(done) == 1 and done[0].startswith("told: ") and "ThinkOS-Setup.exe" in done[0]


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
@pytest.mark.parametrize("shortcut", ["Setup", "open_app.py", "open-javis.vbs"])
def test_two_clicks_start_one_server_and_open_two_windows(tmp_path, shortcut):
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
    pythonw = str(root / ".venv" / "Scripts" / "pythonw.exe")
    command = {"Setup": [pythonw, str(ICON), str(root)], "open_app.py": [pythonw, str(server / "open_app.py")],
               "open-javis.vbs": ["wscript.exe", "//B", "//nologo", str(root / "open-javis.vbs")]}[shortcut]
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
