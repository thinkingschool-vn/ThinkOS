"""A copy of the data before an update: STATE_DIR/backup/<old version>-<time>/ (docs/dev/rust/dot-6-dac-ta.md, section 4).

    state/    the JSON files and databases of the state folder, and the key that encrypted values need
    state-2/  the same of a second data folder, which an install with JAVIS_STATE_DIR only in .env can have
    brains/   reminders.json and loop-state.json of every brain, below outside/ those of brains kept elsewhere

A file that cannot be copied stops the update, unless it is one that ThinkOS makes again or that belongs to a plugin: the
update goes on and names it.

Made while the server still runs, so a copy that fails costs nothing. Nothing restores it by itself: going back to an
older version leaves the data alone. It holds secrets: only the owner can read it, and git ignores it.

Standard library only, because updater.py uses it.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import time
import urllib.parse
from pathlib import Path

FOLDER = "backup"
KEEP = 3
LOCK_WAIT_S = 30
SPARE_BYTES = 200 * 1024 * 1024        # left free for the update itself
DATABASES = (".db", ".sqlite", ".sqlite3")
# Folders below the state folder with data of packs. The others hold programs, caches or copies of their own.
INSIDE = ("packs-state", "plugin-data")
KEY_FILE = ".secret_key"
BRAIN_FILES = ("reminders.json", "loop-state.json")
# A program that has one of these open does not stop an update.
OPTIONAL = re.compile(r"(^|/)plugin-data/|(^|[-_./])(cache|log|logs)([-_.][^/]*)?$", re.IGNORECASE)
_OURS = re.compile(r".+-\d{8}-\d{6}(-\d+)?")


class BackupError(Exception):
    """No copy could be made. The text is for the owner."""


def make(state_dir, brains_dir, old_version: str, other_state="", skipped=None) -> Path:
    """Copy the data and return the new folder. Raises BackupError, and then leaves nothing behind. The files that could
    be left out, and had to be, are added to the list `skipped`."""
    skipped = [] if skipped is None else skipped
    state, folder = Path(state_dir), Path(state_dir) / FOLDER
    wanted = _of_state(state, "state") + _of_brains(Path(brains_dir)) + _of_outside(state)
    if other_state and Path(other_state).is_dir() and not os.path.samefile(other_state, state):
        wanted += _of_state(Path(other_state), "state-2") + _of_outside(Path(other_state))
    try:
        _prepare(folder)
        _check_room(wanted, folder)
        target = _free_name(folder, re.sub(r"[^A-Za-z0-9._-]", "_", old_version or "").strip(".") or "0")
        part = folder / f".{target.name}.part"       # a power cut leaves only this, and the next copy removes it
        try:
            part.mkdir(mode=0o700)
            for source, name in wanted:
                try:
                    _copy(source, part / name)
                except BackupError:
                    if not OPTIONAL.search(name.as_posix()):
                        raise
                    (part / name).unlink(missing_ok=True)
                    skipped.append(str(source))
            os.replace(part, target)
        except BaseException:
            shutil.rmtree(part, ignore_errors=True)
            raise
    except OSError as exc:
        raise BackupError(_both(f"Không sao lưu được dữ liệu vào {folder}: {exc}",
                                f"Could not back up the data to {folder}: {exc}")) from exc
    _drop_old(folder)
    return target


def _both(vi: str, en: str) -> str:
    try:
        import localefmt
        return localefmt.chu(vi, en)
    except Exception:  # noqa: BLE001 - the updater also runs on a half-updated tree
        return vi


def _of_state(state: Path, place: str) -> list:
    """(file, its place in the copy)."""
    found = [path for path in _files(state)]
    for name in INSIDE:
        for folder, _dirs, names in os.walk(state / name):
            found += [path for path in (Path(folder) / one for one in names) if _is_data(path)]
    return [(path, Path(place) / path.relative_to(state)) for path in found]


def _of_brains(brains: Path) -> list:
    out = []
    try:
        roots = sorted(path for path in brains.iterdir() if path.is_dir())
    except OSError:
        roots = []
    for root in roots:
        out += [(root / "Javis" / name, Path("brains") / root.name / name) for name in BRAIN_FILES
                if (root / "Javis" / name).is_file()]
    return out


def _of_outside(state: Path) -> list:
    """Brains that do not lie in BRAINS_DIR: the server lists them by their path (accepted_brains.py)."""
    try:
        listed = json.loads((state / "accepted_brains.json").read_text("utf-8"))["outside"]
        roots = [Path(one) for one in listed if isinstance(one, str)]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [(root / "Javis" / name, Path("brains", "outside", f"{number}-{root.name}", name))
            for number, root in enumerate(roots, 1) for name in BRAIN_FILES if (root / "Javis" / name).is_file()]


def _files(state: Path) -> list:
    try:
        return sorted(path for path in state.iterdir() if _is_data(path) or path.name == KEY_FILE)
    except OSError as exc:
        raise BackupError(_both(f"Không đọc được thư mục dữ liệu {state}: {exc}",
                                f"Could not read the data folder {state}: {exc}")) from exc


def _is_data(path: Path) -> bool:
    return path.suffix in (".json", *DATABASES) and path.is_file()


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _free(folder: Path) -> int:
    return shutil.disk_usage(folder).free


def _check_room(wanted: list, folder: Path) -> None:
    need = sum(_size(source) + _size(Path(f"{source}-wal")) for source, _ in wanted) + SPARE_BYTES
    free = _free(folder)
    if free < need:
        need_mb, free_mb = need // 1024 ** 2, free // 1024 ** 2
        raise BackupError(_both(
            f"Ổ đĩa không đủ chỗ để sao lưu dữ liệu: cần khoảng {need_mb} MB, còn trống {free_mb} MB. Hãy dọn bớt ổ đĩa, "
            f"hoặc xoá các bản sao lưu cũ trong {folder}.",
            f"Not enough disk space to back up the data: about {need_mb} MB needed, {free_mb} MB free. Free some space, "
            f"or delete old backups in {folder}."))


def _prepare(folder: Path) -> None:
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(folder, 0o700)
    for left in folder.glob(".*.part"):
        shutil.rmtree(left, ignore_errors=True)
    # Its own, because an older version this install may go back to does not name the folder in its .gitignore.
    (folder / ".gitignore").write_text("*\n", "utf-8")


def _stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def _free_name(folder: Path, version: str) -> Path:
    name = f"{version}-{_stamp()}"
    target, n = folder / name, 2
    while target.exists():
        target, n = folder / f"{name}-{n}", n + 1
    return target


def _copy(source: Path, target: Path) -> None:
    _make_folder(target.parent)
    try:
        if source.suffix in DATABASES and _copy_database(source, target):
            return
        _copy_file(source, target)
    except FileNotFoundError:
        if source.exists():
            raise
    except (OSError, sqlite3.Error) as exc:
        raise BackupError(_both(f"Không sao lưu được tệp {source}: {exc}", f"Could not back up {source}: {exc}")) from exc


def _make_folder(folder: Path) -> None:
    if not folder.exists():
        _make_folder(folder.parent)
        folder.mkdir(mode=0o700)


def _private(path, flags) -> int:
    return os.open(path, flags, 0o600)


def _copy_file(source: Path, target: Path) -> None:
    for left in range(4, -1, -1):
        try:
            with open(source, "rb") as old, open(target, "wb", opener=_private) as new:
                shutil.copyfileobj(old, new)
                new.flush()
                os.fsync(new.fileno())
            return
        except PermissionError:      # Windows, while the server puts a new file in its place
            if not left:
                raise
            time.sleep(0.2)


def _copy_database(source: Path, target: Path) -> bool:
    """SQLite's own copy, which takes in the -wal file and waits for writers. False: not a database SQLite can read, and
    its files are copied as they are."""
    with open(target, "wb", opener=_private):
        pass
    old = new = None
    try:
        old = sqlite3.connect(f"{_address(source)}?mode=ro", uri=True, timeout=LOCK_WAIT_S)
        new = sqlite3.connect(target)
        old.execute("SELECT count(*) FROM sqlite_master").fetchone()
        old.backup(new)
        return True
    except sqlite3.OperationalError as exc:
        # A -journal left by a server that was cut off: reading alone may not put the database right.
        if "readonly" not in str(exc) or not Path(f"{source}-journal").is_file():
            raise
    except sqlite3.DatabaseError:
        pass
    finally:
        for connection in (new, old):
            if connection is not None:
                connection.close()
    for end in ("-wal", "-shm", "-journal"):
        if Path(f"{source}{end}").is_file():
            _copy_file(Path(f"{source}{end}"), Path(f"{target}{end}"))
    return False


def _address(path) -> str:
    """The file: address SQLite takes, also for a folder of another computer: its name goes behind an empty host."""
    given = os.path.abspath(path)
    if os.name == "nt":
        given = given.replace("\\", "/")
    return f"file://{'' if given.startswith('/') else '/'}{urllib.parse.quote(given, safe='/:')}"


def _drop_old(folder: Path) -> None:
    ours = [path for path in folder.iterdir() if path.is_dir() and _OURS.fullmatch(path.name)]
    ours.sort(key=lambda path: re.search(r"\d{8}-\d{6}(-\d+)?$", path.name)[0])
    for path in ours[:-KEEP]:
        shutil.rmtree(path, ignore_errors=True)
