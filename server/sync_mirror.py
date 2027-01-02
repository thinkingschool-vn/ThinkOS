"""git's side of the copy that the GitHub sync merges in, STATE_DIR/brains-backup (git_brain.py, sync_step.py): move it to
a commit, and mend it after a power cut or a git that was killed. What cannot be mended starts anew; the brains are
somewhere else and are not touched."""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

import git_brain
import localefmt


class Stopped(Exception):
    """The sync cannot go on. Its text is for the owner."""


# What git itself writes down between two steps. Nothing here reads it, and an empty one makes git stop.
PASSING = ("ORIG_HEAD", "FETCH_HEAD", "MERGE_HEAD", "MERGE_MSG", "MERGE_MODE", "AUTO_MERGE", "COMMIT_EDITMSG", "gc.log")



def _git(mirror, *args) -> subprocess.CompletedProcess:
    return git_brain._git(str(mirror), *args, timeout=git_brain.BULK_GIT_TIMEOUT)


def head(mirror) -> Optional[str]:
    found = _git(mirror, "rev-parse", "-q", "--verify", "HEAD^{commit}")
    return found.stdout.strip() if found.returncode == 0 else None


def go_back(mirror, commit: Optional[str]) -> bool:
    """HEAD, the index and the files as they were at `commit`; None is before the first one. True when that was not possible
    any more and the mirror starts anew. Stopped when it fails."""
    done = _try_back(mirror, commit)
    if done.returncode:
        (Path(mirror) / ".git" / "index").unlink(missing_ok=True)       # a power cut can leave half of these two
        if not head(mirror):
            _branch(mirror).unlink(missing_ok=True)
        done = _try_back(mirror, commit)
    if not done.returncode:
        return False
    if commit and head(mirror) and _readable(mirror, commit):
        why = done.stderr.strip()[-200:]
        raise Stopped(localefmt.chu(
            f"Chưa đưa được bản sao trên máy về trạng thái trước lần đồng bộ bị ngắt: {why}. Chưa gửi gì đi, lần sau "
            "ThinkOS thử lại.",
            f"The local copy cannot be taken back to where it was before the sync that was cut off: {why}. Nothing was "
            "sent, ThinkOS tries again next time."))
    start_anew(mirror)
    return True


def _try_back(mirror, commit: Optional[str]) -> subprocess.CompletedProcess:
    if commit:
        # First git looks which files are as it left them. In a mirror that was copied it would write all of them again, and
        # their times would say nothing any more (sync_brake.Snapshot). Its return code only says whether any is different.
        _git(mirror, "update-index", "-q", "--refresh")
        steps = [("reset", "--hard", commit), ("clean", "-ffdq")]
    else:
        steps = [("reset", "--hard"), ("read-tree", "--empty"), ("clean", "-ffdxq")]
        if head(mirror) or _branch(mirror).is_file():
            steps.insert(1, ("update-ref", "-d", "HEAD"))
    for step in steps:
        done = _git(mirror, *step)
        if done.returncode:
            break
    return done


def go_to(mirror, commit: str) -> None:
    """The files of the mirror as in this commit, which the remote's are merged into. The reflog says so for `_guess`."""
    done = subprocess.run(["git", "-C", str(mirror), "reset", "--hard", commit], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=git_brain.BULK_GIT_TIMEOUT,
                          creationflags=git_brain._no_window(), env={**git_brain._git_env(), "GIT_REFLOG_ACTION": "merge"})
    if done.returncode:
        raise RuntimeError("git reset: " + done.stderr.strip()[-200:])


def mend(mirror) -> bool:
    """After a sync that failed: whether git's own files were damaged. Then they are repaired, or the mirror starts anew."""
    try:
        if _is_sound(mirror):
            return False
        for one in (Path(mirror) / ".git" / "objects").rglob("*"):
            if one.is_file() and not one.stat().st_size:
                force(os.unlink, one, None)            # git fetches it again
        (Path(mirror) / ".git" / "index").unlink(missing_ok=True)
        if not _is_sound(mirror):
            start_anew(mirror)
        return True
    except (OSError, subprocess.SubprocessError, Stopped) as e:
        print(f"[sync mend] {type(e).__name__}: {e}", file=sys.stderr)
        return False


def _is_sound(mirror) -> bool:
    if not git_brain.is_git_checkout(str(mirror)):
        return False
    done = _git(mirror, "fsck", "--no-reflogs", "--no-dangling", "--no-progress")
    # It is never content with a mirror that has no commit yet.
    return done.returncode == 0 or not head(mirror) and "error" not in done.stderr


def _branch(mirror) -> Path:
    """The file of the branch. Not asked of git, which says nothing when that file is damaged."""
    git = Path(mirror) / ".git"
    return git / ((git / "HEAD").read_text(encoding="utf-8", errors="replace").strip().removeprefix("ref: "))


def _readable(mirror, commit: str) -> bool:
    """git has every file of this commit. A power cut can leave empty objects."""
    return subprocess.run(["git", "-C", str(mirror), "archive", "--format=tar", commit], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=git_brain.BULK_GIT_TIMEOUT,
                          creationflags=git_brain._no_window(), env=git_brain._git_env()).returncode == 0


def start_anew(mirror) -> None:
    """A mirror that is beyond repair, or whose past nobody knows. The next merge then keeps the files of both sides."""
    print(f"[sync] {mirror} starts anew", file=sys.stderr)
    shutil.rmtree(aside(mirror), onerror=force)
    os.replace(mirror, aside(mirror))
    Path(mirror).mkdir()
    made = _git(mirror, "init")
    if made.returncode:
        raise Stopped(made.stderr.strip()[-200:])
    shutil.rmtree(aside(mirror), onerror=force)


def aside(mirror) -> Path:
    return Path(mirror).with_name(Path(mirror).name + ".old")


def force(remove, path, _error) -> None:
    """git makes its objects read-only, and Windows does not delete such a file."""
    try:
        os.chmod(path, stat.S_IRWXU)
        remove(path)
    except OSError:
        pass


def clear_locks(mirror, wait: float) -> None:
    """A git that was killed leaves its lock files, and no later one gets past them."""
    git = Path(mirror) / ".git"
    until = time.monotonic() + wait
    for lock in [*git.glob("*.lock"), *(git / "refs").rglob("*.lock")]:
        try:
            made = lock.stat().st_mtime
            while time.time() - made < wait and time.monotonic() < until and lock.exists():
                time.sleep(0.25)
            lock.unlink()
        except FileNotFoundError:
            pass
