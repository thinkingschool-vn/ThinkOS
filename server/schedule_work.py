"""What schedule_clock.py needs to know of reminders and loops: what is due, run one, settle one.

An item is {brain, item, slot, lane}. `brain` is the resolved folder, `slot` names one firing of the item: the same text
until the file says that this firing is over.
"""
from __future__ import annotations

import asyncio
import contextlib
import sys
from typing import Optional

import kept
import reminders
from schedule_clock import Refused

BUSY = "it is running already"
CHANGED = "it is no longer due"


class _Work:
    def __init__(self, feature):
        self._feature = feature

    def _names(self) -> list:
        raise NotImplementedError

    def _brains(self) -> list:
        """(folder, name) of every brain that is visited. The name is what the feature is given, as the old clock did."""
        out = []
        for name in self._names():
            with contextlib.suppress(Exception):        # a folder that is gone
                out.append((kept.resolved(self._feature.deps.brain_root(name)), name))
        return out

    def brain(self, folder: str) -> Optional[str]:
        return next((name for root, name in self._brains() if root == folder), None)

    def cut_short(self, brain: str, item: str, slot: str, attempts: int) -> Optional[dict]:
        return self._feature.cut_short(brain, item, slot, attempts)

    def ran_before(self, brain: str, item: str, slot: str) -> Optional[dict]:
        return self._feature.ran_before(brain, item, slot)

    def is_over(self, brain: str, item: str, outcome: dict) -> bool:
        """The item is gone, or its file holds this outcome or that of a later run."""
        return self._feature.is_over(brain, item, outcome)

    async def due(self) -> list:
        out = []
        for folder, name in self._brains():
            try:
                out += [(since, {"brain": folder, **item}) for since, item in await self._due_in(name)]
            except Exception as exc:  # noqa: BLE001 - one unreadable brain does not stop the others
                print(f"[schedules] {name}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return [item for _since, item in sorted(out, key=lambda pair: pair[0])]         # the longest due first

    async def _due_in(self, brain: str) -> list:
        """(since when, {item, slot, lane}) of each firing that is due."""
        raise NotImplementedError


class ReminderWork(_Work):
    def _names(self) -> list:
        return self._feature._tick_brains()

    async def _due_in(self, brain: str) -> list:
        feature = self._feature
        return [(reminders.due_time(rem), {"item": rem["id"], "slot": feature.slot_text(rem), "lane": feature.lane(rem)})
                for rem in await feature.ready_now(brain) if feature.is_free(rem)]

    @contextlib.asynccontextmanager
    async def hold(self, _brain: str, rid: str):
        if not self._feature.claim(rid):
            raise Refused(BUSY)
        try:
            yield
        finally:
            self._feature.release(rid)

    async def run(self, brain: str, rid: str, slot: str) -> dict:
        rem = await self._feature.due_firing(brain, rid, slot)
        outcome = rem and await self._feature.run_firing(brain, rem)
        if not outcome:
            raise Refused(CHANGED)
        return outcome

    async def settle(self, brain: str, outcome: dict) -> None:
        await self._feature.settle_firing(brain, outcome)


class LoopWork(_Work):
    def _names(self) -> list:
        return self._feature.visited_brains()

    async def due(self) -> list:
        # One round at a time, also one started by hand.
        return [] if self._feature.lock.locked() else await super().due()

    async def _due_in(self, brain: str) -> list:
        rounds = await asyncio.to_thread(self._feature.due_rounds, brain)
        return [(since, {"item": slug, "slot": slot, "lane": "loop"}) for since, slug, slot in rounds]

    @contextlib.asynccontextmanager
    async def hold(self, brain: str, slug: str):
        if self._feature.lock.locked():
            raise Refused(BUSY)
        async with self._feature.lock:
            with self._feature.marked_running(brain, slug):
                yield

    async def run(self, brain: str, slug: str, slot: str) -> dict:
        loop = await asyncio.to_thread(self._feature.due_round, brain, slug, slot)
        if loop is None:
            raise Refused(CHANGED)
        outcome = await self._feature.run_round(brain, slug, loop, "scheduled")
        if "ended_at" not in outcome:           # its account is held, or there is no engine
            raise Refused(str(outcome.get("error") or CHANGED))
        return outcome

    async def settle(self, brain: str, outcome: dict) -> None:
        await self._feature.settle_round(brain, outcome)
