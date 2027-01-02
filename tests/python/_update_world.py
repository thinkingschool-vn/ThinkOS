"""A release channel in a folder, an install of it and small servers that stand for ThinkOS, for test_update_play.py."""
import hashlib
import http.client
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request

from _paths import ROOT

WINDOWS = os.name == "nt"
OURS = ("updater.py", "update_state.py", "update_backup.py", "update_steps.py", "update_rollback.py", "update_env.py",
        "release_channel.py", "winproc.py", "file_lock.py", "replace_file.py", "env_file.py", "state_folder.py")
SERVER = r'''
import http.server, json, os, sys, threading, time
here = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, here)
import file_lock
version = open(os.path.join(here, "..", "VERSION")).read().strip()
behind = os.path.basename(__file__) == "thinkos_bridge.py"
while file_lock.take(os.path.join(os.environ["JAVIS_STATE_DIR"], "server.lock")).state != "taken": time.sleep(0.1)
BROKEN = False
if BROKEN: raise RuntimeError("this version does not start")
class Answer(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/quit": os._exit(0)
        body = json.dumps({"version": version, "front": "rust" if behind else "python"}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *_): pass
port = int(sys.argv[1]) if behind else int(os.environ["JAVIS_PORT"])
if behind: threading.Thread(target=lambda: (sys.stdin.read(), time.sleep(0.2), os._exit(0)), daemon=True).start()
http.server.ThreadingHTTPServer(("127.0.0.1", port), Answer).serve_forever()
'''
# Stands for the Rust server: holds the public port, and starts its Python again when that ends.
FRONT = r'''#!PYTHON
import os, socket, subprocess, sys, threading, time
root = sys.argv[sys.argv.index("--app-root") + 1]; port = int(sys.argv[sys.argv.index("--port") + 1])
inner = socket.socket(); inner.bind(("127.0.0.1", 0)); hidden = inner.getsockname()[1]; inner.close()
def python():
    while True:
        subprocess.Popen([sys.executable, os.path.join(root, "server", "thinkos_bridge.py"), str(hidden)], stdin=subprocess.PIPE).wait()
        time.sleep(0.2)
threading.Thread(target=python, daemon=True).start()
def serve(one):
    try:
        asked = one.recv(65536)
        if b"/quit" in asked: os._exit(0)
        with socket.create_connection(("127.0.0.1", hidden), 5) as two:
            two.sendall(asked.replace(b"keep-alive", b"close"))
            while (got := two.recv(65536)): one.sendall(got)
    except OSError: pass
    finally: one.close()
door = socket.create_server(("127.0.0.1", port))
while True: threading.Thread(target=serve, args=(door.accept()[0],), daemon=True).start()
'''
LAUNCH = r'''
import os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__)); root = os.path.dirname(here)
if "--port" in sys.argv: os.environ["JAVIS_PORT"] = sys.argv[sys.argv.index("--port") + 1]
command = [sys.executable, here + "/main.py"]
if os.environ.get("THINKOS_SERVER") == "rust":
    folder = os.path.join(root, "rust-bin", "one")
    command = ([os.path.join(folder, "thinkos-server.exe"), os.path.join(folder, "front.py")] if os.name == "nt"
               else [os.path.join(folder, "thinkos-server")])
    command += ["--port", os.environ["JAVIS_PORT"], "--app-root", root]
if os.name == "nt": sys.exit(subprocess.call(command))
os.execv(command[0], command)
'''
START_VBS = '''Set sh = CreateObject("WScript.Shell")
root = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
sh.Run "cmd /c """"PYTHON"" """ & root & "\\server/launch.py"" > """ & root & "\\server\\javis.log"" 2>&1""", 0, False
'''


def git(folder, *args):
    done = subprocess.run(["git", *args], cwd=folder, capture_output=True, text=True)
    assert done.returncode == 0, (args, done.stdout, done.stderr)
    return done.stdout.strip()


def wait(condition, seconds=30):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.1)
    return False


class Play:
    def __init__(self, base, front):
        self.remote, self.root, self.state, self.brains = base / "remote", base / "Think OS", base / "state", base / "brains"
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        names = ("SystemRoot", "SystemDrive", "ProgramData", "TEMP", "TMP", "TMPDIR", "ComSpec", "PATHEXT")
        keep = {name: os.environ[name] for name in names if name in os.environ}
        powershell = os.path.join(os.environ.get("SystemRoot", ""), "System32", "WindowsPowerShell", "v1.0")
        self.env = {**keep, "PATH": os.pathsep.join([powershell, os.environ["PATH"]]), "HOME": str(base / "home"),
                    "USERPROFILE": str(base / "home"), "JAVIS_STATE_DIR": str(self.state), "BRAINS_DIR": str(self.brains),
                    "JAVIS_PORT": str(self.port), "THINKOS_UPDATE_REPO": "acme/thinkos", "THINKOS_SERVER": front,
                    "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{self.remote.as_uri()}.insteadOf",
                    "GIT_CONFIG_VALUE_0": "https://github.com/acme/thinkos.git", "PIP_NO_INDEX": "1",
                    "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PYTHONDONTWRITEBYTECODE": "1", "THINKOS_STOP_WAIT_S": "10",
                    "JAVIS_LAUNCHD_LABEL": "thinkos.test.none", "JAVIS_NAME": "thinkos-test-none"}
        (self.remote / "server").mkdir(parents=True)
        (self.remote / "bin").mkdir()
        (base / "home").mkdir()
        for name in OURS:
            shutil.copy(ROOT / "server" / name, self.remote / "server")
        text = (ROOT / "server" / "updater.py").read_text("utf-8")
        assert "HEALTH_WAIT_S = 90" in text and "HEALTH_EVERY_S = 3" in text
        assert text.count("time.sleep(2)") == 2
        text = text.replace("time.sleep(2)", "time.sleep(0.2)").replace("HEALTH_WAIT_S = 90", "HEALTH_WAIT_S = 15").replace("HEALTH_EVERY_S = 3", "HEALTH_EVERY_S = 0.3")
        self.write("server/updater.py", text)
        self.write("server/config.py", 'import os\nfrom pathlib import Path\nSTATE_DIR = Path(os.environ["JAVIS_STATE_DIR"])\n')
        for name in ("stop-javis.bat", "stop-javis.ps1", "bin/stop-lib.sh"):
            shutil.copy(ROOT / name, self.remote / name)
        for name, body in (("server/main.py", SERVER), ("server/thinkos_bridge.py", SERVER), ("server/launch.py", LAUNCH),
                           ("requirements.txt", ""), (".gitignore", "rust-bin/\nserver/javis.log\n__pycache__/\n"),
                           ("start-javis.vbs", START_VBS.replace("PYTHON", sys.executable))):
            self.write(name, body)
        git(self.remote, "init", "-q", "-b", "main")
        self.identify(self.remote)
        git(self.remote, "config", "core.autocrlf", "false")
        self.release("1.0.0")
        git(base, "-c", "core.autocrlf=false", "clone", "-q", str(self.remote), str(self.root))
        self.identify(self.root)
        git(self.root, "config", "core.autocrlf", "false")
        self._front_program()
        self._data()

    def identify(self, folder):
        git(folder, "config", "user.name", "Test")
        git(folder, "config", "user.email", "test@example.invalid")

    def write(self, name, body):
        (self.remote / name).write_text(body, "utf-8", newline="\n")

    def release(self, version, broken=False, **files):
        self.write("VERSION", version + "\n")
        for name in ("server/main.py", "server/thinkos_bridge.py"):
            self.write(name, SERVER.replace("BROKEN = False", f"BROKEN = {broken}"))
        for name, body in files.items():
            self.write(name.replace("__", "/") + ".txt", body)
        git(self.remote, "add", "-A")
        git(self.remote, "commit", "-qm", version)

    def _front_program(self):
        folder = self.root / "rust-bin" / "one"
        folder.mkdir(parents=True)
        if WINDOWS:
            shutil.copy(os.path.join(sys.base_prefix, "Lib", "venv", "scripts", "nt", "python.exe"), folder / "thinkos-server.exe")
            (folder / "pyvenv.cfg").write_text(f"home = {sys.base_prefix}\n", "utf-8")
            (folder / "front.py").write_text(FRONT, "utf-8")
        else:
            (folder / "thinkos-server").write_text(FRONT.replace("PYTHON", sys.executable), "utf-8")
            (folder / "thinkos-server").chmod(0o755)

    def _data(self):
        self.state.mkdir()
        (self.state / "settings.json").write_text('{"a": 1}', "utf-8")
        with sqlite3.connect(self.state / "kanban.sqlite3") as base:
            base.execute("CREATE TABLE t (n)")
            base.execute("INSERT INTO t VALUES (7)")
        base.close()
        (self.brains / "One" / "Javis").mkdir(parents=True)
        (self.brains / "One" / "Javis" / "reminders.json").write_text("{}", "utf-8")
        self.data = self.hashes()

    def hashes(self):
        files = (self.state / "settings.json", self.state / "kanban.sqlite3", self.brains / "One" / "Javis" / "reminders.json")
        return [hashlib.sha256(path.read_bytes()).hexdigest() for path in files]

    def health(self):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2) as answer:
                said = json.load(answer)
                return said["version"], said["front"]
        except (OSError, ValueError):
            return None

    def start(self):
        if WINDOWS:
            subprocess.run(["wscript.exe", "//nologo", str(self.root / "start-javis.vbs")], cwd=self.root, env=self.env,
                           check=True)
        else:
            server = subprocess.Popen([sys.executable, str(self.root / "server" / "launch.py")], cwd=self.root / "server",
                                      env=self.env, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            threading.Thread(target=server.wait, daemon=True).start()       # or it stays on the process list when it ends
        assert wait(self.health)

    def updater(self, *args):
        return subprocess.Popen([sys.executable, str(self.root / "server" / "updater.py"), *args], cwd=self.root, env=self.env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8")

    def update(self):
        args = ("--old-sha", self.head(), "--old-version", self.version(), "--port", str(self.port))
        return self.updater(*args)

    def finish(self, process):
        said, _ = process.communicate(timeout=180)
        return process.returncode, self.said(), said

    def said(self):
        return json.loads((self.state / "update_state.json").read_text("utf-8"))

    def head(self):
        return git(self.root, "rev-parse", "HEAD")

    def version(self):
        return (self.root / "VERSION").read_text("utf-8").strip()

    def quit(self):
        """As fast as it goes, for the end of a play."""
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/quit", timeout=5).close()
        except (OSError, http.client.HTTPException):
            pass

    def stop(self):
        command = (["cmd", "/c", str(self.root / "stop-javis.bat")] if WINDOWS else
                   ["bash", "-c", '. "$1/bin/stop-lib.sh"; thinkos_stop "$1" "$2"', "stop", str(self.root), str(self.port)])
        subprocess.run(command, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, timeout=90)


class Held:
    """A file that another program has open. Windows then refuses to replace it; elsewhere nothing does that, so there the
    folder is closed for writing."""
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        if WINDOWS:
            import msvcrt, ctypes  # noqa: E401
            ctypes.windll.kernel32.CreateFileW.restype = ctypes.c_void_p
            handle = ctypes.windll.kernel32.CreateFileW(str(self.path), 0x80000000, 1, None, 3, 0, None)     # others may read
            self.file = os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY), "rb")
        else:
            self.path.parent.chmod(0o555)
        return self

    def __exit__(self, *_):
        if WINDOWS:
            self.file.close()
        else:
            self.path.parent.chmod(0o755)
