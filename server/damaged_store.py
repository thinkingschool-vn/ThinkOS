"""The JSON files that schedules live in: one that cannot be read is put aside, never overwritten.

    docs/dev/rust/dot-5-dac-ta.md, section 5

reminders.json and loop-state.json are in the brain, where git, people and assistants write too. A conflict marker or a
half written file used to be read as empty, and the next save wrote that emptiness over everything. Now the damaged file
is renamed beside the original, the owner is told once, and the work goes on with a new file. Somebody may be writing it
at this very moment, so it only counts as damaged when it is still the same, and still bad, a little later.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Callable

import localefmt

# Windows refuses to open or rename a file for the moment in which another thread or program has it open. For writing,
# replace_file.py waits.
TRIES = 5
PAUSE_S = 0.02
WRITTEN_WITHIN_S = 2        # a bad file that stays the same for so long is not being written any more

_moving = threading.Lock()
_untold: list = []          # (brain folder, name of the damaged copy) or a text, until `tell` has reported it
_suspects: dict = {}        # file -> (hash of its bad content, since when), guarded by _moving


class HalfWritten(OSError):
    """The content is bad, and it is too early to say that it stays so."""


def _patiently(action: Callable):
    for left in reversed(range(TRIES)):
        try:
            return action()
        except PermissionError:
            if not left:
                raise
            time.sleep(PAUSE_S)


def read(path: Path, is_good: Callable[[object], bool]) -> tuple:
    """(data, damaged): the content, None when there is no such file or it was damaged and is now put aside. OSError when
    it cannot be read or moved, or may be half written: the caller must not write over it."""
    data, bad = _parse(path, is_good)
    if bad is None and str(path) not in _suspects:
        return data, False
    with _moving:                       # another thread may have moved it, and a new one may be there
        data, bad = _parse(path, is_good)
        if bad is None:
            _suspects.pop(str(path), None)
            return data, False
        _wait_for_the_writer(path, bad)
        _put_aside(path)
        del _suspects[str(path)]
    return None, True


def peek(path: Path, is_good: Callable[[object], bool]):
    """The content, None when there is no such file. Never moves or writes: a damaged file raises HalfWritten and stays
    where it is, for the next `read` to deal with."""
    data, bad = _parse(path, is_good)
    if bad is not None:
        raise HalfWritten(f"{path.name} is half written or damaged")
    return data


def _wait_for_the_writer(path: Path, bad: bytes) -> None:
    now, content = time.monotonic(), hashlib.sha256(bad).digest()
    known, since = _suspects.get(str(path), (None, now))
    if known != content:
        since = now
        _suspects[str(path)] = content, since
    if known != content or now - since < WRITTEN_WITHIN_S:
        raise HalfWritten(localefmt.chu(f"{path.name} đang được ghi dở hoặc bị hỏng, hãy thử lại sau vài giây",
                                        f"{path.name} is half written or damaged, try again in a few seconds"))


def _parse(path: Path, is_good) -> tuple:
    """(data, None), or (None, the bytes) when they are not good."""
    try:
        raw = _patiently(path.read_bytes)
    except (FileNotFoundError, NotADirectoryError):
        return None, None
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        return None, raw
    return (data, None) if is_good(data) else (None, raw)


def _put_aside(path: Path) -> None:
    stamp = f"{path.name}.damaged-{localefmt.now().strftime('%Y%m%d-%H%M%S')}"
    aside, n = path.with_name(stamp), 1
    while aside.exists():
        n += 1
        aside = path.with_name(f"{stamp}-{n}")
    _patiently(lambda: os.replace(path, aside))
    _untold.append((str(path.parent.parent), aside.name))
    print(f"[schedules] {path} cannot be read, kept as {aside.name}", file=sys.stderr)


def say(text: str) -> None:
    """Something else about such a file, for the next `tell`."""
    _untold.append(text)


async def tell(notify: Callable) -> None:
    """Report every file put aside since the last call, each once. `notify(text)` is a coroutine function."""
    while _untold:
        one = _untold.pop(0)
        await notify(one if isinstance(one, str) else _message(*one))


def _message(brain: str, aside: str) -> str:
    if aside.startswith("accepted_brains"):
        return localefmt.chu(
            f"⚠ Danh sách bộ não được phép tự chạy việc bị hỏng. ThinkOS giữ bản hỏng ở {aside} trong thư mục dữ liệu. Nhắc "
            "hẹn, vòng lặp và việc nền đang chờ: mở trang Việc và bấm Cho phép tự chạy ở từng bộ não.",
            f"⚠ The list of brains that may run work by themselves is damaged. ThinkOS kept the damaged copy as {aside} in "
            "the data folder. Reminders, loops and background jobs wait: open the Tasks page and press Allow automatic runs "
            "for each brain.")
    name, folder = Path(brain).name, f"{Path(brain).name}/Javis"
    if aside.startswith("loop-state"):
        return localefmt.chu(
            f"⚠ Tệp trạng thái vòng lặp của bộ não '{name}' bị hỏng. ThinkOS giữ bản hỏng ở {folder}/{aside} và tạo tệp mới. "
            "Các vòng lặp của bộ não này chạy lại sau một chu kỳ.",
            f"⚠ The loop state file of the brain '{name}' is damaged. ThinkOS kept the damaged copy as {folder}/{aside} and "
            "started a new one. The loops of this brain run again after one interval.")
    return localefmt.chu(
        f"⚠ Tệp nhắc hẹn của bộ não '{name}' bị hỏng nên các nhắc hẹn trong đó chưa chạy được. ThinkOS giữ bản hỏng ở "
        f"{folder}/{aside}. Sửa tệp đó rồi đổi tên lại thành reminders.json, hoặc tạo lại các nhắc hẹn.",
        f"⚠ The reminder file of the brain '{name}' is damaged, so its reminders cannot run. ThinkOS kept the damaged copy "
        f"as {folder}/{aside}. Repair it and rename it back to reminders.json, or create the reminders again.")
