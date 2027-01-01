"""What people, other programs and a closed line do to background work in the middle of things. Each play starts a server."""
from __future__ import annotations

import json
import time

import background_kanban as kanban
from background_crash import set_up, wait_for
from background_evidence import bell, calm, done, problems, record, seen, turns
from background_jobs import namer
from background_switch import has_clock
from background_world import BackgroundWorld
from chat_world import until
from fake_provider import openai_error

AI_FAILS_WITHIN_S = 3
LOOKS_WITHIN_S = 12         # two rounds of the clock of the Rust server


def _brain_works(world: BackgroundWorld, brain: str) -> list:
    """What is wrong with a reminder that is set up in this brain now."""
    job = set_up(world, brain, "notify")
    done(world, [job], 40)
    return problems(seen(world, job))


def loop_made_again() -> dict:
    """A loop fails three times, is deleted, and a good one is made under its name."""
    with BackgroundWorld() as world:
        refuses = openai_error(400, "the model refuses this request")
        loop = namer(world.new_brain("Não"))("vong", says=refuses)
        world.loop(loop)
        for failures in range(1, 4):
            until(lambda: record(world, loop).get("fail_streak") == failures, 60)
            calm(world, [loop], 1)
            if failures < 3:
                world.make_due(loop)
        before, told = turns(loop), len(bell(world, loop))
        paused = bool(record(world, loop)["auto_paused_reason"])
        assert world.owner.post("/loops/delete", data={"slug": loop.id, "brain": loop.brain}).json()["ok"]
        forgotten = loop.id not in json.loads((loop.files / "loop-state.json").read_text("utf-8"))
        loop.says = ""
        answer = world.owner.post("/loops", data={"name": loop.name, "enabled": "1", "mode": "full", "interval_min": "60",
                                                  "brain": loop.brain, "body": f"Nhập hàng {loop.name} {loop.mark}"})
        assert answer.json()["ok"]
        until(lambda: record(world, loop).get("last_run"), 40)
        calm(world, [loop])
        new = record(world, loop)
        return {"paused": paused, "forgotten": forgotten, "turns": turns(loop) - before,
                "told": len(bell(world, loop)) - told, "failures": new["fail_streak"], "rounds": new["runs_today"]}


def records_by_hand() -> dict:
    """An assistant wrote some records without the fields, or with the types, that ThinkOS writes."""
    with BackgroundWorld() as world:
        brain, other = world.new_brain("Não một"), world.new_brain("Não hai")
        file = namer(brain)("tay").files / "reminders.json"
        file.parent.mkdir(parents=True, exist_ok=True)
        said = {"mode": "notify", "status": "pending", "chat_id": ""}
        file.write_text(json.dumps({"reminders": [
            {**said, "id": 7, "text": "số bảy", "due_at": 5}, {**said, "id": "r_khong_gio", "text": "không giờ"},
            {**said, "id": "r_sai", "text": "giờ sai", "due_at": "mai"}]}, ensure_ascii=False), encoding="utf-8")
        wrong = {"same brain": _brain_works(world, brain), "other brain": _brain_works(world, other)}
        status = {str(entry["id"]): entry["status"] for entry in json.loads(file.read_text("utf-8"))["reminders"]}
        return {**wrong, "by hand": [status[rid] for rid in ("7", "r_khong_gio", "r_sai")],
                "log lines": sum("r_sai" in line for line in world.log().splitlines())}


def line_closed() -> dict:
    """The clock line closes while a task runs, and Python goes on."""
    with BackgroundWorld() as world:
        if not has_clock(world):
            return {"clock": False}
        brain = world.new_brain("Não")
        job = wait_for(world, brain, "task", "first")
        (world.control / "spoil").touch()
        until(lambda: "the line to the Rust server has closed" in world.log(), 30)
        works = _brain_works(world, brain)          # over the next line, while the task still runs
        running = turns(job)
        job.let_go()
        done(world, [job])
        calm(world, [job])
        return {"clock": True, "others": works, "turns meanwhile": running, "broke": problems(seen(world, job))}


def half_written() -> dict:
    """Another program writes reminders.json slowly, in place, while the clock looks at it."""
    with BackgroundWorld() as world:
        brain = world.new_brain("Não")
        job = world.remind(namer(brain)("nhac"), due=time.time() + 3600)
        path = job.files / "reminders.json"
        stored = json.loads(path.read_text("utf-8"))
        stored["reminders"][0]["due_at"] = job.due = time.time()
        whole = json.dumps(stored, ensure_ascii=False, indent=2)
        for part in range(1, LOOKS_WITHIN_S + 1):
            path.write_text(whole[:len(whole) * part // (LOOKS_WITHIN_S + 2)], encoding="utf-8")
            time.sleep(1)
        path.write_text(whole, encoding="utf-8")
        until(lambda: bell(world, job), 40)
        calm(world, [job])
        return {"broke": problems(seen(world, job)), "put aside": len(list(path.parent.glob("*.damaged-*")))}


def paused_while_it_runs() -> dict:
    """{how the run ended: what is there after the owner resumes the reminder}."""
    with BackgroundWorld() as world:
        brain, out = world.new_brain("Não"), {}
        for ended in ("stopped", "failed"):
            job = wait_for(world, brain, "task", "first")
            for path, more in (("pause", {"paused": "1"}), ("stop", {})) if ended == "stopped" else (("pause", {}),):
                assert world.owner.post(f"/reminders/{path}", data={"id": job.id, "brain": brain, **more}).json()["ok"]
            if ended == "failed":
                job.says = openai_error(400, "the model refuses this request")
            job.let_go()
            until(lambda: record(world, job).get("fired_at"), 60)
            calm(world, [job])
            before, told, job.says = turns(job), len(bell(world, job)), ""
            assert world.owner.post("/reminders/pause", data={"id": job.id, "brain": brain, "paused": "0"}).json()["ok"]
            done(world, [job], 40)
            calm(world, [job])
            out[ended] = {"status": record(world, job)["status"], "new turns": turns(job) - before,
                          "new reports": len(bell(world, job)) - told}
        return out


def stopped_gently() -> dict:
    """{way of running: what is wrong after the server was asked to stop in the middle of it}. The run is no failure."""
    with BackgroundWorld() as world:
        brain = world.new_brain("Não")
        return {way: _stopped(world, wait_for(world, brain, way, moment))
                for way, moment in (("task", "first"), ("loop", "first"), ("script", "running"))}


def ai_ends_with_the_server() -> dict:
    """The same when the AI is ended too: its turn fails while the server stops."""
    with BackgroundWorld() as world:
        brain, board = world.new_brain("Não"), kanban.board(world)
        out = {way: _stopped(world, wait_for(world, brain, way, "first"), ai_fails=True) for way in ("task", "loop")}
        for stage in ("spec", "first"):
            out[f"kanban {stage}"] = _stopped(world, kanban.wait_for(world, board, stage), ai_fails=True)
        return out


def _stopped(world: BackgroundWorld, job, ai_fails: bool = False) -> list:
    def fail():
        job.ends = openai_error(400, "ended by signal 15")
        job.let_go()
        time.sleep(AI_FAILS_WITHIN_S)
        job.ends = None

    world.end_gently(fail if ai_fails else lambda: None)
    done(world, [job])
    calm(world, [job])
    entry = record(world, job)
    failed = entry.get("status") in ("failed", "blocked") or bool(entry.get("fail_streak") or entry.get("error"))
    return problems(seen(world, job), runs=2) + ["filed as a failure"] * failed + (
        ["the attempt counts"] if entry.get("attempts", 0) > 2 else [])
