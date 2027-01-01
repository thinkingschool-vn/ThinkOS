"""The reminders and loops of one brain: every mode, for one time and repeating, going well and going wrong."""
from __future__ import annotations

import time
import uuid

from background_world import LOOK, BackgroundWorld, Job
from fake_provider import openai_error

CRON_MINUTE = (time.gmtime().tm_min + 30) % 60      # the same in every brain, and never by itself during a test


def namer(brain: str):
    """Makes the jobs of one brain. Their names end alike and sort the same way in every brain."""
    tail = f"z{uuid.uuid4().hex[:6]}"
    return lambda name, **fields: Job(f"{name}-{tail}", brain, **fields)


def some_jobs(world: BackgroundWorld, brain: str, job=None) -> list:
    """One job of each way of running."""
    job = job or namer(brain)
    return [world.remind(job("nhac")),
            world.remind(job("nhac-lap"), repeat_min=5),
            world.remind(job("viec", mode="task")),
            world.remind(job("kich-ban", mode="script")),
            world.loop(job("vong"))]


def all_jobs(world: BackgroundWorld, brain: str) -> list:
    """`some_jobs`, and the less common ways a run can go. The cron job comes first: its due time is set by hand."""
    job = namer(brain)
    by_cron = world.remind(job("lich"), cron=f"{CRON_MINUTE} * * * *")
    world.make_due(by_cron)
    never = [world.remind(job("huy", reports=False), due=time.time() + 3), world.remind(job("dung", reports=False),
                                                                                       due=time.time() + 3)]
    for path, one in zip(("/reminders/cancel", "/reminders/pause"), never):
        assert world.owner.post(path, data={"id": one.id, "brain": brain}).json()["ok"]
    refused = openai_error(400, "the model refuses this request")
    return [by_cron, *never, *some_jobs(world, brain, job),
            world.remind(job("viec-lap", mode="task"), repeat_min=30, remember_last=True),
            world.remind(job("viec-doc", mode="task", tool=LOOK), muc_quyen="suggest"),
            world.remind(job("viec-loi", mode="task", says=refused)),
            world.remind(job("viec-im", mode="task", says="[SILENT]", reports=False)),
            world.remind(job("kich-ban-im", mode="script", says="print('[SILENT]')\n", reports=False)),
            world.remind(job("kich-ban-loi", mode="script", says="raise SystemExit(3)\n"), repeat_min=10),
            world.loop(job("vong-doc", tool=LOOK), mode="suggest"),
            world.loop(job("vong-sai", check='{"pass": false, "reason": "thiếu số"}'))]
