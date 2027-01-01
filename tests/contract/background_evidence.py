"""What background work left behind, seen from outside, and what is wrong with it.

`seen(world, job)` counts for one job: reports in the bell and in the chats, turns of the AI, calls of the tool, runs of
the script, and its record in the brain. `problems(seen)` applies gate 5 to it. `story(world, job)` is the same as text
that is equal for two servers that did the same: compare two with `differences`."""
from __future__ import annotations

import contextlib
import difflib
import json
import re
import time
from pathlib import Path

from background_kanban_job import KanbanJob
from background_switch import CLOCK
from background_world import BackgroundWorld, Job
from chat_world import until

CALM_S = 6.5 if CLOCK else 3.0      # longer than a round of the clock, which would show a second run
CALM_AT_MOST_S = 90
NOTICES = ("incident", "schedules")      # words about a job that are no report of it


def bell(world: BackgroundWorld, job: Job) -> list:
    """Every report of this job, also those the page does not show because a chat has them. The word of ThinkOS Core about
    a job that failed, or about loops that begin after an update, is another notice, not a report."""
    items = world.read(world.root / "state" / "inbox.json", {"items": []})["items"]
    return [item for item in items if job.name in item["title"] + item["body"] and item["source"] not in NOTICES]


def chat_copies(world: BackgroundWorld, job: Job) -> list:
    chats = dict.fromkeys(item["session_id"] for item in bell(world, job) if item["session_id"])
    return [text for chat in chats for role, text in world.stored(chat) if role == "assistant" and job.name in text]


def record(world: BackgroundWorld, job: Job) -> dict:
    """The entry of the job in the file of its brain, {} when there is none."""
    if isinstance(job, KanbanJob):
        return job.card(world)
    if job.kind == "loop":
        return world.read(job.files / "loop-state.json", {}).get(job.id, {})
    stored = world.read(job.files / "reminders.json", {"reminders": []})["reminders"]
    return next((entry for entry in stored if entry["id"] == job.id), {})


def still_due(world: BackgroundWorld, job: Job) -> bool:
    entry = record(world, job)
    if isinstance(job, KanbanJob):
        return entry.get("status") in KanbanJob.OPEN
    if job.kind == "loop":
        return float(entry.get("last_run", 0)) < job.due
    return entry.get("status") == "pending" and float(entry["due_at"]) <= time.time()


def script_runs(job: Job) -> int:
    runs = job.program.with_suffix(".runs")
    return len(runs.read_text("utf-8").splitlines()) if runs.exists() else 0


def turns(job: Job) -> int:
    """How often the AI was asked to begin the work of this job."""
    return job.stages().count("first")


def tool_calls(world: BackgroundWorld, job: Job) -> int:
    return sum(arguments.get("hang") == job.name for arguments in world.full.named(job.tool))


def seen(world: BackgroundWorld, job: Job) -> dict:
    return {"job": job.name, "mode": job.mode, "kind": job.kind, "repeats": job.repeats, "must report": job.reports,
            "bell": len(bell(world, job)), "chat": len(chat_copies(world, job)), "turns": turns(job),
            "tool": tool_calls(world, job), "script": script_runs(job),
            "still due": still_due(world, job), "known": bool(record(world, job)), "record": record(world, job)}


def problems(found: dict, runs: int = 1) -> list:
    """What breaks gate 5 for a job that was due once. `runs`: how often its work may begin, 1 when nothing was cut."""
    out = []
    if not found["known"]:
        out.append("lost: the job is gone from the file")
    if found["still due"]:
        out.append("lost: still due")
    if found["must report"] and not found["bell"]:
        out.append("lost: no report")
    if not found["repeats"] and found["record"].get("status") == "pending":
        out.append("lost: a job for one time is still waiting")
    for place in ("bell", "chat"):
        if found[place] > 1:
            out.append(f"twice: {found[place]} reports in the {place}")
    if found["tool"] > 1:
        out.append(f"twice: the tool was called {found['tool']} times")
    for what in ("turns", "script"):
        if found[what] > runs:
            out.append(f"too often: {found[what]} {what}, at most {runs}")
    return [f"{found['job']}: {problem}" for problem in out]


def calm(world: BackgroundWorld, jobs: list, quiet: float = CALM_S) -> None:
    """Wait until nothing of these jobs moves any more. A job that never ends does not hold this up for ever."""
    def state() -> str:
        return json.dumps([[len(bell(world, job)), len(job.script.requests), tool_calls(world, job), script_runs(job),
                            record(world, job)] for job in jobs], sort_keys=True)

    end, before, since = time.monotonic() + CALM_AT_MOST_S, state(), time.monotonic()
    while time.monotonic() < end:
        time.sleep(0.1)
        now = state()
        if now != before:
            before, since = now, time.monotonic()
        elif time.monotonic() - since >= quiet:
            return


def done(world: BackgroundWorld, jobs: list, wait: float = CALM_AT_MOST_S) -> bool:
    """True once none of these jobs is due any more, False when that does not happen."""
    with contextlib.suppress(AssertionError):
        return bool(until(lambda: not any(still_due(world, job) for job in jobs), wait))
    return False


# ---- the same work on two servers

_MOMENT = re.compile(r"\b1[789]\d{8}(\.\d+)?\b")
_CLOCK = re.compile(r"\b\d{1,2}:\d{2}(:\d{2}(\.\d+)?)?\b")
_CITED = re.compile(r"javis-cite:inbox:[0-9a-f]{12}")
_LOOPS_BY_NOW = re.compile(r"Loops: [^\n\\]*")      # of the whole brain, as the list of what there is stood then
_BORN = re.compile(r"(?<=\d@)[0-9a-f]{16}\b")       # of a loop: chance
_FILE_TIME = re.compile(r"@\d{19}\b")
_USED_TODAY = re.compile(r"\n# === MỨC DÙNG HÔM NAY[^\n]*\n[^\n]*")    # grows with every other job
_DAY = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{2}/\d{2}/\d{4}\b")


def _plain(world: BackgroundWorld, job: Job, text: str) -> str:
    brain = str(Path(job.brain))
    for path in (brain, str(world.root)):
        for form in (json.dumps(path, ensure_ascii=False)[1:-1], path, path.replace("\\", "/")):
            text = text.replace(form, "<brain>" if path == brain else "<root>")
    for own, same in ((job.id, "<id>"), (job.mark, "<mark>"), ("-" + job.name.rpartition("-")[2], ""),
                      (Path(brain).name, "<brain name>"), (world.server.netloc, "<server>")):
        text = text.replace(own, same) if own else text
    for pattern, same in ((_USED_TODAY, ""), (_LOOPS_BY_NOW, "Loops: <some>"), (_CITED, "<cited>"), (_BORN, "<born>"),
                          (_FILE_TIME, "<file time>"), (_MOMENT, "<moment>"), (_CLOCK, "<clock>"), (_DAY, "<day>")):
        text = pattern.sub(same, text)
    return text


def _next_due(job: Job, entry: dict) -> str:
    """The next due time by its rule, not by its value."""
    due = float(entry["due_at"])
    if entry.get("cron"):
        minute = int(entry["cron"].split()[0])
        return f"minute {int(due // 60) % 60 - minute:+d}, second {due % 60:g}, in the future: {due > entry['fired_at']}"
    return f"{round(due - job.due, 3)} s after the time it was due"


def _filed(world: BackgroundWorld, job: Job) -> dict:
    entry = dict(record(world, job))
    if job.kind != "loop" and entry:
        entry["due_at"] = _next_due(job, entry) if entry.get("fired_at") else "not fired"
        entry["last_slot"] = entry.get("last_slot") == job.due or entry.get("last_slot")
    elif entry:
        entry["born"] = bool(re.fullmatch("[0-9a-f]{16}", entry.get("born", "")))
    return entry


_ITEM = ("kind", "title", "body", "summary", "read", "hidden", "filtered", "why", "source", "group", "level", "channel",
         "dedup", "brain", "delivery")


def _asked(request) -> dict:
    body = {name: value for name, value in request.body.items() if name not in ("messages", "tools")}
    tools = sorted(tool["function"]["name"] for tool in request.body.get("tools") or [])
    return {"to": request.path, **body, "tools": tools, "messages": request.body["messages"]}


def story(world: BackgroundWorld, job: Job) -> list:
    """Lines: the record, the notices, the copies in chats, every request to the AI, the calls of the tool."""
    notices = [{name: item.get(name) for name in _ITEM} for item in bell(world, job)]
    told = {"record": _filed(world, job), "bell": notices, "chat": chat_copies(world, job), "script runs": script_runs(job),
            "tool": [args for args in world.full.named(job.tool) if args.get("hang") == job.name],
            "asked": [_asked(request) for request in list(job.script.requests)]}
    text = json.dumps(told, ensure_ascii=False, indent=1, sort_keys=True).replace("\\n", "\n")
    return [line for line in _plain(world, job, text).splitlines() if line.strip()]


def differences(one: list, other: list) -> list:
    lines = difflib.unified_diff(one, other, "expected", "got", n=0, lineterm="")
    return [line[:300] for line in lines if not line.startswith(("---", "+++", "@@"))]
