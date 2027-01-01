"""Kill a server in the middle of a Kanban job, start it again on the same folders, and count. Two servers at once.

    python tests/contract/background_kanban.py --runs 50 --seed 7       # random moments, prints what broke

What the job may leave behind: its AI begins at most twice, its tool is called once, and its owner hears of it once.
When the server died while the tool was being called, nobody knows whether the call arrived: then the job asks its owner."""
from __future__ import annotations

import argparse
import random
import sys
import time

import background_crash as crash
from background_evidence import bell, calm, done, problems, seen, tool_calls
from background_kanban_job import KanbanJob, queue, switch_board_on
from background_switch import has_clock
from background_world import BackgroundWorld
from chat_world import until

AI = ("spec", "first", "last", "check")
MOMENTS = (*AI, "tool", "before inbox.json", "after inbox.json")
GROUPS = 4
CALM_S = 3.0        # the board is looked at with every tick of the tests, not by the clock of Rust
ONE_SIDE = ("spec", "first", "tool", "before inbox.json")      # cut with only Python, or only Rust, killed
DONE, ASKS = ("done", ""), ("blocked", "needs_input")


def board(world: BackgroundWorld) -> str:
    brain = world.new_brain("Việc")
    switch_board_on(world, brain)
    return brain


def wait_for(world: BackgroundWorld, brain: str, moment: str) -> KanbanJob:
    if moment in (*AI, "tool"):
        job = queue(world, brain, lambda job: job.stop_at(moment))
        reached = (lambda: moment in job.stages()) if moment in AI else (lambda: tool_calls(world, job))
    else:
        job = queue(world, brain)
        world.stop_at(moment)
        reached = world.stands_still
    until(reached, crash.REACH_S, f"{job.name} never came to `{moment}`")
    return job


def _after_end(world: BackgroundWorld, job: KanbanJob, who: str, ends: tuple) -> list:
    world.end(who)
    done(world, [job])
    calm(world, [job], CALM_S)
    found = seen(world, job)
    end = found["record"].get("status"), found["record"].get("block_kind")
    wrong = [] if end in ends else [f"{job.name}: it ended as {end}"]
    if end == DONE and not found["tool"]:
        wrong.append(f"{job.name}: lost: done without its tool")
    return problems(found, runs=2) + wrong


def cut(world: BackgroundWorld, brain: str, moment: str, who: str = "all") -> list:
    job = wait_for(world, brain, moment)
    return _after_end(world, job, who, (ASKS,) if moment == "tool" else (DONE,))


def cut_any_time(world: BackgroundWorld, brain: str, wait: float, who: str) -> list:
    job = queue(world, brain)
    time.sleep(wait)
    return _after_end(world, job, who, (DONE, ASKS))


def _guarded(play, *arguments) -> list:
    try:
        return play(*arguments)
    except AssertionError as problem:
        return [str(problem)]


# ---- plays

def undisturbed() -> dict:
    with BackgroundWorld() as world:
        job = queue(world, board(world))
        done(world, [job])
        calm(world, [job], CALM_S)
        found = seen(world, job)
        return {"broke": problems(found), "status": found["record"]["status"], "tool": found["tool"],
                "stages": list(dict.fromkeys(job.stages()))}


def cuts(group: int) -> dict:
    """{moment: what broke} for a part of the moments."""
    with BackgroundWorld() as world:
        brain = board(world)
        return {moment: _guarded(cut, world, brain, moment) for moment in MOMENTS[group::GROUPS]}


def part_killed(who: str, moments: tuple) -> dict:
    """Only "python", or only "rust", is killed."""
    with BackgroundWorld() as world:
        if not world.python_side():
            return {}
        brain = board(world)
        return {moment: _guarded(cut, world, brain, moment, who) for moment in moments}


def one_state_folder() -> dict:
    """The second server waits for the folder. It has it, and the job that was cut, once the first one is killed."""
    with BackgroundWorld() as first:
        brain = board(first)
        second = BackgroundWorld(share=first, folders=first.root)
        try:
            second.start_beside(first)
            job = wait_for(first, brain, "last")
            first.kill()
            job.let_go()
            until(second.serves, 75, "the second server did not take over")
            done(second, [job])
            calm(second, [job], CALM_S)
            return {"broke": problems(seen(second, job), runs=2), "status": job.card(second)["status"]}
        finally:
            second.kill()


def one_brains_folder() -> dict:
    """Each server has a board of its own. Both run their jobs at once, whoever has the lock of the brains, and no job
    runs on the other server as well."""
    with BackgroundWorld() as first:
        with BackgroundWorld(share=first, extra={"BRAINS_DIR": str(first.root / "brains")}) as second:
            brain = board(first)
            switch_board_on(second, brain)
            second.allow(brain)
            jobs = [(world, queue(world, brain)) for world in (first, second)]
            for world, job in jobs:
                done(world, [job], 40)
                calm(world, [job], CALM_S)
            broke, ends = [], []
            for world, job in jobs:
                other = second if world is first else first
                broke += problems(seen(world, job))
                broke += [f"{job.name}: known to the other server"] if job.card(other) or bell(other, job) else []
                ends.append(job.card(world)["status"])
            return {"broke": broke, "ends": ends}


# ---- random moments

def random_cuts(world: BackgroundWorld, runs: int, seed: int, ways=("kanban",)):
    """(what was done, what broke) of each run. `ways` may also name those of background_crash.py."""
    dice, clock = random.Random(seed), has_clock(world)
    killers = ("all", "python", "rust") if world.python_side() else ("all",)
    brain = board(world)
    for number in range(runs):
        way, who, wait = dice.choice(ways), dice.choice(killers), round(dice.uniform(0, 2.5), 2)
        named = MOMENTS if way == "kanban" else (*crash.MOMENTS[way], *(crash.FRAMES if clock else ()))
        moment = dice.choice([*named, None])
        world.rest()
        if way == "kanban":
            broke = _guarded(cut, world, brain, moment, who) if moment else _guarded(cut_any_time, world, brain, wait, who)
        elif moment:
            broke = _guarded(crash.cut, world, brain, way, moment, who)
        else:
            broke = _guarded(crash.cut_any_time, world, brain, way, wait, who)
        yield f"{seed}/{number}: {way}, {moment or f'after {wait} s'}, {who}", broke


def few_random_cuts(seed: int, runs: int) -> dict:
    with BackgroundWorld() as world:
        return dict(random_cuts(world, runs, seed, ("kanban", *crash.MOMENTS)))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--seed", type=int, default=1)
    wanted, broken = parser.parse_args(), 0
    with BackgroundWorld() as world:
        for name, broke in random_cuts(world, wanted.runs, wanted.seed):
            broken += bool(broke)
            print(name, "ok" if not broke else broke, flush=True)
    print(f"{broken} of {wanted.runs} runs broke something")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
