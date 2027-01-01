"""The brains in which work may start by itself on this server (docs/dev/rust/dot-5-dac-ta.md, section 2).

Reminders, loops, Kanban jobs and nudges lie in the folder of their brain, and such a folder can come from anywhere: a
copy, a backup, the GitHub sync. So each server keeps one list in its own state folder, STATE_DIR/accepted_brains.json:

    {"version": 1, "seeded": true, "brains": ["Shop"], "outside": ["/abs/path"], "told": ["Old shop"]}

`brains` are folders of BRAINS_DIR by name, so that it can move; `outside` are others by their path; `told` are the
waiting ones that the owner has heard of. Nothing in a brain or in BRAINS_DIR adds to it. What does:

- `seed`, at the first start with this list on a state folder that a server has used before: every brain there is;
- the app, when it makes or imports a brain;
- the owner, with the button on the Tasks page (POST /brains/allow-background).

The GitHub sync takes a brain off when it brings work from elsewhere into one that had none (`withdraw`). This process
alone writes the file, so it is read once. When it cannot be read or is gone nothing is accepted, and the owner is told.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import unicodedata
from pathlib import Path
from typing import Callable, Iterable, Optional

import damaged_store
import kept
import localefmt
import replace_file
import server_lock

NAME = "accepted_brains.json"
MARK = "accepted_brains.made"       # beside it: there was a list once
VERSION = 1
# Only a server writes these, and after it has read this list. settings.json also comes from the setup.
_USED_BEFORE = ("kanban.sqlite3", "conversations.db", "loop_config.json")
READ_AGAIN_S = 30
_LISTS = ("brains", "outside", "told")


def _fold(name: str) -> str:
    """Two spellings of one folder are one name: its case on Windows, and how its accents are composed."""
    return unicodedata.normalize("NFC", os.path.normcase(name))


def _has(names: Iterable, name: str) -> bool:
    return _fold(name) in map(_fold, names)


def _without(names: Iterable, name: str) -> list:
    return [one for one in names if _fold(one) != _fold(name)]


def _is_list(data) -> bool:
    return isinstance(data, dict) and all(
        isinstance(data.get(name, []), list) and all(isinstance(one, str) for one in data.get(name, [])) for name in _LISTS)


class AcceptedBrains:
    def __init__(self, state_dir, brains_dir: Callable[[], str]):
        self._path, self._mark, self._brains_dir = Path(state_dir) / NAME, Path(state_dir) / MARK, brains_dir
        self._lock = threading.RLock()
        self._data = {name: [] for name in _LISTS}
        self._is_read, self._read_at, self._said = False, 0.0, ""
        self.needs_seed = False

    # ---- the file ----

    def open(self, is_server: bool = True) -> None:
        """Once, before anything else writes to the state folder. A tool or a test that only loads main.py leaves no file."""
        has_file = self._path.exists()
        used = not has_file and any((self._path.parent / name).exists() for name in _USED_BEFORE)
        had_list = self._mark.exists() or any(self._path.parent.glob(f"{NAME}.damaged-*"))
        self._read(patient=True)
        if has_file or not self._is_read:
            if is_server and self._is_read and not self.needs_seed:
                self._leave_mark()
            return
        self.needs_seed = used and not had_list
        if is_server and not self.needs_seed:
            self._save_or_say()
            if had_list:
                self._say("is gone, so nothing starts by itself until the owner allows it again")
                damaged_store.say(localefmt.chu(
                    "⚠ Danh sách bộ não được phép tự chạy việc đã mất. Nhắc hẹn, vòng lặp và việc nền đang chờ: mở trang Việc "
                    "và bấm Cho phép tự chạy ở từng bộ não.",
                    "⚠ The list of brains that may run work by themselves is gone. Reminders, loops and background jobs wait: "
                    "open the Tasks page and press Allow automatic runs for each brain."))

    def _leave_mark(self) -> None:
        if not self._mark.exists():
            try:
                self._mark.write_text("", encoding="utf-8")
            except OSError as exc:
                self._say(f"gets no mark beside it: {exc}")

    def _read(self, patient: bool = False) -> None:
        """A file that looks half written is looked at again, for as long as damaged_store.py needs to be sure."""
        self._read_at = time.monotonic()
        give_up = self._read_at + damaged_store.WRITTEN_WITHIN_S + 2
        while True:
            try:
                data, damaged = damaged_store.read(self._path, _is_list)
                break
            except damaged_store.HalfWritten:
                if not patient or time.monotonic() > give_up:
                    return
                time.sleep(0.25)
            except OSError as exc:
                if self._say(f"cannot be read, so nothing starts by itself: {exc}"):
                    damaged_store.say(localefmt.chu(
                        "⚠ ThinkOS chưa đọc được danh sách bộ não được phép tự chạy việc, nên nhắc hẹn, vòng lặp và việc "
                        "nền đang chờ. ThinkOS thử lại mỗi 30 giây.",
                        "⚠ ThinkOS cannot read the list of brains that may run work by themselves, so reminders, loops and "
                        "background jobs wait. ThinkOS tries again every 30 seconds."))
                return
        self._data = {name: list((data or {}).get(name, [])) for name in _LISTS}
        self._is_read = True
        self.needs_seed = (data or {}).get("seeded") is False
        if damaged:
            self._save_or_say()

    def _save(self, data: dict) -> None:
        """OSError when the file cannot be written: then nothing has changed."""
        text = json.dumps({"version": VERSION, "seeded": not self.needs_seed, **data}, ensure_ascii=False, indent=1) + "\n"
        beside = self._path.with_suffix(".tmp")
        beside.write_text(text, encoding="utf-8")
        replace_file.replace(beside, self._path)
        self._data = data
        if not self.needs_seed:
            self._leave_mark()

    def _save_or_say(self) -> None:
        try:
            self._save(self._data)
        except OSError as exc:
            self._say(f"cannot be written: {exc}")

    def _say(self, what: str) -> bool:
        """One line for the log, and not the same one at every look."""
        if what == self._said:
            return False
        self._said = what
        print(f"[accepted-brains] {self._path} {what}", file=sys.stderr, flush=True)
        return True

    # ---- who is on it ----

    def _key(self, folder) -> tuple:
        """("brains", name) for an entry of BRAINS_DIR, also when that is a link to another place; ("outside", path)."""
        base, root = Path(self._brains_dir()), Path(folder)
        resolved = Path(kept.resolved(folder))
        if resolved.parent == Path(kept.resolved(base)):
            return "brains", resolved.name
        if kept.resolved(root.parent) == kept.resolved(base):
            return "brains", root.name
        for name in self._data["brains"]:
            if kept.resolved(base / name) == str(resolved):
                return "brains", name
        return "outside", str(resolved)

    def accepts(self, folder) -> bool:
        with self._lock:
            if not self._is_read and time.monotonic() - self._read_at >= READ_AGAIN_S:
                self._read()
            kind, name = self._key(folder)
            return self._is_read and _has(self._data[kind], name)

    def folders(self) -> list:
        """The accepted brains that are there."""
        with self._lock:
            if not self._is_read and time.monotonic() - self._read_at >= READ_AGAIN_S:
                self._read()
            names, outside = {_fold(name) for name in self._data["brains"]}, sorted(self._data["outside"])
        base = Path(self._brains_dir())
        try:
            inside = sorted(str(base / name) for name in os.listdir(base) if _fold(name) in names)
        except OSError:
            inside = []
        return [folder for folder in inside + outside if os.path.isdir(folder)]

    def _add(self, folders: Iterable) -> None:
        with self._lock:
            if not self._is_read:
                self._read()
            if not self._is_read:
                raise OSError(localefmt.chu("Chưa đọc được danh sách bộ não được phép tự chạy việc, hãy thử lại sau.",
                                            "The list of brains that may run work by themselves cannot be read yet, try "
                                            "again later."))
            data = {name: list(entries) for name, entries in self._data.items()}
            for folder in folders:
                kind, name = self._key(folder)
                if not _has(data[kind], name):
                    data[kind].append(name)
                data["told"] = _without(data["told"], name)
            if data != self._data:
                self._save(data)

    def seed(self, folders: Iterable, left_out: Iterable = ()) -> None:
        """Everything that ran before this list existed goes on. Without `needs_seed` it does nothing. While the folder of
        brains has nothing but what the app has just made (a disk that is not there yet), the next start does it again."""
        if not self.needs_seed:
            return
        with self._lock:
            folders = [folder for folder in folders if os.path.isdir(folder)]
            for folder in [*folders, *left_out]:
                kind, name = self._key(folder)
                if kind == "brains" and not _has(self._data[kind], name) and any(os.scandir(folder)):
                    self.needs_seed = False
            for kind, name in map(self._key, folders):
                if not _has(self._data[kind], name):
                    self._data[kind] = [*self._data[kind], name]
            self._save_or_say()         # without the file the next start does this again

    def accept(self, folder) -> None:
        """The owner said so. OSError when it cannot be written down."""
        self._add([folder])

    def made_here(self, folder) -> None:
        """The app is making or importing this brain. When that cannot be written down, the brain waits like any other."""
        try:
            self._add([folder])
        except OSError as exc:
            self._say(f"does not get {Path(folder).name}: {exc}")

    def forget(self, name: str) -> None:
        """A brain of BRAINS_DIR was deleted: another one of this name is not the same."""
        with self._lock:
            if not self._is_read:
                self._read()
            if self._is_read and self._drop(name):
                self._save_or_say()

    def withdraw(self, name: str) -> None:
        """It waits again from now on. OSError when that cannot be written down: then it would run after a restart."""
        with self._lock:
            if not self._is_read:
                raise OSError(f"{self._path.name} cannot be read")
            self._drop(name)
            self._save(self._data)

    def _drop(self, name: str) -> bool:
        before = self._data
        self._data = {**self._data, "brains": _without(self._data["brains"], name),
                      "told": _without(self._data["told"], name)}
        return self._data != before

    def has_name(self, name: str) -> bool:
        """Of a brain of BRAINS_DIR, which need not be there yet. Also when the list cannot be read: nobody knows then."""
        with self._lock:
            return not self._is_read or _has(self._data["brains"], name)

    def first_time_told(self, folder) -> bool:
        """True once for each brain that waits. Not when it was accepted a moment ago."""
        with self._lock:
            kind, name = self._key(folder)
            if not self._is_read or _has(self._data["told"], name) or _has(self._data[kind], name):
                return False
            self._data = {**self._data, "told": [*self._data["told"], name]}
            self._save_or_say()
            return True


current: Optional[AcceptedBrains] = None


def start(state_dir, brains_dir: Callable[[], str]) -> AcceptedBrains:
    """The list of this server, for main.py."""
    global current
    current = AcceptedBrains(state_dir, brains_dir)
    current.open(server_lock.is_server())
    return current


def forget(name: str) -> None:
    if current:
        current.forget(name)


def accepts_name(name: str) -> bool:
    return bool(current) and current.has_name(name)


def withdraw(name: str) -> None:
    if current:
        current.withdraw(name)


def waits(folder) -> str:
    """What to tell somebody who sets up work in this brain. Empty when it starts by itself, and outside a server."""
    if current is None or current.accepts(folder):
        return ""
    return localefmt.chu(
        "Bộ não này chưa được phép tự chạy việc trên máy này, nên việc đã lưu nhưng đang chờ. Vào trang Việc và bấm "
        "Cho phép tự chạy.",
        "This brain may not run work by itself on this machine yet, so the job is saved and waits. Open the Tasks page and "
        "press Allow automatic runs.")
