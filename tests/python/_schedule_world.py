"""Reminders and loops of one temporary brain with no model, no channel and no main.py, for the schedule tests."""
from _paths import ROOT  # noqa: F401

import json
from pathlib import Path

import once_ledger
import reminders
import self_improve

PASS = '{"pass": true, "reason": "ok"}'


def write_text(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")


class Engine:
    """Answers each turn with the next of `answers`: a text, an exception to raise, or a coroutine function."""
    max_wall_s = 0

    def __init__(self, world):
        self.world = world

    def is_available(self):
        return True

    async def query(self, prompt):
        self.world.jobs.append(once_ledger.current_job())
        self.world.prompts.append(prompt)
        answer = self.world.answers.pop(0)
        if callable(answer):
            answer = await answer()
        if isinstance(answer, Exception):
            raise answer
        yield {"type": "final", "content": answer}


class World:
    def __init__(self, folder: Path):
        self.brain = folder / "brain"
        self.brain.mkdir(parents=True)
        once_ledger.configure(folder / "once.sqlite3")
        self.sent, self.jobs, self.prompts, self.answers, self.seen_keys = [], [], [], [], set()
        common = dict(brain_root=lambda _b: str(self.brain), atomic_write_text=write_text, aux_model=lambda: None,
                      build_system_prompt=lambda _b: "", safe_tools=[], readonly_tools=[])
        self.reminders = reminders.RemindersFeature(reminders.RemindersDeps(
            send_telegram=self.report, scheduler_brains=lambda: [str(self.brain)], **common))
        self.loops = self_improve.LoopFeature(self_improve.LoopDeps(
            project_root=Path("."), state_dir=folder, report=self.report, **common))
        self.reminders._run_task = self.task
        self.loops._make_cli = lambda *_a, **_k: Engine(self)

    async def task(self, _brain, text, _level="", **_extra):
        self.jobs.append(once_ledger.current_job())
        self.prompts.append(text)
        answer = self.answers.pop(0)
        answer = await answer() if callable(answer) else answer
        return answer if isinstance(answer, tuple) else (answer, "")

    async def report(self, chat, text, *, dedup="", viec=None, **_more):
        """Files each key once, as the inbox does."""
        if dedup not in self.seen_keys:
            self.sent.append(text)
        self.seen_keys.add(dedup)
        return True, ""

    # ---- files ----

    def file(self, name: str) -> Path:
        return self.brain / "Javis" / name

    def add(self, rid: str, **fields) -> dict:
        rem = {"id": rid, "mode": "notify", "text": f"text of {rid}", "status": "pending", "chat_id": "",
               "due_at": reminders._now() - 1, **fields}
        data = self.reminders._load(str(self.brain))
        data["reminders"].append(rem)
        self.reminders._save(str(self.brain), data)
        return dict(rem)

    def stored(self, rid: str) -> dict:
        return next(r for r in json.loads(self.file("reminders.json").read_text("utf-8"))["reminders"] if r["id"] == rid)

    def add_loop(self, slug: str, mode="suggest", last_run=None, **fields) -> None:
        head = "".join(f"{k}: {v}\n" for k, v in {"name": slug, "goal": "custom", "mode": mode, "enabled": "true",
                                                  "interval_min": 5, **fields}.items())
        write_text(self.file(f"loops/{slug}.md"), f"---\n{head}---\nwork of {slug}\n")
        if last_run is not None:
            self.loops._update_state(str(self.brain), slug, last_run=last_run)

    def state(self, slug: str) -> dict:
        return json.loads(self.file("loop-state.json").read_text("utf-8"))[slug]
