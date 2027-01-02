"""Opens ThinkOS in a window of its own: what the Desktop and Start menu shortcuts of Windows run.

    .venv\\Scripts\\pythonw.exe server\\open_app.py

A server that runs, or is still starting, is never started again: that would end its background jobs. Only the window
opens. Otherwise the server is started without a console window, as start-javis.vbs does, and the window opens once it answers.

pythonw.exe has no console, so whatever goes wrong is told in a message box.

This is Python and not a script for Windows Script Host: one that asks the network, starts hidden programs and puts
commands together at run time looks like malware to an antivirus program, and was deleted from people's computers.
"""
from __future__ import annotations

import http.client
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import env_file
import file_lock
import launch
import winproc

SERVER = Path(os.path.abspath(__file__)).parent    # not resolve(): stop-javis.ps1 looks for the path as it was given
ROOT = SERVER.parent
TURN = SERVER / "open-app.lock"   # held by the click that starts the server
BOOT_S = 45                       # for a server that somebody else started
START_S = 90                      # for the one started here
FREE_S = 5                        # until Windows lets go of the port of a server that was stopped
PAUSE_S = 0.5
LOGS_KEPT = 5
# Edge comes with Windows 10 and 11. Both open a page with --app= as a window without an address bar.
BROWSERS = (("ProgramFiles(x86)", r"Microsoft\Edge\Application\msedge.exe"),
            ("ProgramFiles", r"Microsoft\Edge\Application\msedge.exe"),
            ("ProgramFiles", r"Google\Chrome\Application\chrome.exe"),
            ("LocalAppData", r"Google\Chrome\Application\chrome.exe"))


class Problem(Exception):
    """Something the person has to know, in words for them."""


def main() -> int:
    try:
        _open()
        return 0
    except Problem as problem:
        _tell(str(problem))
    except Exception as exc:  # noqa: BLE001 - without a console nobody would ever see it
        _tell(f"ThinkOS chưa mở được. / ThinkOS could not be opened.\n\n{type(exc).__name__}: {exc}")
    return 1


def _open() -> None:
    port = _port()
    if not _answers(port, "/health"):
        if file_lock.take(TURN).state == file_lock.BUSY:
            return      # an earlier click is starting the server and opens the window
        try:
            _bring_up(port)
        finally:
            file_lock.release(TURN)
    _show(f"http://127.0.0.1:{port}")


def _port() -> int:
    return int(launch.Settings().get("JAVIS_PORT", "7787"))


def _bring_up(port: int) -> None:
    # thinkos-server answers /healthz from its first moment, /health only once Python is ready behind it.
    if _answers(port, "/healthz") or _server_runs():
        if _wait(lambda: _answers(port, "/health"), BOOT_S) or _answers(port, "/healthz"):
            return
    _stop_leftovers()      # of this folder only, as one that hangs
    if not _wait(lambda: not _in_use(port), FREE_S):
        raise Problem(f"Cổng {port} đang do một chương trình khác dùng, nên ThinkOS chưa chạy được. Tắt chương trình đó, "
                      "hoặc đặt JAVIS_PORT bằng một số khác trong tệp .env của ThinkOS.\n\n"
                      f"Another program uses port {port}, so ThinkOS cannot start. Close that program, or set JAVIS_PORT to "
                      "another number in the .env file of ThinkOS.")
    server = _start_server()
    _wait(lambda: _answers(port, "/health") or server.poll() is not None, START_S)
    if not _answers(port, "/health") and not _answers(port, "/healthz"):
        raise Problem("ThinkOS chưa trả lời. Chờ một phút rồi mở lại. Nếu vẫn vậy, xem lý do trong tệp:\n"
                      "ThinkOS does not answer yet. Wait a minute and open it again. If that does not help, this file "
                      f"tells why:\n\n{SERVER / 'javis.log'}")


def _answers(port: int, path: str) -> bool:
    """Whether ThinkOS answers there, and not some other program that has a page for every address."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        connection.request("GET", path)
        answer = connection.getresponse()
        said = json.loads(answer.read()) if answer.status == 200 else None
        return isinstance(said, dict) and said.get("status") == "ok"
    except (OSError, http.client.HTTPException, ValueError):
        return False
    finally:
        connection.close()


def _server_runs() -> bool:
    """A server holds its data folder (server_lock.py) long before it answers."""
    named = (os.environ.get("JAVIS_STATE_DIR"), env_file.read().get("JAVIS_STATE_DIR"))
    return any(_held(Path(folder) / "server.lock") for folder in {str(SERVER), *filter(None, named)})


def _held(path: Path) -> bool:
    if not path.is_file():
        return False
    state = file_lock.take(path).state
    if state == file_lock.TAKEN:
        file_lock.release(path)
    return state == file_lock.BUSY


def _in_use(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def _wait(is_done, seconds: float) -> bool:
    until = time.monotonic() + seconds
    while not is_done():
        if time.monotonic() >= until:
            return False
        time.sleep(PAUSE_S)
    return True


def _stop_leftovers() -> None:
    with open(SERVER / "stop-last.log", "wb") as log:
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "stop-javis.ps1")],
                       cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                       creationflags=winproc.no_window())


def _start_server() -> subprocess.Popen:
    """The server outlives this process. It gets a console that is never shown, for the programs it starts itself."""
    _keep_old_logs()
    python = Path(sys.executable).with_name("python.exe")
    with open(SERVER / "javis.log", "wb") as log:
        return subprocess.Popen([str(python), f"{ROOT}\\server/launch.py"], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
                                stderr=subprocess.STDOUT, creationflags=winproc.no_window())


def _keep_old_logs() -> None:
    """javis.log becomes javis-1.log, and so on. The oldest one goes."""
    names = ["javis.log", *(f"javis-{number}.log" for number in range(1, LOGS_KEPT + 1))]
    if not (SERVER / names[0]).exists():
        return
    for newer, older in reversed(list(zip(names, names[1:]))):
        try:
            os.replace(SERVER / newer, SERVER / older)
        except OSError:
            pass      # missing, or open in another program: an old log is not worth a server that does not start


def _show(url: str) -> None:
    for base, rest in BROWSERS:
        browser = Path(os.environ.get(base, ""), *rest.split("\\"))
        if os.environ.get(base) and browser.is_file():
            subprocess.Popen([str(browser), f"--app={url}"], creationflags=winproc.no_window())
            return
    try:
        os.startfile(url)      # the default browser
    except OSError as exc:
        raise Problem("ThinkOS đang chạy nhưng máy không mở được trình duyệt. Hãy tự mở địa chỉ này:\n"
                      f"ThinkOS runs, but no browser could be opened. Open this address yourself:\n\n{url}") from exc


def _tell(text: str) -> None:
    if os.name != "nt":
        print(text, file=sys.stderr)
        return
    import ctypes
    information, in_front = 0x40, 0x10000
    ctypes.windll.user32.MessageBoxW(None, text, "ThinkOS", information | in_front)


if __name__ == "__main__":
    sys.exit(main())
