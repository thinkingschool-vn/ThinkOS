"""Machines that sync their brains through one bare repository on this disk, for the tests of the GitHub sync."""
import shutil
import subprocess
from pathlib import Path

import git_brain
import sync_brake
import sync_step

LONG_AGO = 1_700_000_000


class Machine:
    def __init__(self, world, name):
        self.world, self.home = world, world / name
        self.brains, self.mirror, self.trash = self.home / "brains", self.home / "mirror", self.home / "trash"
        self.brains.mkdir(parents=True, exist_ok=True)

    def sync(self, **more):
        return git_brain.sync_brains(str(self.brains), str(self.mirror), (self.world / "remote.git").as_uri(), "x", "main",
                                     trash_dir=str(self.trash), **more)

    def synced(self, **more):
        done = self.sync(**more)
        assert done["ok"], done
        return done

    def write(self, rel, text):
        at = self.brains / rel
        at.parent.mkdir(parents=True, exist_ok=True)
        at.write_bytes(text.encode("utf-8"))

    def delete(self, rel):
        (self.brains / rel).unlink()

    def delete_brain(self, name):
        git_brain.move_to_trash(str(self.brains / name), str(self.trash), name)
        git_brain.write_tombstone(str(self.brains), name)

    def files(self):
        """{path: text} of the brains."""
        return {one.relative_to(self.brains).as_posix(): one.read_bytes().decode("utf-8")
                for one in self.brains.rglob("*") if one.is_file() and not one.name.endswith(".lock") and one.name != sync_brake.MARK
                and git_brain.TOMBSTONE_DIR not in one.parts}


def new_world(folder):
    folder.mkdir(parents=True)
    subprocess.run(["git", "init", "--bare", "-q", "-b", "main", str(folder / "remote.git")], check=True)
    return folder


def remote_files(world):
    """The paths in the remote."""
    out = subprocess.run(["git", "-C", str(world / "remote.git"), "-c", "core.quotepath=false", "ls-tree", "-r",
                          "--name-only", "main"], capture_output=True, check=True).stdout.decode("utf-8")
    return {rel for rel in out.splitlines() if not rel.startswith(git_brain.TOMBSTONE_DIR)}


def busy_world(folder):
    """`here` is about to get a bit of everything: both machines have added, edited and deleted since their last sync."""
    world = new_world(folder)
    here, there = Machine(world, "here"), Machine(world, "there")
    for name in ("same", "theirs", "mine", "both", "they-delete", "i-delete"):
        here.write(f"Main/{name}.md", "one")
    here.write("Main/both.canvas", "one")       # its conflict copy sorts after it
    here.write("Gone/note.md", "one")
    here.synced()
    there.synced()
    there.write("Main/theirs.md", "TWO")        # as long as before: only the time tells
    there.write("Main/both.md", "there")
    there.write("Main/both.canvas", "there")
    there.write("Main/added/deep.md", "new")
    there.write("New/note.md", "new brain")
    there.delete("Main/they-delete.md")
    there.delete_brain("Gone")
    there.synced()
    here.write("Main/mine.md", "MY2")
    here.write("Main/both.md", "here")
    here.write("Main/both.canvas", "here")
    here.write("Main/own.md", "own")
    here.delete("Main/i-delete.md")
    return world


def copy_world(world, to):
    shutil.copytree(world, to)
    return to


def wrong_after(world):
    """What is not as it must be in the end, on each machine and in the remote. Empty when all is well."""
    here, there = Machine(world, "here"), Machine(world, "there")
    out = []
    expected = {"Main/same.md": "one", "Main/theirs.md": "TWO", "Main/mine.md": "MY2", "Main/added/deep.md": "new",
                "New/note.md": "new brain", "Main/own.md": "own"}
    for who, files in (("here", here.files()), ("there", there.files())):
        out += [f"{who}: {rel} is {files.get(rel)!r}" for rel, text in expected.items() if files.get(rel) != text]
        for ending in ("md", "canvas"):
            copies = sorted(text for rel, text in files.items() if rel.startswith("Main/both") and rel.endswith(ending))
            if copies != ["here", "there"]:
                out.append(f"{who}: both.{ending} is {copies}")
        out += [f"{who}: {rel} is back" for rel in ("Main/they-delete.md", "Main/i-delete.md", "Gone/note.md") if rel in files]
        out += [f"{who}: left over {rel}" for rel in files if rel.endswith(".tmp")]
    if remote_files(world) != set(here.files()):
        out.append(f"remote differs: {sorted(remote_files(world) ^ set(here.files()))}")
    return out


class Killed(BaseException):
    """Nothing in the sync catches it, like the end of the process."""


def settle(world):
    """The next syncs, which must all go well."""
    for name in ("here", "there", "here"):
        Machine(world, name).synced()


def cut_while_applying(monkeypatch, machine, files_done, error=Killed, **more):
    """The sync ends after this many files have been copied into the brains."""
    left, real = [files_done], sync_step.copy

    def copy(source, target, **kw):
        if str(target).startswith(str(machine.brains)) and git_brain.TOMBSTONE_DIR not in str(target):
            left[0] -= 1
            if left[0] < 0:
                raise error()
        return real(source, target, **kw)
    with monkeypatch.context() as patch:
        patch.setattr(sync_step, "copy", copy)
        try:
            return machine.sync(**more)
        except Killed:
            return None
