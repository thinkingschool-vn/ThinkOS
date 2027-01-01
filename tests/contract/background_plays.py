"""What the tests of background work look at. Each play starts servers of its own and gives plain data; `Plays` runs them
side by side, because most of their time is a server that starts and a clock that is waited for."""
from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor

import background_crash as crash
from background_evidence import calm, done, problems, record, seen, story
from background_jobs import all_jobs, some_jobs
from background_switch import CLOCK, has_clock, has_lock
from background_world import BackgroundWorld
from broken_server import MISTAKES
from chat_world import until
from harness import python_command

# As many servers at once as the machine has room for.
AT_ONCE = max(4, min(10, (os.cpu_count() or 4) // 3))
ONLY_AFTER_A_CUT = ("no ledger", "marked before the run", "forgotten report")
CUTS_IN_GROUPS = 5


def _group_name(job) -> str:
    return job.name.rpartition("-")[0]


def _work(world: BackgroundWorld, jobs: list) -> dict:
    """{name of the job: what is wrong with it, and its story}."""
    return {_group_name(job): {"problems": problems(seen(world, job)), "story": story(world, job)} for job in jobs}


def same_work(command=None) -> dict:
    """Every kind of job, in two brains of one server."""
    with BackgroundWorld(command) as world:
        brains = [all_jobs(world, world.new_brain(name)) for name in ("Não một", "Não hai")]
        done(world, world.jobs)
        calm(world, world.jobs)
        return {"one": _work(world, brains[0]), "other": _work(world, brains[1]), "clock": has_clock(world),
                "lock": has_lock(world)}


def same_work_on_python() -> dict:
    return same_work(python_command)


def mistakes() -> dict:
    """One server with a brain for each mistake, and one brain without."""
    wrong = {f"sai-{number}-": name for number, name in enumerate(MISTAKES) if name not in ONLY_AFTER_A_CUT}
    with BackgroundWorld(mistakes=wrong) as world:
        sets = {"none": some_jobs(world, world.new_brain("Đúng"))}
        sets.update((name, some_jobs(world, world.new_brain(brain))) for brain, name in wrong.items())
        calm(world, world.jobs)
        return {name: _work(world, jobs) for name, jobs in sets.items()}


def cuts(group: int) -> dict:
    """{(way, moment): what broke} for a part of all moments."""
    wanted = [(way, moment) for way, moments in crash.MOMENTS.items() for moment in moments][group::CUTS_IN_GROUPS]
    with BackgroundWorld() as world:
        brain = world.new_brain("Não")
        return {cut: _broke(world, brain, *cut) for cut in wanted}


def _broke(world: BackgroundWorld, brain: str, way: str, moment: str, who: str = "all") -> list:
    world.rest()
    try:
        return crash.cut(world, brain, way, moment, who)
    except AssertionError as problem:
        return [str(problem)]


def mistakes_after_a_cut() -> dict:
    """The mistakes that only show when a run is cut, each at the moment that shows it."""
    moments = {"no ledger": ("task", "last"), "marked before the run": ("task", "first"),
               "forgotten report": ("notify", "before reminders.json")}
    wrong = {f"sai-{number}-": name for number, name in enumerate(moments)}
    with BackgroundWorld(mistakes=wrong) as world:
        return {name: _broke(world, world.new_brain(brain), *moments[name]) for brain, name in wrong.items()}


def part_killed(who: str) -> dict:
    """Only "python", or only "rust", is killed, at frames of the clock line."""
    with BackgroundWorld() as world:
        if not has_clock(world):
            return {"clock": False}
        brain = world.new_brain("Não")
        plan = (("notify", "got fire"), ("task", "says outcome"), ("script", "got kept"), ("loop", "says settled"),
                ("task", "tool"))
        return {"clock": True, **{cut: _broke(world, brain, *cut, who) for cut in plan}}


def cut_again_and_again() -> dict:
    """A task whose run is cut four times."""
    with BackgroundWorld() as world:
        job = crash.wait_for(world, world.new_brain("Não"), "task", "first")
        for begun in range(2, 6):
            world.end("all", before_start=lambda: job.stop_at("first"))
            if not _begins_again(job, begun):
                break
        job.let_go()
        done(world, [job])
        calm(world, [job])
        return {"clock": has_clock(world), "seen": seen(world, job)}


def _begins_again(job, times: int) -> bool:
    deadline = time.monotonic() + (20 if CLOCK else 10)
    while time.monotonic() < deadline:
        if job.stages().count("first") >= times:
            return True
        time.sleep(0.05)
    return False


def punctual() -> dict:
    """Seconds from due to fired, with the normal 30 s clock: at rest, and while another step of that clock is busy."""
    def delay(due_in: float) -> float:
        job = crash.set_up(world, brain, "notify", due=time.time() + due_in)
        return until(lambda: record(world, job)["fired_at"], 120) - job.due

    with BackgroundWorld(tick=30) as world:
        brain = world.new_brain("Não")
        (world.control / "busy").write_text("20", "utf-8")
        return {"clock": has_clock(world), "at rest": delay(1), "busy": delay(1)}


class Plays:
    """`plays(function, *arguments)` gives its result; what was named in `ahead` runs already."""

    def __init__(self, *ahead):
        self._pool = ThreadPoolExecutor(AT_ONCE)
        self._running = {}
        for play in ahead:
            self._begin(*play)

    def _begin(self, function, *arguments):
        key = (function, *arguments)
        if key not in self._running:
            self._running[key] = self._pool.submit(function, *arguments)
        return self._running[key]

    def __call__(self, function, *arguments) -> dict:
        return self._begin(function, *arguments).result()

    def close(self) -> None:
        self._pool.shutdown(cancel_futures=True)
