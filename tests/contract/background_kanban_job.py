"""A job of the Kanban board: the AI prepares it, does it with one call of the tool, and checks the result."""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass

from background_world import LOOK, BackgroundWorld, Job
from chat_world import FULL
from fake_provider import Call, Say

SPECIFIER, CHECKER = "You are the specifier of the ThinkOS AI queue", "independent ACCEPTANCE CHECKER"


@dataclass
class KanbanJob(Job):
    """`gates` as in Job, and "spec": the AI prepares the job. "check" is the check of its result."""
    kind: str = "kanban"
    mode: str = "full"

    OPEN = ("triage", "todo", "ready", "running")

    def stage(self, body: dict) -> str:
        said = json.dumps(body.get("messages") or [], ensure_ascii=False)
        return "spec" if SPECIFIER in said else "check" if CHECKER in said else super().stage(body)

    def answer(self, request):
        stage = self.stage(request.body)
        if stage not in ("spec", "check"):
            return super().answer(request)
        self.wait_at(stage)
        if self.ends:
            return self.ends
        # A question about live data has to begin with a tool, or ThinkOS does not take the answer.
        if not any(m.get("role") == "tool" for m in request.body["messages"]):
            return Say("", (Call(f"{FULL}__{LOOK}", {"hang": f"xem {self.name}"}),))
        return Say(self.check if stage == "check" else json.dumps({
            "intent": f"Tự tạo phiếu nhập {self.name} {self.mark}, không cần hỏi", "capability": "external-write",
            "execution_mode": "full", "acceptance": ["phiếu nhập đã được tạo"]}, ensure_ascii=False))

    def card(self, world: BackgroundWorld) -> dict:
        """What the board of the server has of this job, {} when it is gone."""
        path = (world.root / "state" / "kanban.sqlite3").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(path, uri=True, timeout=10)) as store:
            row = store.execute("SELECT status, block_kind, attempts FROM tasks WHERE id=?", (self.id,)).fetchone()
        return dict(zip(("status", "block_kind", "attempts"), row)) if row else {}


def switch_board_on(world: BackgroundWorld, brain: str) -> None:
    answer = world.owner.post("/kanban/orchestration", data={"mode": "auto", "brain": brain}).json()
    assert answer.get("ok"), answer


def queue(world: BackgroundWorld, brain: str, prepare=lambda job: None) -> KanbanJob:
    """A job for the board of this brain. `prepare(job)` runs before the server knows it."""
    job = KanbanJob(f"the-viec-z{uuid.uuid4().hex[:6]}", brain)
    prepare(job)
    world._play(job)
    answer = world.owner.post("/kanban/task", data={
        "title": job.name, "intent": f"Nhập hàng {job.name} {job.mark}, không cần hỏi", "brain": brain,
        "execution_mode": job.mode}).json()
    assert answer.get("ok"), answer
    job.id = answer["id"]
    return job
