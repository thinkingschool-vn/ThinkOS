"""The one file that says who may use what: people, teams and their grants.

Only the server writes it (secret_guard keeps the engines away, copies and staged files included).
- A missing file is the empty store.
- A file that cannot be read, is malformed or has an unknown version raises Unreadable: nothing is guessed from it and
  nothing is written over it, so the records in it stay for the owner to recover.
- read() gives one read-only view per load (mappings and tuples), cheap enough for every permission question.
  plain(view) makes an ordinary copy of it, for a JSON answer.
- Every write bumps `rev`, keeps the five previous files (.1 newest, .5 oldest) and replaces the file atomically. A
  quiet one (change) does neither of the first two.
- hold(edit) is for what must be true at once although it may not be possible to write it: read() shows it from then on
  and the next change that succeeds writes it. It is kept in memory only.
- Nobody who reads waits for a write: until it is done, read() answers from the document before it.
- `finish(before, after)` of Store() sees every write last, whatever made it, and gives what is written.
- One server process writes it. A change made on disk by hand is noticed by the next read.
"""
import json
import math
import os
import threading
import time
from pathlib import Path
from types import MappingProxyType
from typing import Callable, Mapping, Optional

from private_files import staged_bytes

FILE_NAME = ".business_people.json"
VERSION = 1
COPIES = 5
UNLIMITED = "unlimited"
MAX_DEPTH = 64                       # the real document is about six deep
RETRY_DELAYS = (0.02, 0.05, 0.1)     # seconds; another program holding the file open usually lets go at once

_locks: dict = {}
_locks_guard = threading.Lock()
_editing = threading.local()         # the paths this thread is inside change() of


class Conflict(Exception):
    """The caller read an older `rev` than the file has now. Nothing was written."""


class Unreadable(Exception):
    """The file is there but cannot be trusted. Nothing is written over it."""


def _optional() -> dict:
    """The keys a document may leave out, with what they then mean."""
    return {"rev": 0, "default_spend_usd": 1.0, "company_brain": ""}


def _empty() -> dict:
    return {"version": VERSION, **_optional(), "people": {}, "teams": {}}


def plain(value):
    """An ordinary, mutable copy (dicts and lists) of a view from read(), or of any part of it."""
    if isinstance(value, Mapping):
        return {key: plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(item) for item in value]
    return value


def _freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value


def _lock_for(key: str) -> threading.RLock:
    with _locks_guard:
        return _locks.setdefault(key, threading.RLock())


def _check_values(value, depth: int = 0) -> None:
    """Every number in the document is finite and not negative, and nothing is nested without end."""
    if depth > MAX_DEPTH:
        raise ValueError("the document is nested too deeply")
    if isinstance(value, dict):
        for item in value.values():
            _check_values(item, depth + 1)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _check_values(item, depth + 1)
    elif isinstance(value, float) and not (math.isfinite(value) and value >= 0):
        raise ValueError("a number must be finite and not negative")
    elif isinstance(value, int) and value < 0:
        raise ValueError("a number must not be negative")


def _complete(data) -> dict:
    """The document as it is kept, read and written: optional keys filled in, and what the store owns checked. What is
    inside a person or a team is for the code that uses them."""
    if not isinstance(data, dict):
        raise ValueError("the document is not an object")
    data = {**_optional(), **data}
    if type(data.get("version")) is not int or data["version"] != VERSION:
        raise ValueError("unknown version")
    if type(data["rev"]) is not int:
        raise ValueError("rev is not a whole number")
    spend = data["default_spend_usd"]
    if type(spend) not in (int, float) and spend != UNLIMITED:
        raise ValueError(f'default_spend_usd is neither a number nor "{UNLIMITED}"')
    if not isinstance(data["company_brain"], str):
        raise ValueError("company_brain is not text")
    for key in ("people", "teams"):
        entries = data.get(key)
        if not isinstance(entries, dict):
            raise ValueError(f"{key} is not an object")
        for name, entry in entries.items():
            if not isinstance(name, str) or not name:
                raise ValueError(f"an id in {key} is empty or not text")
            if not isinstance(entry, dict):
                raise ValueError(f"an entry of {key} is not an object")
    _check_values(data)
    return data


def _parse(raw: bytes) -> dict:
    try:
        return _complete(json.loads(raw.decode("utf-8-sig")))
    except (ValueError, RecursionError) as e:
        raise Unreadable(f"{FILE_NAME}: {e}") from e


def _keep_private(tmp: Path) -> None:
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass    # a volume without POSIX permissions


def _replace_held(source: Path, target: Path) -> None:
    """os.replace, tried again for a moment when the target is held open (Windows refuses the replace then)."""
    for delay in RETRY_DELAYS:
        try:
            os.replace(source, target)
            return
        except PermissionError:
            time.sleep(delay)
    os.replace(source, target)


class Store:
    def __init__(self, path: Path, finish: Optional[Callable[[Mapping, dict], dict]] = None):
        self.path = Path(path)
        self._finish = finish or (lambda _before, after: after)
        self._key = os.path.normcase(os.path.abspath(self.path))
        self._lock = _lock_for(self._key)
        # The fields below are read and set under _view_lock, which is never held during a write (_lock is).
        self._view_lock = threading.Lock()
        self._cached = None    # (signature of the file, its view or None, why there is no view)
        self._held: tuple = ()    # the edits of hold() not written yet, oldest first
        self._writing = False     # the file is being replaced: _cached is the answer and the file is left alone

    def _signature(self):
        """None when there is no file. The inode (the file id on Windows) tells a swapped file of the same size and
        timestamp apart."""
        try:
            st = self.path.stat()
        except FileNotFoundError:
            return None
        except OSError as e:
            raise Unreadable(f"{FILE_NAME}: {e}") from e
        return st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino

    def _load(self) -> tuple:
        """(document, its bytes on disk or None)."""
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return _empty(), None
        except OSError as e:
            raise Unreadable(f"{FILE_NAME}: {e}") from e
        return _parse(raw), raw

    def read(self) -> Mapping:
        """The document as a read-only view, the same object until the file changes. Costs one stat meanwhile, for a
        broken file too. A file that could not be opened is tried again on the next call."""
        with self._view_lock:
            if not self._writing:
                signature = self._signature()
                if self._cached is None or self._cached[0] != signature:
                    self._cached = self._view(signature)
            _, view, broken = self._cached
            if broken:
                raise Unreadable(broken)
            return view

    def _view(self, signature) -> tuple:
        if signature is None:
            return signature, _freeze(self._with_held(_empty())), ""
        try:
            return signature, _freeze(self._with_held(self._load()[0])), ""
        except Unreadable as e:
            if isinstance(e.__cause__, OSError):
                raise    # not about the contents: nothing to remember
            return signature, None, str(e)

    def _with_held(self, data: Mapping) -> Mapping:
        for edit in self._held:
            data = edit(data)
        return data

    def hold(self, edit: Callable[[Mapping], dict]) -> None:
        """Make `edit` true for every read() from now on; the next change() that succeeds writes it, before its own
        edit. `edit` must change nothing in place, do nothing when there is nothing left to do, and never raise."""
        with self._view_lock:
            self._held = (*self._held, edit)
            self._cached = (None, _freeze(edit(self._cached[1])), "") if self._writing else None

    def healthy(self) -> bool:
        try:
            self.read()
        except Unreadable:
            return False
        return True

    def change(self, edit: Callable[[dict], dict], rev: Optional[int] = None, quiet: bool = False) -> dict:
        """Write what `edit` makes of the document and return it, as plain data. `edit` gets a copy it may do what it
        likes with. `rev` is the revision the caller read: when the file has moved on, Conflict. An edit that raises, or
        returns a document of the wrong shape (ValueError), changes nothing. Calling change() from inside an edit raises
        RuntimeError: the outer write would lose the inner one.

        `quiet`: a note that changes nobody's rights and that no page edits. It keeps `rev`, so nobody's open page goes
        stale for it, and leaves the previous files alone, so many notes do not push them out. Not so when an edit of
        hold() is written with it."""
        with self._lock:
            held = _editing.__dict__.setdefault("paths", set())
            if self._key in held:
                raise RuntimeError(f"change() of {FILE_NAME} called from inside an edit of it")
            held.add(self._key)
            try:
                return self._change(edit, rev, quiet)
            finally:
                held.discard(self._key)

    def _change(self, edit, rev, quiet) -> dict:
        current, raw = self._load()
        if rev is not None and rev != current["rev"]:
            raise Conflict(f"the file is at rev {current['rev']}, not {rev}")
        before = _freeze(current)               # a copy: `edit` may do what it likes with `current`
        with self._view_lock:
            taken, current = len(self._held), self._with_held(current)
        quiet = quiet and not taken
        next_rev = before["rev"] + (0 if quiet else 1)
        edited = edit(current)
        if isinstance(edited, dict):
            edited = {**edited, "rev": next_rev}    # the rev belongs to the store
        edited = _complete(self._finish(before, _complete(edited)))
        body = json.dumps(edited, ensure_ascii=False, indent=1, allow_nan=False).encode("utf-8")
        with self._view_lock:
            self._cached, self._writing = (None, _freeze(self._with_held(before)), ""), True
        written = 0
        try:
            self._write(body, None if quiet else raw)
            written = taken
        finally:
            with self._view_lock:
                self._held = self._held[written:]
                self._cached, self._writing = None, False    # the next read looks at the file
        return json.loads(body)

    def _write(self, body: bytes, previous: Optional[bytes]) -> None:
        # The new file is staged first: with a full disk the write stops before any copy has moved.
        with staged_bytes(self.path, body, sync=True) as tmp:
            _keep_private(tmp)
            if previous is not None:
                self._keep_copy(previous)
            _replace_held(tmp, self.path)

    def _copy_path(self, number: int) -> Path:
        return self.path.with_name(f"{self.path.name}.{number}")

    def _keep_copy(self, previous: bytes) -> None:
        """Put the file about to be replaced in .1, moving the older copies one place on. Any failure stops the write.

        Nothing moves when .1 already holds it (an earlier write got this far and then failed), and only the copies up
        to the first free place move, so a write that keeps failing does not push the older ones out."""
        newest = self._copy_path(1)
        try:
            if newest.read_bytes() == previous:
                return
        except FileNotFoundError:
            pass
        free = next((n for n in range(1, COPIES + 1) if not self._copy_path(n).exists()), COPIES)
        with staged_bytes(newest, previous, sync=True) as tmp:
            _keep_private(tmp)
            for number in range(free - 1, 0, -1):
                os.replace(self._copy_path(number), self._copy_path(number + 1))
            os.replace(tmp, newest)
