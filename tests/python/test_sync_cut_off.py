"""The GitHub sync ends in the middle, in any way, and the next one loses nothing (server/sync_step.py).

`sync_world.busy_world` has a bit of everything for one sync. It is cut off at one git call or file write after another;
the next syncs must bring every machine and the remote to the same, complete state. By default a sample of the points is
tried. All of them, about half an hour: THINKOS_SYNC_EVERY_POINT=1.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import git_brain
import sync_step
import sync_world
from sync_world import Killed, Machine, busy_world, copy_world, cut_while_applying, new_world, remote_files, settle, wrong_after

EVERY = 1 if os.environ.get("THINKOS_SYNC_EVERY_POINT") else 9
FILE_CALLS = ((os, "replace"), (os, "unlink"), (shutil, "copy2"), (shutil, "move"))


@pytest.fixture(autouse=True)
def no_wait_for_locks(monkeypatch):
    monkeypatch.setattr(sync_step, "LOCK_WAIT_S", 0)


@pytest.fixture(scope="module")
def busy(tmp_path_factory):
    return busy_world(tmp_path_factory.mktemp("busy") / "world")


def sync_cut_at(machine, point, how, **more):
    """One sync in which call number `point` goes wrong. Returns whether there was such a call."""
    count, run = [0], subprocess.run
    fails = {"killed before": Killed(), "killed after": Killed(), "disk full": OSError(28, "No space left on device")}

    def is_it():
        count[0] += 1
        return count[0] == point

    def git(cmd, *args, **kw):
        if not is_it():
            return run(cmd, *args, **kw)
        if how == "git fails":
            return run(["git", "--no-such-option"], *args, **kw)
        if how != "killed before":
            run(cmd, *args, **kw)
        raise fails.get(how) or subprocess.TimeoutExpired(cmd, 30)

    def broken(real):
        def call(*args, **kw):
            if is_it():
                if how == "killed after":
                    real(*args, **kw)
                raise fails[how]
            return real(*args, **kw)
        return call

    with pytest.MonkeyPatch.context() as patch:
        if how != "disk full":
            patch.setattr(subprocess, "run", git)
        if how in fails:
            for module, name in FILE_CALLS:
                patch.setattr(module, name, broken(getattr(module, name)))
        try:
            machine.sync(**more)
        except Killed:
            pass
    return count[0] >= point


@pytest.mark.parametrize("how", ["killed before", "killed after", "git runs too long", "git fails", "disk full"])
def test_cut_off_anywhere(busy, tmp_path, how):
    point = 1 + len(how) % EVERY
    while True:
        world = copy_world(busy, tmp_path / str(point))
        if not sync_cut_at(Machine(world, "here"), point, how):
            break
        settle(world)
        assert wrong_after(world) == [], f"{how} at call {point}"
        point += EVERY
    assert point > 20


def test_a_step_that_takes_too_long_after_the_merge(busy, tmp_path, monkeypatch):
    world = copy_world(busy, tmp_path / "w")
    here = Machine(world, "here")
    with monkeypatch.context() as patch:
        def slow(*_args):
            raise subprocess.TimeoutExpired(["git", "-C", "x", "commit"], 30)
        patch.setattr(git_brain, "_apply_tombstones", slow)
        failed = here.sync()
    assert not failed["ok"] and "git commit" in failed["error"] and not failed.get("pushed")
    settle(world)
    assert wrong_after(world) == []


def test_many_failures_in_a_row(busy, tmp_path, monkeypatch):
    world = copy_world(busy, tmp_path / "w")
    for files_done in (5, 0, 3, 1, 4, 2, 6, 6):
        cut_while_applying(monkeypatch, Machine(world, "here"), files_done, Killed if files_done % 2 else PermissionError)
    settle(world)
    assert wrong_after(world) == []


def test_edits_and_deletions_between_the_cut_and_the_next_sync(tmp_path, monkeypatch):
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    for name in "abcde":
        here.write(f"Main/{name}.md", "one")
    here.synced()
    there.synced()
    for name in "abcd":
        there.write(f"Main/{name}.md", "TWO")
    there.synced()
    cut_while_applying(monkeypatch, here, 2)            # a and b are in place, c and d are not
    assert [here.files()[f"Main/{name}.md"] for name in "abcd"] == ["TWO", "TWO", "one", "one"]
    here.write("Main/b.md", "b+2")                      # an edit of the new version, as long as the old one
    here.write("Main/c.md", "c+1")                      # and one of the old version: a conflict
    here.delete("Main/e.md")
    settle(world)
    for files in (here.files(), there.files()):
        assert files["Main/a.md"] == files["Main/d.md"] == "TWO"
        assert sorted(text for rel, text in files.items() if rel.startswith("Main/c")) == ["TWO", "c+1"]
        assert files["Main/b.md"] == "b+2" and "Main/e.md" not in files


def test_what_a_cut_off_sync_brought_does_not_beat_a_newer_edit(tmp_path, monkeypatch):
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    here.write("Main/a.md", "one")
    here.write("Main/b.md", "one")
    here.synced()
    there.synced()
    there.write("Main/a.md", "two")
    there.write("Main/b.md", "two")
    there.synced()
    cut_while_applying(monkeypatch, here, 1)
    there.write("Main/a.md", "three")
    there.synced()
    settle(world)
    assert here.files() == there.files() == {"Main/a.md": "three", "Main/b.md": "two"}


def test_an_edit_keeps_its_copy_when_the_disk_fills_up(tmp_path, monkeypatch):
    """The winner of a conflict never goes over the local file before the copy of that one is there."""
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    here.write("Main/both.canvas", "one")
    here.synced()
    there.synced()
    here.write("Main/both.canvas", "here")
    with monkeypatch.context() as patch:
        patch.setenv("GIT_COMMITTER_DATE", f"{sync_world.LONG_AGO} +0000")
        here.write("Main/other.md", "x")
        git_brain._sync_mirror(str(here.brains), str(here.mirror))
        for args in (("add", "-A"), ("commit", "-m", "backup: long ago")):
            assert git_brain._git(str(here.mirror), *args).returncode == 0
        commit = sync_step.head(here.mirror)
        sync_step.write(here.mirror, sync_step.Step(commit))
    there.write("Main/both.canvas", "there")
    there.synced()
    failed = cut_while_applying(monkeypatch, here, 0, OSError)
    assert not failed["ok"] and here.files()["Main/both.canvas"] == "here"
    settle(world)
    assert sorted(text for rel, text in here.files().items() if "both" in rel) == ["here", "there"]


CHILD = """
import sys, time
sys.path[:0] = {paths!r}
import git_brain, sync_step
from sync_world import Machine
from pathlib import Path
here = Machine(Path({world!r}), "here")
left, real = [{files_done}], sync_step.copy
def copy(source, target, **kw):
    if str(target).startswith(str(here.brains)):
        left[0] -= 1
        if left[0] < 0:
            print("now", flush=True)
            time.sleep(60)
    return real(source, target, **kw)
sync_step.copy = copy
here.sync()
"""


@pytest.mark.parametrize("files_done", [0, 3, 5])
def test_a_process_that_is_really_killed(busy, tmp_path, files_done):
    world = copy_world(busy, tmp_path / "w")
    code = CHILD.format(paths=[str(SERVER), str(Path(__file__).parent)], world=str(world), files_done=files_done)
    child = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "now"
    finally:
        child.kill()
        child.wait()
        child.stdout.close()
    settle(world)
    assert wrong_after(world) == []


def test_a_brain_that_is_copied_back_only_in_part(tmp_path, monkeypatch):
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    for name in "abcd":
        here.write(f"Shop/{name}.md", name)
    here.write("Main/x.md", "x")
    here.synced()
    there.synced()
    before = here.files()
    # An older version did this on its own for a folder that was gone (sync_brake.py asks now), and ended in the middle.
    shutil.rmtree(here.brains / "Shop")
    sync_step.write(here.mirror, sync_step.read(here.mirror)._replace(refill=("Shop",)))
    failed = cut_while_applying(monkeypatch, here, 2, PermissionError)
    assert not failed["ok"] and "Shop" in failed["error"] and not failed.get("pushed")
    cut_while_applying(monkeypatch, here, 1)
    settle(world)
    assert here.files() == there.files() == before


def test_an_emptied_folder_that_fills_only_in_part(tmp_path, monkeypatch):
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    for name in "abcd":
        here.write(f"Shop/{name}.md", name)
    here.synced()
    there.synced()
    before = here.files()
    for name in "abcd":
        here.delete(f"Shop/{name}.md")
    question, = here.synced()["waiting"]
    assert here.files() == {} and there.synced() and there.files() == before
    take_back = {"Shop": {"id": question["id"], "delete": False}}
    cut_while_applying(monkeypatch, here, 2, answers=take_back)
    assert len(here.files()) == 2
    question, = here.synced()["waiting"]                # the two that did not come are not deleted either
    assert question["here"] == 2 and len(remote_files(world)) == 4
    here.synced(answers={"Shop": {"id": question["id"], "delete": False}})
    settle(world)
    assert here.files() == there.files() == before


def test_a_deleted_brain_stays_deleted(tmp_path, monkeypatch):
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    here.write("Shop/a.md", "a")
    here.write("Main/x.md", "x")
    here.synced()
    there.synced()
    there.delete_brain("Shop")
    there.synced()
    with monkeypatch.context() as patch:                # in the trash already, and then the end
        def killed(*_args):
            raise Killed()
        patch.setattr(git_brain, "_let_new_work_wait", killed)
        with pytest.raises(Killed):
            here.sync()
    assert not (here.brains / "Shop").exists()
    settle(world)
    assert here.files() == there.files() == {"Main/x.md": "x"} and remote_files(world) == {"Main/x.md"}


def test_images_switched_on_later_are_fetched_not_deleted(tmp_path):
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    here.write("Main/x.md", "x")
    here.synced()
    there.write("Main/z.md", "z")
    there.write("Main/one.png", "1")
    there.write("Main/two.png", "2")
    there.synced(sync_images=True)
    here.synced()
    assert "Main/one.png" not in here.files()
    here.synced(sync_images=True)
    assert {"Main/one.png", "Main/two.png"} <= set(here.files()) and "Main/one.png" in remote_files(world)
    here.delete("Main/one.png")                         # from now on a missing one is a deleted one
    here.synced(sync_images=True)
    there.synced(sync_images=True)
    assert "Main/one.png" not in there.files() and "Main/two.png" in there.files()


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
