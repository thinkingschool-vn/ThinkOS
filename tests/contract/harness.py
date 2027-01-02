"""Start, reach and stop a ThinkOS server from the outside.

Nothing here imports a server module: the server is a process and a network address. The safety rules live in
`build_env`: the child gets a short allowlist of variables, every data folder points into a temp folder, and no address
outside this machine is reachable through the usual clients.
"""
from __future__ import annotations

import atexit
import http.client
import os
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import psutil
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import connect as ws_connect

import loop_sockets

loop_sockets.install()

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_DIR = REPO_ROOT / "server"
READY_TIMEOUT_S = float(os.environ.get("THINKOS_CONTRACT_READY_TIMEOUT", "180"))
STOP_TIMEOUT_S = 15
START_ATTEMPTS = 3
HTTP_TIMEOUT_S = 30
WS_TIMEOUT_S = 15
# Another address of this same machine. The server's rules know 127.0.0.1 and ::1 only, so a caller at this one is
# treated as a caller from the network, without a second machine and without listening on a public address.
NEIGHBOUR = "127.0.0.2"

# The operating system variables a process needs. Everything else (keys, tokens, JAVIS_*, CLAUDE_*) stays behind.
_OS_VARS = ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATHEXT", "NUMBER_OF_PROCESSORS", "OS",
            "PROCESSOR_ARCHITECTURE", "LANG", "LC_ALL", "TZ", "LD_LIBRARY_PATH")
# Switches of the Rust server under test, taken over from the person who runs the tests: which engine work it takes, and
# how long its pauses before another try last compared with Python's (docs in README.md).
_SWITCHES = ("THINKOS_RUST_ENGINE", "THINKOS_TEST_PAUSE_SCALE")
# The server looks for these on PATH and can run or update them.
_ENGINE_CLIS = ("claude", "codex", "grok", "agy", "gemini", "npm", "npx")
_EXECUTABLE_SUFFIXES = ("", ".exe", ".cmd", ".bat", ".ps1")
# Port 9 is "discard": nothing listens there, so an outgoing HTTP call fails at once instead of leaving the machine.
_DEAD_PROXY = "http://127.0.0.1:9"


def _safe_path() -> str:
    """PATH without any folder that holds an AI engine CLI."""
    if os.name == "nt":
        root = os.environ.get("SYSTEMROOT", r"C:\Windows")
        folders = [os.path.join(root, "System32"), root]
    else:
        folders = ["/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"]
    return os.pathsep.join(
        folder for folder in folders
        if not any(os.path.exists(os.path.join(folder, name + suffix))
                   for name in _ENGINE_CLIS for suffix in _EXECUTABLE_SUFFIXES))


def build_env(root: Path, port: int) -> dict:
    """The whole environment of a server under test. `root` is a fresh temp folder that holds all of its data."""
    folders = {name: root / name for name in ("state", "brains", "vault", "sources", "legacy-brain", "home", "tmp",
                                              "appdata", "localappdata")}
    for folder in folders.values():
        folder.mkdir(parents=True, exist_ok=True)
    # Windows only: with the owner's own Javis set to start with the machine, a server that lives for a minute
    # re-registers its scheduled task to point at THIS folder (server/windows_watchdog.py). The marker opts out.
    (folders["state"] / "watchdog-off").write_text("contract tests\n", encoding="utf-8")
    env = {name: os.environ[name] for name in (*_OS_VARS, *_SWITCHES) if name in os.environ}
    env.update(
        PATH=_safe_path(),
        HOME=str(folders["home"]), USERPROFILE=str(folders["home"]),
        APPDATA=str(folders["appdata"]), LOCALAPPDATA=str(folders["localappdata"]),
        TMP=str(folders["tmp"]), TEMP=str(folders["tmp"]), TMPDIR=str(folders["tmp"]),
        JAVIS_STATE_DIR=str(folders["state"]), BRAINS_DIR=str(folders["brains"]),
        OBSIDIAN_VAULT_PATH=str(folders["vault"]), SOURCES_PATH=str(folders["sources"]),
        BRAIN_PATH=str(folders["legacy-brain"]),
        JAVIS_HOST="127.0.0.1", JAVIS_PORT=str(port),
        # Without this a server on loopback lets the signed-in owner browse the whole drive. Tests must not.
        JAVIS_FILES_ROOT="brain",
        # Set, though empty, so a .env file in the checkout cannot supply the real ones.
        JAVIS_ADMIN_PASSWORD="", JAVIS_REQUIRE_LOGIN="", JAVIS_REQUIRE_SETUP_CODE="", JAVIS_ALLOWED_HOSTS="",
        JAVIS_SECURE_COOKIE="", JAVIS_DEV_CORS="", JAVIS_RESET_2FA="", JAVIS_SESSIONS_DB=str(
            folders["state"] / "conversations.db"),
        # No call home, no self-update, no model calls.
        JAVIS_INSTALL_PING_URL="", JAVIS_RELEASE_FEED_URL="",
        JAVIS_CLAUDE_AUTO_UPDATE="0", JAVIS_CODEX_AUTO_UPDATE="0", JAVIS_AGY_AUTO_UPDATE="0",
        JAVIS_GROK_AUTO_UPDATE="0", JAVIS_CODEX_LOG_CLEANUP="0", JAVIS_WORKTREE_CLEANUP="0",
        JAVIS_NO_REAL_JUDGE_ENGINE="1", JAVIS_NO_REAL_REVIEW_ENGINE="1", JAVIS_NO_REAL_TEAM_ENGINE="1",
        JAVIS_NO_STT_MODEL_DISCOVERY="1", JAVIS_AUTO_LEARNING_PAUSED="1", JAVIS_AUTO_BACKGROUND_PAUSED="1",
        JAVIS_PULSE_TICK_PAUSED="1", JAVIS_RESONANCE_TICK_PAUSED="1", JAVIS_ENABLE_USER_PLUGINS="false",
        PIP_NO_INDEX="1", GIT_TERMINAL_PROMPT="0",
        HTTP_PROXY=_DEAD_PROXY, HTTPS_PROXY=_DEAD_PROXY, ALL_PROXY=_DEAD_PROXY,
        NO_PROXY="127.0.0.1,localhost,::1",
        PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1",
    )
    return env


def _unused_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


_given: set = set()
_given_lock = threading.Lock()


def free_port() -> int:
    """A port nobody holds and no other server of this run was given. A server binds its port seconds after it got it, and
    the system may name the same one again meanwhile. Then one of two servers started at once leaves ("address already in
    use"), its test takes the answers of the other one for its own, and finds nobody there once that one is stopped."""
    while True:
        port = _unused_port()
        with _given_lock:
            if port not in _given:
                _given.add(port)
                return port


def python_command(port: int) -> list:
    """The Python server alone: the reference, whatever server the run is about."""
    return [sys.executable, "-m", "uvicorn", "main:app", "--app-dir", str(SERVER_DIR),
            "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"]


def server_command(port: int) -> list:
    """The Python server, or whatever THINKOS_CONTRACT_SERVER_CMD says ("{port}" is replaced)."""
    template = os.environ.get("THINKOS_CONTRACT_SERVER_CMD", "").strip()
    if template:
        parts = [p.strip('"') for p in shlex.split(template, posix=os.name != "nt")]
        return [p.replace("{port}", str(port)) for p in parts]
    return python_command(port)


def temp_root() -> Path:
    # realpath: a short 8.3 name on Windows or the /var link on macOS would not match the paths the server reports.
    return Path(os.path.realpath(tempfile.mkdtemp(prefix="thinkos-contract-")))


def remove_root(root: Path) -> None:
    for _ in range(10):   # Windows lets go of the SQLite files a moment after the process ends
        shutil.rmtree(root, ignore_errors=True)
        if not root.exists():
            break
        time.sleep(0.3)


@dataclass
class Server:
    """A server the tests can talk to. `state_dir` and `brains_dir` are None for one we did not start."""
    base_url: str
    state_dir: Path | None = None
    brains_dir: Path | None = None
    pid: int | None = None

    @property
    def launched(self) -> bool:
        return self.state_dir is not None

    @property
    def netloc(self) -> str:
        return urlsplit(self.base_url).netloc

    def client(self, **kwargs) -> httpx.Client:
        """A client with its own cookie jar. trust_env=False: the proxy settings of the machine play no part."""
        return httpx.Client(base_url=self.base_url, timeout=HTTP_TIMEOUT_S, trust_env=False, **kwargs)


def _is_gone(process: psutil.Process) -> bool:
    try:
        return not process.is_running() or process.status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True


def _wait_gone(processes: list) -> None:
    """Not psutil.wait_procs: on Linux it fails for a process that is collected at that very moment."""
    deadline = time.monotonic() + STOP_TIMEOUT_S
    while not all(_is_gone(process) for process in processes):
        if time.monotonic() > deadline:
            raise TimeoutError("killed processes of the test server are still there")
        time.sleep(0.02)


class ServerProcess:
    """One server process and its temp folder. `stop` is safe to call twice and also runs at interpreter exit.

    `root`: a folder of the caller, kept after `stop`, so that several servers can run on the same data one after the
    other. `command`: port -> command line, when it must not be the server THINKOS_CONTRACT_SERVER_CMD names. `extra`:
    variables on top of `build_env`."""

    def __init__(self, prepare=None, root: Path | None = None, command=None, extra: dict | None = None):
        self._keep_root = root is not None
        self.root = root or temp_root()
        self._prepare = prepare
        self._command = command or server_command
        self._extra = extra or {}
        self._process = None
        self._log = None
        self.server = None

    def start(self) -> Server:
        atexit.register(self.stop)
        try:
            for attempt in range(1, START_ATTEMPTS + 1):
                port = free_port()
                env = {**build_env(self.root, port), **self._extra}
                if self._prepare and attempt == 1:
                    self._prepare(self.root / "state", self.root / "brains")
                self._spawn(port, env)
                if self._wait_ready(f"http://127.0.0.1:{port}"):
                    self.server = Server(f"http://127.0.0.1:{port}", self.root / "state", self.root / "brains",
                                         self._process.pid)
                    return self.server
                self._kill_tree()   # it exited by itself: most likely the port was taken in between
            raise RuntimeError(f"the server exited during start-up, {START_ATTEMPTS} times:\n{self.log_tail()}")
        except BaseException:
            self.stop()
            raise

    def _spawn(self, port: int, env: dict) -> None:
        self._log = open(self.root / "server.log", "ab")
        group = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
                 if os.name == "nt" else {"start_new_session": True})
        self._process = subprocess.Popen(self._command(port), cwd=str(self.root), env=env, stdin=subprocess.DEVNULL,
                                         stdout=self._log, stderr=subprocess.STDOUT, **group)

    def _wait_ready(self, base_url: str) -> bool:
        """True once GET /health answers 200, False when the process has exited."""
        deadline = time.monotonic() + READY_TIMEOUT_S
        with httpx.Client(timeout=5, trust_env=False) as client:
            while time.monotonic() < deadline:
                if self._process.poll() is not None:
                    return False
                try:
                    if client.get(base_url + "/health").status_code == 200:
                        return True
                except httpx.HTTPError:
                    pass
                time.sleep(0.2)
        raise TimeoutError(f"the server was not ready after {READY_TIMEOUT_S:.0f} s:\n{self.log_tail()}")

    def log_tail(self, size: int = 4000) -> str:
        try:
            return (self.root / "server.log").read_bytes()[-size:].decode("utf-8", errors="replace")
        except OSError:
            return "(no log)"

    def _kill_tree(self) -> None:
        """Stop the process we started and its children, by PID. Never by name."""
        process, self._process = self._process, None
        if process is not None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
            else:
                # The Rust server gives Python a group of its own, so the group of the server is not all of it.
                try:
                    tree = psutil.Process(process.pid).children(recursive=True)
                except psutil.NoSuchProcess:
                    tree = []
                try:
                    os.killpg(process.pid, signal.SIGKILL)   # its own session, so its own group
                except ProcessLookupError:
                    pass
                for child in tree:
                    try:
                        child.kill()
                    except psutil.NoSuchProcess:
                        pass
                _wait_gone(tree)
            if process.poll() is None:
                process.kill()
            process.wait(timeout=STOP_TIMEOUT_S)
        if self._log is not None:
            self._log.close()
            self._log = None

    def stop(self) -> None:
        self._kill_tree()
        if not self._keep_root:
            remove_root(self.root)
        atexit.unregister(self.stop)


@dataclass(frozen=True)
class RawResponse:
    status: int
    headers: dict
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


def raw_request(server: Server, method: str, target: str, headers: dict | None = None, host: str | None = None,
                body: bytes | None = None, source: str | None = None) -> RawResponse:
    """One request whose target and Host go out exactly as given. httpx tidies "/../" away, an attacker does not.

    `source` is the address of this machine the call is made from."""
    url = urlsplit(server.base_url)
    kind = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    connection = kind(url.hostname, url.port, timeout=HTTP_TIMEOUT_S, source_address=_bind(source))
    try:
        connection.putrequest(method, target, skip_host=True, skip_accept_encoding=True)
        connection.putheader("Host", url.netloc if host is None else host)
        for name, value in (headers or {}).items():
            connection.putheader(name, value)
        if body is not None:
            connection.putheader("Content-Length", str(len(body)))
        connection.endheaders(body)
        response = connection.getresponse()
        return RawResponse(response.status, {k.lower(): v for k, v in response.getheaders()}, response.read())
    finally:
        connection.close()


def raw_exchange(server: Server, request: bytes, source: str | None = None) -> RawResponse:
    """Send these exact bytes and read one answer: for requests no client library agrees to write."""
    url = urlsplit(server.base_url)
    with socket.create_connection((url.hostname, url.port), HTTP_TIMEOUT_S, _bind(source)) as connection:
        connection.sendall(request)
        response = http.client.HTTPResponse(connection, method=request.split(b" ", 1)[0].decode("ascii"))
        response.begin()
        return RawResponse(response.status, {k.lower(): v for k, v in response.getheaders()}, response.read())


def _bind(source: str | None) -> tuple | None:
    return (source, 0) if source else None


def neighbour_can_call(server: Server) -> bool:
    """False on a system without 127.0.0.2 (macOS), or for a server that is not reached over IPv4 loopback."""
    url = urlsplit(server.base_url)
    try:
        socket.create_connection((url.hostname, url.port), 5, _bind(NEIGHBOUR)).close()
    except OSError:
        return False
    return True


def websocket_refusal(server: Server, path: str, headers: dict | None = None, origin: str | None = None,
                      source: str | None = None) -> int | None:
    """The HTTP status that refused the handshake, or None when the socket opened.

    A socket that opens and closes again without a word also counts as open: the handshake is the contract."""
    url = "ws" + server.base_url[len("http"):] + path
    try:
        with ws_connect(url, additional_headers=headers or {}, origin=origin, open_timeout=WS_TIMEOUT_S,
                        close_timeout=1, compression=None, source_address=_bind(source)):
            return None
    except InvalidStatus as refused:
        return refused.response.status_code
    except ConnectionClosed:
        return None
