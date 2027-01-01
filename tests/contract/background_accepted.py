"""Brains that somebody puts into the folder of brains by hand, with work that is due (docs/dev/rust/dot-5-dac-ta.md,
section 2). Each play starts servers of its own."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from background_evidence import bell, calm, done, problems, script_runs, seen, turns
from background_jobs import namer
from background_switch import CLOCK
from background_world import SCRIPT, BackgroundWorld, Job
from chat_world import until

WAYS = ("notify", "task", "script", "loop")
NOTHING_FOR_S = 12 if CLOCK else 4          # two questions of the clock of Rust, many rounds of Python
LIST = ("accepted_brains.json", "accepted_brains.made")


def carried(world: BackgroundWorld, folder: Path) -> list:
    """Write a brain as it comes out of a copy: a reminder of each mode that is due, and a loop that is switched on."""
    named, jobs, records = namer(str(folder)), [], []
    files = folder / "Javis"
    for way in WAYS:
        job = named({"notify": "nhac", "task": "viec", "script": "kich-ban", "loop": "vong"}[way],
                    mode="full" if way == "loop" else way)
        world._play(job)
        job.due, jobs = time.time() - 60, [*jobs, job]
        text = f"Nhập hàng {job.name} {job.mark}"
        if way == "loop":
            job.kind, job.repeats, job.id = "loop", True, job.name
            (files / "loops").mkdir(parents=True)
            (files / "loops" / f"{job.id}.md").write_text(
                f"---\ntype: loop\nname: {job.name}\nenabled: true\ngoal: custom\nmode: full\ninterval_min: 60\n---\n\n{text}\n",
                encoding="utf-8")
            continue
        job.id = f"r_{job.name}"
        record = {"id": job.id, "text": text, "label": job.name, "mode": way, "status": "pending", "chat_id": "",
                  "due_at": job.due, "muc_quyen": "full"}
        if way == "script":
            job.program.parent.mkdir(parents=True)
            job.program.write_text(SCRIPT + f"print({job.name!r})\n", encoding="utf-8")
            record["script"] = job.program.name
        records.append(record)
    files.mkdir(parents=True, exist_ok=True)
    (files / "reminders.json").write_text(json.dumps({"reminders": records}, ensure_ascii=False), encoding="utf-8")
    return jobs


def ran(world: BackgroundWorld, jobs: list) -> list:
    return [job.name for job in jobs if turns(job) or script_runs(job) or bell(world, job)]


def _all_once(world: BackgroundWorld, jobs: list) -> list:
    done(world, jobs, 60)
    calm(world, jobs)
    return [problem for job in jobs for problem in problems(seen(world, job))]


def _notices(world: BackgroundWorld, folder: Path) -> int:
    """How often the bell has said that this brain waits."""
    items = world.read(world.root / "state" / "inbox.json", {"items": []})["items"]
    return sum(f"brain {folder.name} " in item["title"] + item["body"] or f"Bộ não {folder.name} " in item["title"] + item["body"]
               for item in items)


def _waiting(world: BackgroundWorld) -> dict:
    return {Path(one["path"]).name: one["count"] for one in world.owner.get("/viec/all").json()["waiting"]}


def copied_by_hand() -> dict:
    with BackgroundWorld() as world:
        folder = world.root / "brains" / "Chép tay"
        jobs = carried(world, folder)
        brain, loop = str(folder), jobs[-1]
        time.sleep(NOTHING_FOR_S)
        waits = _waiting(world)
        for path in ("/loops", "/reminders", "/kanban", "/my-tasks"):
            assert world.owner.get(path, params={"brain": brain}).status_code == 200
        world.owner.post("/reminders/pause", data={"id": jobs[0].id, "brain": brain, "paused": "1"})
        world.owner.post("/reminders/pause", data={"id": jobs[0].id, "brain": brain, "paused": "0"})
        answers = [world.owner.post("/loops/toggle", data={"slug": loop.id, "brain": brain}).json() for _ in range(2)]
        time.sleep(NOTHING_FOR_S)
        out = {"waits": waits, "the switch says so": ["waits" in answer for answer in answers],
               "ran before the click": ran(world, jobs), "told": _notices(world, folder)}
        world.end()                                     # and a restart is no click
        time.sleep(NOTHING_FOR_S)
        out["ran after a restart"] = ran(world, jobs)
        world.allow(brain)
        out.update({"broke after the click": _all_once(world, jobs), "waits then": _waiting(world),
                    "told in all": _notices(world, folder)})
        return out


def run_by_hand() -> dict:
    """The button that runs one reminder works in a brain that waits, and moves nothing else."""
    with BackgroundWorld() as world:
        jobs = carried(world, world.root / "brains" / "Chép tay")
        task = jobs[1]
        assert world.owner.post("/reminders/run-now", data={"id": task.id, "brain": task.brain}).json()["ok"]
        until(lambda: bell(world, task), 60)
        calm(world, jobs)
        return {"ran": ran(world, jobs) == [task.name], "still waits": bool(_waiting(world))}


def updated() -> dict:
    """A server with data, and the version before had no list: everything there goes on. What comes later waits.
    The loop was never registered and its brain had other work, so the bell names it."""
    with BackgroundWorld() as world:
        mine = [world.remind(namer(world.new_brain("Của tôi"))("nhac"), due=time.time() + 3600)]
        theirs = carried(world, world.root / "brains" / "Có từ trước")
        world.kill()
        before = ran(world, theirs)
        for name in LIST:
            (world.root / "state" / name).unlink()
        world.make_due(mine[0])
        world.start()
        broke = _all_once(world, [*mine, *theirs])
        named = sum(theirs[-1].name in item["title"] + item["body"] and item["source"] == "schedules"
                    for item in world.read(world.root / "state" / "inbox.json", {"items": []})["items"])
        later = carried(world, world.root / "brains" / "Đến sau")
        time.sleep(NOTHING_FOR_S)
        return {"ran before": before, "broke": broke, "loop is named": named, "later ran": ran(world, later), "waits": _waiting(world)}


def new_install() -> dict:
    """The folder of brains came from another machine, and this server has never run."""
    world, jobs = BackgroundWorld(), []
    world.before_first_start = lambda _state, brains: jobs.extend(carried(world, Path(brains) / "Mang sang"))
    with world:
        own = world.remind(namer(world.new_brain("Của tôi"))("nhac"))
        broke = _all_once(world, [own])
        time.sleep(NOTHING_FOR_S)
        return {"broke": broke, "ran": ran(world, jobs), "waits": _waiting(world)}


def deleted_and_copied_again() -> dict:
    with BackgroundWorld() as world:
        folder = world.root / "brains" / "Trở lại"
        world.new_brain(folder.name)
        answer = world.owner.post("/brains/delete", data={"name": folder.name, "confirm": folder.name}).json()
        assert answer["ok"], answer
        shutil.rmtree(folder, ignore_errors=True)
        jobs = carried(world, folder)
        time.sleep(NOTHING_FOR_S)
        return {"ran": ran(world, jobs), "waits": _waiting(world)}


def second_server() -> dict:
    """Two servers with the same brains. What was allowed on the first one is not allowed on the second."""
    with BackgroundWorld() as first:
        with BackgroundWorld(share=first, extra={"BRAINS_DIR": str(first.root / "brains")}) as second:
            brain = first.new_brain("Chung")
            job: Job = first.remind(namer(brain)("nhac"), due=time.time() + 3600)
            first.kill()
            until(lambda: second.owner.get("/schedules/this-machine").json()["runs"], 75, "it did not take over")
            second.make_due(job)
            time.sleep(NOTHING_FOR_S)
            before = bell(second, job)
            second.allow(brain)
            return {"ran by itself": len(before), "broke after the click": _all_once(second, [job])}
