"""Mistakes put into a running server on purpose, each for the jobs of one brain: proof that the tests see them.

`MISTAKES[name](brain)` changes what the modules of the server do for brains whose path contains `brain`. The changes sit
on what the spec keeps in Python whoever keeps the time: running a job, sending its report, writing its files. When one
of those names changes, the import fails with an AttributeError and the mistake must be written again."""
import functools
import inspect
import sys
import time

MISTAKES = {}


def _mistake(function):
    MISTAKES[function.__name__.replace("_", " ")] = function
    return function


def _main():
    return sys.modules["main"]


def _around(owner, name: str, brain: str, instead) -> None:
    """Calls with `brain` in one of their arguments go to `instead(original, *args, **more)`."""
    original = getattr(owner, name)

    def meant(args, more) -> bool:
        return any(brain in str(value) for value in (*args, *more.values()) if isinstance(value, str))

    if inspect.iscoroutinefunction(original):
        @functools.wraps(original)
        async def changed(*args, **more):
            return await (instead(original, *args, **more) if meant(args, more) else original(*args, **more))
    else:
        @functools.wraps(original)
        def changed(*args, **more):
            return instead(original, *args, **more) if meant(args, more) else original(*args, **more)
    setattr(owner, name, changed)


def _reports(brain: str, instead) -> None:
    _around(_main().reminders_feature.deps, "send_telegram", brain, instead)


def _no_ledger(brain: str) -> None:
    ledger = sys.modules["once_ledger"]
    run = ledger.run

    async def straight(tool, args, call, job=None):
        turn = sys.modules["turn_context"].current() or {}
        return await (call(args) if brain in str(turn.get("brain")) else run(tool, args, call, job))

    ledger.run = straight


async def _run_twice(run, *args, **more):
    await run(*args, **more)
    return await run(*args, **more)


@_mistake
def no_report(brain):
    async def silent(send, *args, **more):
        return True, ""
    _reports(brain, silent)


@_mistake
def two_reports(brain):
    async def twice(send, *args, **more):
        await send(*args, **more)
        return await send(*args, **{**more, "dedup": more["dedup"] + ":again"})
    _reports(brain, twice)


@_mistake
def another_text(brain):
    async def louder(send, chat, text, *args, **more):
        return await send(chat, text + "!", *args, **more)
    _reports(brain, louder)


@_mistake
def two_turns(brain):
    _around(_main().reminders_feature, "_run_task", brain, _run_twice)


@_mistake
def two_tool_calls(brain):
    _no_ledger(brain)
    _around(_main().reminders_feature, "_run_task", brain, _run_twice)


@_mistake
def two_script_runs(brain):
    _around(_main().reminders_feature, "_run_script", brain, _run_twice)


@_mistake
def another_request(brain):
    async def longer(run, where, text, *args, **more):
        return await run(where, text + " nhé", *args, **more)
    _around(_main().reminders_feature, "_run_task", brain, longer)


@_mistake
def another_level(brain):
    async def less(run, where, text, level="", *args, **more):
        return await run(where, text, "suggest", *args, **more)
    _around(_main().reminders_feature, "_run_task", brain, less)


@_mistake
def drifting_time(brain):
    def later(save, where, data):
        for entry in data["reminders"]:
            if entry.get("repeat_min") and entry.get("fired_at"):
                entry["due_at"] = entry["fired_at"] + 60 * entry["repeat_min"]
        return save(where, data)
    _around(_main().reminders_feature, "_save", brain, later)


@_mistake
def result_not_kept(brain):
    def without(save, where, data):
        for entry in data["reminders"]:
            entry["result"] = ""
        return save(where, data)
    _around(_main().reminders_feature, "_save", brain, without)


@_mistake
def forgotten_job(brain):
    def not_due(load, where):
        data = load(where)
        return {**data, "reminders": [entry for entry in data["reminders"] if entry.get("mode") != "script"]}
    _around(_main().reminders_feature, "_load", brain, not_due)


@_mistake
def uncounted_round(brain):
    def without(write, where, state):
        return write(where, {name: {k: v for k, v in one.items() if k != "runs_today"} for name, one in state.items()})
    _around(_main().loop_feature, "_write_state", brain, without)


@_mistake
def no_ledger(brain):
    """Seen only when a run is cut after its tool call."""
    _no_ledger(brain)


@_mistake
def marked_before_the_run(brain):
    """Seen only when a run is cut."""
    feature = _main().reminders_feature

    async def marked(run, where, text, *args, **more):
        data = feature._load(where)
        for entry in data["reminders"]:
            if entry["text"] == text:
                entry.update(status="done", fired_at=time.time())
        feature._save(where, data)
        return await run(where, text, *args, **more)
    _around(feature, "_run_task", brain, marked)


@_mistake
def forgotten_report(brain):
    """Seen only when the server ends between the report and the file: every start gives the report a new key."""
    born = str(time.time_ns())

    async def another_key(send, *args, **more):
        return await send(*args, **{**more, "dedup": f"{more['dedup']}:{born}"})
    _reports(brain, another_key)
