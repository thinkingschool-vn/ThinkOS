"""Two machines change the same things, and the GitHub sync loses no edit of either (server/sync_merge.py)."""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import shutil
import subprocess
import sys
import time
import types

import pytest

import accepted_brains
import git_brain
import self_starting
import sync_merge
import sync_mirror
import sync_step
from sync_world import Killed, Machine, cut_while_applying, new_world, remote_files, settle

LOOP = "---\ntype: loop\nname: l\nenabled: {on}\ninterval_min: {every}\n---\n\ndo it\n"
L = "Main/Javis/loops/l.md"


@pytest.fixture(autouse=True)
def no_wait_for_locks(monkeypatch):
    monkeypatch.setattr(sync_step, "LOCK_WAIT_S", 0)


def two(tmp_path, **files):
    """Two machines that are in step, with these files of the brain Main."""
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    here.write("Main/k.md", "k")
    for name, text in files.items():
        here.write(f"Main/{name}.md", text)
    here.synced()
    there.synced()
    return world, here, there


def texts(machine):
    return sorted(machine.files().values())


@pytest.mark.parametrize("last", [LOOP.format(on="true", every=30), None], ids=["edited there", "deleted there"])
def test_an_own_edit_back_to_an_earlier_version_of_the_other_machine(tmp_path, last):
    world, here, there = two(tmp_path)
    here.write(L, LOOP.format(on="true", every=60))
    settle(world)
    off = LOOP.format(on="false", every=60)
    there.write(L, off)
    there.synced()
    there.write(L, last) if last else there.delete(L)
    there.synced()
    time.sleep(1.1)
    here.write(L, off)                                  # the later one of the two edits
    assert here.synced()["conflicts"]
    settle(world)
    assert here.files()[L] == off and here.files() == there.files()
    assert not last or last in texts(here)


def test_an_edit_after_a_cut_is_an_edit(tmp_path, monkeypatch):
    """The cut off sync brought "two". The owner writes the same text again, later than the "three" of the other machine."""
    world, here, there = two(tmp_path, a="one", b="one")
    there.write("Main/a.md", "two")
    there.write("Main/b.md", "two")
    there.synced()
    cut_while_applying(monkeypatch, here, 1)
    there.write("Main/a.md", "three")
    there.synced()
    time.sleep(1.1)
    here.write("Main/a.md", "two")
    settle(world)
    assert here.files()["Main/a.md"] == "two" and "three" in texts(here) and here.files() == there.files()


def long_note():
    return [f"line {i} of the plan with some words {i * 7}\n" for i in range(100)]


@pytest.mark.parametrize("error", [Killed, OSError])
def test_an_edit_here_of_a_note_that_was_moved_and_rewritten_there(tmp_path, monkeypatch, error):
    base = long_note()
    world, here, there = two(tmp_path, **{"a-plan": "".join(base)})
    there.delete("Main/a-plan.md")
    there.write("Main/b-plan.md", "".join(f"REWRITTEN {i}\n" if 8 <= i < 50 else line for i, line in enumerate(base)))
    there.synced()
    mine = [line for i, line in enumerate(base) if not 56 <= i < 97]
    here.write("Main/a-plan.md", "".join([*mine[:2], "MY NEW LINE\n", *mine[3:]]))
    cut_while_applying(monkeypatch, here, 0, error)
    assert any("MY NEW LINE" in text for text in texts(here))
    settle(world)
    for machine in (here, there):
        assert any("MY NEW LINE" in text for text in texts(machine)) and any("REWRITTEN" in text for text in texts(machine))


def test_a_conflict_copy_is_never_merged_into(tmp_path, monkeypatch):
    """git would take the copy for the renamed note, and write the other machine's text into it."""
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    here.write("Main/n.md", "text one\n")
    here.synced()
    there.write("Main/n.md", "text two\n")
    there.synced()
    (here.brains / "Main/n.md").rename(here.brains / "Main/moved.md")
    with monkeypatch.context() as patch:
        def killed(*_args):
            raise Killed()
        patch.setattr(sync_step, "in_place", killed)
        with pytest.raises(Killed):
            here.sync()
    settle(world)
    for machine in (here, there):
        assert {"text one\n", "text two\n"} <= set(texts(machine))


def test_the_first_sync_of_two_machines_ends_before_the_conflict_copy_is_there(tmp_path, monkeypatch):
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    there.write("Main/a.md", "there")
    there.synced()
    here.write("Main/a.md", "here")
    for error in (Killed, OSError):
        cut_while_applying(monkeypatch, here, 0, error)
    settle(world)
    assert texts(here) == texts(there) == ["here", "there"]


def test_edits_while_the_sync_runs(tmp_path, monkeypatch):
    world, here, there = two(tmp_path, a="one", b="one", c="one", d="one")
    there.write("Main/a.md", "there")
    there.write("Main/new.md", "there too")
    there.delete("Main/b.md")
    there.synced()
    real = subprocess.run

    def run(cmd, *args, **kw):
        if "fetch" in cmd:
            here.write("Main/a.md", "here")
            os.utime(here.brains / "Main/a.md", (1_700_000_000,) * 2)       # from a backup, with its old date
            here.write("Main/new.md", "here too")
            here.write("Main/b.md", "b is needed")
            here.delete("Main/c.md")
        return real(cmd, *args, **kw)
    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "run", run)
        done = here.synced()
    assert len(done["conflicts"]) == 2
    settle(world)
    for machine in (here, there):
        files = machine.files()
        assert files["Main/a.md"] == "here" and files["Main/new.md"] == "here too" and files["Main/b.md"] == "b is needed"
        assert {"there", "there too"} <= set(files.values()) and "Main/c.md" not in files


@pytest.mark.parametrize("fails", [0, 1, 2, 3, 4, 5])
def test_a_question_to_git_that_fails_is_not_a_no(tmp_path, monkeypatch, fails):
    """HEAD and the last common commit are asked for several times. Without an answer the sync stops, or changes nothing."""
    world, here, there = two(tmp_path, a="one", b="one")
    there.write("Main/new.md", "new")
    there.delete("Main/b.md")
    there.synced()
    here.write("Main/a.md", "here")
    real, asked = git_brain._git, [0]

    def git(root, *args, **kw):
        if str(root) == str(here.mirror) and (args[0] == "merge-base" or args[0] == "rev-parse" and "HEAD" in args[-1]):
            asked[0] += 1
            if asked[0] == fails + 3:
                return real(root, "no-such-command")
        return real(root, *args, **kw)
    with monkeypatch.context() as patch:
        patch.setattr(git_brain, "_git", git)
        here.sync()
    settle(world)
    assert here.files() == there.files() == {"Main/k.md": "k", "Main/a.md": "here", "Main/new.md": "new"}


# ---- names ----

def test_a_renamed_file_leaves_its_old_name(tmp_path):
    world, here, there = two(tmp_path, note="hello")
    here.write(L, LOOP.format(on="true", every=5))
    settle(world)
    (here.brains / L).rename(here.brains / "Main/Javis/loops/new.md")
    (here.brains / "Main/note.md").rename(here.brains / "Main/moved.md")
    settle(world)
    assert set(here.files()) == set(there.files()) == {"Main/k.md", "Main/moved.md", "Main/Javis/loops/new.md"}


def test_an_edit_follows_a_loop_to_its_new_name(tmp_path, monkeypatch):
    world, here, there = two(tmp_path)
    here.write(L, LOOP.format(on="true", every=5) + "".join(long_note()))
    settle(world)
    (here.brains / L).rename(here.brains / "Main/Javis/loops/new.md")
    there.write(L, LOOP.format(on="true", every=99) + "".join(long_note()))
    there.synced()
    cut_while_applying(monkeypatch, here, 1)
    settle(world)
    loops = {rel: text for rel, text in here.files().items() if "loops" in rel}
    assert list(loops) == ["Main/Javis/loops/new.md"] and "99" in loops["Main/Javis/loops/new.md"]
    assert here.files() == there.files()


def test_only_the_case_of_a_name_changes(tmp_path):
    world, here, there = two(tmp_path, note="hello")
    (here.brains / "Main/note.md").rename(here.brains / "Main/Note.md")
    settle(world)
    assert sorted(texts(there)) == sorted(texts(here)) == ["hello", "k"]


def test_long_names(tmp_path):
    world, here, there = two(tmp_path)
    name = "x" * 245
    long = here.brains / "Main" / f"{name}.md"
    if os.name == "nt":                                 # without long paths Windows stops at 260 in all
        name = "x" * max(1, 255 - len(str(here.mirror / "Main")) - 5)
        long = here.brains / "Main" / f"{name}.md"
    long.write_text("one")
    settle(world)
    assert f"Main/{name}.md" in remote_files(world) and there.files()[f"Main/{name}.md"] == "one"
    copy = sync_merge.conflict_name(f"Main/{'é' * 120}.md", "local", "0123456789")
    assert len(copy.rpartition("/")[2].encode("utf-8")) <= 200 and copy.endswith(".md")


def test_a_conflict_copy_takes_no_name_that_is_there():
    names = {"Main/a.md"}
    for _ in range(3):
        names.add(sync_merge.conflict_name("Main/a.md", "local", "0123456789", names.__contains__))
    assert len(names) == 4 and all(name.endswith(".md") for name in names)


def test_an_edited_conflict_copy_is_not_overwritten(tmp_path, monkeypatch):
    """The same conflict again, after a cut and in the same second. Meanwhile somebody wrote into the first copy."""
    monkeypatch.setattr(sync_merge.time, "strftime", lambda *_args: "20270101-000000")
    world, here, there = two(tmp_path, a="one")
    there.write("Main/a.md", "there")
    there.write("Main/z.md", "z")
    there.synced()
    here.write("Main/a.md", "here")
    cut_while_applying(monkeypatch, here, 1)
    copy = next(rel for rel in here.files() if ".conflict-" in rel)
    here.write(copy, "my notes on it")
    settle(world)
    assert set(texts(here)) == {"k", "z", "here", "there", "my notes on it"} and here.files() == there.files()


@pytest.mark.parametrize("edited", [False, True])
@pytest.mark.parametrize("folder_first", [False, True])
def test_a_file_becomes_a_folder_or_the_other_way_round(tmp_path, folder_first, edited):
    world, here, there = two(tmp_path)
    before, after = ("Main/p.md/in.md", "Main/p.md") if folder_first else ("Main/p.md", "Main/p.md/in.md")
    here.write(before, "before")
    settle(world)
    shutil.rmtree(there.brains / "Main/p.md") if folder_first else there.delete(before)
    there.write(after, "after")
    if edited:
        here.write(before, "before, edited")
    there.synced()
    settle(world)
    settle(world)
    assert texts(here) == (["after", "before, edited", "k"] if edited else ["after", "k"])
    assert here.files() == there.files() and remote_files(world) == set(here.files())


@pytest.mark.parametrize("fails", [False, True])
def test_a_file_here_and_a_folder_there(tmp_path, monkeypatch, fails):
    world, here, there = two(tmp_path)
    here.write("Main/p.md", "file")
    there.write("Main/p.md/in.md", "inner")
    there.synced()
    if fails:
        for _ in range(3):
            cut_while_applying(monkeypatch, here, 1, PermissionError)
            time.sleep(1.1)
    settle(world)
    assert texts(here) == texts(there) == ["file", "inner", "k"] and "Main/p.md/in.md" in here.files()
    assert here.files() == there.files()


def test_two_copies_in_one_second(tmp_path, monkeypatch):
    world, here, there = two(tmp_path, a="one")
    third = Machine(world, "third")
    third.synced()
    monkeypatch.setattr(git_brain.time, "strftime", lambda *_args: "20270101-000000")
    for machine, text in ((here, "here"), (there, "there"), (third, "third")):
        machine.write("Main/a.md", text)
    for machine in (here, there, third, here, there):
        machine.synced()
    assert {"here", "there", "third"} <= set(texts(here)) and here.files() == there.files() == third.files()


def test_a_conflict_copy_of_a_loop_does_not_run(tmp_path):
    import self_improve
    world, here, there = two(tmp_path)
    here.write(L, LOOP.format(on="true", every=1))
    settle(world)
    here.write(L, LOOP.format(on="true", every=2))
    there.write(L, LOOP.format(on="true", every=3))
    settle(world)
    here.write("Main/Javis/loops/l.conflict-local-20260101-000000.md", LOOP.format(on="true", every=4))     # an older version's
    brain = here.brains / "Main"
    assert len(list((brain / "Javis/loops").iterdir())) == 3
    assert len(list((brain / "Javis/loops").glob("*.md"))) == 2
    assert len(self_starting.items(brain)) == 1
    reader = self_improve.LoopFeature.__new__(self_improve.LoopFeature)
    reader.deps = types.SimpleNamespace(brain_root=lambda one: one)
    assert [loop["slug"] for loop in reader.list_loops(str(brain))] == ["l"]


# ---- a damaged mirror ----

def empty(*names):
    def damage(machine):
        for name in names:
            (machine.mirror / ".git" / name).write_bytes(b"")
    return damage


def empty_objects(machine):
    for one in (machine.mirror / ".git/objects").rglob("*"):
        if one.is_file():
            one.chmod(0o600)
            one.write_bytes(b"")


def no_mirror(machine):
    shutil.rmtree(machine.mirror, onerror=sync_mirror.force)


@pytest.mark.parametrize("damage", [empty("ORIG_HEAD", "FETCH_HEAD"), empty("config"), empty("packed-refs", "HEAD"),
                                    empty("shallow"), empty_objects, no_mirror],
                         ids=["passing", "config", "refs", "shallow", "objects", "gone"])
def test_a_damaged_mirror_mends_itself(tmp_path, damage):
    world, here, there = two(tmp_path, a="one", b="one", c="one")
    there.write("Main/a.md", "there")
    there.write("Main/c.md", "changed there")
    there.synced()
    damage(here)
    here.write("Main/a.md", "here")
    here.delete("Main/b.md")
    settle(world)
    for machine in (here, there):
        files = machine.files()
        assert {"here", "there"} <= set(files.values()) and "Main/b.md" not in files
        assert files["Main/c.md"] == "changed there" and len(files) == 4


@pytest.mark.parametrize("cut", [False, True])
def test_a_brain_that_lost_files_together_with_the_mirror_gets_them_back(tmp_path, monkeypatch, cut):
    world, here, there = two(tmp_path, **{f"n{i}": f"note {i}" for i in range(20)})
    here.write("Shop/s.md", "s")
    here.write("Shop/t.md", "t")
    settle(world)
    before = here.files()
    no_mirror(here)
    for i in range(12):
        here.delete(f"Main/n{i}.md")
    here.write("Main/n15.md", "an older one")           # from a backup, say: nobody knows if it is an edit
    here.delete("Shop/t.md")                            # one of another brain: that is the owner's deletion
    if cut:
        cut_while_applying(monkeypatch, here, 10)       # now only two are missing
    settle(world)
    del before["Shop/t.md"]
    assert set(before.values()) <= set(texts(here)) and here.files() == there.files()
    assert len(here.files()) == len(before) + 1 and "an older one" in texts(here)


def test_an_object_of_a_fetch_that_was_cut_off_is_empty(tmp_path, monkeypatch):
    world, here, there = two(tmp_path)
    there.write("Main/n.md", "from there")
    there.synced()
    real = subprocess.run

    def run(cmd, *args, **kw):
        done = real(cmd, *args, **kw)
        if "fetch" in cmd:
            raise Killed()
        return done
    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "run", run)
        with pytest.raises(Killed):
            here.sync()
    blob = git_brain._git(str(here.mirror), "rev-parse", "FETCH_HEAD:Main/n.md").stdout.strip()
    at = here.mirror / ".git/objects" / blob[:2] / blob[2:]
    at.chmod(0o600)
    at.write_bytes(b"")
    here.synced()
    assert here.files()["Main/n.md"] == "from there"


def test_a_half_restored_brain_and_then_a_damaged_mirror(tmp_path, monkeypatch):
    world, here, there = two(tmp_path, a="a", b="b", c="c")
    before = here.files()
    here.write("Other/x.md", "x")
    settle(world)
    shutil.rmtree(here.brains / "Main")
    cut_while_applying(monkeypatch, here, 2)            # half of it is back
    empty_objects(here)
    time.sleep(1.1)
    there.write("Main/a.md", "a2")
    there.synced()
    assert not cut_while_applying(monkeypatch, here, 0, OSError)["ok"]
    settle(world)
    files = {rel: text for rel, text in here.files().items() if ".conflict-" not in rel}
    assert files == {**before, "Main/a.md": "a2", "Other/x.md": "x"} and here.files() == there.files()


# ---- brains that may run work by themselves ----

@pytest.fixture
def accepted(tmp_path, monkeypatch):
    def make(machine):
        state = machine.home / "state"
        state.mkdir()
        mine = accepted_brains.AcceptedBrains(state, lambda: str(machine.brains))
        mine.open(True)
        mine.accept(machine.brains / "Main")
        monkeypatch.setattr(accepted_brains, "current", mine)
        return lambda: mine.accepts(machine.brains / "Main")
    return make


@pytest.mark.parametrize("damage", [empty_objects, no_mirror])
def test_a_mirror_made_anew_stops_no_work_of_a_single_machine(tmp_path, accepted, damage):
    here = Machine(new_world(tmp_path / "w"), "here")
    here.write(L, LOOP.format(on="true", every=1))
    here.write("Main/Javis/loops/old.md", LOOP.format(on="true", every=2))
    runs = accepted(here)
    here.synced()
    damage(here)
    here.write(L, LOOP.format(on="true", every=3))
    here.delete("Main/Javis/loops/old.md")
    here.synced()
    assert runs() and list(here.files()) == [L] and "3" in here.files()[L]


def test_own_work_that_comes_back_to_a_single_machine_goes_on(tmp_path, accepted):
    here = Machine(new_world(tmp_path / "w"), "here")
    for i in range(8):
        here.write(f"Main/Javis/loops/l{i}.md", LOOP.format(on="true", every=i + 1))
    runs, before = accepted(here), here.files()
    here.synced()
    no_mirror(here)
    for i in range(7):
        here.delete(f"Main/Javis/loops/l{i}.md")
    here.synced()
    assert runs() and here.files() == before


def test_a_loop_added_as_the_sync_begins(tmp_path, accepted, monkeypatch):
    world, here, there = two(tmp_path)
    runs = accepted(here)
    there.write("Main/n.md", "n")
    there.synced()
    real = git_brain._sync_mirror

    def snapshot(*args, **kw):
        here.write(L, LOOP.format(on="true", every=1))
        return real(*args, **kw)
    monkeypatch.setattr(git_brain, "_sync_mirror", snapshot)
    here.synced()
    assert runs() and "Main/n.md" in here.files()


def test_work_that_could_not_be_copied_stops_nothing(tmp_path, accepted, monkeypatch):
    world, here, there = two(tmp_path)
    runs = accepted(here)
    there.write(L, LOOP.format(on="true", every=1))
    there.synced()
    assert not cut_while_applying(monkeypatch, here, 0, PermissionError)["ok"]
    assert L not in here.files() and runs()
    here.synced()
    assert L in here.files() and not runs()             # now it is there, and waits


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
