"""Two servers at once on one state folder, and on one brains folder with a state folder each. And files that broke, and
a job that is cancelled while it waits for its turn."""
from __future__ import annotations

import time

from background_crash import set_up, wait_for
from background_evidence import bell, calm, done, problems, seen, turns
from background_jobs import namer, some_jobs
from background_switch import CLOCK, has_clock, has_lock
from background_world import BackgroundWorld
from chat_world import until

COMES_UP_S = 25          # far longer than a server needs to answer
TAKES_OVER_S = 75        # it looks for a free lock every 30 s, or waits for it up to 60 s
WAITS_AT_MOST_S = 60
LOOP_FOLLOWS_S = 20
NO_RUN_S = 12 if CLOCK else 4


def _becomes(what, wait: float) -> bool:
    try:
        return bool(until(what, wait))
    except AssertionError:
        return False


def _check(first: BackgroundWorld, second: BackgroundWorld, jobs: list) -> list:
    """What is wrong after both servers are gone and the first is back. The second may have a bell of its own."""
    second.kill()
    first.end()
    broke = []
    for job in jobs:
        found = seen(first, job)
        found["bell"] += len(bell(second, job)) if second.root != first.root else 0
        broke += problems(found)
    return broke


def one_state_folder() -> dict:
    with BackgroundWorld() as first:
        second = BackgroundWorld(share=first, folders=first.root)
        try:
            second.start_beside(first)
            served = _becomes(second.serves, COMES_UP_S)
            jobs = some_jobs(first, first.new_brain("Não"))
            done(first, jobs, 30)
            calm(first, jobs)
            broke = _check(first, second, jobs)
            return {"lock": has_lock(first), "both served": served, "broke": broke, "takes over": _takes_over(first)}
        finally:
            second.kill()


def _takes_over(first: BackgroundWorld) -> bool:
    """The first server is killed while the second waits for its place."""
    second = BackgroundWorld(share=first, folders=first.root)
    try:
        second.start_beside(first)
        if _becomes(second.serves, 15):
            return False            # it did not wait
        first.kill()
        return _becomes(second.serves, TAKES_OVER_S)
    finally:
        second.kill()


def waits_then_leaves() -> dict:
    """A second server gives up after a minute and says why. `left` is its exit code."""
    with BackgroundWorld() as first:
        if not has_lock(first):
            return {"lock": has_lock(first), "left": False}
        before = len(first.log())
        second = BackgroundWorld(share=first, folders=first.root)
        try:
            second.start_beside(first)
            started = time.monotonic()
            _becomes(second.has_left, WAITS_AT_MOST_S + 40)
            return {"lock": True, "left": second.exit_code(), "after": time.monotonic() - started, "said": first.log()[before:]}
        finally:
            second.kill()


def one_brains_folder() -> dict:
    with BackgroundWorld() as first:
        brains = {"BRAINS_DIR": str(first.root / "brains")}
        with BackgroundWorld(share=first, extra=brains) as second:
            brain = first.new_brain("Não")
            jobs, theirs = some_jobs(first, brain), set_up(first, brain, "loop")     # nobody asks the second about it
            done(first, [*jobs, theirs], 30)
            calm(first, [*jobs, theirs])
            first.kill()
            second.allow(brain)
            second.make_due(theirs)
            later = set_up(second, brain, "notify")
            takes_over = done(second, [later], TAKES_OVER_S) and done(second, [theirs], LOOP_FOLLOWS_S)
            broke = _check(first, second, jobs)
            return {"lock": (first.root / "brains" / ".thinkos-background.lock").exists(), "broke": broke,
                    "takes over": takes_over}


def told_by_the_next_server() -> dict:
    """The first server is killed when its ledger holds the outcome of a task, and nobody has heard of it. The second one
    runs the task again. The first one comes back and says nothing."""
    with BackgroundWorld() as first:
        if not has_clock(first):
            return {"clock": False}
        with BackgroundWorld(share=first, extra={"BRAINS_DIR": str(first.root / "brains")}) as second:
            job = wait_for(first, first.new_brain("Não"), "task", "last")
            second.allow(job.brain)
            first.stop_at("before inbox.json")
            job.let_go()
            until(first.stands_still, 60)
            first.kill()
            first.go_on()
            told = _becomes(lambda: bell(second, job), TAKES_OVER_S + 15)
            calm(second, [job])
            first.start()
            time.sleep(NO_RUN_S)
            return {"clock": True, "second told": told, "first tells": len(bell(first, job)), "turns": turns(job),
                    "reports": len(bell(second, job))}


def cancelled_while_it_waits() -> dict:
    with BackgroundWorld() as world:
        job, due = namer(world.new_brain("Não")), time.time() + 2
        runs, waits = job("viec-a", mode="task"), job("viec-b", mode="task")
        runs.stop_at("first")
        world.remind(runs, due=due)
        world.remind(waits, due=due + 0.01)
        until(lambda: runs.stages(), 60)
        answer = world.owner.post("/reminders/cancel", data={"id": waits.id, "brain": waits.brain}).json()
        runs.let_go()
        done(world, [runs])
        calm(world, [runs, waits])
        return {"cancelled": answer["ok"], "turns": len(waits.stages()), "tool": seen(world, waits)["tool"]}


def broken_files() -> dict:
    """Both files of a brain are cut in half while the server is down. What is kept, what is told, what runs."""
    with BackgroundWorld() as world:
        brain = world.new_brain("Não")
        later = world.remind(namer(brain)("sau-nay"), due=time.time() + 3600)
        loops = [set_up(world, brain, "loop") for _ in range(2)]
        done(world, loops)
        calm(world, loops)
        ran = [len(loop.stages()) for loop in loops]
        world.kill()
        files = later.files / "reminders.json", later.files / "loop-state.json"
        halves = []
        for path in files:
            text = path.read_text("utf-8")
            halves.append(text[:-len(text) // 3])
            path.write_text(halves[-1], encoding="utf-8")
        world.start()
        time.sleep(NO_RUN_S)
        told = [item["title"] + item["body"] for item in world.read(world.root / "state" / "inbox.json", {})["items"]]
        world.remind(namer(brain)("moi"), due=time.time() + 3600)
        world.kill()
        kept = [path.read_text("utf-8", errors="replace") for path in later.files.rglob("*") if path.is_file()]
        return {"kept": [half in kept for half in halves],
                "told": [sum(path.name in text for text in told) for path in files],
                "loops began": [len(loop.stages()) - before for loop, before in zip(loops, ran)]}
