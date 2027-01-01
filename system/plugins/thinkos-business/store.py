"""The one file that says who may use what: people, teams and their grants.

Only the server writes it (secret_guard keeps the engines away, copies and staged files included).
- A missing file is the empty store.
- A file that cannot be read, is malformed or has an unknown version raises Unreadable: nothing is guessed from it and
  nothing is written over it, so the records in it stay for the owner to recover.
- Every write bumps `rev`, keeps the five previous files (.1 newest, .5 oldest) and replaces the file atomically.
- One server process writes it. A change made on disk by hand is noticed by the next read.
"""
import copy
import json
import math
import os
import threading
from pathlib import Path
from typing import Callable, Optional

from private_files import staged_bytes

FILE_NAME = ".business_people.json"
VERSION = 1
COPIES = 5

_locks: dict = {}
_locks_guard = threading.Lock()


class Conflict(Exception):
    """The caller read an older `rev` than the file has now. Nothing was written."""


class Unreadable(Exception):
    """The file is there but cannot be trusted. Nothing is written over it."""


def _empty() -> dict:
    return {"version": VERSION, "rev": 0, "default_spend_usd": 1.0, "company_brain": "", "people": {}, "teams": {}}


def _lock_for(path: Path) -> threading.RLock:
    key = os.path.normcase(os.path.abspath(path))
    with _locks_guard:
        return _locks.setdefault(key, threading.RLock())


def _check_numbers(value) -> None:
    if isinstance(value, dict):
        for item in value.values():
            _check_numbers(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _check_numbers(item)
    elif isinstance(value, float) and not (math.isfinite(value) and value >= 0):
        raise ValueError("a number must be finite and not negative")
    elif isinstance(value, int) and value < 0:
        raise ValueError("a number must not be negative")


def _check_shape(data) -> None:
    """The outer shape only. What the entries mean is for the code that uses them."""
    if not isinstance(data, dict):
        raise ValueError("the document is not an object")
    if type(data.get("version")) is not int or data["version"] != VERSION:
        raise ValueError("unknown version")
    for key in ("people", "teams"):
        if not isinstance(data.get(key), dict):
            raise ValueError(f"{key} is not an object")
    _check_numbers(data)


def _parse(raw: bytes) -> dict:
    try:
        data = json.loads(raw.decode("utf-8-sig"))
        _check_shape(data)
        if type(data.get("rev", 0)) is not int:
            raise ValueError("rev is not a whole number")
    except (ValueError, RecursionError) as e:
        raise Unreadable(f"{FILE_NAME}: {e}") from e
    return {**_empty(), **data}


def _stage_private(tmp: Path) -> None:
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass    # a volume without POSIX permissions


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = _lock_for(self.path)
        self._cached = None    # (signature of the file, its document)

    def _signature(self):
        """None when there is no file."""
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

    def read(self) -> dict:
        """A copy of the document: changing it changes nothing here. Costs one stat while the file is unchanged."""
        with self._lock:
            signature = self._signature()
            if signature is None:
                return _empty()
            if self._cached is None or self._cached[0] != signature:
                self._cached = (signature, self._load()[0])
            return copy.deepcopy(self._cached[1])

    def healthy(self) -> bool:
        try:
            self.read()
        except Unreadable:
            return False
        return True

    def change(self, edit: Callable[[dict], dict], rev: Optional[int] = None) -> dict:
        """Write what `edit` makes of the document and return it. `rev` is the revision the caller read: when the file
        has moved on, Conflict. An edit that raises, or returns a document of the wrong shape, changes nothing."""
        with self._lock:
            current, raw = self._load()
            if rev is not None and rev != current["rev"]:
                raise Conflict(f"the file is at rev {current['rev']}, not {rev}")
            next_rev = current["rev"] + 1
            edited = edit(current)    # `current` was parsed for this call, so the edit may do what it likes with it
            _check_shape(edited)
            body = json.dumps({**edited, "rev": next_rev}, ensure_ascii=False, indent=1,
                              allow_nan=False).encode("utf-8")
            self._write(body, raw)
            return json.loads(body)

    def _write(self, body: bytes, previous: Optional[bytes]) -> None:
        # The new file is staged first: with a full disk the write stops before any copy has moved.
        with staged_bytes(self.path, body, sync=True) as tmp:
            _stage_private(tmp)
            if previous is not None:
                self._keep_copy(previous)
            os.replace(tmp, self.path)
        self._cached = None

    def _copy_path(self, number: int) -> Path:
        return self.path.with_name(f"{self.path.name}.{number}")

    def _keep_copy(self, previous: bytes) -> None:
        """Shift .1 to .4 one place older and put the file being replaced in .1. Any failure stops the write."""
        newest = self._copy_path(1)
        with staged_bytes(newest, previous, sync=True) as tmp:
            _stage_private(tmp)
            for number in range(COPIES - 1, 0, -1):
                try:
                    os.replace(self._copy_path(number), self._copy_path(number + 1))
                except FileNotFoundError:
                    pass
            os.replace(tmp, newest)
