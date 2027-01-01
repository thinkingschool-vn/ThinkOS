"""What the next GitHub sync finds after one that was cut off, and what may not read as deleted (server/sync_step.py)."""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import shutil
import subprocess
import sys
import threading
import time

import pytest

import git_brain
import sync_mirror
import sync_step
from sync_world import Machine, busy_world, copy_world, cut_while_applying, new_world, remote_files, settle, wrong_after


@pytest.fixture(autouse=True)
def no_wait_for_locks(monkeypatch):
    monkeypatch.setattr(sync_step, "LOCK_WAIT_S", 0)


@pytest.fixture(scope="module")
def busy(tmp_path_factory):
    return busy_world(tmp_path_factory.mktemp("busy") / "world")


# ---- a mirror from before sync_step.py ----

def old_mirror(machine):
    (machine.mirror / ".git" / sync_step.NAME).unlink()


def merge_without_applying(machine):
    """What the old sync left behind when it ended after the merge."""
    url = (machine.world / "remote.git").as_uri()
    for args in (("fetch", url, "main"), ("merge", "--no-edit", "FETCH_HEAD")):
        assert git_brain._git(str(machine.mirror), *args).returncode == 0


@pytest.mark.parametrize("files_done", [0, 1])
def test_an_old_install_in_the_half_state_is_repaired(tmp_path, files_done):
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    here.write("Main/x.md", "x")
    here.write("Main/y.md", "y")
    here.synced()
    there.synced()
    there.write("Main/a.md", "a")
    there.write("Main/b.md", "b")
    there.write("Main/x.md", "X")
    there.synced()
    expected = there.files()
    merge_without_applying(here)
    if files_done:
        shutil.copy2(here.mirror / "Main/a.md", here.brains / "Main/a.md")
    old_mirror(here)
    settle(world)
    assert here.files() == there.files() == expected


def test_an_old_install_that_is_well_keeps_deleting(tmp_path):
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    here.write("Main/x.md", "x")
    here.write("Main/y.md", "y")
    here.synced()
    there.synced()
    there.write("Main/a.md", "a")
    there.synced()
    here.synced()
    old_mirror(here)
    here.delete("Main/y.md")
    here.write("Main/a.md", "a here")
    settle(world)
    assert here.files() == there.files() == {"Main/x.md": "x", "Main/a.md": "a here"}


def test_an_old_install_without_a_reflog_keeps_everything(tmp_path):
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    here.write("Main/x.md", "x")
    here.synced()
    there.synced()
    there.write("Main/a.md", "a")
    there.synced()
    merge_without_applying(here)
    old_mirror(here)
    (here.mirror / ".git/logs/HEAD").unlink()
    settle(world)
    assert here.files() == there.files() == {"Main/x.md": "x", "Main/a.md": "a"}


# ---- a damaged mirror ----

def damage_branch(git):
    next((git / "refs/heads").iterdir()).write_bytes(b"\0" * 41)


def damage_head(git):
    (git / "HEAD").write_bytes(b"\0" * 20)


def damage_index(git):
    (git / "index").write_bytes(b"\0" * 10)


def damage_objects(git):
    for one in (git / "objects").rglob("*"):
        if one.is_file():
            one.chmod(0o600)
            one.write_bytes(b"")


def damage_step(git):
    (git / sync_step.NAME).write_bytes(b"\0" * 60)


def leave_lock(git):
    (git / "index.lock").write_bytes(b"")


@pytest.mark.parametrize("damage", [damage_branch, damage_head, damage_index, damage_objects, damage_step, leave_lock])
def test_what_a_power_cut_leaves(busy, tmp_path, monkeypatch, damage):
    world = copy_world(busy, tmp_path / "w")
    here = Machine(world, "here")
    cut_while_applying(monkeypatch, here, 3)
    damage(here.mirror / ".git")
    settle(world)
    wrong = wrong_after(world)
    if damage is damage_objects:            # nobody knows any more what was deleted here, so it is kept
        wrong = [one for one in wrong if not one.endswith("-delete.md is back")]
    assert wrong == []


# ---- what else may not read as deleted ----

def test_a_folder_that_cannot_be_listed(tmp_path, monkeypatch):
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    here.write("Main/deep/a.md", "a")
    here.write("Main/x.md", "x")
    here.write("Main/z.md", "z")
    here.synced()
    here.delete("Main/x.md")
    real = os.scandir

    def scandir(path="."):
        if str(path) == str(here.brains / "Main" / "deep"):
            raise PermissionError(13, "Access is denied", str(path))
        return real(path)
    with monkeypatch.context() as patch:
        patch.setattr(os, "scandir", scandir)
        here.synced()
    there.synced()
    assert there.files() == {"Main/deep/a.md": "a", "Main/z.md": "z"}


def test_a_snapshot_that_git_refuses_is_not_called_done(tmp_path, monkeypatch):
    world = new_world(tmp_path / "w")
    here = Machine(world, "here")
    here.write("Main/a.md", "a")
    here.write("Main/b.md", "b")
    here.synced()
    here.delete("Main/a.md")
    real = git_brain._git

    def git(root, *args, **kw):
        return real(root, *(("add", "no-such-file") if args[:2] == ("add", "-A") else args), **kw)
    with monkeypatch.context() as patch:
        patch.setattr(git_brain, "_git", git)
        failed = here.sync()
    assert not failed["ok"] and not failed.get("pushed") and "Main/a.md" not in here.files()
    here.synced()
    assert remote_files(world) == {"Main/b.md"}


def test_a_file_that_cannot_be_read_is_not_overwritten(tmp_path, monkeypatch):
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    here.write("Main/a.md", "one")
    here.synced()
    there.synced()
    there.write("Main/a.md", "there")
    there.synced()
    here.write("Main/a.md", "here")
    real = shutil.copy2

    def copy2(source, target, **kw):
        if str(source) == str(here.brains / "Main" / "a.md"):
            raise PermissionError(13, "in use")
        return real(source, target, **kw)
    with monkeypatch.context() as patch:
        patch.setattr(shutil, "copy2", copy2)
        done = here.synced()
    assert done["not_copied"] == 1 and done["not_copied_sample"] == ["Main/a.md"]
    assert here.files()["Main/a.md"] == "here" and sorted(here.files().values()) == ["here", "there"]
    settle(world)
    assert sorted(here.files().values()) == ["here", "there"]


def test_the_second_round_of_one_sync(tmp_path, monkeypatch):
    """Another machine pushes in between, twice the same file: what the first round put in place is not a local edit."""
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    here.write("Main/a.md", "one")
    here.write("Main/b.md", "one")
    here.synced()
    there.synced()
    there.write("Main/a.md", "two")
    there.write("Main/b.md", "two")
    there.synced()
    here.write("Main/own.md", "own")
    real, raced = git_brain._git, []

    def git(root, *args, **kw):
        if args[0] == "push" and not raced and str(root) == str(here.mirror):
            raced.append(True)
            there.write("Main/a.md", "three")
            there.delete("Main/b.md")
            other = str(there.mirror)
            git_brain._sync_mirror(str(there.brains), other)
            real(other, "add", "-A")
            real(other, "commit", "-m", "backup: in between")
            assert real(other, "push", args[1], "HEAD:refs/heads/main").returncode == 0
        return real(root, *args, **kw)
    monkeypatch.setattr(git_brain, "_git", git)
    here.synced()
    settle(world)
    assert here.files() == there.files() == {"Main/a.md": "three", "Main/own.md": "own"}


def test_the_remote_starts_a_new_history_while_a_sync_is_cut_off(tmp_path, monkeypatch):
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    here.write("Main/x.md", "x")
    here.synced()
    there.synced()
    there.write("Main/a.md", "a")
    there.write("Main/b.md", "b")
    there.synced()
    cut_while_applying(monkeypatch, here, 1)
    for args in (("checkout", "-q", "--orphan", "fresh"), ("commit", "-q", "-m", "x"),
                 ("push", "-q", "-f", (world / "remote.git").as_uri(), "HEAD:refs/heads/main")):
        assert git_brain._git(str(there.mirror), *args).returncode == 0
    settle(world)
    assert here.files() == there.files() == {"Main/x.md": "x", "Main/a.md": "a", "Main/b.md": "b"}


def test_a_mirror_with_a_single_commit(tmp_path, monkeypatch):
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    here.write("Main/x.md", "x")
    here.synced()
    here.write("Main/y.md", "y")
    here.synced()
    there.synced()
    subprocess.run(["git", "clone", "-q", "--depth", "1", (world / "remote.git").as_uri(), str(world / "shallow")], check=True)
    shutil.rmtree(here.mirror, onerror=sync_mirror.force)
    os.replace(world / "shallow", here.mirror)
    there.write("Main/a.md", "a")
    there.write("Main/b.md", "b")
    there.synced()
    here.delete("Main/y.md")
    cut_while_applying(monkeypatch, here, 1)
    settle(world)
    files = {rel: text for rel, text in here.files().items() if rel != "Main/y.md"}     # no reflog: y may come back
    assert files == {"Main/x.md": "x", "Main/a.md": "a", "Main/b.md": "b"} and here.files() == there.files()


def test_two_syncs_at_once(busy, tmp_path):
    world = copy_world(busy, tmp_path / "w")
    done = []
    both = [threading.Thread(target=lambda: done.append(Machine(world, "here").sync())) for _ in range(2)]
    for one in both:
        one.start()
    for one in both:
        one.join()
    assert sorted((one["ok"], bool(one.get("busy"))) for one in done) in ([(False, True), (True, False)],
                                                                         [(True, False), (True, False)])
    settle(world)
    assert wrong_after(world) == []


def test_brain_folders_that_differ_only_in_case(tmp_path):
    """Windows and macOS have one folder for both spellings. The remote has two."""
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    here.write("Shop/a.md", "a")
    here.synced()
    there.write("shop/b.md", "b")
    for _ in range(2):
        there.synced()
        here.synced()
    for files in (here.files(), there.files()):
        assert sorted(files.values()) == ["a", "b"]
    assert {rel.lower() for rel in remote_files(world)} == {"shop/a.md", "shop/b.md"}


def test_a_young_lock_is_waited_for(tmp_path, monkeypatch):
    (tmp_path / ".git" / "refs").mkdir(parents=True)
    lock = tmp_path / ".git" / "index.lock"
    lock.write_bytes(b"")
    begun = time.monotonic()
    sync_mirror.clear_locks(tmp_path, 0.6)
    assert not lock.exists() and time.monotonic() - begun > 0.3


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
