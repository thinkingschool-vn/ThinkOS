"""Damaged schedule files are kept and never overwritten, and a cron time is always ahead (dot-5-dac-ta.md, section 5).

    python tests/run.py schedule_files
"""
from _paths import ROOT  # noqa: F401

import asyncio
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone, tzinfo

import pytest

if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="schedule-files-"))

import cron_util  # noqa: E402
import damaged_store  # noqa: E402
from _schedule_world import World, write_text  # noqa: E402

CONFLICT = '<<<<<<< HEAD\n{"reminders": [{"id": "r_old"}]}\n=======\n'


@pytest.fixture
def world(tmp_path):
    damaged_store._untold.clear()
    return World(tmp_path)


def told():
    said = []

    async def notify(text):
        said.append(text)
    asyncio.run(damaged_store.tell(notify))
    return said


def copies(world, name):
    return [path.read_text("utf-8") for path in world.file(name).parent.glob(f"{name}.damaged-*")]


def wait_a_little(monkeypatch):
    passed = time.monotonic() + damaged_store.WRITTEN_WITHIN_S
    monkeypatch.setattr(damaged_store.time, "monotonic", lambda: passed)


def test_a_file_that_is_still_being_written_is_left_alone(world, monkeypatch):
    world.add("r_1")
    whole = world.file("reminders.json").read_text("utf-8")
    for part in (20, 40, 60):
        write_text(world.file("reminders.json"), whole[:part])
        asyncio.run(world.reminders.tick())
        monkeypatch.undo()
        wait_a_little(monkeypatch)                          # its content changed meanwhile: not long enough
    write_text(world.file("reminders.json"), whole)
    asyncio.run(world.reminders.tick())
    assert world.stored("r_1")["status"] == "done" and copies(world, "reminders.json") == []


@pytest.mark.parametrize("damage", [CONFLICT, '{"reminders": [', "", "[]", '{"reminders": {}}'])
def test_a_damaged_reminder_file_is_kept_beside_the_new_one(world, monkeypatch, damage):
    write_text(world.file("reminders.json"), damage)
    asyncio.run(world.reminders.tick())
    with pytest.raises(OSError):
        world.add("r_new")
    assert world.file("reminders.json").read_text("utf-8") == damage and told() == []      # it may still be written
    wait_a_little(monkeypatch)
    asyncio.run(world.reminders.tick())
    world.add("r_new")
    assert world.stored("r_new") and copies(world, "reminders.json") == [damage]
    said = told()
    assert len(said) == 1 and "reminders.json.damaged-" in said[0] and told() == []


def test_a_reminder_file_that_cannot_be_read_is_not_overwritten(world, monkeypatch):
    world.add("r_1")
    before = world.file("reminders.json").read_bytes()

    def locked(_path):
        raise PermissionError("in use")
    with monkeypatch.context() as patch:
        patch.setattr(damaged_store, "PAUSE_S", 0)
        patch.setattr(type(world.file("x")), "read_bytes", locked)
        with pytest.raises(OSError):
            world.add("r_2")
    assert world.file("reminders.json").read_bytes() == before and copies(world, "reminders.json") == []


def test_a_mark_at_the_start_of_the_file_is_not_damage(world):
    world.add("r_1")
    path = world.file("reminders.json")
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    world.add("r_2")
    assert world.stored("r_1") and copies(world, "reminders.json") == []


@pytest.mark.parametrize("damage", [CONFLICT, '{"a": ', "[]"])
def test_after_a_damaged_loop_state_the_loops_wait_one_interval(world, monkeypatch, damage):
    world.add_loop("a"), world.add_loop("b")
    write_text(world.file("loop-state.json"), damage)
    began = time.time()
    assert world.loops._pick_due() is None and copies(world, "loop-state.json") == []
    wait_a_little(monkeypatch)
    assert world.loops._pick_due() is None
    assert min(world.state(slug)["last_run"] for slug in "ab") >= began - 1
    assert copies(world, "loop-state.json") == [damage]
    said = told()
    assert len(said) == 1 and "loop-state.json.damaged-" in said[0]


def test_the_loops_wait_also_when_the_new_state_cannot_be_written_at_once(world, monkeypatch):
    world.add_loop("a")
    write_text(world.file("loop-state.json"), "[]")
    assert world.loops._pick_due() is None
    wait_a_little(monkeypatch)
    with monkeypatch.context() as patch:
        patch.setattr(world.loops.deps, "atomic_write_text", lambda *_a: (_ for _ in ()).throw(OSError("full")))
        assert world.loops._pick_due() is None
    assert world.loops._pick_due() is None and world.state("a")["last_run"] > 0


def test_a_new_loop_without_a_state_file_is_due_at_once(world):
    world.add_loop("a")
    assert world.loops._pick_due()[1]["slug"] == "a"


class ClocksGoBack(tzinfo):
    """One hour back at 02:00 on 1 November 2026, as in New York: 01:00 to 02:00 comes twice."""
    def utcoffset(self, at):
        again = at.replace(tzinfo=None) >= datetime(2026, 11, 1, 2) or (
            at.fold and at.replace(tzinfo=None) >= datetime(2026, 11, 1, 1))
        return timedelta(hours=-5 if again else -4)

    def dst(self, at):
        return self.utcoffset(at) + timedelta(hours=5)

    def tzname(self, _at):
        return "test"

    def fromutc(self, at):
        plain = at.replace(tzinfo=None)
        if plain < datetime(2026, 11, 1, 6):
            return (plain - timedelta(hours=4)).replace(tzinfo=self)
        local = plain - timedelta(hours=5)
        return local.replace(tzinfo=self, fold=int(local < datetime(2026, 11, 1, 2)))


@pytest.mark.parametrize("cron", ["*/15 * * * *", "0 * * * *", "30 1 * * *", "0 7 * * *"])
def test_a_cron_time_is_ahead_when_the_clocks_go_back(cron):
    start = datetime(2026, 11, 1, 4, 30, tzinfo=timezone.utc).timestamp()
    for minute in range(0, 240, 5):
        now = start + minute * 60
        then = cron_util.cron_next(cron, now, ClocksGoBack())
        assert now < then <= now + 2 * 86400, minute
    again = datetime(2026, 11, 1, 6, 5, tzinfo=timezone.utc).timestamp()        # 01:05 for the second time
    assert cron_util.cron_next("*/15 * * * *", again, ClocksGoBack()) == again + 600


def test_json_of_the_files_is_unchanged(world):
    world.add("r_1", due_at=1.5)
    assert set(json.loads(world.file("reminders.json").read_text("utf-8"))) == {"reminders", "updated"}
