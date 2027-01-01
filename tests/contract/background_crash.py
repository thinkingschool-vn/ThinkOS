"""Kill a server in the middle of background work, start it again on the same folders, and count.

    python tests/contract/background_crash.py --runs 50 --seed 7        # random moments, prints what broke
    THINKOS_CONTRACT_SERVER_CMD="... --port {port}" python tests/contract/background_crash.py ...

A cut is "<way> <moment> <who>": a way of running from WAYS, a moment of MOMENTS, and who is killed: all, python, rust."""
from __future__ import annotations

import argparse
import random
import sys
import time

from background_evidence import calm, done, problems, script_runs, seen, tool_calls
from background_jobs import namer
from background_switch import has_clock
from background_world import BackgroundWorld, Job
from chat_world import until

REACH_S = 60
AI = ("first", "last", "check")
FRAMES = ("got fire", "says outcome", "got kept", "says settled")
_AROUND = ("before inbox.json", "after inbox.json", "before reminders.json", "after reminders.json")
MOMENTS = {
    "notify": _AROUND,
    "task": ("first", "tool", "last", *_AROUND),
    "script": ("running", *_AROUND),
    "loop": ("first", "tool", "last", "check", "before loop-state.json", "after loop-state.json", "before inbox.json",
             "after inbox.json"),
}


def set_up(world: BackgroundWorld, brain: str, way: str, due: float | None = None, prepare=None, **fields) -> Job:
    """A job of this way that is due at once. `prepare(job)` runs before the server knows it."""
    job = namer(brain)({"notify": "nhac", "task": "viec", "script": "kich-ban", "loop": "vong"}[way],
                       mode="full" if way == "loop" else way)
    if prepare:
        prepare(job)
    return world.loop(job, **fields) if way == "loop" else world.remind(job, due=due, **fields)


def _gate_of_script(job: Job) -> None:
    job.program.parent.mkdir(parents=True, exist_ok=True)
    job.program.with_suffix(".gate").touch()


def _reached(world: BackgroundWorld, job: Job, moment: str) -> bool:
    if moment in AI:
        return moment in job.stages()
    return {"tool": lambda: tool_calls(world, job) > 0, "running": lambda: script_runs(job) > 0}.get(
        moment, world.stands_still)()


def wait_for(world: BackgroundWorld, brain: str, way: str, moment: str) -> Job:
    """A job that has come as far as this moment and stands there."""
    if moment in AI or moment == "tool":
        job = set_up(world, brain, way, prepare=lambda job: job.stop_at(moment))
    elif moment == "running":
        job = set_up(world, brain, way, prepare=_gate_of_script)
    elif way == "loop":         # a server that stands still cannot answer the request that sets the job up
        job = set_up(world, brain, way, enabled="0")
        world.stop_at(moment)
        world.switch_on(job)
    else:
        job = set_up(world, brain, way, due=time.time() + 2)
        world.stop_at(moment)
    until(lambda: _reached(world, job, moment), REACH_S, f"{job.name} never came to `{moment}`")
    return job


def cut(world: BackgroundWorld, brain: str, way: str, moment: str, who: str = "all") -> list:
    """Kill at this moment. What is wrong with the job afterwards."""
    job = wait_for(world, brain, way, moment)
    return after_end(world, job, who)


def cut_any_time(world: BackgroundWorld, brain: str, way: str, wait: float, who: str) -> list:
    job = set_up(world, brain, way)
    time.sleep(wait)
    return after_end(world, job, who)


def after_end(world: BackgroundWorld, job: Job, who: str) -> list:
    world.end(who)
    done(world, [job])
    calm(world, [job])
    return problems(seen(world, job), runs=2)


def random_cuts(world: BackgroundWorld, brain: str, runs: int, seed: int):
    """(what was done, what broke) of each run."""
    dice = random.Random(seed)
    clock = has_clock(world)
    killers = ("all", "python", "rust") if world.python_side() else ("all",)
    for number in range(runs):
        way, who = dice.choice(list(MOMENTS)), dice.choice(killers)
        moment = dice.choice([*MOMENTS[way], *(FRAMES if clock else ()), None])
        wait = round(dice.uniform(0, 1.5), 2)
        world.rest()
        name = f"{seed}/{number}: {way}, {moment or f'after {wait} s'}, {who}"
        try:
            broke = cut(world, brain, way, moment, who) if moment else cut_any_time(world, brain, way, wait, who)
        except AssertionError as problem:
            broke = [str(problem)]
        yield name, broke


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--seed", type=int, default=1)
    wanted = parser.parse_args()
    broken = 0
    with BackgroundWorld() as world:
        for name, broke in random_cuts(world, world.new_brain("Não"), wanted.runs, wanted.seed):
            broken += bool(broke)
            print(name, "ok" if not broke else broke, flush=True)
    print(f"{broken} of {wanted.runs} runs broke something")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
