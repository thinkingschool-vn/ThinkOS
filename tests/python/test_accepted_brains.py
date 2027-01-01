"""The list of brains in which work may start by itself on this server (accepted_brains.py), and every way on and off it.

    python tests/run.py accepted_brains
"""
from _paths import ROOT, SERVER  # noqa: F401

import asyncio
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from datetime import datetime
from pathlib import Path

import pytest

if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

STATE, BRAINS = (Path(tempfile.mkdtemp(prefix=f"accepted-{name}-")).resolve() for name in ("state", "brains"))
os.environ.update(JAVIS_STATE_DIR=str(STATE), BRAINS_DIR=str(BRAINS))

import accepted_brains  # noqa: E402
import damaged_store  # noqa: E402
import git_brain  # noqa: E402
import main  # noqa: E402
import replace_file  # noqa: E402

LOOP = "---\ntype: loop\nname: l\nenabled: true\ngoal: custom\ninterval_min: 5\n---\n\ndo it\n"


@pytest.fixture
def place(tmp_path):
    """(state folder, brains folder) of a server that has never run."""
    for name in ("state", "brains"):
        (tmp_path / name).mkdir()
    return tmp_path / "state", tmp_path / "brains"


def opened(place, is_server=True):
    one = accepted_brains.AcceptedBrains(place[0], lambda: str(place[1]))
    one.open(is_server)
    return one


def brain(place, name) -> str:
    (place[1] / name / "Javis" / "loops").mkdir(parents=True, exist_ok=True)
    (place[1] / name / "Javis" / "loops" / "l.md").write_text(LOOP, "utf-8")
    return str(place[1] / name)


def stored(place) -> dict:
    return json.loads((place[0] / accepted_brains.NAME).read_text("utf-8"))


# ---- the list

def test_a_new_install_accepts_nothing_that_was_there(place):
    shop, one = brain(place, "Shop"), opened(place)
    one.seed([shop])
    assert not one.accepts(shop) and one.folders() == [] and stored(place)["brains"] == []


@pytest.mark.parametrize("left", accepted_brains._USED_BEFORE)
def test_an_update_accepts_what_is_there_and_nothing_later(place, tmp_path, left):
    (place[0] / left).write_text("x")
    shop, outside = brain(place, "Shop"), tmp_path / "outside"
    outside.mkdir()
    one = opened(place)
    assert one.needs_seed and not one.accepts(shop)
    one.seed([shop, str(outside), str(tmp_path / "gone")])
    assert one.folders() == [shop, str(outside)]
    assert stored(place) == {"version": 1, "seeded": True, "brains": ["Shop"], "outside": [str(outside)], "told": [],
                             "synced": []}
    later, again = brain(place, "Later"), opened(place)
    again.seed([shop, later])
    assert again.accepts(shop) and not again.accepts(later)


def test_settings_alone_are_no_update(place):
    """The setup of an install can write them before the first start."""
    (place[0] / "settings.json").write_text("{}")
    assert not opened(place).needs_seed


def test_an_update_that_was_cut_before_it_wrote_the_list_does_it_again(place):
    (place[0] / "kanban.sqlite3").write_text("x")
    opened(place)
    assert opened(place).needs_seed


def test_what_only_loads_the_server_leaves_no_file(place):
    opened(place, is_server=False)
    assert list(place[0].iterdir()) == []


def test_the_names_stay_when_the_folder_of_brains_moves(place, tmp_path):
    opened(place).accept(brain(place, "Shop"))
    moved = place[0], tmp_path / "elsewhere"
    shutil.move(place[1], moved[1])
    assert opened(moved).folders() == [str(moved[1] / "Shop")]


def test_nothing_beside_or_in_a_brain_adds_to_it(place):
    shop = brain(place, "Shop")
    for folder in (place[1], Path(shop), Path(shop) / "Javis"):
        (folder / accepted_brains.NAME).write_text(json.dumps({"version": 1, "brains": ["Shop"]}))
    assert not opened(place).accepts(shop)


def test_it_is_told_once_for_each_brain_also_after_a_restart(place):
    shop, one = brain(place, "Shop"), opened(place)
    assert [one.first_time_told(shop), one.first_time_told(shop), opened(place).first_time_told(shop)] == [True, False, False]
    one.forget("Shop")
    assert one.first_time_told(shop)
    one.accept(shop)
    assert not one.first_time_told(shop)


def test_two_servers_each_have_their_own(place, tmp_path):
    shop, other = brain(place, "Shop"), (tmp_path / "state two", place[1])
    other[0].mkdir()
    opened(place).accept(shop)
    assert opened(place).accepts(shop) and not opened(other).accepts(shop)


@pytest.mark.parametrize("text", ['{"brains": ["Sh', "[]", '{"brains": [7]}'])
def test_a_damaged_list_accepts_nothing_and_is_kept(place, monkeypatch, text):
    monkeypatch.setattr(damaged_store, "WRITTEN_WITHIN_S", 0.3)
    monkeypatch.setattr(damaged_store, "_untold", [])
    shop, file = brain(place, "Shop"), place[0] / accepted_brains.NAME
    (place[0] / "kanban.sqlite3").write_text("x")           # no reason to take it for an update
    file.write_text(text, "utf-8")
    one, told = opened(place), []
    one.seed([shop])
    assert one.folders() == [] and [p.read_text("utf-8") for p in place[0].glob("*.damaged-*")] == [text]

    async def notify(said):
        told.append(said)
    asyncio.run(damaged_store.tell(notify))
    assert len(told) == 1 and "accepted_brains.json.damaged-" in told[0]
    file.unlink()                                           # cut before the new one was written
    assert not opened(place).needs_seed


def test_a_list_that_cannot_be_read_is_tried_again_and_never_replaced(place, monkeypatch, capsys):
    shop = brain(place, "Shop")
    opened(place).accept(shop)
    before, read = stored(place), damaged_store.read
    monkeypatch.setattr(damaged_store, "_untold", [])
    monkeypatch.setattr(accepted_brains, "READ_AGAIN_S", 0)

    def refuse(*_args):
        raise PermissionError("in use")
    monkeypatch.setattr(damaged_store, "read", refuse)
    one = opened(place)
    assert not any(one.accepts(shop) for _ in range(3)) and not one.needs_seed
    with pytest.raises(OSError):
        one.accept(shop)
    assert stored(place) == before and len(damaged_store._untold) == 1
    assert capsys.readouterr().err.count("[accepted-brains]") == 1
    monkeypatch.setattr(damaged_store, "read", read)
    assert one.accepts(shop)


def test_a_list_that_cannot_be_written(place, monkeypatch, capsys):
    """The click says so, a new brain waits, an update goes on in this run, and the log has one line."""
    shop, mine = brain(place, "Shop"), brain(place, "Mine")
    (place[0] / "kanban.sqlite3").write_text("x")

    def refuse(*_args):
        raise PermissionError("read-only")
    monkeypatch.setattr(replace_file, "replace", refuse)
    one = opened(place)
    one.seed([shop])
    assert one.accepts(shop)
    with pytest.raises(OSError):
        one.accept(mine)
    one.forget("gone"), one.first_time_told(mine), one.first_time_told(mine)
    assert not one.accepts(mine) and capsys.readouterr().err.count("cannot be written") == 1


@pytest.mark.parametrize("stored_as, asked", [("Cửa hàng", unicodedata.normalize("NFD", "Cửa hàng"))] + (
    [("Shop", "shop"), ("shop", "SHOP")] if os.name == "nt" else []))
def test_two_spellings_of_a_name_are_one(place, stored_as, asked):
    opened(place).accept(brain(place, stored_as))
    os.rename(place[1] / stored_as, place[1] / "between")
    os.rename(place[1] / "between", place[1] / asked)
    accepted_brains.kept.forget_resolved()
    one = opened(place)
    assert one.accepts(place[1] / asked) and [Path(folder).name for folder in one.folders()] == [asked]
    one.accept(place[1] / asked)
    assert stored(place)["brains"] == [stored_as]
    one.forget(asked)
    assert stored(place)["brains"] == []


@pytest.mark.parametrize("way", ["new", "seeded"])
def test_a_list_that_is_gone_is_not_made_from_what_is_there(place, monkeypatch, way):
    monkeypatch.setattr(damaged_store, "_untold", [])
    if way == "seeded":
        (place[0] / "kanban.sqlite3").write_text("x")
    shop, one = brain(place, "Shop"), opened(place)
    one.seed([shop])
    (place[0] / "kanban.sqlite3").write_text("x")
    (place[0] / accepted_brains.NAME).unlink()
    after = opened(place)
    after.seed([shop])
    assert not after.accepts(shop) and len(damaged_store._untold) == 1
    opened(place)
    assert len(damaged_store._untold) == 1


def test_an_update_while_the_folder_of_brains_is_not_there_yet(place, tmp_path):
    """A disk that comes up late. The brains that the state folder names go on when it is there, and nothing else does."""
    (place[0] / "kanban.sqlite3").write_text("x")
    one, default = opened(place), place[1] / "Brain Default"
    default.mkdir()
    one.seed([str(default)], known=[str(place[1] / "Shop"), str(tmp_path / "outside")])
    one.made_here(brain(place, "Brain Default"))
    shop, copied, after = brain(place, "Shop"), brain(place, "Copied"), opened(place)
    after.seed([str(default), shop, copied])
    assert not after.needs_seed and after.folders() == [str(default), shop] and stored(place)["outside"] == []


def test_what_the_state_folder_names_is_not_taken_when_the_brains_are_there(place):
    (place[0] / "kanban.sqlite3").write_text("x")
    one = opened(place)
    one.seed([brain(place, "Shop")], known=[str(place[1] / "Deleted long ago")])
    assert stored(place)["brains"] == ["Shop"]


def test_a_list_from_before_the_memory_of_the_sync(place):
    """Its brains stay, those that the sync knows have been through it, and a seed that waited is over."""
    (place[0] / accepted_brains.NAME).write_text(json.dumps(
        {"version": 1, "seeded": False, "brains": ["Shop", "Alone"], "outside": [], "told": ["Sent"]}), "utf-8")
    shop, sent, one = brain(place, "Shop"), brain(place, "Sent"), opened(place)
    assert one.needs_synced and not one.needs_seed
    one.remember_synced(["Shop", "Sent"])
    one.seed([shop, sent])
    assert stored(place) == {"version": 1, "seeded": True, "brains": ["Shop", "Alone"], "outside": [], "told": ["Sent"],
                             "synced": ["Shop"]}
    again = opened(place)
    assert not again.needs_synced and again.accepts(shop) and not again.accepts(sent)


def test_a_deleted_brain_is_written_down_later(place, monkeypatch):
    shop, one, replace = brain(place, "Shop"), opened(place), replace_file.replace
    one.accept(shop)

    def refuse(*_args):
        raise PermissionError("in use")
    monkeypatch.setattr(replace_file, "replace", refuse)
    one.forget("Shop")
    assert not one.accepts(shop) and stored(place)["brains"] == ["Shop"]
    with pytest.raises(OSError):
        one.work_arrives(["Shop"])              # no sync goes on while the file still has the name
    monkeypatch.setattr(replace_file, "replace", replace)
    one.accepts(shop)
    assert stored(place)["brains"] == ["Shop"]  # not at every look
    monkeypatch.setattr(accepted_brains, "READ_AGAIN_S", 0)
    assert not one.accepts(shop) and stored(place)["brains"] == [] and not opened(place).accepts(shop)


def test_a_brain_deleted_while_the_list_cannot_be_read(place, monkeypatch):
    shop, read = brain(place, "Shop"), damaged_store.read
    opened(place).accept(shop)
    monkeypatch.setattr(damaged_store, "_untold", [])
    monkeypatch.setattr(accepted_brains, "READ_AGAIN_S", 0)

    def refuse(*_args):
        raise PermissionError("in use")
    monkeypatch.setattr(damaged_store, "read", refuse)
    one = opened(place)
    one.forget("Shop")
    monkeypatch.setattr(damaged_store, "read", read)
    assert not one.accepts(shop) and stored(place)["brains"] == []


# ---- the app

def accepts(name) -> bool:
    return main.ACCEPTED_BRAINS.accepts(BRAINS / name)


def put(name) -> Path:
    """Somebody copies a brain with a loop into the folder of brains."""
    brain((STATE, BRAINS), name)
    main._brain_paths_changed()
    return BRAINS / name


def body(answer):
    return answer if isinstance(answer, dict) else json.loads(answer.body)


def visited() -> list:
    return [Path(main._brain_root(one)).name for one in main.loop_feature.visited_brains()]


def test_a_copied_brain_is_seen_and_waits_whatever_is_done_with_it():
    folder = put("Copied")
    for _ in range(2):
        seen = main._viec_all_sync()
    assert [one["label"] for one in seen["waiting"]] == ["Copied"] and seen["waiting"][0]["count"] == 1
    assert any(one["path"] == str(folder) and one["loops"] for one in seen["brains"])
    assert main.loop_feature.toggle(str(folder), "l")["enabled"] is False
    assert main.loop_feature.toggle(str(folder), "l")["enabled"] is True
    main.loop_feature.register_brain(str(folder))
    asyncio.run(main.brain_set_default(brain=str(folder)))          # the default brain, and still not accepted
    assert not accepts("Copied") and "Copied" not in visited() and main.loop_feature._pick_due() is None
    assert str(folder) not in main._background_brains() and str(folder) in main._known_brains()
    assert str(folder) not in [main._brain_root(one) for one in main.reminders_feature._tick_brains()]
    assert accepted_brains.waits(folder)
    answer = body(asyncio.run(main.brain_allow_background(brain=str(folder))))
    assert answer["ok"] and accepts("Copied") and "Copied" in visited() and not accepted_brains.waits(folder)
    assert main._waiting_brains() == [] and main.loop_feature._pick_due()[1]["slug"] == "l"


def test_the_button_names_a_brain_that_is_known():
    for wrong in ("", "..", "nowhere", str(STATE)):
        answer = asyncio.run(main.brain_allow_background(brain=wrong))
        assert answer.status_code == 404
    access = json.loads((Path(SERVER) / "route_access.json").read_text("utf-8"))
    assert "owner" in json.dumps([v for k, v in _flat(access) if k == "POST /brains/allow-background"])


def _flat(data):
    for key, value in data.items():
        yield key, value
        if isinstance(value, dict):
            yield from _flat(value)


def test_made_renamed_deleted_and_copied_again():
    assert body(asyncio.run(main.new_brain(name="Mine", parent="")))["ok"] and accepts("Mine")
    assert body(asyncio.run(main.brain_set_label(brain="Mine", label="Another name")))["ok"] and accepts("Mine")
    assert body(asyncio.run(main.delete_brain(name="Mine", confirm="Mine")))["ok"] and not accepts("Mine")
    put("Mine")
    assert not accepts("Mine") and "Mine" not in visited()


def test_the_own_brain_of_an_account():
    main._scaffold_own_sub_brain(BRAINS / "Own")
    assert accepts("Own")


def test_imported():
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as z:
        z.writestr("Packed/CLAUDE.md", "# Packed")
        z.writestr("Packed/Javis/loops/l.md", LOOP)
    packed.seek(0)
    made = main.brain_export.import_zip(packed, BRAINS, "Packed.zip", "", STATE / "io")
    main._after_brain_import(made)
    assert accepts(made["name"]) and not any(lp["enabled"] for lp in main.loop_feature.list_loops(made["path"]))


@pytest.mark.skipif(not git_brain.has_git(), reason="needs git")
def test_the_github_sync(tmp_path, monkeypatch):
    """A brain that another machine sent waits here. One that was deleted there leaves the list here."""
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", str(remote)], capture_output=True, check=True)
    here, there = (tmp_path / "state", tmp_path / "here"), (tmp_path / "state two", tmp_path / "there")
    for folder in (*here, *there):
        folder.mkdir()

    def sync(place):
        done = git_brain.sync_brains(str(place[1]), str(place[0] / "mirror"), remote.as_uri(), "x", "main",
                                     trash_dir=str(place[0] / "trash"))
        assert done["ok"], done
    sent = brain(there, "Sent")
    brain(here, "Here")
    sync(there)
    one = opened(here)
    monkeypatch.setattr(accepted_brains, "current", one)
    sync(here)
    arrived = here[1] / "Sent"
    assert (arrived / "Javis/loops/l.md").exists() and not one.accepts(arrived)
    one.accept(arrived)
    sync(here)
    assert one.accepts(arrived)
    shutil.rmtree(sent)
    git_brain.write_tombstone(str(there[1]), "Sent")
    for path in arrived.rglob("*"):
        os.utime(path, (1, 1))
    sync(there)
    sync(here)
    assert not arrived.exists() and "Sent" not in stored(here)["brains"]


@pytest.fixture
def two_machines(tmp_path, monkeypatch):
    """(here, there, sync, the list here): two folders of brains and one remote."""
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", str(remote)], capture_output=True, check=True)
    here, there = (tmp_path / "state", tmp_path / "here"), (tmp_path / "state two", tmp_path / "there")
    for folder in (*here, *there):
        folder.mkdir()
    one = opened(here)
    monkeypatch.setattr(accepted_brains, "current", one)

    def sync(place):
        with monkeypatch.context() as machine:
            if place is there:                                  # it has a list of its own
                machine.setattr(accepted_brains, "current", None)
            return git_brain.sync_brains(str(place[1]), str(place[0] / "mirror"), remote.as_uri(), "x", "main",
                                         trash_dir=str(place[0] / "trash"))
    return here, there, sync, one


def notes(place, name) -> Path:
    (place[1] / name).mkdir()
    (place[1] / name / "note.md").write_text(f"of {place[1].name}", "utf-8")
    return place[1] / name


WORK = {
    "loops/l.md": LOOP, "reminders.json": '{"reminders": [{"id": "a", "status": "pending"}]}',
    "kanban.json": '{"tasks": [{"id": "a", "status": "ready"}]}', "my-tasks.json": '{"tasks": [{"id": "a", "status": "todo"}]}',
    "reminders.json ": "{half"}


@pytest.mark.skipif(not git_brain.has_git(), reason="needs git")
@pytest.mark.parametrize("file", WORK)
def test_work_that_the_first_sync_brings_waits(two_machines, file):
    here, there, sync, one = two_machines
    brain(there, "Main"), notes(there, "Plain")
    shutil.rmtree(there[1] / "Main" / "Javis")
    target = there[1] / "Main" / "Javis" / file.strip()
    target.parent.mkdir(parents=True)
    target.write_text(WORK[file], "utf-8")
    for name in ("Main", "Plain"):
        one.accept(notes(here, name))
    assert sync(there)["ok"] and sync(here)["ok"]
    assert (here[1] / "Main" / "Javis" / file.strip()).exists()
    assert not one.accepts(here[1] / "Main") and one.accepts(here[1] / "Plain") and stored(here)["brains"] == ["Plain"]


@pytest.mark.skipif(not git_brain.has_git(), reason="needs git")
@pytest.mark.parametrize("before", ["other first", "this machine first", "after quiet syncs", "beside own work", "over own work"])
def test_the_first_work_from_another_machine_waits_and_later_work_runs(two_machines, before):
    here, there, sync, one = two_machines
    main_here = here[1] / "Main"
    one.accept(notes(here, "Main"))
    if before == "beside own work":
        (main_here / "Javis").mkdir()
        (main_here / "Javis/my-tasks.json").write_text('{"tasks": [{"id": "a", "title": "milk", "status": "open"}]}', "utf-8")
    if before == "over own work":
        (main_here / "Javis/loops").mkdir(parents=True)
        (main_here / "Javis/loops/l.md").write_text(LOOP + "mine\n", "utf-8")
        os.utime(main_here / "Javis/loops/l.md", (1_700_000_000,) * 2)      # so the other machine's, the later one, comes in
    if before == "this machine first":
        assert sync(here)["ok"]
    if before == "after quiet syncs":
        notes(there, "Main")
        assert all(sync(place)["ok"] for place in (there, here, there, here))
    assert one.accepts(main_here)
    brain(there, "Main")
    assert sync(there)["ok"] and sync(here)["ok"]
    assert (main_here / "Javis/loops/l.md").exists() and not one.accepts(main_here) and one.waits_since_sync(main_here)
    assert not opened(here).accepts(main_here)
    one.accept(main_here)
    (there[1] / "Main/Javis/loops/other.md").write_text(LOOP, "utf-8")
    assert sync(there)["ok"] and sync(here)["ok"]
    assert (main_here / "Javis/loops/other.md").exists() and one.accepts(main_here) and opened(here).accepts(main_here)


@pytest.mark.skipif(not git_brain.has_git(), reason="needs git")
def test_own_work_does_not_count(two_machines, monkeypatch):
    """Sent to the remote, changed there without more of it, and finished here while the sync runs."""
    here, there, sync, one = two_machines
    one.accept(brain(here, "Main"))
    reminders = here[1] / "Main/Javis/reminders.json"
    reminders.write_text('{"reminders": [{"id": "a", "text": "x", "status": "pending", "due_at": 1}]}', "utf-8")
    assert sync(here)["ok"] and sync(there)["ok"]
    (there[1] / "Main/note.md").write_text("from there", "utf-8")
    (there[1] / "Main/Javis/reminders.json").write_text(
        '{"reminders": [{"id": "a", "text": "x", "status": "pending", "due_at": 2}]}', "utf-8")
    assert sync(there)["ok"]
    integrate = git_brain._merge_remote

    def finished_meanwhile(*args):
        reminders.write_text('{"reminders": []}', "utf-8")
        return integrate(*args)
    monkeypatch.setattr(git_brain, "_merge_remote", finished_meanwhile)
    assert sync(here)["ok"]
    assert (here[1] / "Main/note.md").exists() and one.accepts(here[1] / "Main") and stored(here)["synced"] == []


@pytest.mark.skipif(not git_brain.has_git(), reason="needs git")
def test_machines_that_synced_before_the_update_go_on(two_machines, monkeypatch):
    here, there, sync, _one = two_machines
    monkeypatch.setattr(accepted_brains, "current", None)
    notes(here, "Main"), brain(there, "Main")
    assert sync(there)["ok"] and sync(here)["ok"]
    for file in here[0].glob("accepted_brains*"):
        file.unlink()
    (here[0] / "kanban.sqlite3").write_text("x")
    one = opened(here)
    monkeypatch.setattr(accepted_brains, "current", one)
    one.seed([str(here[1] / "Main")], synced=git_brain.brains_in(here[0] / "mirror"))
    (there[1] / "Main/Javis/loops/other.md").write_text(LOOP, "utf-8")
    assert sync(there)["ok"] and sync(here)["ok"]
    assert (here[1] / "Main/Javis/loops/other.md").exists() and one.accepts(here[1] / "Main")


def test_a_new_brain_of_the_same_name_has_not_been_through_the_sync(place):
    one, shop = opened(place), brain(place, "Shop")
    one.accept(shop), one.work_arrives(["Shop"]), one.accept(shop)
    assert stored(place)["synced"] == ["Shop"]
    one.made_here(shop)
    assert stored(place)["synced"] == [] and one.accepts(shop)


@pytest.mark.skipif(not git_brain.has_git(), reason="needs git")
def test_nothing_is_taken_over_while_the_list_cannot_be_written(two_machines, monkeypatch):
    here, there, sync, one = two_machines
    brain(there, "Main"), one.accept(notes(here, "Main"))
    assert sync(there)["ok"]
    save = one._save

    def refuse(_data):
        raise OSError("read-only")
    monkeypatch.setattr(one, "_save", refuse)
    for _ in range(2):
        assert not sync(here)["ok"] and not (here[1] / "Main/Javis").exists() and one.accepts(here[1] / "Main")
    monkeypatch.setattr(one, "_save", save)
    one.accept(here[1] / "Main")
    assert sync(here)["ok"] and not one.accepts(here[1] / "Main")        # still the first time


def test_a_brain_that_could_not_be_made_or_imported_is_not_on_the_list(monkeypatch):
    def refuse(_root):
        raise OSError("disk full")
    monkeypatch.setattr(main, "_ensure_brain_scaffold", refuse)
    assert asyncio.run(main.new_brain(name="Broken", parent="")).status_code == 500 and not accepts("Broken")
    put("Half")
    with pytest.raises(OSError):
        main._after_brain_import({"name": "Half", "path": str(BRAINS / "Half")})
    assert not accepts("Half")
    for name in ("Broken", "Half"):                 # allowed before, and its folder was gone
        main.ACCEPTED_BRAINS.accept(BRAINS / name)
        shutil.rmtree(BRAINS / name, ignore_errors=True)
    assert asyncio.run(main.new_brain(name="Broken", parent="")).status_code == 500 and accepts("Broken")
    put("Half")
    with pytest.raises(OSError):
        main._after_brain_import({"name": "Half", "path": str(BRAINS / "Half")})
    assert accepts("Half")


def test_the_update_seeds_what_ran_before(monkeypatch, tmp_path):
    """A loop that is on but was never registered did not run."""
    place = tmp_path / "state", BRAINS
    place[0].mkdir()
    (place[0] / "kanban.sqlite3").write_text("x")
    for name in ("Registered", "Never ran", "Both", "No loop"):
        folder = put(name)
        if name != "No loop":
            continue
        shutil.rmtree(folder / "Javis" / "loops")
    main.loop_feature.register_brain(str(BRAINS / "Registered"))
    (BRAINS / "Both/Javis/reminders.json").write_text(json.dumps({"reminders": [
        {"id": "r", "text": "x", "mode": "notify", "status": "pending", "due_at": 9e9}]}), "utf-8")
    one = opened(place)
    monkeypatch.setattr(main, "ACCEPTED_BRAINS", one)
    monkeypatch.setattr(damaged_store, "_untold", [])
    main._seed_accepted_brains()
    got = {name: one.accepts(BRAINS / name) for name in ("Registered", "Never ran", "Both", "No loop")}
    assert got == {"Registered": True, "Never ran": False, "Both": True, "No loop": True}
    told, = damaged_store._untold
    assert "l (Both)" in told and "Registered" not in told and "Never ran" not in told
    assert not one.needs_seed
    main._seed_accepted_brains()
    assert len(damaged_store._untold) == 1


@pytest.mark.parametrize("was_allowed", [False, True])
def test_an_own_brain_that_could_not_be_made_leaves_the_list_as_it_was(monkeypatch, was_allowed):
    name = f"Own {was_allowed}"
    (BRAINS / "Whole").mkdir(exist_ok=True)
    if was_allowed:
        main.ACCEPTED_BRAINS.accept(BRAINS / name)

    def refuse(*_args):
        raise OSError("disk full")
    import accounts
    monkeypatch.setattr(accounts, "get", lambda _uid: {"id": "someone", "name": name})
    monkeypatch.setattr(main.own_sub_brain, "_write_key", refuse)
    with pytest.raises(OSError, match="disk full"):
        main.own_sub_brain.create("someone", "Whole")
    assert accepts(name) is was_allowed and not (BRAINS / name).exists()


@pytest.mark.parametrize("was_allowed", [False, True])
def test_an_own_brain_that_is_taken_back_leaves_the_list_as_it_was(monkeypatch, was_allowed):
    """The next step of an invitation failed. What the owner allowed before is not lost with the folder."""
    name = f"Back {was_allowed}"
    (BRAINS / "Whole").mkdir(exist_ok=True)
    if was_allowed:
        main.ACCEPTED_BRAINS.accept(BRAINS / name)
    import accounts
    monkeypatch.setattr(accounts, "get", lambda _uid: {"id": "someone", "name": name})
    made = main.own_sub_brain.create("someone", "Whole")
    assert made["created"] and made["folder"] == name and accepts(name)
    assert main.own_sub_brain.take_back(name)
    assert accepts(name) is was_allowed and not (BRAINS / name).exists()


def test_the_start_reads_what_the_sync_and_the_state_folder_know(monkeypatch, tmp_path):
    """An older list learns which brains took part in the sync. An update without brains takes those that are known."""
    for name in ("Shared", "Board only"):
        (STATE / "brains-backup" / name).mkdir(parents=True, exist_ok=True)
    for file, text in ((accepted_brains.NAME, '{"version": 1, "seeded": true, "brains": ["Shared", "Alone"]}'),
                       ("kanban.sqlite3", "x")):
        place = tmp_path / file, tmp_path / file / "brains"
        place[1].mkdir(parents=True)
        (place[0] / file).write_text(text, "utf-8")
        monkeypatch.setattr(main, "BRAINS_DIR", str(place[1]))
        monkeypatch.setattr(main, "ACCEPTED_BRAINS", opened(place))
        main._seed_accepted_brains()
        got = stored(place)
        if file == accepted_brains.NAME:
            assert (got["brains"], got["synced"]) == (["Shared", "Alone"], ["Shared"])
        else:
            assert {"Shared", "Board only"} <= set(got["brains"]) and set(got["synced"]) == {"Shared", "Board only"}
    shutil.rmtree(STATE / "brains-backup")


def test_the_owner_hears_of_work_from_another_machine(monkeypatch):
    """At once, not when it is due, and the Tasks page has the button also for a board that is switched off here."""
    folder, told = put("From there"), []
    main.ACCEPTED_BRAINS.accept(folder)
    shutil.rmtree(folder / "Javis/loops")
    (folder / "Javis/kanban.json").write_text('{"tasks": [{"id": "a", "title": "Count", "status": "ready"}]}', "utf-8")
    main.ACCEPTED_BRAINS.work_arrives(["From there"])

    async def notify(text, **_more):
        told.append(text)
    monkeypatch.setattr(main, "_loop_notify", notify)
    for _ in range(2):
        asyncio.run(main._tell_of_waiting_brains())
    assert len([text for text in told if "From there" in text and "GitHub" in text]) == 1
    assert [one["count"] for one in main._waiting_brains() if one["label"] == "From there"] == [1]
    main.ACCEPTED_BRAINS.accept(folder)
    assert not [one for one in main._waiting_brains() if one["label"] == "From there"]


def test_one_brain_that_cannot_be_read_does_not_silence_the_others(monkeypatch):
    for name in ("Aa broken", "Zz fine"):
        put(name)
    told, label, due = [], main.brain_label.display, main.loop_feature.has_due

    def broken_label(root):
        if Path(root).name == "Copied":
            raise OSError("gone")
        return label(root)

    def broken_due(root):
        if Path(root).name == "Aa broken":
            raise OSError("cannot be read")
        return due(root)

    async def notify(text, **_more):
        told.append(text)
    monkeypatch.setattr(main, "_loop_notify", notify)
    monkeypatch.setattr(main.loop_feature, "has_due", broken_due)
    put("Copied")
    main.ACCEPTED_BRAINS.forget("Copied")
    monkeypatch.setattr(main.brain_label, "display", broken_label)
    asyncio.run(main._tell_of_waiting_brains())
    assert any("Zz fine" in text for text in told) and not any("Aa broken" in text for text in told)


def test_jobs_of_a_waiting_board_are_queued_and_not_started():
    folder = str(put("Board"))
    tasks = main.tasks_feature
    tasks.store.set_orchestration(tasks._ensure(folder), "auto")
    job = tasks.enqueue(folder, "Count", "Count the stock", "auto", 2, [], False, "user", "", "files", "auto", "")
    assert job not in [one["id"] for one in tasks._scan_candidates(set())]
    assert tasks._waits(folder)["waits"] and tasks.queued_to_run(tasks._root(folder)) == 1
    assert body(asyncio.run(main.brain_allow_background(brain=folder)))["ok"]
    assert job in [one["id"] for one in tasks._scan_candidates(set())]


def test_nudges_of_a_waiting_brain(monkeypatch):
    folder, told = str(put("Habits")), []
    mine = main.my_tasks_feature
    now = datetime.now(mine.deps.tz())
    mine.save(folder, {**mine.load(folder), "tasks": [
        {"id": "t1", "title": "Call", "kind": "appt", "date": now.date().isoformat(),
         "time": now.strftime("%H:%M"), "status": "todo"}]})

    async def notify(_chat, text, **_more):
        told.append(text)
    monkeypatch.setattr(mine.deps, "notify", notify)
    monkeypatch.setattr(mine.deps, "ask", None)
    asyncio.run(mine.tick())
    assert not any("Call" in text for text in told) and mine.nudging(folder) == 1
    main.ACCEPTED_BRAINS.accept(folder)
    asyncio.run(mine.tick())
    assert any("Call" in text for text in told)
