"""The GitHub sync stops and asks the owner before it deletes very many files at once (git_brain.py, sync_merge.py).

A machine that lost a folder looks like one whose owner emptied it, and a repository that lost it too. So when the merge is
known, and before anything is written, both sides are compared with it: what the repository has and would lose, and what
this machine has and would lose. That is asked on every machine, whatever version of ThinkOS the deletion comes from.

A brain that would lose too many (`too_many`) is kept apart: the repository keeps its files of it as they are, this machine
too, and the other brains go on. sync_step.py remembers

    {"old": "<tree with what both sides had of these brains>", "brains": {"Shop": {"id": ..., "since": ..., ...}}}

so each sync compares them again with what both really had. It waits until the owner answers, or until nothing is missing
any more; also below the limit, because files that come back one by one must not end as a few deletions.

The answer holds the `id` of the question: a hash of every path, its content and the side that would lose it. When any of
that is different by now, the question is asked again. Only POST /backup/deletions of the owner's browser gives an answer.
A brain that was deleted in the app is not asked about: it has a marker (git_brain.write_tombstone) and goes to the trash.
"""
from __future__ import annotations

import hashlib
import time
from collections import Counter
from typing import Callable, Optional

import git_brain
import sync_merge

MANY = 100              # asked about in a brain of any size
SOME, SHARE = 10, 5     # from ten files on when they are a fifth of the brain
FEW = 3                 # a small brain: more than three, and more than half
SAMPLE = 5
REF = "refs/thinkos/waiting"        # so that git keeps the tree


def too_many(lost: int, has: int) -> bool:
    """Whether a brain of `has` files that would lose this many is asked about. Somebody who tidies up deletes a few files,
    or a folder that is a small part of the brain. A folder that is gone or not mounted takes all or most of them."""
    if not lost:
        return False
    return lost >= has or lost >= MANY or (lost >= SOME and lost * SHARE >= has) or (lost > FEW and lost * 2 > has)


def brain_of(path: str) -> str:
    """The brain of a path. "" for a file beside the brains."""
    return path.split("/", 1)[0] if "/" in path else ""


def only(files: dict, names) -> dict:
    return {path: entry for path, entry in files.items() if brain_of(path) in names}


def without(files: dict, names) -> dict:
    return {path: entry for path, entry in files.items() if brain_of(path) not in names} if names else files


class Guard:
    """One sync. `waiting`: what sync_step.py remembers. `answers`: {brain: {"id", "delete"}} of the owner.
    `in_scope`: whether this machine syncs a path. `is_meant`: whether a brain is deleted by its marker in these files."""

    def __init__(self, mirror, waiting: dict, answers: Optional[dict], in_scope: Callable[[str], bool],
                 is_meant: Callable[[str, dict], bool]):
        self._mirror, self._answers, self._in_scope, self._is_meant = mirror, answers or {}, in_scope, is_meant
        self._asked = dict(waiting.get("brains") or {})         # before this sync: only these can be answered
        self._old = sync_merge.tree(mirror, waiting["old"]) if self._asked else {}
        self._here: dict = {}           # after a first try: the files here of the brains that wait
        self.stopped: dict = {}         # {brain: question}
        self._seen: dict = {}           # {path: entry} both sides had, of the brains in `stopped`
        self.fresh: set = set()         # brains that waited, and that another machine has changed meanwhile

    # ---- what the merge starts from ----

    def mine(self, files: dict) -> dict:
        """The files of this machine. After a first try the mirror has those of the repository for a brain that waits."""
        return {**without(files, self.stopped), **self._here} if self.stopped else files

    def both_had(self, old: dict) -> dict:
        names = self.stopped or self._asked
        return {**without(old, names), **(self._seen if self.stopped else self._old)} if names else old

    def before_snapshot(self) -> None:
        """The mirror has the files of the repository for a brain that waits. Back to what both had: a file here that cannot
        be read now stays in the mirror as it is there, and must not count as the one of the repository."""
        if self._asked:
            files = {**without(sync_merge.tree(self._mirror, "HEAD"), self._asked), **self._old}
            done = git_brain._git(str(self._mirror), "read-tree", "--reset", "-u", sync_merge.write_tree(self._mirror, files),
                                  timeout=git_brain.BULK_GIT_TIMEOUT)
            if done.returncode:
                raise RuntimeError("git read-tree: " + (done.stderr or "").strip()[:200])

    # ---- what came out ----

    def look(self, result: dict, mine: dict, other: dict, old: dict) -> tuple:
        """(the paths that the owner wants to keep, whether brains are kept apart now). Then the merge is done again."""
        lost = [(path, side) for side, files in (("here", other), ("there", mine)) for path in files.keys() - result.keys()
                if self._in_scope(path)]
        first = not self.stopped
        if first:
            self.fresh = {brain_of(path) for path, entry in only(other, self._asked).items() if entry != self._old.get(path)}
        known = self._asked if first else self.stopped
        raw = Counter((brain_of(path), side) for path, side in lost)
        names = {name for name, side in raw if name != git_brain.TOMBSTONE_DIR and not self._is_meant(name, result)
                 and (name in known or too_many(raw[name, side], self._count(other if side == "here" else mine, name)))}
        keep, stopped = set(), {} if first else dict(self.stopped)
        for name, gone in (self._deletions(names, result, mine, other) if names else {}).items():
            limit = any(too_many(len(gone[side]), self._count(files, name)) for side, files in (("here", other), ("there", mine)))
            if not (gone["here"] or gone["there"]) or not (name in known or limit):
                continue
            question = self._question(name, gone, max(self._count(other, name), self._count(mine, name)))
            answer = self._answers.get(name) if name in self._asked and name not in self.stopped else None
            if answer and answer.get("id") == question["id"]:
                keep |= set() if answer.get("delete") is True else gone["here"].keys() | gone["there"].keys()
            else:
                stopped[name] = question
        self.stopped = stopped
        self._seen = only(old, stopped)
        return keep, bool(stopped)

    def _count(self, files: dict, name: str) -> int:
        return sum(1 for path in files if brain_of(path) == name and self._in_scope(path))

    def _deletions(self, names: set, result: dict, mine: dict, other: dict) -> dict:
        """{brain: {"here": {path: entry}, "there": ...}}: what git does not find again under another name."""
        out = {name: {"here": {}, "there": {}} for name in names}
        made = sync_merge.write_tree(self._mirror, result)
        for side, files in (("here", other), ("there", mine)):
            if any(brain_of(path) in names for path in files.keys() - result.keys()):
                gone = git_brain._git_lines_z(str(self._mirror), "diff-tree", "-r", "-M60%", "-l0", "-z", "--diff-filter=D",
                                              "--name-only", sync_merge.write_tree(self._mirror, files), made,
                                              timeout=git_brain.BULK_GIT_TIMEOUT)
                for path in gone:
                    if brain_of(path) in names and self._in_scope(path):
                        out[brain_of(path)][side][path] = files[path]
        return out

    def _question(self, name: str, gone: dict, total: int) -> dict:
        lines = sorted(f"{side} {entry} {path}" for side, paths in gone.items() for path, entry in paths.items())
        before = self._asked.get(name) or self.stopped.get(name) or {}
        return {"id": hashlib.sha256("\n".join(lines).encode("utf-8", "surrogatepass")).hexdigest()[:32],
                "since": before.get("since") or time.time(), "here": len(gone["here"]), "there": len(gone["there"]),
                "total": total, "sample": sorted({**gone["here"], **gone["there"]})[:SAMPLE]}

    # ---- what is remembered ----

    def taken_over(self, mine: dict) -> dict:
        """The other brains are in place. What sync_step.py is to remember."""
        self._here = only(mine, self.stopped)
        if not self.stopped:
            git_brain._git(str(self._mirror), "update-ref", "-d", REF)
            return {}
        tree = sync_merge.write_tree(self._mirror, self._seen)
        kept = git_brain._git(str(self._mirror), "update-ref", REF, tree)
        if kept.returncode:
            raise RuntimeError("git update-ref: " + (kept.stderr or "").strip()[:200])
        return {"old": tree, "brains": self.stopped}

    def report(self) -> list:
        return [{"brain": name, **question} for name, question in sorted(self.stopped.items())]
