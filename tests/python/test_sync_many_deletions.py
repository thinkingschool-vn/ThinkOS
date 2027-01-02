"""One sync would delete very many files: it stops for that brain and asks the owner (server/sync_brake.py)."""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import random
import shutil
import subprocess
import sys
import time

import pytest

import accepted_brains
import git_brain
import sync_brake
import sync_mirror
import sync_step
from sync_world import LONG_AGO, Killed, Machine, copy_world, cut_while_applying, new_world, remote_files, settle
from test_sync_cut_off import EVERY, sync_cut_at

STEP = 1 if EVERY == 1 else 19        # a cut of each kind at every 19th call
LOOP = "---\ntype: loop\nname: l\nenabled: true\ninterval_min: 60\n---\n\ndo it\n"


@pytest.fixture(autouse=True)
def no_wait_for_locks(monkeypatch):
    monkeypatch.setattr(sync_step, "LOCK_WAIT_S", 0)


def note(brain, n):
    return f"{brain}/n{n:03}.md"


def two(tmp_path, count=40):
    """Two machines in step, each with the brains Main and Shop of `count` notes."""
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    for brain in ("Main", "Shop"):
        for n in range(count):
            here.write(note(brain, n), f"{brain} {n}\n" + f"the text of note {n * 7919} in {brain}\n" * 5)
    here.synced()
    there.synced()
    return world, here, there


def answer(machine, delete, brain="Shop", question=None):
    """What the button of the owner does."""
    question = question or waiting(machine)[brain]
    return machine.synced(answers={brain: {"id": question["id"], "delete": delete}})


def waiting(machine):
    step = sync_step.read(machine.mirror)
    return step.waiting.get("brains", {}) if step else {}


def lose(machine, brain="Shop", keep=0):
    for path in sorted((machine.brains / brain).glob("*.md"))[keep:]:
        path.unlink()


def shop(machine_or_files):
    files = machine_or_files if isinstance(machine_or_files, set) else machine_or_files.files()
    return {rel for rel in files if rel.startswith("Shop/")}


def wipe(machine, how):
    if how == "folder gone":
        shutil.rmtree(machine.brains / "Shop")
    elif how == "folder empty":
        lose(machine)
    elif how == "most files gone":
        lose(machine, keep=5)
    else:                                   # what the app puts into a brain that it finds empty
        lose(machine)
        machine.write("Shop/CLAUDE.md", "fresh\n")
        machine.write("Shop/memory/MEMORY.md", "fresh\n")


LOSSES = ["folder gone", "folder empty", "most files gone", "made anew by the app"]


# ---- this machine lost files ----

@pytest.mark.parametrize("how", LOSSES)
def test_a_machine_that_lost_a_brain_deletes_it_nowhere(tmp_path, how):
    world, here, there = two(tmp_path)
    before = there.files()
    wipe(here, how)
    left = here.files()
    there.write("Main/new.md", "from there")
    there.synced()
    for _ in range(3):
        done = here.synced()
        there.synced()
        asked, = done["waiting"]
        assert asked["brain"] == "Shop" and asked["here"] == (35 if how == "most files gone" else 40)
        assert asked["there"] == 0 and len(asked["sample"]) == sync_brake.SAMPLE
        assert asked["sample"][0].startswith("Shop/n")
    assert here.files() == {**left, "Main/new.md": "from there"}            # the other brain goes on, this one waits
    assert {rel: text for rel, text in there.files().items() if rel in before} == before


def test_both_brains_gone_at_once_like_a_disk_that_is_not_mounted(tmp_path):
    world, here, there = two(tmp_path)
    before = there.files()
    aside = here.home / "aside"
    here.brains.rename(aside)
    here.brains.mkdir()
    done = here.synced()
    assert {one["brain"] for one in done["waiting"]} == {"Main", "Shop"}
    assert here.files() == {} and remote_files(world) == set(before)        # nothing is put where the disk belongs
    there.write("Shop/n000.md", "edited there")
    there.synced()
    here.synced()
    shutil.rmtree(here.brains)
    aside.rename(here.brains)                                               # the disk is back
    here.write("Main/n001.md", "edited here")
    done = here.synced()
    there.synced()
    assert not done["waiting"] and not waiting(here)
    assert here.files() == there.files() == {**before, "Shop/n000.md": "edited there", "Main/n001.md": "edited here"}


@pytest.mark.parametrize("how", LOSSES)
def test_taking_the_files_back(tmp_path, how):
    world, here, there = two(tmp_path)
    before = there.files()
    wipe(here, how)
    here.synced()
    there.write("Shop/n001.md", "edited there")
    there.write("Shop/more.md", "new there")
    there.synced()
    here.synced()
    done = answer(here, delete=False)
    assert not done["waiting"] and not waiting(here)
    settle(world)
    got = here.files()
    assert got == there.files()
    assert {**before, "Shop/n001.md": "edited there", "Shop/more.md": "new there"}.items() <= got.items()


def test_the_owner_says_that_the_files_are_to_go(tmp_path):
    world, here, there = two(tmp_path)
    lose(here, keep=5)
    here.synced()
    assert not answer(here, delete=True)["waiting"]
    settle(world)                       # the other machine got the answer of its owner's first machine as a mass deletion
    assert waiting(there) and len([rel for rel in there.files() if rel.startswith("Shop/")]) == 40
    answer(there, delete=True)
    settle(world)
    assert here.files() == there.files() and len([rel for rel in here.files() if rel.startswith("Shop/")]) == 5


# ---- the other direction ----

def old_version_pushes(world, tmp_path, remove=(), write=()):
    """An older ThinkOS, or anybody with git, changes the repository without asking."""
    clone = tmp_path / "old"
    shutil.rmtree(clone, onerror=sync_mirror.force)

    def git(*args):
        subprocess.run(["git", "-C", str(clone), "-c", "user.name=o", "-c", "user.email=o@x", *args], check=True,
                       capture_output=True)
    subprocess.run(["git", "clone", "-q", "-b", "main", str(world / "remote.git"), str(clone)], check=True)
    for rel in remove:
        (clone / rel).unlink()
    for rel, text in dict(write).items():
        (clone / rel).write_bytes(text.encode())
    git("add", "-A")
    git("commit", "-q", "-m", "x")
    git("push", "-q", "origin", "HEAD:main")


def test_a_mass_deletion_in_the_repository_is_not_followed(tmp_path):
    world, here, there = two(tmp_path)
    before = here.files()
    old_version_pushes(world, tmp_path, [note("Shop", n) for n in range(40)], {"Main/n000.md": "edited"})
    for machine in (here, there, here, there):
        asked, = machine.synced()["waiting"]
        assert (asked["brain"], asked["here"], asked["there"]) == ("Shop", 0, 40)
    assert here.files() == there.files() == {**before, "Main/n000.md": "edited"}
    answer(here, delete=False)                  # the repository gets them again
    assert set(before) == remote_files(world)
    settle(world)
    assert not waiting(here) and not waiting(there)
    assert here.files() == there.files() == {**before, "Main/n000.md": "edited"}


def test_a_mass_deletion_in_the_repository_that_was_meant(tmp_path):
    world, here, there = two(tmp_path)
    old_version_pushes(world, tmp_path, [note("Shop", n) for n in range(30)])
    here.synced()
    here.write("Shop/n003.md", "edited while it waits")
    here.write("Shop/mine.md", "new while it waits")
    here.synced()
    asked = waiting(here)["Shop"]
    assert asked["there"] == 29                                     # an edited file is not deleted
    answer(here, delete=True)
    shop = {rel: text for rel, text in here.files().items() if rel.startswith("Shop/")}
    assert len(shop) == 12 and shop["Shop/n003.md"] == "edited while it waits" and shop["Shop/mine.md"] == "new while it waits"
    assert set(here.files()) == remote_files(world)


# ---- what is asked and what not ----

@pytest.mark.parametrize("lost, has, asks", [
    (1, 40, False), (5, 40, False), (9, 40, False), (10, 40, True), (10, 51, False), (99, 5000, False), (100, 5000, True),
    (3, 5, False), (4, 7, True), (4, 8, False), (1, 1, True), (3, 3, True), (0, 0, False), (0, 9, False)])
def test_the_limit(lost, has, asks):
    assert sync_brake.too_many(lost, has) is asks


def test_daily_tidying_is_not_asked_about(tmp_path):
    world, here, there = two(tmp_path)
    for n in range(8):
        here.delete(note("Shop", n))
    assert not here.synced()["waiting"]
    there.synced()
    assert here.files() == there.files() and len(here.files()) == 72


def test_moving_and_renaming_is_not_deleting(tmp_path):
    world, here, there = two(tmp_path)
    (here.brains / "Shop/archive").mkdir()
    for n in range(35):
        (here.brains / note("Shop", n)).rename(here.brains / f"Shop/archive/{n}.md")
    here.write("Shop/archive/3.md", (here.brains / "Shop/archive/3.md").read_text() + "one more line\n")
    assert not here.synced()["waiting"]
    assert not there.synced()["waiting"]
    assert here.files() == there.files()
    (here.brains / "Shop").rename(here.brains / "Store")            # the whole brain, by hand
    assert not here.synced()["waiting"]
    there.synced()
    assert here.files() == there.files() and not any(rel.startswith("Shop/") for rel in there.files())


def test_a_copy_that_was_there_before_does_not_count_as_moved(tmp_path):
    world, here, there = two(tmp_path)
    for n in range(40):
        here.write(f"Main/copy{n}.md", here.files()[note("Shop", n)])
    here.synced()
    there.synced()
    shutil.rmtree(here.brains / "Shop")
    assert [one["brain"] for one in here.synced()["waiting"]] == ["Shop"]


def test_a_brain_deleted_in_the_app_is_deleted_everywhere(tmp_path):
    world, here, there = two(tmp_path)
    here.delete_brain("Shop")
    for machine in (here, there, here):
        assert not machine.synced()["waiting"]
    assert here.files() == there.files() and len(here.files()) == 40
    assert list(there.trash.glob("Shop__*"))


def test_a_brain_that_waits_can_still_be_deleted_in_the_app(tmp_path):
    world, here, there = two(tmp_path)
    lose(here, keep=5)
    here.synced()
    here.delete_brain("Shop")
    assert not here.synced()["waiting"] and not waiting(here)
    settle(world)
    assert here.files() == there.files() and len(here.files()) == 40


def test_a_marker_that_is_older_than_the_brain_does_not_hide_a_loss(tmp_path):
    """The default brain is never deleted by a marker (protected_names)."""
    world, here, there = two(tmp_path)
    shutil.rmtree(here.brains / "Shop")
    git_brain.write_tombstone(str(here.brains), "Shop")
    assert [one["brain"] for one in here.synced(protected_names={"Shop"})["waiting"]] == ["Shop"]
    assert len(remote_files(world)) == 80


def test_a_new_machine_gets_everything_without_a_question(tmp_path):
    world, here, there = two(tmp_path)
    third = Machine(world, "third")
    assert not third.synced()["waiting"]
    assert third.files() == here.files()


def test_files_that_this_machine_does_not_sync_do_not_hide_an_empty_brain(tmp_path):
    world = new_world(tmp_path / "w")
    here, there = Machine(world, "here"), Machine(world, "there")
    for n in range(3):
        there.write(f"Shop/{n}.md", str(n))
    for n in range(20):
        there.write(f"Shop/{n}.png", str(n))
    there.synced(sync_images=True)
    here.synced()
    for n in range(3):
        here.delete(f"Shop/{n}.md")
    assert here.synced()["waiting"]


# ---- the answer ----

def test_an_old_answer_does_not_count_for_a_larger_deletion(tmp_path):
    world, here, there = two(tmp_path)
    lose(here, keep=25)
    here.synced()
    first = waiting(here)["Shop"]
    lose(here, keep=5)
    asked, = answer(here, delete=True, question=first)["waiting"]
    assert asked["id"] != first["id"] and asked["here"] == 35 and asked["since"] == first["since"]
    assert len(remote_files(world)) == 80


def test_an_edit_on_the_other_side_makes_an_answer_old(tmp_path):
    world, here, there = two(tmp_path)
    lose(here, keep=5)
    here.synced()
    first = waiting(here)["Shop"]
    there.write(note("Shop", 20), "edited there")
    there.synced()
    assert answer(here, delete=True, question=first)["waiting"]
    answer(here, delete=True)
    settle(world)
    assert here.files()[note("Shop", 20)] == "edited there"


def test_an_answer_before_anybody_was_asked_does_nothing(tmp_path):
    world, here, there = two(tmp_path)
    lose(here, keep=5)
    other = Machine(shutil.copytree(world, tmp_path / "copy"), "here")
    other.synced()
    question = waiting(other)["Shop"]
    assert answer(here, delete=True, question=question)["waiting"]
    assert len(remote_files(world)) == 80


def test_once_asked_it_waits_also_below_the_limit(tmp_path):
    """Files come back one by one. The last ones are not deleted because they are few."""
    world, here, there = two(tmp_path)
    before = here.files()
    lose(here, keep=5)
    here.synced()
    for n in range(5, 38):
        here.write(note("Shop", n), before[note("Shop", n)])
    asked, = here.synced()["waiting"]
    assert asked["here"] == 2 and len(remote_files(world)) == 80
    for n in (38, 39):
        here.write(note("Shop", n), before[note("Shop", n)])
    assert not here.synced()["waiting"] and not waiting(here)


@pytest.mark.parametrize("delete", [False, True])
@pytest.mark.parametrize("files_done", [0, 7, 33])
@pytest.mark.parametrize("error", [Killed, OSError])
def test_an_answer_that_is_cut_off_is_asked_again(tmp_path, monkeypatch, delete, files_done, error):
    world, here, there = two(tmp_path)
    before = there.files()
    lose(here, keep=5)
    here.synced()
    take_back = {"Shop": {"id": waiting(here)["Shop"]["id"], "delete": False}}
    cut_while_applying(monkeypatch, here, files_done, error, answers=take_back)
    asked, = here.synced()["waiting"]
    assert asked["here"] == 35 - files_done and remote_files(world) == set(before)
    answer(here, delete)
    there.synced()
    if delete:
        assert len([rel for rel in remote_files(world) if rel.startswith("Shop/")]) == 5 + files_done
    else:
        assert here.files() == there.files() == before


def test_an_answer_that_cannot_reach_github_changes_nothing(tmp_path):
    world, here, there = two(tmp_path)
    lose(here, keep=5)
    here.synced()
    question = waiting(here)["Shop"]
    (world / "remote.git").rename(world / "away.git")
    for delete in (True, False):
        done = here.sync(answers={"Shop": {"id": question["id"], "delete": delete}})
        assert not done["ok"] and "waiting" not in done
    (world / "away.git").rename(world / "remote.git")
    assert waiting(here)["Shop"]["id"] == question["id"] and len(here.files()) == 45
    assert len(remote_files(world)) == 80


# ---- while it waits ----

def test_edits_of_both_sides_while_it_waits(tmp_path):
    world, here, there = two(tmp_path)
    lose(here, keep=10)
    here.synced()
    here.write(note("Shop", 1), "here\n")
    there.write(note("Shop", 2), "there\n")
    here.write(note("Shop", 3), "both: here\n")
    there.write(note("Shop", 3), "both: there\n")
    here.write("Shop/new-here.md", "n")
    there.delete(note("Shop", 4))
    there.synced()
    for _ in range(2):
        assert here.synced()["waiting"] and not here.synced()["conflicts"]
        there.synced()
    assert here.files()[note("Shop", 1)] == "here\n" and "Shop/new-here.md" not in there.files()
    done = answer(here, delete=False)
    assert len(done["conflicts"]) == 2                  # the files of GitHub count, and the two edits here stay beside them
    settle(world)
    got = here.files()
    assert got == there.files() and len(shop(here)) == 43
    assert got[note("Shop", 1)].startswith("Shop 1\n") and got[note("Shop", 2)] == "there\n"
    assert got[note("Shop", 3)] == "both: there\n" and got["Shop/new-here.md"] == "n"
    assert note("Shop", 4) in got                   # deleted over there meanwhile: it was among the files that were asked about
    assert {"here\n", "both: here\n"} <= set(got.values())


def test_waiting_does_not_fill_the_history(tmp_path):
    world, here, there = two(tmp_path)
    lose(here, keep=5)
    here.synced()

    def commits():
        return subprocess.run(["git", "-C", str(world / "remote.git"), "rev-list", "--count", "main"], capture_output=True,
                              text=True, check=True).stdout
    count = commits()
    for _ in range(3):
        here.synced()
    assert commits() == count


def test_a_mirror_made_anew_while_it_waits_loses_nothing(tmp_path):
    world, here, there = two(tmp_path)
    before = there.files()
    lose(here, keep=5)
    here.synced()
    there.write(note("Shop", 1), "edited there")
    there.synced()
    here.synced()
    shutil.rmtree(here.mirror, onerror=sync_mirror.force)
    settle(world)
    if waiting(here):
        answer(here, delete=False)
        settle(world)
    assert here.files() == there.files() and set(here.files()) >= set(before)
    assert "edited there" in here.files().values()


def test_what_both_had_survives_the_housekeeping_of_git(tmp_path):
    world, here, there = two(tmp_path)
    lose(here, keep=5)
    here.synced()
    assert git_brain._git(str(here.mirror), "gc", "--prune=now", "-q").returncode == 0
    assert here.synced()["waiting"]
    answer(here, delete=False)
    settle(world)
    assert len(here.files()) == 80


def test_the_repository_is_gone_or_a_new_one(tmp_path):
    """The branch is not there: what this machine sends has the files that it lost."""
    world, here, there = two(tmp_path)
    before = here.files()
    shutil.rmtree(here.brains / "Shop")
    shutil.rmtree(world / "remote.git", onerror=sync_mirror.force)
    subprocess.run(["git", "init", "--bare", "-q", "-b", "main", str(world / "remote.git")], check=True)
    assert here.synced()["waiting"]
    assert remote_files(world) == set(before)
    answer(here, delete=False)
    assert here.files() == before


def test_another_machine_sends_while_this_one_does(tmp_path, monkeypatch):
    """The push is refused and the merge is done a second time; the brain that waits is still as it was."""
    world, here, there = two(tmp_path)
    lose(here, keep=5)
    here.write(note("Shop", 1), "edited here")
    here.write("Main/x.md", "x")
    left = here.files()
    real, pushed = subprocess.run, []

    def run(cmd, *args, **kw):
        if "push" in cmd and str(here.mirror) in cmd and not pushed:
            pushed.append(1)
            there.write("Main/y.md", "y")
            there.write("Shop/z.md", "z")
            with monkeypatch.context() as inner:
                inner.setattr(subprocess, "run", real)
                inner.setattr(git_brain, "_SYNC_LOCK", __import__("threading").Lock())
                there.synced()
        return real(cmd, *args, **kw)
    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "run", run)
        asked, = here.synced()["waiting"]
    assert asked["here"] == 35 and here.files() == {**left, "Main/y.md": "y"}
    answer(here, delete=False)
    settle(world)
    assert here.files() == there.files() and "edited here" in here.files().values() and len(here.files()) == 84


def test_work_that_came_while_it_waited_does_not_start_by_itself(tmp_path, monkeypatch):
    world, here, there = two(tmp_path)
    told = []
    monkeypatch.setattr(accepted_brains, "work_arrives", lambda new: told.extend(new))
    lose(here, keep=5)
    here.synced()
    there.write("Shop/Javis/loops/l.md", LOOP)
    there.synced()
    here.synced()
    assert told == ["Shop"] or told == []               # `there` took nothing over, `here` has not got it yet
    told.clear()
    here.synced()
    answer(here, delete=False)
    assert (here.brains / "Shop/Javis/loops/l.md").is_file() and told == ["Shop"]


# ---- what hides a loss ----

SEEDS = {**{f"skills/s{n}/SKILL.md": f"skill {n} of the app" for n in range(40)}, "CLAUDE.md": "rules of the app",
         "memory/MEMORY.md": "# empty"}


def seed(machine, brain):
    """What the app puts into a brain that is empty or new."""
    for rel, text in SEEDS.items():
        if not (machine.brains / brain / rel).exists():
            machine.write(f"{brain}/{rel}", text)


def seeded(tmp_path, notes=4):
    world, here, there = two(tmp_path, notes)
    seed(here, "Shop")
    here.write("Shop/memory/MEMORY.md", "what the owner told")
    here.synced()
    there.synced()
    return world, here, there


def test_a_lost_brain_that_the_app_has_filled_again(tmp_path):
    """Four notes of forty-six are missing: few, but the folder is another one."""
    world, here, there = seeded(tmp_path)
    before = there.files()
    shutil.rmtree(here.brains / "Shop")
    seed(here, "Shop")
    asked, = here.synced()["waiting"]
    assert asked["here"] == 4 and remote_files(world) == set(before)
    answer(here, delete=False)
    settle(world)
    for machine in (here, there):
        got = machine.files()
        assert got["Shop/memory/MEMORY.md"] == "what the owner told" and "# empty" in got.values()
        assert set(before) <= set(got)


def refill(machine):
    """`rm -rf Shop/*` leaves the hidden files, and then the app fills the folder."""
    for path in (machine.brains / "Shop").iterdir():
        if not path.name.startswith("."):
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    seed(machine, "Shop")


@pytest.mark.parametrize("older", [False, True], ids=["now", "first sync after the update"])
def test_a_folder_that_was_emptied_and_filled_again(tmp_path, older):
    world, here, there = seeded(tmp_path)
    before = there.files()
    if older:                                   # no marks yet
        sync_step.write(here.mirror, sync_step.read(here.mirror)._replace(marked=()))
        (here.brains / "Shop" / sync_brake.MARK).unlink()
    time.sleep(2.2)
    refill(here)
    assert older or (here.brains / "Shop" / sync_brake.MARK).is_file()
    assert here.synced()["waiting"] and remote_files(world) == set(before)
    answer(here, delete=False)
    settle(world)
    assert before.items() <= here.files().items() and here.files() == there.files()


@pytest.mark.parametrize("notes", [2, 9])
def test_what_the_app_puts_into_a_brain_does_not_count_as_left(tmp_path, notes):
    """`rm -rf Shop/*`, and the app fills the folder: its skills with their old times, and much more files than the owner's."""
    world, here, there = two(tmp_path, notes)
    skills = [path for path in (ROOT / ".claude/skills").rglob("*.md") if path.is_file()]

    def fill():
        for path in skills:
            to = here.brains / "Shop/skills" / path.relative_to(ROOT / ".claude/skills")
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, to)
        for rel in ("CLAUDE.md", "AGENTS.md", "Javis/README.md", "Javis/index.md", "memory/MEMORY.md", "wiki/index.md",
                    "wiki/log.md", "00 - Dashboard/Dashboard.md"):
            here.write(f"Shop/{rel}", f"of the app: {rel}")
    fill()
    here.synced()
    there.synced()
    assert len(shop(here)) > notes + 10
    time.sleep(2.2)
    for path in (here.brains / "Shop").iterdir():
        if path.name != sync_brake.MARK:
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    fill()
    asked, = here.synced()["waiting"]
    assert asked["here"] == notes and len([rel for rel in remote_files(world) if "/n0" in rel]) == notes * 2


def test_which_files_are_of_the_app():
    ours = ["Shop/CLAUDE.md", "Shop/skills/notes/SKILL.md", "Shop/.javis/system-manifest.json", "Shop/07 - Wiki/index.md",
            "Shop/00 - Dashboard/Dashboard.md", "Shop/memory/MEMORY.md", "Shop/Javis/index.md"]
    owners = ["Shop/notes/CLAUDE.md", "Shop/skills/my-own/SKILL.md", "Shop/wiki/price.md", "Shop/memory/facts/a.md", "CLAUDE.md",
              "Shop/Javis/loops/a.md", "Shop/skills/notes.md"]
    assert all(map(sync_brake.is_of_the_app, ours)) and not any(map(sync_brake.is_of_the_app, owners))


def test_a_folder_put_back_from_an_older_backup(tmp_path):
    world, here, there = two(tmp_path, 60)
    backup = tmp_path / "backup"
    shutil.copytree(here.brains / "Shop", backup)           # with its mark, and with the old times
    time.sleep(2.2)
    for n in range(5):
        here.write(f"Shop/later{n}.md", f"later {n}")
    here.write(note("Shop", 1), "edited later")
    here.synced()
    there.synced()
    before = there.files()
    shutil.rmtree(here.brains / "Shop")
    shutil.copytree(backup, here.brains / "Shop")
    asked, = here.synced()["waiting"]
    assert asked["here"] == 5
    answer(here, delete=False)
    settle(world)
    assert before.items() <= here.files().items() and here.files() == there.files()


def test_an_older_backup_that_lacks_no_file(tmp_path):
    world, here, there = two(tmp_path, 12)
    backup = tmp_path / "backup"
    shutil.copytree(here.brains / "Shop", backup)
    time.sleep(2.2)
    here.write(note("Shop", 1), "edited later")
    here.synced()
    there.synced()
    shutil.rmtree(here.brains / "Shop")
    shutil.copytree(backup, here.brains / "Shop")
    here.write(note("Shop", 2), "edited after that")
    assert not here.synced()["waiting"]
    settle(world)
    got = there.files()
    assert got == here.files() and got[note("Shop", 1)] == "edited later" and got[note("Shop", 2)] == "edited after that"


def test_a_brain_deleted_in_the_app_while_the_other_machine_syncs_on(tmp_path):
    world, here, there = two(tmp_path)
    here.write("Main/first.md", "x")
    here.synced()
    time.sleep(1.1)
    here.delete_brain("Shop")
    time.sleep(2.2)
    there.write("Main/more.md", "y")
    there.synced()                              # it does not know yet, and writes its marks
    here.synced()
    done = there.synced()
    assert done["brains_deleted"] == ["Shop"] and not done["waiting"] and not shop(there) and not shop(remote_files(world))


def test_a_renamed_brain_with_a_small_change(tmp_path):
    world, here, there = two(tmp_path)
    (here.brains / "Shop").rename(here.brains / "Store")
    here.delete("Store/n001.md")
    here.write("Store/n002.md", "edited")
    assert not here.synced()["waiting"]
    for _ in range(2):                                      # over there nobody can tell that
        assert [one["there"] for one in there.synced()["waiting"]] == [40]
    answer(there, delete=True)
    settle(world)
    assert here.files() == there.files() and len(here.files()) == 79 and not shop(here)


@pytest.mark.skipif(sys.platform != "win32", reason="needs a system on which Shop and shop are one folder")
def test_two_brains_that_differ_only_in_case(tmp_path):
    world, here, there = two(tmp_path, 12)
    clone = tmp_path / "linux"
    subprocess.run(["git", "clone", "-q", "-b", "main", str(world / "remote.git"), str(clone)], check=True)
    tree = subprocess.run(["git", "-C", str(clone), "rev-parse", "HEAD:Shop"], capture_output=True, text=True).stdout.strip()
    for args in (("read-tree", "--prefix=shop/", tree), ("-c", "user.name=l", "-c", "user.email=l@x", "commit", "-q", "-m", "l"),
                 ("push", "-q", "origin", "HEAD:main")):
        subprocess.run(["git", "-C", str(clone), *args], check=True, capture_output=True)
    count = len(remote_files(world))
    for _ in range(3):
        done = here.synced()
        for question in done["waiting"]:
            here.synced(answers={question["brain"]: {"id": question["id"], "delete": False}})
    assert len(remote_files(world)) == count == 36


def test_a_new_brain_does_not_look_like_the_lost_one_renamed(tmp_path):
    world, here, there = seeded(tmp_path)
    before = there.files()
    shutil.rmtree(here.brains / "Shop")
    seed(here, "Brand new")
    asked, = here.synced()["waiting"]
    assert asked["brain"] == "Shop" and asked["here"] == 46
    answer(here, delete=False)
    settle(world)
    assert before.items() <= here.files().items() and here.files() == there.files()


def test_new_notes_from_the_same_template_do_not_count_as_the_old_ones(tmp_path):
    world, here, there = two(tmp_path, 3)
    page = "# Diary {}\n" + "## morning\n\n## evening\n\n## thanks\n\nthe same words on every page\n" * 4
    for n in range(30):
        here.write(f"Shop/2026-11-{n:02}.md", page.format(n))
    here.synced()
    there.synced()
    for n in range(30):
        here.delete(f"Shop/2026-11-{n:02}.md")
    for n in range(4):
        here.write(f"Shop/2026-12-{n:02}.md", page.format(f"12-{n}"))
    asked, = here.synced()["waiting"]
    assert asked["here"] == 30
    answer(here, delete=False)
    settle(world)
    assert len([rel for rel in there.files() if "/2026-" in rel]) == 34


def test_notes_moved_into_or_out_of_a_brain_that_waits(tmp_path):
    world, here, there = two(tmp_path)
    texts = set(here.files().values())
    lose(here, keep=5)
    here.synced()
    (here.brains / "Main").joinpath("n000.md").rename(here.brains / "Shop/from-main.md")
    for n in range(1, 20):
        (here.brains / note("Main", n)).rename(here.brains / f"Shop/m{n}.md")
    there.synced()
    (there.brains / note("Main", 30)).rename(there.brains / "Shop/from-there.md")
    there.synced()
    for _ in range(2):
        here.synced()
        there.synced()
        assert set(there.files().values()) >= texts
        assert {text for text in texts if text.startswith("Main")} <= set(here.files().values())
    answer(here, delete=False)
    settle(world)
    assert here.files() == there.files() and texts <= set(here.files().values())


def test_a_folder_that_cannot_be_listed_does_not_end_the_waiting(tmp_path, monkeypatch):
    world, here, there = two(tmp_path)
    lose(here, keep=5)
    here.synced()
    there.write("Shop/new.md", "new there")
    there.write(note("Shop", 1), "edited there")
    there.synced()
    real = os.scandir

    def scandir(path="."):
        if str(path) == str(here.brains / "Shop"):
            raise PermissionError(13, "denied", str(path))
        return real(path)
    with monkeypatch.context() as patch:
        patch.setattr(os, "scandir", scandir)
        question = waiting(here)["Shop"]
        assert here.synced()["waiting"] and answer(here, delete=True, question=question)["waiting"]
    assert here.synced()["waiting"]
    answer(here, delete=False)
    settle(world)
    got = here.files()
    assert got == there.files() and got["Shop/new.md"] == "new there" and got[note("Shop", 1)] == "edited there"


def test_a_note_that_another_program_holds_open(tmp_path, monkeypatch):
    world, here, there = two(tmp_path)
    lose(here, keep=5)
    here.synced()
    there.write(note("Shop", 1), "edited there")
    there.synced()
    here.synced()
    real, held = sync_step.copy, str(here.brains / "Shop" / "n001.md")

    def copy(source, target, **more):
        if str(source) == held:
            raise PermissionError(13, "in use", held)
        return real(source, target, **more)
    with monkeypatch.context() as patch:
        patch.setattr(sync_step, "copy", copy)
        answer(here, delete=False)
    settle(world)
    assert here.files() == there.files() and "edited there" in here.files().values()


def test_losses_on_both_sides(tmp_path):
    world, here, there = two(tmp_path)
    old_version_pushes(world, tmp_path, [note("Shop", n) for n in range(20)])
    for n in range(30, 40):
        here.delete(note("Shop", n))
    asked, = here.synced()["waiting"]
    assert (asked["here"], asked["there"]) == (10, 20)
    answer(here, delete=False)
    assert len(shop(here)) == len(shop(remote_files(world))) == 40


def test_files_beside_the_brains_are_no_question_of_their_own(tmp_path):
    """The app keeps which brain is the default one there."""
    world, here, there = two(tmp_path)
    here.write(".javis-default-brain.json", "{}")
    here.synced()
    there.synced()
    for path in list(here.brains.iterdir()):
        shutil.rmtree(path) if path.is_dir() else path.unlink()
    for _ in range(2):
        assert [one["brain"] for one in here.synced()["waiting"]] == ["Main", "Shop"]
    assert here.files() == {} and ".javis-default-brain.json" in remote_files(world)
    for brain in ("Main", "Shop"):
        answer(here, False, brain)
    settle(world)
    assert len(here.files()) == 81 and here.files() == there.files() and not waiting(here)


def test_a_new_repository_that_has_a_file_already(tmp_path):
    for waits_already in (False, True):
        world, here, there = two(tmp_path / str(waits_already))
        before = here.files()
        lose(here, keep=5)
        if waits_already:
            here.synced()
        shutil.rmtree(world / "remote.git", onerror=sync_mirror.force)
        subprocess.run(["git", "init", "--bare", "-q", "-b", "main", str(world / "remote.git")], check=True)
        third = Machine(world, "third")
        third.write("Readme/README.md", "new")
        third.synced()
        asked, = here.synced()["waiting"]
        assert asked["here"] == 35 and remote_files(world) == {*before, "Readme/README.md"}
        answer(here, delete=False)
        assert here.files() == {**before, "Readme/README.md": "new"}


def test_images_switched_on_while_a_brain_waits(tmp_path):
    world, here, there = two(tmp_path)
    for n in range(20):
        there.write(f"Shop/{n}.png", str(n))
    there.synced(sync_images=True)
    lose(here, keep=5)
    here.synced()
    for _ in range(2):
        asked, = here.synced(sync_images=True)["waiting"]
        assert asked["here"] == 35
    here.synced(sync_images=True, answers={"Shop": {"id": asked["id"], "delete": True}})
    assert len([rel for rel in remote_files(world) if rel.endswith(".png")]) == 20
    here.synced(sync_images=True)
    assert len([rel for rel in here.files() if rel.endswith(".png")]) == 20


def test_a_second_try_begins_where_the_first_one_ended(tmp_path, monkeypatch):
    """The files came back by themselves and the brain waits no more; then the push is refused once."""
    world, here, there = two(tmp_path)
    before = here.files()
    lose(here, keep=5)
    here.synced()
    there.write(note("Shop", 1), "a mistake")
    there.write("Shop/tmp.md", "t")
    there.synced()
    here.synced()
    for rel in before:
        if not (here.brains / rel).exists():
            here.write(rel, before[rel])
    real, pushed = subprocess.run, []

    def run(cmd, *args, **kw):
        if "push" in cmd and str(here.mirror) in cmd and not pushed:
            pushed.append(1)
            time.sleep(1.1)             # both are this computer, and git would make one commit out of two in one second
            there.write(note("Shop", 1), before[note("Shop", 1)])
            there.delete("Shop/tmp.md")
            with monkeypatch.context() as inner:
                inner.setattr(subprocess, "run", real)
                inner.setattr(git_brain, "_SYNC_LOCK", __import__("threading").Lock())
                there.synced()
        return real(cmd, *args, **kw)
    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "run", run)
        done = here.synced()
    assert pushed and not done["waiting"]
    settle(world)
    assert here.files() == there.files() == before


def test_the_remembered_tree_is_gone(tmp_path):
    world, here, there = two(tmp_path)
    before = there.files()
    lose(here, keep=5)
    here.synced()
    tree = sync_step.read(here.mirror).waiting["old"]
    (here.mirror / ".git/objects" / tree[:2] / tree[2:]).chmod(0o700)
    (here.mirror / ".git/objects" / tree[:2] / tree[2:]).unlink()
    settle(world)
    assert here.files() == there.files() == before


def test_an_older_version_goes_on_while_a_brain_waits(tmp_path):
    """It reads "commit": null, like in a mirror made anew, and takes the files back."""
    world, here, there = two(tmp_path)
    before = there.files()
    lose(here, keep=5)
    here.synced()
    at = here.brains / note("Shop", 1)      # the later edit wins, and git knows only whole seconds
    os.utime(at, (LONG_AGO, LONG_AGO))
    there.write(note("Shop", 1), "edited there")
    there.synced()
    here.synced()
    state = json.loads((here.mirror / ".git" / sync_step.NAME).read_text("utf-8"))
    assert state["commit"] is None and state["agreed"]
    for key in ("waiting", "agreed", "apart", "marked"):        # what it does not read
        del state[key]
    (here.mirror / ".git" / sync_step.NAME).write_text(json.dumps(state), "utf-8")
    settle(world)
    assert here.files() == there.files() and {**before, note("Shop", 1): "edited there"}.items() <= here.files().items()


# ---- a sync that ends anywhere ----

@pytest.fixture(scope="module")
def waiting_world(tmp_path_factory):
    """`here` waits for its owner, and both machines have changed both brains since."""
    world, here, there = two(tmp_path_factory.mktemp("waiting"), 12)
    lose(here, keep=3)
    here.synced()
    for machine in (here, there):
        for brain in ("Main", "Shop"):
            machine.write(note(brain, 1 if machine is here else 2), f"edited {machine.home.name} {brain}")
            machine.write(f"{brain}/new {machine.home.name}.md", f"new {machine.home.name} {brain}")
    there.synced()
    return world


@pytest.mark.parametrize("delete", [None, False])
@pytest.mark.parametrize("how", ["killed before", "killed after", "git runs too long", "git fails", "disk full"])
def test_cut_off_anywhere_while_a_brain_waits(waiting_world, tmp_path, monkeypatch, how, delete):
    point = 1 + (len(how) + bool(delete is None)) % STEP
    while True:
        world = copy_world(waiting_world, tmp_path / str(point))
        here, there = Machine(world, "here"), Machine(world, "there")
        answers = None if delete is None else {"Shop": {"id": waiting(here)["Shop"]["id"], "delete": False}}
        if answers:                                     # the edits over there came after the question
            here.synced()
            answers["Shop"]["id"] = waiting(here)["Shop"]["id"]
            there.write("Main/later.md", "later")
            there.synced()
        if not sync_cut_at(here, point, how, answers=answers):
            break
        for _ in range(2):
            here.synced()
            there.synced()
        assert waiting(here) or answers, f"{how} at call {point}"
        for question in list(waiting(here).values()):
            here.synced(answers={"Shop": {"id": question["id"], "delete": False}})
        settle(world)
        assert here.files() == there.files() and not waiting(here) and not waiting(there), f"{how} at call {point}"
        assert set(here.files()) == remote_files(world), f"{how} at call {point}"
        assert len([rel for rel in here.files() if ".conflict-" not in rel]) == 28 + bool(answers), f"{how} at call {point}"
        assert not [rel for rel in here.files() if rel.startswith("Main/") and ".conflict-" in rel], f"{how} at call {point}"
        edited = {f"{what} {who} {brain}" for what in ("edited", "new") for who in ("here", "there") for brain in ("Main", "Shop")}
        assert edited <= set(here.files().values()), f"{how} at call {point}"
        point += STEP
    assert point > 20


# ---- anything in any order ----

@pytest.mark.parametrize("seed", range(int(os.environ.get("THINKOS_SYNC_SEEDS") or 6)))
def test_nothing_is_lost_whatever_happens(tmp_path, monkeypatch, seed):
    """Two machines, each with accidents. A text that was there is on a machine or in the repository until an owner deleted
    it: one file at a time, or by an answer."""
    dice = random.Random(seed)
    world, here, there = two(tmp_path, 14)
    alive, count = set(here.files().values()), 0
    for _ in range(26):
        machine = dice.choice((here, there))
        files = machine.files()
        what = dice.choice(["edit", "add", "delete", "lose", "sync", "sync", "cut", "keep", "drop"])
        brain = dice.choice(("Main", "Shop"))
        inside = sorted(rel for rel in files if rel.startswith(brain + "/"))
        if what == "edit" and inside:
            count += 1
            rel = dice.choice(inside)
            text = f"edit {count} {'x' * count}"
            alive.discard(files[rel])
            machine.write(rel, text)
            alive.add(text)
        elif what == "add":
            count += 1
            machine.write(f"{brain}/add{count}.md", f"add {count} {'y' * count}")
            alive.add(f"add {count} {'y' * count}")
        elif what == "delete" and inside and not waiting(machine):
            rel = dice.choice(inside)
            alive.discard(files[rel])
            machine.delete(rel)
        elif what == "lose" and len(inside) > 8 and not waiting(machine):
            machine.synced()                    # what only this machine has cannot be saved by anybody
            settle(world)
            shutil.rmtree(machine.brains / brain)
        elif what == "cut":
            cut_while_applying(monkeypatch, machine, dice.randrange(6), dice.choice((Killed, OSError)))
        elif what in ("keep", "drop"):
            for name, question in waiting(machine).items():
                if what == "drop" and dice.random() < 0.3:
                    there_now = {**here.files(), **there.files()}
                    machine.synced(answers={name: {"id": question["id"], "delete": True}})
                    alive = {text for rel, text in there_now.items() if text in alive and not rel.startswith(name + "/")}
                elif what == "keep":
                    machine.synced(answers={name: {"id": question["id"], "delete": False}})
        else:
            machine.synced()
    for _ in range(4):
        for machine in (here, there):
            for name, question in waiting(machine).items():
                machine.synced(answers={name: {"id": question["id"], "delete": False}})
            machine.synced()
    assert not waiting(here) and not waiting(there)
    assert here.files() == there.files() and set(here.files()) == remote_files(world)
    assert alive <= set(here.files().values())


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
