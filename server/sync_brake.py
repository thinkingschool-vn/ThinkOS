"""The GitHub sync stops and asks the owner before it deletes very many files at once (git_brain.py, sync_merge.py).

A machine that lost a folder looks like one whose owner emptied it, and a repository that lost it too. So when the merge is
known, and before anything is written, both sides are compared with it: what the repository has and would lose, and what
this machine has and would lose. That is asked on every machine, whatever version of ThinkOS the deletion comes from.

A brain that would lose too much is kept apart: the repository keeps its files of it as they are, this machine too, and the
other brains go on. It waits until the owner answers, or until nothing is missing any more; also below the limit, because
files that come back one by one must not end as a few deletions. sync_step.py remembers

    {"old": "<tree with what both sides had of these brains>", "brains": {"Shop": {"id": ..., "since": ..., ...}}}

What is too much:
- `too_many` of its files;
- anything at all, when the brain ends up empty, or when its folder here is not the one of the last sync. That hides how
  much is gone: the app fills an empty folder with files of its own, and a backup that was put back lacks only the latest.
A folder is the same one when MARK in it names the last sync, and most files still have the time they had then.
Files that the app puts into every brain (`is_of_the_app`) do not count, neither as lost nor as left. They may hold something
of the owner, so they are taken back with the others.
A file that is in another place with the same content, or nearly the same, was moved and not deleted.

The answer holds the `id` of the question: a hash of every path, its content and the side that would lose it. When any of
that is different by now, the question is asked again. Only POST /backup/deletions of the owner's browser gives an answer.
"Take back" means that the files of GitHub count: what is different here stays beside them as a conflict copy.
A brain that was deleted in the app is not asked about: it has a marker (git_brain.write_tombstone) and goes to the trash.
"""
from __future__ import annotations

import hashlib
import re
import time
from collections import Counter
from pathlib import Path
from typing import Callable, NamedTuple, Optional

import git_brain
import sync_merge
import sync_mirror
import system_sync

MANY = 100              # asked about in a brain of any size
SOME, SHARE = 10, 5     # from ten files on when they are a fifth of the brain
FEW = 3                 # a small brain: more than three, and more than half
SAME = 90               # percent of the content, from which on a file counts as moved
COARSE, FAR = 10_000_000, 2_100_000_000     # nanoseconds: some disks keep no finer time than that, FAT only two seconds
SAMPLE = 5
REFS = "refs/thinkos/waiting/"      # so that git keeps the trees
MARK = ".thinkos-synced.tmp"        # in each brain. No version of ThinkOS sends a .tmp


def too_many(lost: int, has: int) -> bool:
    """Whether a brain with `has` files of its owner that would lose this many is asked about. Somebody who tidies up
    deletes a few files, or a folder that is a small part of the brain. A folder that is gone or not mounted takes all or
    most of them."""
    if not lost:
        return False
    return lost >= has or lost >= MANY or (lost >= SOME and lost * SHARE >= has) or (lost > FEW and lost * 2 > has)


def brain_of(path: str) -> str:
    """The brain of a path. "" for a file beside the brains."""
    return path.split("/", 1)[0] if "/" in path else ""


_OF_THE_APP = re.compile(r"(\.javis/.*|\.claude/skills/.*|CLAUDE\.md|AGENTS\.md|Javis/(README|index)\.md|memory/MEMORY\.md"
                         r"|(\d+\s*[-_.]\s*)?dashboard/Dashboard\.md"
                         r"|(\d+\s*[-_.]\s*)?wiki/(index|log|_open-questions|_session-handoff)\.md)", re.IGNORECASE)


def is_skill_of_the_app(path: str) -> bool:
    parts = path.split("/")
    return len(parts) > 3 and parts[1] == "skills" and parts[2] in system_sync.system_skill_slugs()


def is_of_the_app(path: str) -> bool:
    return is_skill_of_the_app(path) or bool(_OF_THE_APP.fullmatch(path.partition("/")[2]))


def only(files: dict, names) -> dict:
    return {path: entry for path, entry in files.items() if brain_of(path) in names}


def without(files: dict, names) -> dict:
    return {path: entry for path, entry in files.items() if brain_of(path) not in names} if names else files


def knows_past(mirror, waiting: dict) -> bool:
    """Whether the tree that was remembered is still there. Asked twice before the answer is no: that ends the waiting."""
    look = ("cat-file", "-e", waiting["old"] + "^{tree}") if waiting else ()
    return not look or any(git_brain._git(str(mirror), *look).returncode == 0 for _ in range(2))


def mark(mirror, brains, names, before) -> tuple:
    """Write the commit of this sync into MARK of these brains. Returns the brains that have one."""
    out, commit = set(before) - set(names), sync_mirror.head(mirror) or ""
    for name in names:
        at = Path(brains) / name / MARK
        try:
            if not at.is_file() or at.read_text("utf-8") != commit:
                at.write_text(commit, "utf-8")
            out.add(name)
        except (OSError, ValueError):
            pass            # then it counts as the same folder
    return tuple(sorted(out))


def is_marked_otherwise(mirror, brains, name: str, mark: Optional[str]) -> bool:
    """The brain has no MARK, or that of an earlier sync, like a copy that was put back. A later one is of a sync that was cut
    off."""
    try:
        found = (Path(brains) / name / MARK).read_text("utf-8").strip()
    except (FileNotFoundError, NotADirectoryError):
        return True
    except (OSError, ValueError):
        return False
    if not mark or not found or found == mark:
        return False
    return git_brain._git(str(mirror), "merge-base", "--is-ancestor", found, mark).returncode == 0


def same_time(one: int, other: int) -> bool:
    """Of a file and its copy, which can be on a disk that keeps the time less exactly."""
    if one // 100 == other // 100:          # Windows
        return True
    return abs(one - other) < FAR and not (one % COARSE and other % COARSE)


class Snapshot:
    """What was seen while the brains were copied into the mirror, where the files had the times of the last sync."""

    def __init__(self, has_times: bool = True):
        self._has_times = has_times
        self.untouched, self.there_before = Counter(), Counter()    # {brain: files}
        self.stale: set = set()         # paths that are older here than they were
        self.pruned: dict = {}          # {path: time} of the files that are gone

    def compared(self, rel: str, before, now) -> None:
        name, is_same = brain_of(rel), same_time(before.st_mtime_ns, now.st_mtime_ns)
        if not self._has_times or is_skill_of_the_app(rel):     # the app copies these with their times, which are old
            return
        self.there_before[name] += 1
        self.untouched[name] += before.st_size == now.st_size and is_same
        if not is_same and now.st_mtime_ns < before.st_mtime_ns:
            self.stale.add(rel)

    def gone(self, rel: str, before) -> None:
        self.there_before[brain_of(rel)] += self._has_times and not is_skill_of_the_app(rel)
        self.pruned[rel] = before.st_mtime_ns

    def is_replaced(self, name: str) -> bool:
        """Hardly any file is still as it was. A handful of files says nothing: somebody can edit those in a day."""
        return self.there_before[name] >= SOME and self.untouched[name] * SHARE < self.there_before[name]


class Lost(NamedTuple):
    paths: dict         # {path: entry} that are in no other place with the same content
    weight: int         # how many of them are the owner's, and are not moved either
    everything: bool    # the brain would have no file left, or none of the owner
    gone: dict          # all paths that are not at their place any more, moved or not


class Guard:
    """One sync. `waiting`: what sync_step.py remembers. `answers`: {brain: {"id", "delete"}} of the owner.
    `in_scope`: whether this machine syncs a path. `is_meant`: whether a brain is deleted by its marker in these files.
    `is_marked_otherwise`: of the folder of a brain, see above. `has_times`: see Step.times."""

    def __init__(self, mirror, waiting: dict, answers: Optional[dict], in_scope: Callable[[str], bool],
                 is_meant: Callable[[str, dict], bool], is_marked_otherwise: Callable[[str], bool],
                 has_times: bool = True):
        self._mirror, self._answers, self._in_scope = mirror, answers or {}, in_scope
        self._is_meant, self._is_marked_otherwise, self._new = is_meant, is_marked_otherwise, {}
        self.snapshot = Snapshot(has_times)
        self._known = dict(waiting.get("brains") or {})     # the brains that wait
        self._old = sync_merge.tree(mirror, waiting["old"]) if self._known else {}
        self._answerable = set(self._known)
        self._here: Optional[dict] = None       # after a first try: the files here of the brains that wait
        self.unread: set = set()                # brains with a folder that could not be listed: nobody knows what is missing
        self.stopped: dict = {}                 # {brain: question}
        self._taken_back: set = set()
        self._questions: dict = {}
        self.fresh: set = set()                 # brains that waited, and that another machine has changed meanwhile
        self._seen: dict = {}

    # ---- what the merge starts from ----

    def before_snapshot(self) -> None:
        """The mirror has the files of the repository for a brain that waits. Back to what both had: a file here that cannot
        be read now stays in the mirror as it is there, and must not count as the one of the repository."""
        if self._known:
            files = {**without(sync_merge.tree(self._mirror, "HEAD"), self._known), **self._old}
            self._git("read-tree", "--reset", "-u", sync_merge.write_tree(self._mirror, files))

    def mine(self, files: dict) -> dict:
        """The files of this machine. After a first try the mirror has those of the repository for a brain that waits."""
        return files if self._here is None else {**without(files, self._known), **self._here}

    def both_had(self, old: dict) -> dict:
        return {**without(old, self._known), **self._old} if self._known else old

    # ---- what came out ----

    def look(self, result: dict, mine: dict, other: dict, old: dict) -> set:
        """The paths that stay on both sides. Sets `stopped`. The merge is done again with that."""
        sides = (("here", other), ("there", mine))      # who would lose, and what it has now
        if self._here is None:
            self.fresh = {brain_of(path) for path, entry in only(other, self._known).items() if entry != self._old.get(path)}
        gone = {side: [path for path in files.keys() - result.keys() if self._in_scope(path)] for side, files in sides}
        names = {brain_of(path) for paths in gone.values() for path in paths} - {git_brain.TOMBSTONE_DIR}
        names = {name for name in names if not self._is_meant(name, result)}
        self.stopped, self._taken_back, keep = {}, set(), set()
        if not any(self._is_suspect(name, gone, sides) for name in names) and not self._known:
            return keep
        moved = {side: self._moved(result, files) if gone[side] else {} for side, files in sides}
        waiting = {name for name in self._known if not self._is_meant(name, result)}
        for name in sorted(names | waiting, reverse=True):      # "" comes last
            lost = {side: self._lost(name, gone[side], moved[side], files, result) for side, files in sides}
            self._decide(name, lost, sides, keep, self._was_renamed(moved["here"], lost["here"].gone))
        for pairs in moved.values():        # the new place of a file is in a brain that waits: so its old one stays too
            keep |= {path for path, (to, _) in pairs.items()
                     if brain_of(to) in self.stopped and brain_of(path) not in self.stopped}
        self._seen = only(old, self.stopped)
        return keep

    def _is_new(self, name: str) -> bool:
        """Whether the folder of this brain is not the one of the last sync."""
        if name not in self._new:
            self._new[name] = bool(name) and (self._is_marked_otherwise(name) or self.snapshot.is_replaced(name))
        return self._new[name]

    def github_counts(self, path: str) -> bool:
        """Where a file is different on both sides: after "take back", and for the older files of a folder put back. In a
        brain that waited the mirror was written anew, and its times say nothing."""
        name = brain_of(path)
        return name in self._taken_back or (path in self.snapshot.stale and name not in self._answerable
                                            and self._is_new(name))

    def _was_renamed(self, moved: dict, gone: dict) -> bool:
        """The folder of a brain has another name: its files are there with their old times. A new brain that only has the
        same files of the app in it got them just now."""
        carried = 0
        for path in gone:
            to, same = moved.get(path, ("", 0))
            if same == 100 and path in self.snapshot.pruned:
                try:
                    at = (Path(self._mirror) / to).stat().st_mtime_ns
                except OSError:
                    continue
                carried += same_time(at, self.snapshot.pruned[path])
        return carried * 2 > len(gone)

    def _is_suspect(self, name: str, gone: dict, sides) -> bool:
        return self._is_new(name) or any(too_many(len(only(dict.fromkeys(gone[side]), {name})), self._count(files, name))
                                         for side, files in sides)

    def _decide(self, name: str, lost: dict, sides, keep: set, was_renamed: bool) -> None:
        paths = {**lost["here"].paths, **lost["there"].paths}
        if name in self._known and (name in self.unread or self._here is not None and not paths):
            self.stopped[name] = self._known[name]
            return
        if not paths:
            return
        if not name:        # a few files of the app itself. They go with the brains, and are never a question of their own
            if self.stopped:
                self.stopped[name] = self._question(name, lost, sides)
            elif name in self._known or len(paths) >= SOME:
                keep.update(paths)
            return
        here, there = lost["here"], lost["there"]
        is_lost = (here.everything or self._is_new(name)) and not was_renamed
        if name not in self._known and not (here.weight and is_lost or there.weight and there.everything) \
                and not any(too_many(lost[side].weight, self._count(files, name)) for side, files in sides):
            return
        if is_lost:         # not moved file by file: a new brain just has the same files of the app in it
            lost = {**lost, "here": here._replace(paths=here.gone)}
        if there.weight and there.everything:       # whether it was renamed over there nobody can tell here
            lost = {**lost, "there": there._replace(paths=there.gone)}
        paths = {**lost["here"].paths, **lost["there"].paths}
        question = self._questions[name] = self._question(name, lost, sides)
        answer = self._answers.get(name) or {}
        can_answer = name in self._answerable and not (name in self._known and self._here is not None)
        if not can_answer or answer.get("id") != question["id"]:
            self.stopped[name] = question
        elif answer.get("delete") is not True:
            keep.update(paths)
            if lost["here"].paths:
                self._taken_back.add(name)

    def go_on_waiting(self, paths: set) -> bool:
        """These files were to be kept, and are not in the result: two brains have one place on this system. True when that
        keeps more brains apart."""
        names = {name for name in map(brain_of, paths) if name in self._questions}
        self.stopped.update({name: self._questions[name] for name in names})
        self._seen.update(only(self._old, names))
        return bool(names)

    def _count(self, files: dict, name: str) -> int:
        return sum(1 for path in files if brain_of(path) == name and self._in_scope(path) and not is_of_the_app(path))

    def _lost(self, name: str, gone: list, moved: dict, files: dict, result: dict) -> Lost:
        mine = [path for path in gone if brain_of(path) == name]
        missing = [path for path in mine if moved.get(path, ("", 0))[1] < SAME]
        weight = sum(1 for path in missing if not is_of_the_app(path))
        is_empty = not any(brain_of(path) == name and self._in_scope(path) for path in result)
        return Lost({path: files[path] for path in mine if moved.get(path, ("", 0))[1] < 100},
                    len(missing) if is_empty else weight, is_empty or weight > FEW and not self._count(result, name),
                    {path: files[path] for path in mine})

    def _moved(self, result: dict, files: dict) -> dict:
        """{path: (its new place, how much of it is the same, in percent)}"""
        parts = iter(git_brain._git_lines_z(
            str(self._mirror), "diff-tree", "-r", "-M50%", "-l1000", "-z", "--diff-filter=R", "--name-status",
            sync_merge.write_tree(self._mirror, files), sync_merge.write_tree(self._mirror, result),
            timeout=git_brain.BULK_GIT_TIMEOUT))
        return {old: (new, int(how[1:])) for how, old, new in zip(parts, parts, parts)}

    def _question(self, name: str, lost: dict, sides) -> dict:
        lines = sorted(f"{side} {entry} {path}" for side in lost for path, entry in lost[side].paths.items())
        return {"id": hashlib.sha256("\n".join(lines).encode("utf-8", "surrogatepass")).hexdigest()[:32],
                "since": self._known.get(name, {}).get("since") or time.time(),
                "here": len(lost["here"].paths), "there": len(lost["there"].paths),
                "total": max(len([path for path in only(files, {name}) if self._in_scope(path)]) for _, files in sides),
                "sample": sorted({**lost["here"].paths, **lost["there"].paths})[:SAMPLE]}

    # ---- what is remembered ----

    def taken_over(self, mine: dict) -> dict:
        """The other brains are in place. What sync_step.py is to remember. A second try starts from that."""
        self._here, self._known, self._old = only(mine, self.stopped), dict(self.stopped), self._seen
        if not self.stopped:
            return {}
        tree = sync_merge.write_tree(self._mirror, self._seen)
        self._git("update-ref", REFS + tree, tree)
        return {"old": tree, "brains": self.stopped}

    def tidy(self, waiting: dict) -> None:
        """Once that is written down, git need not keep the earlier trees."""
        for ref in git_brain._git_lines_z(str(self._mirror), "for-each-ref", "--format=%(refname)%00", REFS):
            if ref.strip() and ref.strip() != REFS + waiting.get("old", ""):
                self._git("update-ref", "-d", ref.strip())

    def _git(self, *args) -> None:
        done = git_brain._git(str(self._mirror), *args, timeout=git_brain.BULK_GIT_TIMEOUT)
        if done.returncode:
            raise RuntimeError(f"git {args[0]}: " + (done.stderr or "").strip()[:200])

    def report(self) -> list:
        return [{"brain": name, **question} for name, question in sorted(self.stopped.items()) if name]
