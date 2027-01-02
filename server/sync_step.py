"""Which commit of the sync mirror the brains on this machine agree with (git_brain.py, the GitHub sync).

The sync compares the brains with the mirror, and a file that only the mirror has was deleted by the owner. That holds
only while the mirror has nothing that the brains never got. Between the merge of the remote and the end of copying it
into the brains it has, and a sync can end there in any way: a git step that takes too long, a full disk, a power cut.

So one small file in the .git folder of the mirror, NAME, says what the brains agree with:

    {"commit": "<id>" or null, "refill": ["Shop"], "images": false, "coming": null, "theirs": null, "arrived": {}}

It is on the disk before the merge, and moves on only when every file is in place. Each sync begins with `recover`, which
takes the mirror back to that commit, and the merge is done again. Nothing has to be finished or undone in the brains, so
this works wherever the last sync ended, and however often. `commit` is null as long as they have not agreed on any.

`coming` and `theirs`: the merged commit that is being copied into the brains, and the remote's commit in it. After a cut
`recover` finds out which files had come: same content and same time as in the mirror, so nobody has touched them since.
`arrived` keeps what both sides had of those from then on, {path: [entry of both sides, entry here, time]}, or they would
look like edits made here.

`refill`: brains that are being copied back from the mirror; a file they lack is not deleted, it has not come yet.
`waiting`: the brains that the owner is asked about before very many files are deleted (sync_brake.py). The mirror has them
as the remote does, and the brains here were left alone. `apart`: the same of the commit in `coming`. Meanwhile the file says
"commit": null and has the commit in "agreed". An older version knows nothing of brains that wait; it then begins anew from
the last commit it sent, which loses no file, instead of taking what is missing for deleted.
`times`: {path: time} of some files of the mirror at the end of the last sync. While they have them, the others have the
times of the files in the brains too. git gives new ones to what it has to write again.
`marked`: the brains with a mark in their folder, which tells it from one that was made again (sync_brake.py).
`mark`: what stands in them, the commit of the last sync that came to its end. `commit` moves on before that.
`images`: the images of the mirror are in the brains too. Without it a switch turned on just now would read them as deleted.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Iterable, NamedTuple, Optional

import git_brain
import localefmt
import private_files
import replace_file
import sync_brake
import sync_merge
import sync_mirror
from sync_mirror import Stopped, head

NAME = "thinkos-in-step.json"
SENT = ".sent"          # beside the mirror, which can be lost: the last commit that the remote took from here
TEMP_PREFIX, TEMP_SUFFIX = ".javis-sync-", ".tmp"       # .tmp is left out of the backup
TIMES = 40              # how many files `Step.times` has
LOCK_WAIT_S = 60        # a git process that outlived its server may still hold a lock this long


class Step(NamedTuple):
    commit: Optional[str]
    refill: tuple = ()
    images: bool = False
    coming: Optional[str] = None
    theirs: Optional[str] = None
    arrived: dict = {}
    waiting: dict = {}
    apart: tuple = ()
    marked: tuple = ()
    times: dict = {}
    mark: Optional[str] = None


def _file(mirror) -> Path:
    return Path(mirror) / ".git" / NAME


def _is_id(text) -> bool:
    return isinstance(text, str) and len(bytes.fromhex(text)) >= 20


def read(mirror) -> Optional[Step]:
    """None when there is no such file, or nothing that makes sense in it. OSError when it cannot be read."""
    try:
        data = json.loads(_file(mirror).read_bytes())
        ids = [data["agreed"] if data.get("waiting") else data["commit"], data.get("coming"), data.get("theirs")]
        arrived = {path: tuple(had) for path, had in (data.get("arrived") or {}).items()}
        waiting, apart = data.get("waiting") or {}, tuple(data.get("apart") or ())
        if waiting and not (_is_id(waiting["old"]) and all(isinstance(one["id"], str) for one in waiting["brains"].values())):
            return None
        if all(one is None or _is_id(one) for one in ids) and all(isinstance(name, str) for name in data["refill"]) \
                and all(len(had) == 3 for had in arrived.values()):
            return Step(ids[0], tuple(data["refill"]), data["images"] is True, ids[1], ids[2], arrived, waiting, apart,
                        tuple(data.get("marked") or ()),
                        dict(data.get("times") or {}), data.get("mark"))
    except (FileNotFoundError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return None


def write(mirror, step: Step) -> None:
    """On the disk when this returns. OSError when it cannot be written: then the old one stands."""
    if read(mirror) != step:
        data = step._asdict()
        if step.waiting:
            data.update(commit=None, agreed=step.commit)
        _save(_file(mirror), json.dumps(data, ensure_ascii=False))


def _save(path: Path, text: str) -> None:
    with private_files.staged_bytes(path, text.encode("utf-8"), sync=True) as beside:
        replace_file.replace(beside, path)


def in_place(mirror, images: bool, waiting: Optional[dict] = None, marked: tuple = ()) -> None:
    """Every file of the mirror's HEAD is in the brains, or the owner has changed it since. Except for brains that wait."""
    commit = head(mirror)
    if commit:
        paths = sorted(sync_merge.tree(mirror, commit))
        times = {path: _time(Path(mirror) / path) for path in paths[::len(paths) // TIMES + 1]}
        write(mirror, Step(commit, (), images, waiting=waiting or {}, marked=marked, mark=commit, times=times))


def has_times(mirror, step: Step) -> bool:
    same = sum(1 for path, at in step.times.items() if at and _time(Path(mirror) / path) == at)
    return same * 2 > len(step.times)


def _sent_file(mirror) -> Path:
    return Path(mirror).with_name(Path(mirror).name + SENT)


def remember_sent(mirror) -> None:
    """The remote has the HEAD of the mirror. An older one in the file is no harm, so a full disk does not matter."""
    try:
        commit = head(mirror)
        if commit and commit != sent(mirror):
            _save(_sent_file(mirror), commit)
    except OSError as e:
        print(f"[sync] {_sent_file(mirror).name}: {e}", file=sys.stderr)


def sent(mirror) -> Optional[str]:
    try:
        text = _sent_file(mirror).read_text(encoding="utf-8").strip()
        return text if _is_id(text) else None
    except (OSError, ValueError):
        return None


def recover(mirror, brains) -> Step:
    """Before anything is compared: the mirror is where the brains are."""
    sync_mirror.clear_locks(mirror, LOCK_WAIT_S)
    shutil.rmtree(sync_mirror.aside(mirror), onerror=sync_mirror.force)
    for name in sync_mirror.PASSING:
        (Path(mirror) / ".git" / name).unlink(missing_ok=True)
    named = Path(mirror) / ".git" / "HEAD"
    if not named.read_bytes().strip(b"\0\n"):       # emptied by a power cut; `go_back` gives the branch its commit
        named.write_text("ref: refs/heads/javis-sync\n", encoding="utf-8")
    step, _ = _back(mirror, brains, read(mirror) or Step(_guess(mirror, brains)))
    if not sync_brake.knows_past(mirror, step.waiting):        # then it takes back what is missing, like any mirror made anew
        sync_mirror.start_anew(mirror)
        step = Step(None)
    write(mirror, step)
    return step


def _back(mirror, brains, step: Step) -> tuple:
    """(where the mirror is now, whether it had to start anew)"""
    if step.coming or step.arrived:
        step = step._replace(coming=None, theirs=None, apart=(), arrived=_arrived(mirror, brains, step))
        write(mirror, step)
    anew = sync_mirror.go_back(mirror, step.commit)
    if anew:
        step = Step(None, step.refill, arrived=step.arrived)
        write(mirror, step)
    return step, anew


def undo(mirror, brains) -> bool:
    """After a failed sync. True when the mirror was so damaged that it had to start anew: then it is worth another try.
    When this fails too, the next sync begins with `recover`."""
    try:
        step = read(mirror)
        if step:
            sync_mirror.clear_locks(mirror, 0)
            return _back(mirror, brains, step)[1]
    except Exception as e:  # noqa: BLE001 - the error of the sync itself is the one to report
        print(f"[sync undo] {type(e).__name__}: {e}", file=sys.stderr)
    return False


def _arrived(mirror, brains, step: Step) -> dict:
    """What both sides have had of the files that a cut off sync did bring, and that are still as it left them."""
    brains, mirror = Path(brains), Path(mirror)
    out = {path: had for path, had in step.arrived.items() if _time(brains / path) == had[2]}
    if not step.coming or not step.theirs:
        return out
    try:
        # What was here. A merge commit has it as its first parent; otherwise the remote's commit was taken as it is.
        ours = step.coming + "^1" if step.coming != step.theirs else step.commit
        old = sync_merge.tree(mirror, ours) if ours else {}
        new, theirs = sync_merge.tree(mirror, step.coming), sync_merge.tree(mirror, step.theirs)
    except RuntimeError:                # git has lost one of them: then the files count as edited here
        return out
    old, new, theirs = (sync_brake.without(files, step.apart) for files in (old, new, theirs))
    everything = True
    for path, entry in new.items():
        if entry != old.get(path) and not git_brain._backup_skip(path):
            at = _time(brains / path)
            if at and at == _time(mirror / path) and content(brains / path) == sync_merge.blob_of(entry):
                out[path] = (theirs.get(path), entry, at)
            else:
                everything = False
    for path in (old.keys() | theirs.keys()) - new.keys():
        at = _time(brains / path)
        if not at and (path in old or everything):
            out[path] = (theirs.get(path), None, 0)
        elif at and everything and content(brains / path) == sync_merge.blob_of(old.get(path)):
            out[path] = (old[path], old[path], at)          # its content is in another file, only the deletion was left
    return out


def _time(path: Path) -> int:
    """0 when there is no such file."""
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


# ---- a mirror from before this file ----

def _guess(mirror, brains) -> Optional[str]:
    """The reflog knows the last merge. If a file that came with it is still in the brains as it was before, the merge may
    never have arrived, and then it is done again. At worst a file that the owner deleted since comes back once."""
    now = head(mirror)
    if not now:
        return None
    before, after = _last_merge(mirror, now)
    if after:
        try:
            old, new = (sync_merge.tree(mirror, one) if one else {} for one in (before, after))
        except RuntimeError:            # git has lost one of them
            return None
        for rel in old.keys() | new.keys():
            if old.get(rel) != new.get(rel) and not git_brain._backup_skip(rel) \
                    and not git_brain._derived_skill_copy(rel, brains) \
                    and content(Path(brains) / rel) == sync_merge.blob_of(old.get(rel)):
                return before
    return now


def _last_merge(mirror, now: str) -> tuple:
    """(commit before, commit after) of the last time the remote came in. (None, None) when that was undone or is long ago.
    Without a reflog all of it may have come in just now."""
    try:
        lines = (Path(mirror) / ".git" / "logs" / "HEAD").read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        lines = []
    if not lines:
        return None, now
    found = (None, None)
    for line in lines:
        ids, _, what = line.partition("\t")
        old, new = (ids.split(" ") + ["", ""])[:2]
        if what.startswith(("merge", "commit (merge)", "reset: moving to FETCH_HEAD", "checkout: ")):
            found = (old if old.strip("0") else None, new)
        elif what.startswith("reset: ") and old != new:
            found = (None, None)
    return found


def content(path: Path) -> Optional[str]:
    """The id that git gives this content, None without such a file."""
    if not path.is_file():
        return None
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


# ---- files ----

def copy(source, target, is_free: Callable[[], bool] = lambda: True) -> bool:
    """In one step, so that nobody finds half a file. `is_free` is asked last of all: False, and the target stays."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    short = hashlib.sha1(target.name.encode("utf-8", "surrogatepass")).hexdigest()[:8]      # the name itself can be too long
    beside = target.parent / f"{TEMP_PREFIX}{short}{TEMP_SUFFIX}"
    try:
        shutil.copy2(source, beside)
        if is_free():
            os.replace(beside, target)
            return True
        return False
    finally:
        try:
            beside.unlink(missing_ok=True)
        except OSError:
            pass


def make_way(mirror, target: Path) -> None:
    """In the mirror, where a file has become a folder in the brains, or a folder a file."""
    above = next((one for one in target.parents if one != Path(mirror) and one.is_file()), None)
    if above:
        above.unlink()
    elif target.is_dir():
        shutil.rmtree(target)


def remove_empty(folder: Path) -> None:
    """This folder with all folders in it, as long as there is no file."""
    for path, _dirs, _files in os.walk(folder, topdown=False):
        try:
            os.rmdir(path)
        except OSError:
            return


def settle(paths: Iterable) -> None:
    """These files are still there after a power cut. Windows has no os.sync; it writes many files at once about as fast as
    one, and one after the other it takes minutes."""
    paths = list(paths)
    if paths and hasattr(os, "sync"):
        os.sync()
    elif paths:
        with ThreadPoolExecutor(16) as pool:
            list(pool.map(_flush, paths))


def _flush(path) -> None:
    try:
        with open(path, "r+b") as file:
            os.fsync(file.fileno())
    except (PermissionError, FileNotFoundError):
        pass                # read-only, or moved away since


def fill(mirror, brains, names: Iterable[str]) -> None:
    """Copy these brains back from the mirror, the files that are not there. Stopped when one cannot be copied."""
    names, step = tuple(names), read(mirror)
    if not names:
        return
    if step:
        write(mirror, step._replace(refill=names))
    copied = []
    for name in names:
        top = Path(mirror) / name
        for source in [top] if top.is_file() else sorted(top.rglob("*")):
            target = Path(brains) / source.relative_to(mirror)
            try:
                if source.is_file() and not target.exists():
                    copy(source, target)
                    copied.append(target)
            except OSError as e:
                raise Stopped(localefmt.chu(
                    f"Chưa chép lại được hết bộ não {name} từ bản sao trên máy ({e}). Chưa gửi gì đi, lần sau ThinkOS làm tiếp.",
                    f"The brain {name} could not be copied back in full from the local copy ({e}). Nothing was sent, "
                    "ThinkOS goes on next time.")) from e
    settle(copied)
    if step:
        write(mirror, step._replace(refill=()))
