"""The clock of reminders and loops kept by the Rust server (dot-5-dac-ta.md, section 3), with a fake Rust end.

    python tests/run.py schedule_clock
"""
from _paths import ROOT, SERVER  # noqa: F401

import asyncio
import json
import os
import sys
import tempfile

import pytest

if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="schedule-clock-"))

import reminders  # noqa: E402
import schedule_clock  # noqa: E402
import thinkos_line  # noqa: E402
from _schedule_world import World, write_text  # noqa: E402
from schedule_work import LoopWork, ReminderWork  # noqa: E402
from test_thinkos_line import KEY, FakeRust, run, soon  # noqa: E402


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.delenv(thinkos_line.SWITCH, raising=False)
    monkeypatch.setattr(schedule_clock, "REOPEN_S", 0.02)
    yield World(tmp_path)
    thinkos_line.configure(None, None)


def clock_of(world, here=lambda: True, **more):
    return schedule_clock.ScheduleClock(
        {"reminder": ReminderWork(world.reminders), "loop": LoopWork(world.loops)}, here, **more)


class Ledger:
    """Asks and answers as the Rust server does, one frame at a time."""

    def __init__(self, peer):
        self.peer, self.asked = peer, 0

    async def due(self):
        self.asked += 1
        await self.peer.say({"type": "ask_due", "id": self.asked})
        answer = await self.hear("due")
        assert answer["id"] == self.asked
        return answer["items"]

    async def hear(self, kind):
        frame = await self.peer.hear()
        assert frame and frame["type"] == kind, frame
        return frame

    async def fire(self, item, key="k1", attempt=1):
        await self.peer.say({"type": "fire", "key": key, "attempt": attempt, **firing(item)})

    async def whole(self, item, key="k1"):
        await self.fire(item, key)
        outcome = (await self.hear("outcome"))["outcome"]
        await self.peer.say({"type": "kept", "key": key})
        assert await self.hear("settled") == {"type": "settled", "key": key}
        return outcome


def firing(item):
    return {name: item[name] for name in ("kind", "brain", "item", "slot")}


def play(world, script, clock=None, **more):
    """`script(ledger)` is the Rust end of one line; then the process ends at once. Returns the clock."""
    clock, done = clock or clock_of(world, **more), []

    async def serve(peer):
        assert peer.opening == {"v": 1, "key": KEY, "open": "clock", "job": {"running": []}}
        await script(Ledger(peer))
        thinkos_line.stop()
        done.append(True)

    async def go():
        async with FakeRust(serve) as rust:
            clock.start()
            assert clock.keeps_time()
            await soon(lambda: done or rust.failed)
            await end(clock)
    run(go())
    return clock


async def end(clock):
    tasks = list(clock._tasks)
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


# ---- who keeps the time ----

def test_without_the_rust_server_python_keeps_the_time(world, monkeypatch):
    clock = clock_of(world)
    clock.start()
    assert not clock.keeps_time()
    thinkos_line.configure(1, KEY)
    monkeypatch.setenv(thinkos_line.SWITCH, "api,mcp")
    clock.start()
    assert not clock.keeps_time() and not thinkos_line.available("jobs")
    monkeypatch.setenv(thinkos_line.SWITCH, "api,jobs")
    assert thinkos_line.available("jobs") and thinkos_line.available("clock")


@pytest.mark.parametrize("why", ["off", "the ledger cannot be read"])
def test_a_refused_clock_goes_back_to_python(world, why):
    async def go():
        async with FakeRust(answer={"type": "refused", "why": why}):
            clock = clock_of(world)
            clock.start()
            await soon(lambda: not clock.keeps_time())
            assert thinkos_line.available("jobs") == (why != "off")
    run(go())


def test_a_process_that_ends_does_not_bring_the_old_clock_back(world):
    async def nothing(_ledger):
        pass
    assert play(world, nothing).keeps_time()


def play_lines(world, *scripts):
    """As `play`, with a line for each script. Returns the clock and what each opening said."""
    clock, openings = clock_of(world), []

    async def serve(peer):
        openings.append(peer.opening["job"]["running"])
        if len(openings) <= len(scripts):
            await scripts[len(openings) - 1](Ledger(peer))

    async def go():
        async with FakeRust(serve) as rust:
            clock.start()
            await soon(lambda: rust.failed or len(openings) > len(scripts) or not clock.keeps_time())
            await end(clock)
    run(go())
    return clock, openings


def test_a_run_goes_on_while_the_line_is_opened_again(world):
    rem = world.add("r_1", mode="task")
    release = asyncio.Event()

    async def slow():
        await release.wait()
        return "the answer"
    world.answers = [slow]

    async def first(ledger):
        await ledger.fire((await ledger.due())[0])
        await soon(lambda: world.prompts)

    async def second(ledger):
        assert await ledger.due() == []
        release.set()
        await ledger.hear("outcome")                        # and the line closes before it is kept

    async def third(ledger):
        assert (await ledger.hear("outcome"))["outcome"]["body"] == "the answer"
        assert world.sent == [] and world.stored("r_1") == rem
        await ledger.peer.say({"type": "kept", "key": "k1"})
        await ledger.hear("settled")
        assert await ledger.due() == []
    _clock, openings = play_lines(world, first, second, third)
    assert openings == [[], ["k1"], ["k1"], []]
    assert world.sent == ["the answer"] and len(world.prompts) == 1 and world.stored("r_1")["status"] == "done"


def test_without_any_line_left_python_reports_and_keeps_the_time(world, monkeypatch):
    monkeypatch.setattr(schedule_clock, "REOPEN_TRIES", 3)
    world.add("r_1", mode="task")
    release, lines = asyncio.Event(), []

    async def slow():
        await release.wait()
        return "the answer"
    world.answers = [slow]

    async def serve(peer):
        lines.append(True)
        if len(lines) == 1:
            ledger = Ledger(peer)
            await ledger.fire((await ledger.due())[0])
            await soon(lambda: world.prompts)

    async def go():
        async with FakeRust(serve):                         # each line closes at once
            clock = clock_of(world)
            clock.start()
            await soon(lambda: not clock.keeps_time())
            assert world.sent == []
            release.set()
            await soon(lambda: not clock._tasks)
    run(go())
    assert len(lines) == 3 and world.sent == ["the answer"] and world.stored("r_1")["status"] == "done"


def test_main_starts_nothing_by_itself_while_the_clock_is_elsewhere():
    source = (SERVER / "main.py").read_text("utf-8")
    for feature in ("loop_feature", "reminders_feature"):
        gate = f"await {feature}.tick()"
        assert source.count(gate) == 1
        assert "SCHEDULE_CLOCK.keeps_time()" in source[source.index(gate) - 250:source.index(gate)]


# ---- what is due ----

def test_what_is_due_has_the_fields_of_the_spec(world):
    world.add("r_late", due_at=10.5), world.add("r_task", mode="task", retry_of=5.0, retry_count=2, due_at=20.0)
    world.add("r_script", mode="script", due_at=30.0), world.add("r_next", due_at=reminders._now() + 99)
    world.add("r_paused", status="paused"), world.add_loop("a", last_run=7.0), world.add_loop("off", enabled="false")
    seen = []

    async def script(ledger):
        seen.extend(await ledger.due())
    play(world, script)
    brain = str(world.brain.resolve())
    assert seen == [
        {"kind": "reminder", "brain": brain, "item": "r_late", "slot": "10.5", "lane": "notify"},
        {"kind": "reminder", "brain": brain, "item": "r_task", "slot": "5.0+2", "lane": "task"},
        {"kind": "reminder", "brain": brain, "item": "r_script", "slot": "30.0", "lane": "script"},
        {"kind": "loop", "brain": brain, "item": "a", "slot": "7.0", "lane": "loop"}]


def test_records_written_by_hand_do_not_stop_the_others(world, capsys):
    write_text(world.file("reminders.json"), json.dumps({"reminders": [
        {"id": 7, "text": "a number", "status": "pending", "due_at": 5},
        {"id": "r_no_time", "text": "no time", "status": "pending"},
        {"text": "no id", "status": "pending", "due_at": "6.5"},
        {"id": "r_bad", "text": "bad time", "status": "pending", "due_at": "soon"},
        {"id": "r_list", "text": "bad time", "status": "pending", "due_at": ["x"]},
        {"id": "r_retry", "text": "bad count", "status": "pending", "due_at": 1, "retry_count": "x"}, "not a record",
        {"id": "r_ok", "text": "good", "status": "pending", "due_at": 7.0}]}))
    world.add_loop("a", last_run=1.0), world.add_loop("b", last_run=1.0)
    world.loops._update_state(str(world.brain), "a", last_run="never")

    async def script(ledger):
        for _ in range(2):
            items = await ledger.due()
        assert [(item["item"], item["slot"]) for item in items] == [
            ("r_no_time", ""), ("7", "5"), ("", "6.5"), ("r_ok", "7.0"), ("b", "1.0")]
        for item in items[:4]:
            await ledger.whole(item)
        assert [item["item"] for item in await ledger.due()] == ["b"]
    play(world, script)
    assert len(world.sent) == 4
    said = capsys.readouterr().err
    for name in ("r_bad", "r_list", "r_retry", "not a record", "a of"):
        assert sum(name in line for line in said.splitlines()) == 1, name


def test_nothing_is_due_when_schedules_are_off_here(world):
    world.add("r_1"), world.add_loop("a")
    here = []

    async def script(ledger):
        here.append(True)
        items = await ledger.due()
        assert len(items) == 2
        here.clear()
        assert await ledger.due() == []
        await ledger.fire(items[0])
        assert (await ledger.hear("refused"))["key"] == "k1"
    play(world, script, here=lambda: bool(here))
    assert world.sent == []


def test_a_question_is_answered_when_a_file_cannot_be_read(world, monkeypatch):
    world.add_loop("a")

    async def broken(_brain):
        raise OSError("disk")
    monkeypatch.setattr(world.reminders, "due_now", broken)

    async def script(ledger):
        assert [item["item"] for item in await ledger.due()] == ["a"]
    play(world, script)


# ---- one firing ----

def test_a_reminder_is_reported_and_written_only_after_it_is_kept(world):
    rem = world.add("r_1", mode="task", repeat_min=60)
    world.answers = ["12 orders"]

    async def script(ledger):
        item, = await ledger.due()
        await ledger.fire(item)
        outcome = (await ledger.hear("outcome"))["outcome"]
        assert outcome["body"] == "12 orders"
        assert await ledger.due() == []                     # it is running
        await ledger.fire(item)                             # the same one again changes nothing
        await asyncio.sleep(0.05)
        assert world.sent == [] and world.stored("r_1") == rem
        assert not (await world.reminders.run_now(str(world.brain), "r_1"))["ok"]
        await ledger.peer.say({"type": "kept", "key": "k1"})
        await ledger.hear("settled")
        assert world.sent == ["12 orders"] and world.stored("r_1")["due_at"] > reminders._now()
        assert await ledger.due() == []
    play(world, script)
    assert world.jobs == [reminders.ledger_job("r_1", rem["due_at"])]


def test_a_line_lost_before_it_is_kept_settles_nothing(world):
    rem = world.add("r_1")

    async def script(ledger):
        await ledger.fire((await ledger.due())[0])
        await ledger.hear("outcome")
    play(world, script)
    assert world.sent == [] and world.stored("r_1") == rem and world.reminders._dang_chay == set()


def test_after_a_restart_an_outcome_is_settled_and_not_run_again(world):
    world.add("r_1", mode="task"), world.add_loop("a", last_run=5.0)
    world.answers = ["reminder", "round"]
    kept = []

    async def first(ledger):
        for number, item in enumerate(await ledger.due()):
            await ledger.fire(item, f"k{number}")
            kept.append({**firing(item), **await ledger.hear("outcome"), "type": "finish"})
    play(world, first)
    assert world.sent == [] and len(kept) == 2

    async def second(ledger):
        for frame in kept * 2:                              # twice: the answer may have been lost
            await ledger.peer.say(frame)
            assert await ledger.hear("settled") == {"type": "settled", "key": frame["key"]}
        assert await ledger.due() == []
    play(world, second)
    assert len(world.sent) == 2 and len(world.prompts) == 2
    assert world.stored("r_1")["status"] == "done" and world.state("a")["runs_today"] == 1


def test_what_changed_before_the_run_is_refused_and_rests(world):
    world.add("r_1"), world.add("r_2"), world.add_loop("a")

    async def script(ledger):
        items = {item["item"]: item for item in await ledger.due()}
        world.reminders.cancel(str(world.brain), "r_1")
        world.loops._update_state(str(world.brain), "a", last_run=9.0)
        for name in ("r_1", "a"):
            await ledger.fire(items[name], name)
            assert (await ledger.hear("refused"))["key"] == name
        await ledger.fire({**items["r_2"], "slot": "1.0"}, "r_2")
        await ledger.hear("refused")
        await ledger.fire({**items["r_2"], "brain": "elsewhere"}, "r_2")
        await ledger.hear("refused")
        assert {item["item"] for item in await ledger.due()} == {"r_2", "a"}        # other slots than the refused ones
    play(world, script)
    assert world.sent == [] and world.prompts == []


def test_what_runs_by_hand_is_not_offered_and_not_run(world):
    world.add("r_1", mode="task"), world.add_loop("a")
    release = asyncio.Event()

    async def slow():
        await release.wait()
        return "by hand"
    world.answers = [slow, slow]

    async def script(ledger):
        items = await ledger.due()
        await world.reminders.run_now(str(world.brain), "r_1")
        cycle = asyncio.create_task(world.loops.run_cycle(str(world.brain), "a"))
        await soon(lambda: len(world.prompts) == 2)
        assert await ledger.due() == []
        for item in items:
            await ledger.fire(item)
            assert (await ledger.hear("refused"))["why"]
        release.set()
        await cycle
        await world.reminders.cho_viec_nen()
    play(world, script)
    assert len(world.sent) == 2


def test_six_notices_go_out_side_by_side(world):
    for number in range(6):
        world.add(f"r_{number}")

    async def script(ledger):
        items = await ledger.due()
        for item in items:
            await ledger.fire(item, item["item"])
        assert {(await ledger.hear("outcome"))["key"] for _ in items} == {item["item"] for item in items}
        for item in items:
            await ledger.peer.say({"type": "kept", "key": item["item"]})
        for _ in items:
            await ledger.hear("settled")
    play(world, script)
    assert len(world.sent) == 6


def test_a_loop_goes_through_both_halves(world):
    world.add_loop("a", last_run=5.0)
    world.answers = ["did it"]

    async def script(ledger):
        outcome = await ledger.whole((await ledger.due())[0])
        assert outcome["summary"] == "did it" and await ledger.due() == []
    play(world, script)
    assert len(world.sent) == 1 and world.state("a")["last_status"] == "ok" and not world.loops.lock.locked()


@pytest.mark.parametrize("kind", ["reminder", "loop"])
def test_a_firing_cut_short_too_often_is_told_and_left_behind(world, kind):
    world.add("x", mode="task", repeat_min=60) if kind == "reminder" else world.add_loop("x", last_run=5.0)

    async def script(ledger):
        item, = await ledger.due()
        for _ in range(2):
            await ledger.peer.say({"type": "give_up", "key": "k1", "attempts": 3, **firing(item)})
            await ledger.hear("settled")
        assert await ledger.due() == []
    play(world, script)
    assert len(world.sent) == 1 and "3" in world.sent[0] and world.prompts == []


@pytest.mark.parametrize("kind", ["reminder", "loop"])
def test_an_old_copy_of_the_file_does_not_repeat_a_run(world, kind):
    """The ledger knows that it ran, and no longer what came of it."""
    world.add("x", mode="task", repeat_min=60, result="old") if kind == "reminder" else world.add_loop("x", last_run=5.0)

    async def script(ledger):
        item, = await ledger.due()
        await ledger.peer.say({"type": "finish", "key": "k1", **firing(item), "outcome": None})
        await ledger.hear("settled")
        assert await ledger.due() == []
    play(world, script)
    assert world.sent == [] and world.prompts == []


def test_what_is_gone_is_settled_without_a_word(world):
    async def script(ledger):
        item = {"kind": "reminder", "brain": str(world.brain.resolve()), "item": "r_gone", "slot": "1.0"}
        await ledger.peer.say({"type": "give_up", "key": "k1", "attempts": 3, **item})
        await ledger.hear("settled")
        await ledger.peer.say({"type": "finish", "key": "k2", **item, "brain": "elsewhere", "outcome": {}})
        await ledger.hear("settled")
    play(world, script)
    assert world.sent == []


def test_a_failure_while_python_stops_is_not_the_outcome(world):
    """The engines are ended with the server. The ledger keeps `running`, so the work is done after the restart."""
    rem = world.add("r_1", mode="task")
    world.answers = [("", "engine ended"), "the real answer"]

    async def script(ledger):
        item, = await ledger.due()
        await ledger.fire(item)
        await soon(lambda: len(world.prompts) == 1 and not world.reminders._dang_chay)
        assert world.sent == [] and world.stored("r_1") == rem
        await ledger.whole(item, "k2")                      # one that came to its end is kept
    play(world, script, closing=lambda: True)
    assert world.sent == ["the real answer"]


def test_half_an_answer_while_python_stops_is_not_the_outcome(world):
    rem = world.add("r_1", mode="task")

    async def ended():
        thinkos_line.stop()
        return "half an", "engine ended"
    world.answers = [ended]

    async def script(ledger):
        await ledger.fire((await ledger.due())[0])
        await soon(lambda: world.prompts and not world.reminders._dang_chay)
    play(world, script)
    assert world.sent == [] and world.stored("r_1") == rem


@pytest.mark.parametrize("kind", ["reminder", "loop"])
def test_what_cannot_be_written_stays_unsettled_and_rests(world, monkeypatch, kind):
    world.add("x", repeat_min=60) if kind == "reminder" else world.add_loop("x", last_run=5.0)
    world.answers = ["did it"]
    write, left = schedule_deps(world, kind).atomic_write_text, [OSError("full")] * 2

    def sometimes(*args):
        if left:
            raise left.pop()
        write(*args)
    monkeypatch.setattr(schedule_deps(world, kind), "atomic_write_text", sometimes)

    async def script(ledger):
        item, = await ledger.due()
        await ledger.fire(item)
        outcome = (await ledger.hear("outcome"))["outcome"]
        await ledger.peer.say({"type": "kept", "key": "k1"})
        for _ in range(2):
            assert (await ledger.hear("refused"))["key"] == "k1"
            assert await ledger.due() == []                 # not before it has rested
            await ledger.peer.say({"type": "finish", "key": "k1", **firing(item), "outcome": outcome})
        await ledger.hear("settled")
    clock = play(world, script)
    assert len(world.sent) == 1 and not world.file("loop-log").exists() or kind == "loop"
    assert list(clock._resting) and len(world.prompts) == (kind == "loop")
    if kind == "loop":
        assert world.state("x")["runs_today"] == 1
        assert sum(path.read_text("utf-8").count("did it") for path in world.file("loop-log").glob("*.md")) == 1


def schedule_deps(world, kind):
    return world.reminders.deps if kind == "reminder" else world.loops.deps


def test_an_outcome_fits_in_its_frame():
    small = {"a": "x", "n": 1.25, "list": ["y"]}
    assert schedule_clock.fit(small) == small
    big = schedule_clock.fit({"body": "ờ" * 300_000, "msg": "\ud800" + "z" * 300_000, "at": 1.5, "bad": float("nan")})
    assert len(json.dumps(big, ensure_ascii=False).encode("utf-8", "replace")) <= schedule_clock.MAX_OUTCOME_BYTES
    assert big["at"] == 1.5 and big["bad"] == 0 and big["body"].endswith("…") and len(big["body"]) > 1000


@pytest.mark.parametrize("kind", ["reminder", "loop"])
def test_what_is_kept_waits_while_another_server_has_the_brains(world, kind):
    """That server may be running the same work. Nothing is said and nothing is written here meanwhile."""
    world.add("x", mode="task", repeat_min=60) if kind == "reminder" else world.add_loop("x", last_run=5.0)
    world.answers, here = ["did it"], [True]
    path = world.file("reminders.json" if kind == "reminder" else "loop-state.json")

    async def script(ledger):
        item, = await ledger.due()
        await ledger.fire(item)
        frame = {**firing(item), **await ledger.hear("outcome")}
        here[0], before = False, path.read_bytes()
        for late in ({**frame, "type": "finish", "key": "k2"},
                     {**firing(item), "type": "give_up", "key": "k3", "attempts": 3}):
            await ledger.peer.say(late)
            assert "schedules" in (await hear_past_outcomes(ledger))["why"]
        assert world.sent == [] and path.read_bytes() == before
        here[0] = True
        await ledger.peer.say({**frame, "type": "finish", "key": "k4"})
        assert await hear_past_outcomes(ledger) == {"type": "settled", "key": "k4"}
    world.clock = clock_of(world, here=lambda: here[0])
    play(world, script, world.clock)
    assert len(world.sent) == 1


async def hear_past_outcomes(ledger):
    while (frame := await ledger.peer.hear())["type"] == "outcome":
        pass
    return frame


@pytest.mark.parametrize("kind, repeats", [("reminder", 0), ("reminder", 60), ("loop", 5)])
def test_what_another_server_has_done_again_is_dropped(world, kind, repeats):
    """It told the owner too. That holds whoever has the brains now."""
    if kind == "reminder":
        world.add("x", mode="task", **({"repeat_min": repeats} if repeats else {}))
    else:
        world.add_loop("x", last_run=5.0)
    world.answers = ["ours", "theirs"]

    async def script(ledger):
        item, = await ledger.due()
        brain, work = str(world.brain), clock_of(world)._works[kind]
        ours = await work.run(brain, "x", item["slot"])
        await asyncio.sleep(0.05)       # the clock of Windows goes in steps
        await work.settle(brain, await work.run(brain, "x", item["slot"]))
        before = json.dumps(stored(world, kind))
        world.seen_keys.clear()         # each server has a bell of its own
        await ledger.peer.say({"type": "finish", "key": "k1", **firing(item), "outcome": ours})
        assert await ledger.hear("settled") == {"type": "settled", "key": "k1"}
        assert json.dumps(stored(world, kind)) == before
    play(world, script)
    assert len(world.sent) == 1 and "theirs" in world.sent[0]


def stored(world, kind):
    return world.stored("x") if kind == "reminder" else world.state("x")


def test_the_outcome_of_a_deleted_reminder_is_dropped(world):
    world.add("x", mode="task")
    world.answers = ["did it"]

    async def script(ledger):
        item, = await ledger.due()
        outcome = await clock_of(world)._works["reminder"].run(str(world.brain), "x", item["slot"])
        world.reminders.delete(str(world.brain), "x")
        await ledger.peer.say({"type": "finish", "key": "k1", **firing(item), "outcome": outcome})
        await ledger.hear("settled")
    play(world, script)
    assert world.sent == []


def test_loops_come_due_in_the_accepted_brains(world):
    """No page has to be opened for that, and a brain that this server merely knows is left out."""
    other = world.brain.parent / "other"
    world.loops.deps.brain_root = lambda brain: str(world.brain if brain == "brain" else brain)
    world.loops.deps.brains = lambda: [str(other), str(world.brain)]
    world.add_loop("mine", last_run=6.0)
    write_text(other / "Javis" / "loops" / "theirs.md", world.file("loops/mine.md").read_text("utf-8"))
    found = asyncio.run(LoopWork(world.loops).due())
    assert sorted(item["item"] for item in found) == ["mine", "theirs"]       # and the brain that has two names once
    assert world.loops._pick_due()[1]["slug"] == "theirs"
    world.loops.deps.brains = lambda: [str(other)]
    assert [item["item"] for item in asyncio.run(LoopWork(world.loops).due())] == ["theirs"]
