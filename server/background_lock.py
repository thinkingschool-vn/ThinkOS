"""One server runs the schedules of a folder of brains (docs/dev/rust/dot-5-dac-ta.md, section 2).

Two servers with a state folder each can share their brains. Reminders, loops and the nudges for habits live in the
brains, so only the server that holds BRAINS_DIR/.thinkos-background.lock starts them by itself. A server whose owner
switched schedules off here lets go of the lock, so that another one can have it.

Kanban and team jobs are not meant: they live in the state folder of their server, which server_lock.py protects.
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path
from typing import Callable

import file_lock
import localefmt
import server_lock

NAME = ".thinkos-background.lock"
RETRY_S = 30       # main.py calls `follow` this often

_guard = threading.Lock()
_state = ""        # what the last try gave, "" when there was none or the lock was let go
_path = None
_told = ""         # the last thing said, so that it is said once


def may_run() -> bool:
    """The lock is ours, there are no locks on this disk, or this process is not a server."""
    return not server_lock.is_server() or _state in (file_lock.TAKEN, file_lock.UNSUPPORTED)


def follow(brains_dir, wanted: Callable[[], bool], busy: Callable[[], bool] = lambda: False) -> bool:
    """Take the lock while schedules are `wanted` here, let go of it when they are not. Something that runs at that
    moment (`busy`) ends first: the next server would start it again. Returns may_run()."""
    global _state, _path
    if server_lock.is_server():
        with _guard:
            _path = Path(brains_dir) / NAME
            if wanted():
                got = file_lock.take(_path)
                _state = got.state
                _say(got, brains_dir)
            elif not busy():
                file_lock.release(_path)
                _state = ""
    return may_run()


def why() -> str:
    """Why schedules that are switched on here do not run, for the owner. Empty when they may."""
    if may_run() or not _state:
        return ""
    if _state == file_lock.FAILED:
        return localefmt.chu(
            "Chưa mở được tệp khoá trong thư mục bộ não, nên lịch tự động chưa chạy trên máy này. ThinkOS thử lại "
            "mỗi 30 giây.",
            "The lock file in the brains folder cannot be opened yet, so scheduled jobs do not run on this machine. "
            "ThinkOS tries again every 30 seconds.")
    pid = file_lock.holder(_path)
    who = f" (PID {pid})" if pid else ""
    return localefmt.chu(
        f"Một máy chủ ThinkOS khác{who} dùng chung các bộ não này và đang chạy lịch tự động. Khi máy chủ đó tắt hoặc "
        "tắt lịch, máy này sẽ tự chạy tiếp.",
        f"Another ThinkOS server{who} shares these brains and runs the scheduled jobs. Once it stops or turns them "
        "off, this one takes over by itself.")


def _say(got: file_lock.Got, brains_dir) -> None:
    global _told
    text = {
        file_lock.TAKEN: "",
        file_lock.BUSY: f"another ThinkOS server runs the schedules of {brains_dir}; this one waits.",
        file_lock.FAILED: f"cannot open {_path} ({got.why}). Schedules wait; tried again every {RETRY_S} s.",
        file_lock.UNSUPPORTED: f"cannot lock {_path} ({got.why}). Schedules run; make sure no other server uses these "
                               "brains.",
    }[got.state]
    if not text and _told:
        text = f"this server runs the schedules of {brains_dir} now."
    if text != _told and (text or _told):
        print(f"[background-lock] {text}", file=sys.stderr, flush=True)
    _told = "" if got.state == file_lock.TAKEN else text
