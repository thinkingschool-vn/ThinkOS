"""A lock on a file that one process holds until it lets go or ends.

The operating system keeps it and lets go of it however the process ends, so nothing is left behind after a crash. Child
processes never hold it.

The file holds the number of the process, for people and for the scripts that stop a server. It is not deleted: that
would let a second process lock a new file of the same name.
"""
from __future__ import annotations

import errno
import os
import threading
from typing import NamedTuple, Optional

TAKEN = "taken"
BUSY = "busy"                  # another process holds it
UNSUPPORTED = "unsupported"    # this disk or folder has no locks, for anybody
FAILED = "failed"              # not known: the file could not be opened or the disk gave an error. Try again

# Windows refuses to read a locked byte, so the one it locks is far behind the number.
_LOCKED_BYTE = 1 << 30
# EACCES: what Windows and network shares on Linux say when another process has the lock.
_HELD_BY_ANOTHER = (errno.EAGAIN, errno.EWOULDBLOCK, errno.EACCES)
# What the lock call says where there are no locks. EBADF: a network share that locks only files open for writing.
_NO_LOCKS = (errno.ENOLCK, errno.ENOSYS, errno.EINVAL, errno.EBADF, errno.ENOTSUP, errno.EOPNOTSUPP)
_NO_WRITING = (errno.EACCES, errno.EPERM, errno.EROFS)


class Got(NamedTuple):
    state: str
    why: str = ""              # only when unsupported or failed


_held: dict = {}               # real path -> descriptor
_seen_busy: set = set()        # real paths that had a holder: there are locks on those disks
_guard = threading.Lock()


def take(path) -> Got:
    """Try once. Taking a lock this process already holds is TAKEN again."""
    key = _key(path)
    with _guard:
        if key in _held:
            return Got(TAKEN)
        try:
            descriptor = _open(path)
        except OSError as exc:
            return _no_answer(key, _can_never_hold(path, exc), exc)
        try:
            _lock(descriptor)
        except OSError as exc:
            os.close(descriptor)
            if exc.errno in _HELD_BY_ANOTHER:
                _seen_busy.add(key)
                return Got(BUSY)
            return _no_answer(key, exc.errno in _NO_LOCKS, exc)
        _held[key] = descriptor
        _write_pid(descriptor)
        return Got(TAKEN)


def release(path) -> None:
    """Let go. Nothing happens when this process does not hold it."""
    with _guard:
        descriptor = _held.pop(_key(path), None)
        if descriptor is not None:
            os.close(descriptor)


def holder(path) -> Optional[int]:
    """The process that took the lock last, None when the file does not say."""
    try:
        with open(path, "rb") as file:
            text = file.read(32).strip()
    except OSError:
        return None
    return int(text) if text.isdigit() else None


def _key(path) -> str:
    return os.path.normcase(os.path.realpath(path))


def _open(path) -> int:
    # os.open gives a descriptor that no started program inherits.
    try:
        return os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    except OSError as exc:
        if exc.errno not in _NO_WRITING:
            raise
    return os.open(path, os.O_RDONLY)   # a file of another user, or a read-only disk: it can be locked all the same


def _can_never_hold(path, exc: OSError) -> bool:
    """Nobody can hold this lock: a folder has its name, or there is no such file and it may not be made here."""
    if os.path.isdir(path):
        return True
    # _open tried to make the file first, so a missing one in a folder that is there means: no writing here.
    return exc.errno == errno.ENOENT and os.path.isdir(os.path.dirname(os.path.abspath(path)))


def _no_answer(key: str, unsupported: bool, exc: OSError) -> Got:
    """A lock that had a holder can be held: then an error is only an error."""
    return Got(UNSUPPORTED if unsupported and key not in _seen_busy else FAILED, str(exc))


def _lock(descriptor: int) -> None:
    if os.name == "nt":
        import msvcrt
        os.lseek(descriptor, _LOCKED_BYTE, os.SEEK_SET)
        msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _write_pid(descriptor: int) -> None:
    try:
        os.ftruncate(descriptor, 0)
        os.lseek(descriptor, 0, os.SEEK_SET)
        os.write(descriptor, b"%d\n" % os.getpid())
    except OSError:
        pass   # the lock holds without the number


def _forget() -> None:
    """In a forked child: its copy of the descriptor would keep the lock after the parent is gone."""
    global _guard
    _guard = threading.Lock()
    for descriptor in _held.values():
        os.close(descriptor)
    _held.clear()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_forget)
