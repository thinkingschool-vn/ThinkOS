"""One server per state folder (docs/dev/rust/dot-5-dac-ta.md, section 2).

Two servers on one state folder would both run its jobs and overwrite each other's files. So a server takes
STATE_DIR/server.lock before anything else and holds it until it ends. port_guard.py only sees two servers on one port.

Taken by a real server start only: `python main.py` and `uvicorn main:app` (`claim`), and thinkos_bridge.py (`hold`).
Importing main from a test or a tool takes nothing.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import file_lock
import port_guard
import state_folder

NAME = "server.lock"
WAIT_S = 60        # the server before this one may still be stopping: systemd gives it 30 s, the updater 30 s
RETRY_S = 0.25
EXIT_CODE = 75     # "try again later" in sysexits.h; port_guard.py and uvicorn use 3, thinkos_bridge.py 1 and 2

_server = False


def state_dir() -> Path:
    """config.STATE_DIR, without importing config: that reads state files, which the old server may still be writing."""
    return Path(os.getenv("JAVIS_STATE_DIR", str(Path(__file__).parent)))


def is_server() -> bool:
    """True in a process that was started as the server."""
    return _server


def claim(argv=None) -> None:
    """For the top of main.py. May run twice: `python main.py` imports main again through uvicorn.

    Settles the state folder (state_folder.py) whoever imports main: this is the last moment before config reads it."""
    state_folder.settle()
    if port_guard.server_launch(sys.argv if argv is None else argv) is not None:
        hold()


def hold(stop=lambda: False) -> None:
    """Take the lock, or end this process. `stop` true while waiting: nobody wants this server any more."""
    global _server
    state_folder.settle()   # thinkos_bridge.py comes here without `claim`
    path = state_dir() / NAME
    deadline = time.monotonic() + WAIT_S
    while (got := _take(path)).state in (file_lock.BUSY, file_lock.FAILED):
        if stop():
            sys.exit(0)
        if time.monotonic() >= deadline:
            _say(_in_use(path) if got.state == file_lock.BUSY else _cannot_open(path, got.why))
            sys.exit(EXIT_CODE)
        time.sleep(RETRY_S)
    if got.state == file_lock.UNSUPPORTED:
        _say(f"cannot lock {path} ({got.why}). Make sure that only one ThinkOS server uses this folder.")
    _server = True


def _take(path: Path) -> file_lock.Got:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass   # the lock then says why
    return file_lock.take(path)


def _in_use(path: Path) -> str:
    pid = file_lock.holder(path)
    who = f" (PID {pid})" if pid else ""
    return (f"Một máy chủ ThinkOS khác{who} đang dùng thư mục dữ liệu {path.parent}, nên bản này dừng lại. / "
            f"Another ThinkOS server{who} already uses the data folder {path.parent}, so this one stops.")


def _cannot_open(path: Path, why: str) -> str:
    return (f"Không mở được tệp khoá {path} ({why}), nên không biết có máy chủ ThinkOS khác đang dùng thư mục này không. "
            f"Bản này dừng lại. / Cannot open the lock file {path}, so it is not known whether another ThinkOS server "
            "uses this folder. This one stops.")


def _say(text: str) -> None:
    print(f"[server-lock] {text}", file=sys.stderr, flush=True)
