"""Steps that the updater and a rollback by hand share: wait for the old server, the Rust program, an update cut short.

Standard library only, and loaded before the code changes: updater.py runs while the files around it are replaced.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import time
from pathlib import Path

import file_lock
import winproc

STOP_WAIT_S = 45       # the Rust server and its Python may take 30 s together
FETCH_WAIT_S = 300      # ThinkOS is down meanwhile; a slower download goes on in launch.py
REPAIR_WAIT_S = 600    # for a file that another program has open
RETRY_S = 3
SERVER_LOCK = "server.lock"


def wait_stopped(port, folders, timeout_s=STOP_WAIT_S) -> bool:
    """True once nothing answers on the port and no server holds one of these data folders."""
    deadline = time.monotonic() + timeout_s
    while _answers(port) or any(_held(Path(folder) / SERVER_LOCK) for folder in folders):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.5)
    return True


def _answers(port) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", int(port or 7787))) == 0


def _held(path: Path) -> bool:
    if not path.is_file():
        return False
    got = file_lock.take(path)
    if got.state == file_lock.TAKEN:
        file_lock.release(path)
    return got.state == file_lock.BUSY


def rust_wanted() -> bool:
    return os.environ.get("THINKOS_SERVER", "").strip().lower() == "rust"


def fetch_rust(root: Path, python: str, log) -> str:
    """Get the Rust program of the code that is now on disk, when this machine uses it. Never fatal: launch.py starts
    Python when there is none, and this returns why and how to get one, for the owner. "" when all is well."""
    if not rust_wanted() or not (root / "server" / "rust_binary.py").is_file():
        return ""
    # By the Python of the install and from the files on disk: those of this process are of the version before.
    code = ("import json, sys; from pathlib import Path; sys.path.insert(0, sys.argv[1] + '/server'); import rust_binary; "
            "root = Path(sys.argv[1]); found = rust_binary.find(root) or rust_binary.fetch(root); "
            "way = getattr(rust_binary, 'how_to_get', None); "
            "print(json.dumps([str(found or ''), '' if found or not way else way(root)]))")
    try:
        done = subprocess.run([python, "-c", code, str(root)], cwd=str(root), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                              timeout=FETCH_WAIT_S, creationflags=winproc.no_window())
        why = (done.stderr or "").strip()[-400:]
        found, way = json.loads((done.stdout or "").strip().splitlines()[-1])
    except (OSError, subprocess.SubprocessError) as exc:
        found, way, why = "", "", f"{type(exc).__name__}: {exc}"
    except (ValueError, IndexError):
        found, way = "", ""
    if found:
        log(f"Rust: {found}")
        return ""
    log(f"Rust: no program for this version, Python will run. {why}".rstrip())
    return both("Bản này chưa có chương trình Rust cho máy này nên ThinkOS chạy bằng Python.",
                "There is no Rust program of this version for this machine yet, so ThinkOS runs in Python.") + (way and f" {way}")


def both(vi: str, en: str) -> str:
    """Text for the owner. The updater also runs on a tree that is half of one version and half of another."""
    try:
        import localefmt
        return localefmt.chu(vi, en)
    except Exception:  # noqa: BLE001
        return vi


def make_whole(run, root: Path, target: str, writing: str, log, wait_s=0) -> str:
    """Every tracked file, and HEAD, at the commit `target`. `writing` is the commit whose files were being written when
    that stopped: what it added is removed. Returns what is in the way, "" when the tree is whole.

    Windows refuses to replace a file that another program has open, so it is tried again for `wait_s`."""
    end = time.monotonic() + wait_s
    while True:
        run(["git", "update-index", "-q", "--refresh"])      # a file that is right already is then not written again
        done = run(["git", "reset", "--hard", target])
        if done.returncode == 0 and is_clean(run):
            _remove_added(run, root, target, writing, log)
            return ""
        if time.monotonic() >= end:
            return last_line(done) or f"git reset --hard {target[:12]}"
        time.sleep(RETRY_S)


def is_clean(run) -> bool:
    status = run(["git", "status", "--porcelain", "--untracked-files=no"])
    return status.returncode == 0 and not (status.stdout or "").strip()


def last_line(done) -> str:
    """What git said about the file, and not only that it could not go on."""
    lines = [line.strip() for line in (done.stderr or "").splitlines() if line.strip()]
    return next((line for line in lines if line.startswith("error:")), lines[-1] if lines else "")[:300]


def _remove_added(run, root: Path, target: str, writing: str, log) -> None:
    """git does not know the files it wrote for a merge that did not end, and would refuse to overwrite them next time."""
    if not writing:
        return
    added = run(["git", "diff", "--name-only", "--no-renames", "--diff-filter=A", "-z", target, writing])
    names = [name for name in (added.stdout or "").split("\0") if name and (root / name).is_file()]
    wanted = {}
    if names:
        for entry in (run(["git", "ls-tree", "-r", "-z", writing]).stdout or "").split("\0"):
            about, _, name = entry.partition("\t")
            wanted[name] = about.split(" ")[-1]
    for start in range(0, len(names), 50):
        part = names[start:start + 50]
        hashes = (run(["git", "hash-object", "--", *part]).stdout or "").split()
        for name, found in zip(part, hashes if len(hashes) == len(part) else [""] * len(part)):
            _remove(root, root / name, found == wanted.get(name), log)


def _remove(root: Path, path: Path, is_ours: bool, log) -> None:
    try:
        if is_ours or not path.stat().st_size:
            path.unlink()
            for folder in path.parents:
                if folder == root or any(folder.iterdir()):
                    break
                folder.rmdir()
        else:       # half written, or somebody's own
            os.replace(path, path.with_name(path.name + ".before-update"))
            log(f"{path} is not the file of the release, kept as {path.name}.before-update")
    except OSError as exc:
        log(f"  {path}: {exc}")


def is_cut_short(state: dict) -> bool:
    return bool(state.get("merging") or state.get("stash"))


def heal(run, root: Path, state: dict, log, wait_s=0) -> str:
    """Put the files of an update that was cut short back as they were before it. Returns what went wrong, "" when fine.

    `merging` is the release whose files were being written, `stash` the owner's own changes that were put away. Both
    are empty after an update that ended, well or badly."""
    merging, stash = state.get("merging") or "", state.get("stash") or ""
    if not is_cut_short(state):
        return ""
    log("The last update was cut short, putting its files back first.")
    if merging:
        kept = (run(["git", "stash", "create", "thinkos-cut-short"]).stdout or "").strip()
        if kept:        # what is there now stays in the stash list
            run(["git", "stash", "store", "-m", "thinkos-cut-short", kept])
        failed = make_whole(run, root, "HEAD", merging, log, wait_s)
        if failed:
            return failed
    if stash and is_clean(run):
        if run(["git", "stash", "apply", "--index", stash]).returncode != 0:
            run(["git", "reset", "--hard", "HEAD"])
            log(f"The changes in git stash {stash[:12]} do not fit any more. They stay in the stash list.")
            return ""
        listed = (run(["git", "stash", "list", "--format=%H"]).stdout or "").split()
        if stash in listed:
            run(["git", "stash", "drop", f"stash@{{{listed.index(stash)}}}"])
    return ""


def undo_or_finish_merge(run, root: Path, before: str, merging: str, log) -> tuple:
    """After a merge that stopped halfway: (the commit the files are at now, what is in the way). First the version
    before, then the release when it only adds to it, then the version before again until REPAIR_WAIT_S is over."""
    failed = make_whole(run, root, before, merging, log, RETRY_S)
    if not failed:
        return before, ""
    if run(["git", "merge-base", "--is-ancestor", before, merging]).returncode == 0 and not make_whole(
            run, root, merging, before, log):
        return merging, ""
    log(f"Waiting for the file to be free: {failed}")
    failed = make_whole(run, root, before, merging, log, REPAIR_WAIT_S)
    return ("", failed) if failed else (before, "")


def not_whole(what: str, stash: str) -> str:
    """For the owner: the one case in which ThinkOS is not started again."""
    text = both(f"Tệp của ThinkOS đang dở giữa hai bản vì không ghi được: {what}. Chưa mở lại ThinkOS. Hãy đóng chương trình "
                "đang dùng tệp đó rồi chạy: python server/updater.py --rollback",
                f"The files of ThinkOS are between two versions, this could not be written: {what}. ThinkOS was not started "
                "again. Close the program that uses that file, then run: python server/updater.py --rollback")
    return text + (both(f". Sửa đổi của bạn nằm trong git stash {stash[:12]}.",
                        f". Your own changes are in git stash {stash[:12]}.") if stash else "")


def clear_git_lock(run, root: Path, log) -> None:
    """After a power cut git leaves index.lock behind and then refuses everything."""
    path = (run(["git", "rev-parse", "--git-path", "index.lock"]).stdout or "").strip()
    lock = root / path
    if path and lock.is_file():
        log(f"Removing {lock}, left by an update that was cut short.")
        try:
            lock.unlink()
        except OSError as exc:
            log(f"  {exc}")
