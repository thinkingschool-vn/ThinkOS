"""The merge of the GitHub sync (git_brain.py): what this machine has, what the remote has, and what both had before.

It works on the lists of files of three commits and gives one commit back. No file on the disk is touched, so a merge that
fails has changed nothing. For each path:

- only one side changed it: that side counts, also when it deleted the file;
- both changed it: the texts are merged like git does it. Where they collide the later edit wins, and the other one is
  kept beside it as `<name>.conflict-<local|remote>-<time>-<id>`;
- one side deleted it and the other edited it: the edit stays;
- one side renamed it and the other edited it: the edit goes to the new name.

`git merge` is not used because it takes a conflict copy for the renamed original, and then writes the next edit into it.
"""
from __future__ import annotations

import itertools
import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable, NamedTuple, Optional

import git_brain
import sync_brake

CONFLICT_MARK = git_brain.CONFLICT_MARK
NAME_MAX = 200          # bytes of the name of a conflict copy. Disks take 255, programs add endings of their own


class Merged(NamedTuple):
    commit: str
    conflicts: list


def merge(mirror, ours: Optional[str], theirs: str, base: Optional[str], arrived: dict, forgotten: Callable[[str, bool], bool],
          edited_at: Callable[[str], float], guard, agreed: Optional[str] = None) -> Merged:
    """`arrived`: {path: (entry both sides had, entry here, ...)} where that is not what `base` says (sync_step.py).
    `forgotten`: whether nobody knows if both had this path of `base` (the path, whether it is here).
    `edited_at`: when the file here was changed.
    `guard` (sync_brake.py): looks at what would be deleted, and may keep brains apart. Those stay as the remote has them.
    `agreed`: the last state of this machine. It counts when the remote has another history, as after a new repository was
    made: what is missing there was not deleted."""
    if ours is None:
        return Merged(theirs, [])
    here, there = tree(mirror, ours), tree(mirror, theirs)
    mine, other, old = guard.mine(here), there, tree(mirror, base) if base else {}
    if not base and agreed:
        before = tree(mirror, agreed)
        other = {**before, **there}
        old = {path: entry for path, entry in guard.both_had(before).items() if path not in there}
    else:
        old = guard.both_had(old)
    known = {path: had[0] for path, had in arrived.items() if blob_of(mine.get(path)) == blob_of(had[1])}
    old = {path: entry for path, entry in {**old, **known}.items() if entry and not forgotten(path, path in mine)}
    moved = _moved(mirror, base, ours, known), _moved(mirror, base, theirs, known)

    def merged(old: dict) -> tuple:
        """Without the brains that are kept apart."""
        apart = guard.stopped.keys()
        mine_, other_, old = (sync_brake.without(files, apart) for files in (mine, other, old))
        here, there = ({a: b for a, b in names.items() if not {sync_brake.brain_of(a), sync_brake.brain_of(b)} & apart}
                       for names in moved)
        plan = _Plan(mirror, mine_, other_, theirs, edited_at, guard.github_counts)
        done = plan.renames(old, here, there)
        for path in old.keys() | mine_.keys() | other_.keys():
            if path not in done:
                plan.decide(path, old.get(path), mine_.get(path), other_.get(path))
        for path, side, entry, conflict in plan.losers:
            conflict["saved"] = _keep_copy(plan.result, path, side, entry, mine_, other_)
        return {**_without_clashes(mirror, plan.result, mine_, other_), **sync_brake.only(other, apart)}, plan.conflicts
    result, conflicts = merged(old)
    keep = guard.look(result, mine, other, old)
    if keep or guard.stopped:
        kept = {path: entry for path, entry in old.items() if path not in keep}
        result, conflicts = merged(kept)
        if guard.go_on_waiting(keep - result.keys()):
            result, conflicts = merged(kept)
    if result == there and (guard.stopped or _is_ancestor(mirror, ours, theirs)):
        return Merged(theirs, [])           # for a brain that waits nothing of this machine is to be sent
    if result == here and _is_ancestor(mirror, theirs, ours):
        return Merged(ours, [])
    return Merged(_commit(mirror, result, ours, theirs), conflicts)


def tree(mirror, commit: str) -> dict:
    """{path: "<mode> <blob id>"}"""
    out = {}
    for line in git_brain._git_lines_z(str(mirror), "ls-tree", "-r", "-z", commit):
        about, _, path = line.partition("\t")
        mode, _, blob = about.split(" ")
        out[path] = f"{mode} {blob}"
    return out


def blob_of(entry: Optional[str]) -> Optional[str]:
    return entry.split(" ")[1] if entry else None


def merge_base(mirror, ours: str, theirs: str, sent: Optional[str]) -> Optional[str]:
    """The last state that both sides had. A mirror made anew has no past; then it is what this machine `sent` last, as
    long as the remote goes back to that."""
    found = _ask(mirror, ours, theirs)
    if found.returncode == 0:
        return found.stdout.split()[0]
    return sent if sent and _is_ancestor(mirror, sent, theirs) else None


def conflict_name(path: str, side: str, blob: str, is_taken: Callable[[str], bool] = lambda _name: False) -> str:
    """A name that is not taken. A copy of a loop ends in .txt: no version of ThinkOS runs it."""
    folder, _, name = path.rpartition("/")
    stem, ext = os.path.splitext(name)
    ext = ext or ".md"
    if f"/{folder}/".endswith("/Javis/loops/"):
        ext += ".txt"
    made = f"{CONFLICT_MARK}{side}-{time.strftime('%Y%m%d-%H%M%S')}-{blob[:8]}"
    for more in itertools.chain([""], (f"-{n}" for n in itertools.count(2))):
        ending = made + more + ext
        short = stem.encode("utf-8")[:NAME_MAX - len(ending.encode("utf-8"))].decode("utf-8", "ignore")
        name = (folder + "/" if folder else "") + short + ending
        if not is_taken(name):
            return name


def is_copy_of(path: str, original: str) -> bool:
    stem, ext = os.path.splitext(original)
    return path.startswith(stem + CONFLICT_MARK) and path.endswith((ext or ".md", ext + ".txt"))


class _Plan:
    def __init__(self, mirror, mine: dict, other: dict, theirs: str, edited_at, github_counts):
        self.mirror, self.mine, self.other, self.theirs, self.edited_at = mirror, mine, other, theirs, edited_at
        self.github_counts = github_counts      # whether the file there wins over an edit here
        self.result, self.conflicts = {}, []
        self.losers = []        # (path, side, entry, its conflict): each gets its copy when all other files are known

    def renames(self, old: dict, here: dict, there: dict) -> set:
        """Edits follow a file to its new name. The paths that are settled with that."""
        done = set()
        for path in here.keys() | there.keys():
            mine_at, other_at = here.get(path, path), there.get(path, path)
            if mine_at == other_at or path not in old or mine_at not in self.mine or other_at not in self.other:
                continue
            if mine_at in self.other or other_at in self.mine:      # the new name is taken on the other side
                continue
            target = other_at if other_at != path else mine_at
            self.decide(target, old[path], self.mine[mine_at], self.other[other_at], at=mine_at)
            done |= {path, mine_at, other_at}
        return done

    def decide(self, path: str, old, mine, other, at: str = "") -> None:
        if mine and other and mine != old and blob_of(mine) != blob_of(other) \
                and self.github_counts(path):
            entry = self._winner(path, mine, other, True)
        elif mine == other or other == old:
            entry = mine
        elif mine == old:
            entry = other
        elif mine is None or other is None:
            entry = mine or other
            self.conflicts.append({"path": path, "winner": "local" if mine else "remote",
                                   "note": git_brain._c("một bên xoá - giữ bản sửa",
                                                        "deleted on one side - kept the edited copy")})
        elif blob_of(mine) == blob_of(other):
            entry = mine
        else:
            entry = (old and self._texts(old, mine, other)) or self._later(path, mine, other, at or path)
        if entry:
            self.result[path] = entry

    def _texts(self, old: str, mine: str, other: str) -> Optional[str]:
        """Both edits in one text, None when they touch the same lines or git cannot tell."""
        with tempfile.TemporaryDirectory(dir=Path(self.mirror) / ".git") as folder:
            files = []
            for name, entry in (("mine", mine), ("old", old), ("other", other)):
                got = git_brain._git_bytes(str(self.mirror), "cat-file", "blob", blob_of(entry))
                if got.returncode and name != "old":
                    raise RuntimeError("git cat-file: " + got.stderr.decode("utf-8", "replace").strip()[:200])
                if got.returncode:
                    return None
                files.append(Path(folder) / name)
                files[-1].write_bytes(got.stdout)
            merged = git_brain._git_bytes(str(self.mirror), "merge-file", "-p", "-q", *map(str, files))
            if merged.returncode:
                return None
            files[0].write_bytes(merged.stdout)
            made = _git(self.mirror, "hash-object", "-w", "--no-filters", str(files[0]))
        if made.returncode:
            raise RuntimeError("git hash-object: " + made.stderr.strip()[:200])
        return f"{mine.split(' ')[0]} {made.stdout.strip()}"

    def _later(self, path: str, mine: str, other: str, mine_at: str) -> str:
        return self._winner(path, mine, other,
                            git_brain._last_commit_ts(str(self.mirror), self.theirs, path) > self.edited_at(mine_at))

    def _winner(self, path: str, mine: str, other: str, remote_wins: bool) -> str:
        winner, loser = (other, mine) if remote_wins else (mine, other)
        self.conflicts.append({"path": path, "winner": "remote" if remote_wins else "local"})
        self.losers.append((path, "local" if remote_wins else "remote", loser, self.conflicts[-1]))
        return winner


# ---- git ----

def _git(mirror, *args) -> subprocess.CompletedProcess:
    return git_brain._git(str(mirror), *args, timeout=git_brain.BULK_GIT_TIMEOUT)


def _ask(mirror, *args) -> subprocess.CompletedProcess:
    """git merge-base: 1 is its no, anything above is a failure."""
    done = _git(mirror, "merge-base", *args)
    if done.returncode > 1:
        raise RuntimeError("git merge-base: " + done.stderr.strip()[:200])
    return done


def _is_ancestor(mirror, old: str, new: str) -> bool:
    return _ask(mirror, "--is-ancestor", old, new).returncode == 0


def _moved(mirror, base: Optional[str], side: str, known: dict) -> dict:
    """{old name: new name} of the files that one side has renamed."""
    if not base:
        return {}
    parts = git_brain._git_lines_z(str(mirror), "diff-tree", "-r", "-M", "-z", "--diff-filter=R", "--name-status", base, side,
                                   "--", ".", f":(exclude,glob)**/*{CONFLICT_MARK}*", timeout=git_brain.BULK_GIT_TIMEOUT)
    return {old: new for old, new in zip(parts[1::3], parts[2::3]) if old not in known and new not in known}


def write_tree(mirror, files: dict) -> str:
    """The id of a tree with these files, as far as this system can have their names."""
    index = Path(mirror) / ".git" / "thinkos-merge-index"
    env = {**git_brain._git_env(), "GIT_INDEX_FILE": str(index)}

    index.unlink(missing_ok=True)
    try:
        _run(mirror, "update-index", "-z", "--index-info", env=env,
             text="".join(f"{entry}\t{path}\0" for path, entry in files.items()))
        return _run(mirror, "write-tree", env=env)
    finally:
        index.unlink(missing_ok=True)


def _run(mirror, *args, env: dict, text: str = "") -> str:
    done = subprocess.run(["git", "-C", str(mirror), *args], input=text.encode("utf-8"), capture_output=True, env=env,
                          timeout=git_brain.BULK_GIT_TIMEOUT, creationflags=git_brain._no_window())
    if done.returncode:
        raise RuntimeError(f"git {args[0]}: " + done.stderr.decode("utf-8", "replace").strip()[:200])
    return done.stdout.decode("utf-8").strip()


def _commit(mirror, files: dict, *parents: str) -> str:
    """A commit with exactly these files."""
    made = write_tree(mirror, files)
    missing = sorted(files.keys() - tree(mirror, made).keys())
    if missing:             # git leaves out a name that this system cannot have, and that would delete it for everybody
        raise RuntimeError(git_brain._c(f"máy này không lưu được tên tệp {missing[0]}",
                                        f"this system cannot have a file named {missing[0]}"))
    return _run(mirror, "commit-tree", made, *(arg for parent in parents for arg in ("-p", parent)), "-m",
                f"sync: merge ({git_brain._host_tag()})", env=git_brain._git_env())


def _keep_copy(files: dict, path: str, side: str, entry: str, *there: dict) -> str:
    """Add the conflict copy of this version of `path` to the files and return its name. An earlier try of the same merge
    may have made it already. `there`: what has a name of its own besides."""
    for name, had in files.items():
        if blob_of(had) == blob_of(entry) and is_copy_of(name, path):
            return name
    taken = {name.casefold() for names in (files, *there) for name in names}
    name = conflict_name(path, side, blob_of(entry), lambda one: one.casefold() in taken)
    files[name] = entry
    return name


def _without_clashes(mirror, files: dict, mine: dict, other: dict) -> dict:
    """Two files cannot have one place: a file where the other side has a folder, and on Windows and macOS two names that
    differ only in case. The one that is not from here becomes a conflict copy."""
    one_case = (Path(mirror) / ".GIT").exists()
    out, taken, folders, moved = {}, {}, set(), []
    for path in files:
        parts = path.split("/")
        folders.update("/".join(parts[:n]) for n in range(1, len(parts)))
    for path in sorted(files, key=lambda one: one not in mine):
        place = path.casefold() if one_case else path
        if path in folders or place in taken and blob_of(files[path]) != blob_of(files[taken[place]]):
            moved.append(path)
        elif place not in taken:
            taken[place] = path
            out[path] = files[path]
    for path in moved:
        _keep_copy(out, path, "local" if path in mine else "remote", files[path], mine, other)
    return out
