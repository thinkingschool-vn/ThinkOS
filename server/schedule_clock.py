"""The clock of reminders and loops when it is kept by the Rust server.

    docs/dev/rust/dot-5-dac-ta.md, section 3

One `clock` line at a time. The Rust server asks every few seconds what is due, writes each firing in its ledger and
sends it back to be run here. So a firing that a crash cut short runs again, and one that had its outcome is only
reported. When the line closes while this process goes on, another one is opened, which is told what still runs here.
What is due, the work and the files stay in reminders.py and self_improve.py (schedule_work.py).

Without the Rust server, or when it leaves `jobs` to Python, the 30 second loop of main.py keeps the time as before.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sys
import time
from typing import Callable

import thinkos_line
from thinkos_line import LineLost

KIND = "clock"
MAX_OUTCOME_BYTES = 256 * 1024
CUTS = (40_000, 10_000, 2_000, 200)     # how long a text may still be, tried in turn until the outcome fits
REST_S = 30                             # a firing that was refused is not offered again sooner, as with the old clock
REOPEN_S = 5                            # between two attempts to open a line that has closed
REOPEN_TRIES = 12                       # then this process keeps the time itself
NOT_HERE = "schedules are switched off on this machine, or another server runs them"
STEADY_S = 60                           # a line that lasted so long was no failed attempt


class Refused(Exception):
    """This firing does not run: cancelled, paused, changed, or running by hand."""


def fit(outcome: dict) -> dict:
    """The outcome as plain JSON within the limit of a frame, its longest texts cut when it must be."""
    text = json.dumps(outcome, ensure_ascii=False, default=str)
    plain = json.loads(text, parse_constant=lambda _name: 0)        # NaN and Infinity are not JSON
    for longest in CUTS:
        if len(text.encode("utf-8", "replace")) <= MAX_OUTCOME_BYTES:
            break
        plain = _cut(plain, longest)
        text = json.dumps(plain, ensure_ascii=False)
    return plain


def is_unfinished(outcome: dict) -> bool:
    """Asked while this process is ending, and the engines with it: a failure or half an answer then says nothing about the
    work, which is done again after the restart. What the owner stopped stays stopped."""
    return bool(outcome.get("failed") or outcome.get("err")) and not outcome.get("stopped")


def _cut(value, longest: int):
    if isinstance(value, dict):
        return {key: _cut(inner, longest) for key, inner in value.items()}
    if isinstance(value, list):
        return [_cut(inner, longest) for inner in value]
    return value[:longest] + "…" if isinstance(value, str) and len(value) > longest else value


class ScheduleClock:
    """`works`: kind of firing -> ReminderWork or LoopWork. `runs_here`: schedules are on for this machine. `closing`:
    this process is stopping, so engines are being ended and what they answer now is not the outcome of the work."""

    def __init__(self, works: dict, runs_here: Callable[[], bool], closing: Callable[[], bool] = lambda: False):
        self._works, self._runs_here, self._closing = works, runs_here, closing
        self._kept_elsewhere = False
        self._line = None
        self._decided = None            # an Event: there is a line, or there will be none any more
        self._tasks: set = set()
        self._active: dict = {}         # key of a firing -> (kind, brain, item, slot), until the last word about it
        self._kept: dict = {}           # key -> Future: True once the ledger holds the outcome, False: line closed
        self._resting: dict = {}        # (kind, brain, item, slot) -> when it may be offered again

    def keeps_time(self) -> bool:
        """The Rust server has the clock, or is being asked. It stays so while a line that closed is opened again."""
        return self._kept_elsewhere

    def start(self) -> None:
        """Once the app has started. Needs the running event loop."""
        if thinkos_line.available(KIND):
            self._kept_elsewhere, self._decided = True, asyncio.Event()
            self._spawn(self._run())

    # ---- the line ----

    async def _run(self) -> None:
        opened, tries = False, REOPEN_TRIES
        while True:
            line, since = await thinkos_line.open_line(KIND, {"running": sorted(self._active)}), time.monotonic()
            if line is not None:
                await self._listen(line)
                opened, tries = True, REOPEN_TRIES if time.monotonic() - since > STEADY_S else tries
            if self._is_closing():
                return                  # what runs now runs again after the restart
            tries -= 1
            if not opened or not tries or not thinkos_line.available(KIND):
                break
            await asyncio.sleep(REOPEN_S)
        if opened:
            print("[schedules] no line to the Rust server any more, Python keeps the time itself", file=sys.stderr)
        self._kept_elsewhere = False
        self._decided.set()

    async def _listen(self, line) -> None:
        self._line = line
        self._decided.set()
        try:
            while True:
                self._take(line, await line.receive())
        except LineLost:
            print("[schedules] the line to the Rust server has closed", file=sys.stderr)
        finally:
            self._drop(line)
            line.close()
            for waiting in self._kept.values():
                if not waiting.done():
                    waiting.set_result(False)

    def _drop(self, line) -> None:
        if self._line is line:
            self._line = None
            self._decided.clear()

    def _is_closing(self) -> bool:
        return self._closing() or thinkos_line.is_stopping()

    async def _say(self, frame: dict) -> bool:
        """Over the line of the moment; while there is none this waits for the next. False when there will be none."""
        while True:
            await self._decided.wait()
            line = self._line
            if line is None:
                return False
            try:
                await line.send(frame)
                return True
            except LineLost:
                self._drop(line)

    def _take(self, line, frame: dict) -> None:
        kind, key = frame.get("type"), frame.get("key")
        if kind == "kept":
            waiting = self._kept.get(key)
            if waiting and not waiting.done():
                waiting.set_result(True)
        elif kind == "ask_due":
            self._spawn(self._due(line, frame["id"]))
        elif kind in ("fire", "finish", "give_up") and key not in self._active:
            self._active[key] = _ident(frame)
            self._spawn(self._answer(kind, frame, key))

    def _spawn(self, work) -> None:
        task = asyncio.get_running_loop().create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # ---- what is due ----

    async def _due(self, line, number: int) -> None:
        items, active = [], set(self._active.values())
        for kind, work in self._works.items():
            try:
                items += [{"kind": kind, **item} for item in await work.due()] if self._runs_here() else []
            except Exception as exc:  # noqa: BLE001 - without an answer the Rust server never asks again
                print(f"[schedules] what is due: {type(exc).__name__}: {exc}", file=sys.stderr)
        now = time.monotonic()
        self._resting = {ident: until for ident, until in self._resting.items() if until > now}
        busy = {*active, *self._active.values(), *self._resting}
        with contextlib.suppress(LineLost):
            await line.send({"type": "due", "id": number, "items": [item for item in items if _ident(item) not in busy]})

    # ---- one firing ----

    async def _answer(self, kind: str, frame: dict, key: str) -> None:
        """Every firing ends with a word to the Rust server, `settled` or `refused`, unless this process is stopping."""
        try:
            if kind == "fire":
                is_over = await self._run_and_settle(frame, key)
            else:
                is_over = await self._close(kind, frame)
            if is_over:
                await self._say({"type": "settled", "key": key})
        except Exception as exc:  # noqa: BLE001 - one firing must not stop the clock
            why = str(exc) if isinstance(exc, Refused) else f"{type(exc).__name__}: {exc}"
            print(f"[schedules] {kind} {frame['kind']} {frame['item']}: {why}", file=sys.stderr)
            self._resting[_ident(frame)] = time.monotonic() + REST_S
            await self._say({"type": "refused", "key": key, "why": why[:300]})
        finally:
            self._active.pop(key, None)

    async def _run_and_settle(self, frame: dict, key: str) -> bool:
        work, item = self._works[frame["kind"]], frame["item"]
        if not self._runs_here():
            raise Refused(NOT_HERE)
        brain = work.brain(frame["brain"])
        if brain is None:
            raise Refused("this brain is not here")
        async with work.hold(brain, item):
            outcome = fit(await work.run(brain, item, frame["slot"]))
            if self._is_closing() and is_unfinished(outcome):
                return False            # the ledger still says running: it runs again after the restart
            await self._keep(key, outcome)
            await work.settle(brain, outcome)
        return True

    async def _keep(self, key: str, outcome: dict) -> None:
        """Returns once the ledger holds the outcome. From then on this firing is never run again. Without any line left
        there is no ledger, and the outcome is reported as it is."""
        is_kept = False
        while not is_kept:
            kept = self._kept[key] = asyncio.get_running_loop().create_future()
            try:
                is_kept = not await self._say({"type": "outcome", "key": key, "outcome": outcome}) or await kept
            finally:
                del self._kept[key]

    async def _close(self, kind: str, frame: dict) -> bool:
        """A firing that is not run here (again). With its brain or its item gone there is nothing to tell, and neither when
        another server that shares the brains has done it meanwhile. While that one has the brains, this one only waits."""
        work, item, slot = self._works[frame["kind"]], frame["item"], frame["slot"]
        # Also in a brain that is no longer visited: this has run already.
        brain = work.brain(frame["brain"]) or (os.path.isdir(frame["brain"]) and frame["brain"])
        if not brain:
            return True
        outcome = frame.get("outcome")
        if kind == "give_up":
            outcome = await asyncio.to_thread(work.cut_short, brain, item, slot, int(frame["attempts"]))
        elif outcome is None:           # settled long ago, and the ledger has forgotten what came of it
            outcome = await asyncio.to_thread(work.ran_before, brain, item, slot)
        elif await asyncio.to_thread(work.is_over, brain, item, outcome):
            outcome = None
        if outcome is None:
            return True
        if not self._runs_here():
            raise Refused(NOT_HERE)
        await work.settle(brain, outcome)
        return True


def _ident(item: dict) -> tuple:
    return item.get("kind"), item.get("brain"), item.get("item"), item.get("slot")
