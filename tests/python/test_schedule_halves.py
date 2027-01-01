"""A firing is run first and reported and written after: the two halves of reminders and loops (dot-5-dac-ta.md, 5).

    python tests/run.py schedule_halves
"""
from _paths import ROOT  # noqa: F401

import asyncio
import json
import os
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="schedule-halves-"))

import reminders  # noqa: E402
import thinkos_line  # noqa: E402
from _schedule_world import PASS, World, write_text  # noqa: E402

NETWORK = ("", "getaddrinfo failed")


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, 20))


def through_json(outcome):
    return json.loads(json.dumps(outcome, allow_nan=False))


REMINDERS = {
    "a plain one": (dict(), None, "done"),
    "every hour": (dict(repeat_min=60), None, "pending"),
    "a task": (dict(mode="task", cron="0 7 * * *"), "12 orders", "pending"),
    "a quiet task": (dict(mode="task"), "[SILENT] nothing", "done"),
    "an empty task": (dict(mode="task"), "", "failed"),
    "no network": (dict(mode="task"), NETWORK, "pending"),
    "an error": (dict(mode="task"), ("", "invalid token"), "failed"),
}


@pytest.mark.parametrize("name", REMINDERS)
def test_a_reminder_settled_twice_is_settled_once(world, name):
    fields, answer, status = REMINDERS[name]
    world.answers = [answer]
    rem, brain = world.add("r_1", **fields), str(world.brain)

    async def go():
        outcome = through_json(await world.reminders.run_firing(brain, rem))
        assert world.sent == [] and world.stored("r_1") == rem         # nothing is told or written yet
        await world.reminders.settle_firing(brain, outcome)
        once = world.file("reminders.json").read_bytes(), world.file("work-log.jsonl").read_bytes(), list(world.sent)
        await world.reminders.settle_firing(brain, outcome)
        return once
    assert run(go()) == (world.file("reminders.json").read_bytes(), world.file("work-log.jsonl").read_bytes(), world.sent)
    assert world.stored("r_1")["status"] == status
    assert len(world.sent) == (0 if name == "a quiet task" else 1)


def test_a_reminder_reported_before_a_crash_is_written_after_it(world, monkeypatch):
    """The process ends between the report and the file."""
    world.answers = ["12 orders"]
    rem, brain = world.add("r_1", mode="task", repeat_min=60), str(world.brain)

    async def go():
        outcome = through_json(await world.reminders.run_firing(brain, rem))
        with monkeypatch.context() as patch:
            patch.setattr(world.reminders, "_save", lambda *_a: (_ for _ in ()).throw(OSError("gone")))
            with pytest.raises(OSError):
                await world.reminders.settle_firing(brain, outcome)
        assert world.stored("r_1") == rem and world.sent == ["12 orders"]
        await world.reminders.settle_firing(brain, outcome)
    run(go())
    assert world.sent == ["12 orders"] and world.stored("r_1")["result"] == "12 orders"
    assert world.stored("r_1")["due_at"] > reminders._now()


def test_a_time_changed_during_the_run_stays(world):
    rem, brain = world.add("r_1", mode="task"), str(world.brain)
    later = reminders._now() + 5000

    async def edit():
        assert world.reminders.update(brain, "r_1", due_at=later)["ok"]
        return "answer"
    world.answers = [edit]
    run(world.reminders._fire(brain, rem))
    assert world.sent == ["answer"] and world.stored("r_1")["result"] == "answer"
    assert (world.stored("r_1")["status"], world.stored("r_1")["due_at"]) == ("pending", later)


@pytest.mark.parametrize("change", ["cancel", "pause", "delete", "stop", "edit"])
def test_a_reminder_changed_while_it_waits_in_the_queue(world, change):
    """Two tasks are due in one round. The second is changed while the first runs."""
    brain, feature = str(world.brain), world.reminders
    world.add("r_1", mode="task"), world.add("r_2", mode="task", text="old words", due_at=reminders._now() - 0.5)

    async def first():
        await asyncio.sleep(0.05)
        {"cancel": lambda: feature.cancel(brain, "r_2"), "pause": lambda: feature.pause(brain, "r_2", True),
         "delete": lambda: feature.delete(brain, "r_2"), "stop": lambda: feature.stop("r_2"),
         "edit": lambda: feature.update(brain, "r_2", text="new words")}[change]()
        return "first"
    world.answers = [first, "second"]

    async def go():
        await feature.tick()
        await feature.cho_viec_nen()
    run(go())
    assert world.prompts == ["text of r_1"] + ["new words"] * (change == "edit")
    assert world.sent == ["first"] + ["second"] * (change == "edit")
    assert feature._stopped == set() and feature._dang_chay == set()


def test_a_plain_reminder_is_not_sent_twice_by_run_now(world):
    brain, feature = str(world.brain), world.reminders
    world.add("r_1", repeat_min=60)
    started, go_on, send = asyncio.Event(), asyncio.Event(), feature.deps.send_telegram

    async def slow(*args, **more):
        started.set()
        await go_on.wait()
        return await send(*args, **more)
    feature.deps.send_telegram = slow

    async def go():
        tick = asyncio.create_task(feature.tick())
        await started.wait()
        assert not (await feature.run_now(brain, "r_1"))["ok"]
        go_on.set()
        await tick
    run(go())
    assert len(world.sent) == 1


def test_an_engine_that_breaks_is_a_failed_run(world):
    async def breaks():
        raise RuntimeError("no engine")
    world.answers = [breaks]
    run(world.reminders._fire(str(world.brain), world.add("r_1", mode="task")))
    assert world.stored("r_1")["status"] == "failed" and "no engine" in world.sent[0]


@pytest.mark.parametrize("ended", ["stopped", "failed"])
def test_a_reminder_paused_during_its_run_runs_again_after_resume(world, ended):
    brain, feature = str(world.brain), world.reminders
    rem = world.add("r_1", mode="task")
    slots = [feature.slot_text(rem)]

    async def first():
        feature.pause(brain, "r_1", True)
        if ended == "stopped":
            feature._stopped.add("r_1")
            return ""
        return "", "invalid token"
    world.answers = [first, "second"]

    async def go():
        for _ in range(2):
            await feature.tick()
            await feature.cho_viec_nen()
            if len(slots) == 1:
                assert feature.pause(brain, "r_1", False)["ok"]
                slots.append(feature.slot_text(world.stored("r_1")))
    run(go())
    assert slots[0] != slots[1] and world.stored("r_1")["status"] == "done"
    assert world.sent[-1] == "second" and len(world.sent) == 1 + (ended == "failed")


def test_an_edit_of_time_or_words_names_a_new_firing(world):
    brain, feature = str(world.brain), world.reminders
    rem = world.add("r_1", repeat_min=60)
    slots = [feature.slot_text(rem)]
    for change in (dict(due_at=rem["due_at"]), dict(text="other words")):
        assert feature.update(brain, "r_1", **change)["ok"]
        slots.append(feature.slot_text(world.stored("r_1")))
    assert len(set(slots)) == 3
    assert feature.update(brain, "r_1", label="name", text="other words")["ok"]
    assert feature.slot_text(world.stored("r_1")) == slots[-1]


@pytest.mark.parametrize("repeat_min", [0, 60])
def test_new_words_during_the_run_do_not_start_it_again(world, repeat_min):
    brain, feature = str(world.brain), world.reminders
    world.add("r_1", mode="task", repeat_min=repeat_min)

    async def edit():
        feature.update(brain, "r_1", text="other words")
        feature.pause(brain, "r_1", True), feature.pause(brain, "r_1", False)
        return "answer"
    world.answers = [edit]

    async def go():
        for _ in range(2):
            await feature.tick()
            await feature.cho_viec_nen()
    run(go())
    assert world.sent == ["answer"] and world.stored("r_1")["text"] == "other words"
    assert world.stored("r_1")["status"] == ("pending" if repeat_min else "done")


def test_files_are_read_and_written_beside_the_event_loop(world):
    """A program that holds a file open for a moment must not hold up every chat."""
    brain, on_loop, main = str(world.brain), [], threading.get_ident()
    rem = world.add("r_1", mode="task")
    world.add_loop("a", last_run=5.0)
    world.answers = ["task", "round"]
    for feature, names in ((world.reminders, ("_load", "_save")), (world.loops, ("read_state", "_write_state"))):
        for name in names:
            original = getattr(feature, name)

            def watched(*args, original=original):
                if threading.get_ident() == main:
                    on_loop.append(traceback.format_stack()[-2])
                return original(*args)
            setattr(feature, name, watched)

    async def go():
        await world.reminders._fire(brain, rem)
        await world.loops.tick()
        await world.loops.cho_viec_nen()
    run(go())
    assert len(world.sent) == 2 and on_loop == []


# ---- loops ----

def test_a_loop_made_again_under_an_old_name_starts_afresh(world):
    brain, keys = str(world.brain), []
    report = world.loops.deps.report

    async def noted(*args, dedup="", **more):
        keys.append(dedup)
        return await report(*args, dedup=dedup, **more)
    world.loops.deps.report = noted
    world.answers, slots = ["one", "two"], []
    for _ in range(2):
        world.add_loop("a")
        (_since, _slug, slot), = world.loops.due_rounds(brain)
        assert world.loops.due_rounds(brain)[0][2] == slot
        slots.append(slot)
        run(world.loops.run_cycle(brain, "a", "scheduled"))
        assert world.state("a")["runs_today"] == 1
        assert world.loops.delete_loop(brain, "a") and json.loads(world.file("loop-state.json").read_text("utf-8")) == {}
    assert len(set(slots)) == len(set(keys)) == len(set(world.jobs)) == 2 and len(world.sent) == 2


def test_a_loop_that_is_off_gets_no_state_file(world):
    world.add_loop("a", enabled="false")
    assert world.loops.due_rounds(str(world.brain)) == [] and not world.file("loop-state.json").exists()


def test_a_state_that_cannot_be_written_is_an_error(world, monkeypatch):
    world.add_loop("a", last_run=5.0)
    world.answers, brain = ["did it"], str(world.brain)

    async def go():
        outcome = await world.loops.run_round(brain, "a", world.loops.get_loop(brain, "a"), "scheduled")
        monkeypatch.setattr(world.loops.deps, "atomic_write_text", lambda *_a: (_ for _ in ()).throw(OSError("full")))
        for _ in range(2):
            with pytest.raises(OSError):
                await world.loops.settle_round(brain, outcome)
    run(go())
    assert len(world.sent) == 1 and not world.file("loop-log").exists()

def test_a_round_settled_twice_is_settled_once(world):
    world.add_loop("a", mode="full", last_run=5.0)
    world.answers, brain = ["did it", PASS], str(world.brain)

    async def go():
        outcome = through_json(await world.loops.run_round(brain, "a", world.loops.get_loop(brain, "a"), "scheduled"))
        assert world.sent == [] and world.state("a") == {"last_run": 5.0}
        first = await world.loops.settle_round(brain, outcome)
        assert first["ok"] and "did it" in world.sent[0]
        before = world.file("loop-state.json").read_bytes()
        await world.loops.settle_round(brain, outcome)
        assert world.file("loop-state.json").read_bytes() == before
    run(go())
    assert len(world.sent) == 1 and world.state("a")["runs_today"] == 1
    assert sum(path.read_text("utf-8").count("did it") for path in world.file("loop-log").glob("*.md")) == 1


@pytest.mark.parametrize("checks", [RuntimeError("verifier broke"), ""])
def test_three_checks_that_break_pause_the_loop(world, checks):
    world.add_loop("a", mode="full")
    for _ in range(3):
        world.answers = ["did it", checks]
        run(world.loops.run_cycle(str(world.brain), "a", "scheduled"))
    state = world.state("a")
    if checks:
        assert state["fail_streak"] == 3 and state["auto_paused_reason"] and "verifier broke" in state["last_status"]
    else:
        assert state["fail_streak"] == 0 and not state.get("auto_paused_reason")       # no verdict, as before


def test_a_prompt_that_cannot_be_built_is_a_failed_round(world):
    def no_prompt(_brain):
        raise ValueError("no prompt")
    world.add_loop("a")
    world.loops.deps.build_system_prompt = no_prompt
    assert not run(world.loops.run_cycle(str(world.brain), "a", "scheduled"))["ok"]
    assert world.state("a")["fail_streak"] == 1 and world.state("a")["last_run"] > 0


def test_a_round_that_runs_again_keeps_its_job(world):
    """The same firing has the same job in once_ledger, so what it sent before a crash is not sent again."""
    world.add_loop("a", last_run=5.0)
    loop, brain = world.loops.get_loop(str(world.brain), "a"), str(world.brain)
    world.answers = ["x"] * 4
    run(world.loops.run_round(brain, "a", loop, "scheduled"))
    run(world.loops.run_cycle(brain, "a", "scheduled"))
    run(world.loops.run_cycle(brain, "a", "scheduled"))
    run(world.loops.run_round(brain, "a", loop, "manual"))
    first, again, following, by_hand = world.jobs
    assert first == again and first.startswith("loop:") and first.endswith(":a:5.0")
    assert len({first, following, by_hand}) == 3


def test_two_rounds_within_one_step_of_the_clock_both_count(world, monkeypatch):
    world.add_loop("a", last_run=5.0)
    world.answers = ["one", "two"]
    monkeypatch.setattr("self_improve.time.time", lambda: 1_800_000_000.0)
    for _ in range(2):
        run(world.loops.run_cycle(str(world.brain), "a", "manual"))
    assert world.state("a")["runs_today"] == 2 and world.state("a")["last_summary"] == "two"


def test_the_old_clock_runs_a_due_loop_once(world):
    world.add_loop("a")
    write_text(world.file("loops/b.md"), "---\nname: b\nenabled: false\n---\nx\n")
    world.answers = ["did it"]

    async def go():
        await world.loops.tick()
        await world.loops.cho_viec_nen()
        await world.loops.tick()
        await world.loops.cho_viec_nen()
    run(go())
    assert len(world.sent) == 1 and world.state("a")["last_run"] > 0


def test_a_file_sent_with_an_outcome_is_not_sent_again(world, monkeypatch):
    """The voice note goes out beside the message, which only the inbox knows."""
    files, brain, feature = [], str(world.brain), world.reminders

    async def voice(_brain, _text):
        return "attachments/voice.mp3"

    async def send_file(chat, path, _brain):
        files.append((chat, os.path.basename(path)))
        return True, ""
    feature.deps.make_voice, feature.deps.send_file = voice, send_file
    rem = world.add("r_1", speak=True, chat_id="5")

    async def go():
        outcome = through_json(await feature.run_firing(brain, rem))
        with monkeypatch.context() as patch:
            patch.setattr(feature, "_save", lambda *_a: (_ for _ in ()).throw(OSError("gone")))
            with pytest.raises(OSError):
                await feature.settle_firing(brain, outcome)
        await feature.settle_firing(brain, outcome)
    run(go())
    assert files == [("5", "voice.mp3")] and world.stored("r_1")["status"] == "done"


# ---- a server that stops, with Python alone

@pytest.fixture
def stopping():
    yield thinkos_line.stop
    thinkos_line.configure(None, None)


@pytest.mark.parametrize("by_hand", [False, True])
def test_a_reminder_cut_by_the_stop_stays_due(world, stopping, by_hand):
    rem = world.add("x", mode="task")

    async def ended():
        stopping()
        return "", "ended by signal 15"
    world.answers = [ended]
    run(world.reminders._fire(str(world.brain), dict(rem, by_hand=True, due_at=5.0) if by_hand else rem))
    assert world.sent == [] and world.stored("x") == rem
    run(world.reminders.tick())                 # the stop can take long: nothing begins any more
    assert len(world.prompts) == 1


def test_a_reminder_that_its_owner_stopped_is_not_cut(world, stopping):
    rem = world.add("x", mode="task")

    async def ended():
        world.reminders._stopped.add("x")
        stopping()
        return "", "stopped"
    world.answers = [ended]
    run(world.reminders._fire(str(world.brain), rem))
    assert world.sent == [] and world.stored("x")["status"] == "cancelled"


def test_an_answer_during_the_stop_counts(world, stopping):
    rem = world.add("x", mode="task")
    stopping()
    world.answers = ["done in time"]
    run(world.reminders._fire(str(world.brain), rem))
    assert world.sent == ["done in time"] and world.stored("x")["status"] == "done"


def test_a_round_cut_by_the_stop_stays_due(world, stopping):
    world.add_loop("a", last_run=5.0)
    before = world.state("a")

    async def ended():
        stopping()
        return RuntimeError("ended by signal 15")
    world.answers = [ended]
    answer = run(world.loops.run_cycle(str(world.brain), "a", "scheduled"))
    assert not answer["ok"] and world.sent == [] and world.state("a") == before
    run(world.loops.tick())
    assert len(world.prompts) == 1 and not world.loops._viec_nen


# ---- an older outcome, a loop that cannot be deleted, a reminder that is moved

def test_an_older_outcome_does_not_replace_a_newer_result(world):
    brain, rem = str(world.brain), world.add("x", mode="task", repeat_min=60)
    world.answers = ["older", "newer"]

    async def script():
        older = through_json(await world.reminders.run_firing(brain, rem))
        time.sleep(0.05)                # the clock of Windows goes in steps
        await world.reminders._fire(brain, dict(rem, by_hand=True, due_at=reminders._now()))
        before = world.stored("x")
        await world.reminders.settle_firing(brain, older)
        assert world.stored("x") == before and before["result"] == "newer"
        # An old copy of the schedule in the file: it moves on, and the result stays.
        data = world.reminders._load(brain)
        data["reminders"][0]["due_at"] = rem["due_at"]
        world.reminders._save(brain, data)
        await world.reminders.settle_firing(brain, older)
        assert world.stored("x")["result"] == "newer" and world.stored("x")["due_at"] > reminders._now()
    run(script())


def held(monkeypatch, name):
    """Another program has this file open, as Windows sees it."""
    unlink = Path.unlink

    def refuse(path, *args, **more):
        if path.name == name and path.parent.parent.parent.name == "brain":
            raise PermissionError(13, "in use", str(path))
        return unlink(path, *args, **more)
    monkeypatch.setattr(Path, "unlink", refuse)


def test_a_loop_that_cannot_be_deleted_keeps_its_state(world, monkeypatch):
    world.add_loop("a", last_run=5.0)
    world.loops._update_state(str(world.brain), "a", auto_paused_reason="three failures", fail_streak=3)
    before = world.file("loop-state.json").read_text("utf-8")
    held(monkeypatch, "a.md")
    answer = client(world.loops).post("/loops/delete", data={"slug": "a", "brain": "brain"})
    assert answer.status_code == 200 and not answer.json()["ok"] and "a.md" in answer.json()["error"]
    assert world.file("loop-state.json").read_text("utf-8") == before


def test_a_loop_that_cannot_leave_its_brain_stays_as_it_was(world, monkeypatch):
    other = world.brain.parent / "other"
    world.loops.deps.brain_root = lambda brain: str(other if brain == "other" else world.brain)
    world.add_loop("a", last_run=5.0)
    before = world.file("loop-state.json").read_text("utf-8")
    held(monkeypatch, "a.md")
    answer = client(world.loops).post("/loops/move", data={"slug": "a", "from_brain": "brain", "to_brain": "other"})
    assert answer.status_code == 200 and not answer.json()["ok"] and answer.json()["error"]
    assert world.file("loop-state.json").read_text("utf-8") == before and world.file("loops/a.md").exists()
    assert not (other / "Javis/loops/a.md").exists() and world.loops.read_state("other") == {}


def test_a_reminder_that_runs_is_not_moved(world):
    other = world.brain.parent / "other"
    world.reminders.deps.brain_root = lambda brain: str(other if brain == "other" else world.brain)
    world.add("x", mode="task")
    world.reminders.claim("x")
    refused = world.reminders.move("brain", "other", "x")
    assert not refused["ok"] and refused["error"] and not (other / "Javis/reminders.json").exists()
    world.reminders.release("x")
    assert world.reminders.move("brain", "other", "x")["ok"]


def client(feature):
    app = FastAPI()
    app.include_router(feature.router)
    return TestClient(app, raise_server_exceptions=False)


ROUTES = [("get", "", {}), ("post", "", {"json": {"text": "a", "delay_min": 5, "allow_no_channel": True}})] + [
    ("post", f"/{name}", {"data": {"id": "x", "from_brain": "brain", "to_brain": "other"}})
    for name in ("cancel", "update", "pause", "skip", "run-now", "delete", "move", "clear")]


@pytest.mark.parametrize("method, path, more", ROUTES, ids=[path or method for method, path, _more in ROUTES])
def test_a_half_written_file_is_told_on_every_route(world, method, path, more):
    other = world.brain.parent / "other"
    world.reminders.deps.brain_root = lambda brain: str(other if brain == "other" else world.brain)
    write_text(world.file("reminders.json"), '{"reminders": [')
    answer = getattr(client(world.reminders), method)("/reminders" + path, **more)
    assert answer.status_code == 200 and answer.json()["ok"] is False
    assert answer.json()["error"].startswith("reminders.json"), answer.json()
    assert world.file("reminders.json").read_text("utf-8") == '{"reminders": ['


@pytest.mark.parametrize("breaks", [False, True])
def test_a_check_that_the_stop_cuts_is_no_pass(world, stopping, breaks):
    """The round itself was done. It is due again, and its outside calls are not repeated (once_ledger.py)."""
    world.add_loop("a", mode="full", last_run=5.0)
    before = world.state("a")

    class Checked:
        max_wall_s = 0

        def is_available(self):
            return True

        async def query(self, _prompt):
            world.prompts.append(_prompt)
            if len(world.prompts) == 1:
                yield {"type": "final", "content": "did it"}
                return
            stopping()
            if breaks:
                raise RuntimeError("ended by signal 15")
            yield {"type": "error", "content": "ended by signal 15"}
    world.loops._make_cli = lambda *_a, **_k: Checked()
    assert not run(world.loops.run_cycle(str(world.brain), "a", "scheduled"))["ok"]
    assert len(world.prompts) == 2 and world.sent == [] and world.state("a") == before
