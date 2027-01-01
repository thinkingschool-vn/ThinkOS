"""Ends a run that stands still, and says where it stood: the stack of every thread and every task that waits."""
from __future__ import annotations

import asyncio
import faulthandler
import os
import sys
import threading
import time
import traceback

LIMIT_S = 180       # a turn ends within a minute (engine_runner.CASE_TIMEOUT_S), a batch waits some seconds for ports
EXIT_CODE = 4

_now = {"step": "the start", "since": time.monotonic(), "loop": None}
_at_end = []


def step(name: str) -> None:
    """The run has come this far. Called in the event loop, its tasks are shown too."""
    _now.update(step=name, since=time.monotonic(), loop=asyncio._get_running_loop())


def at_end(tidy_up) -> None:
    """For programs that this process started: nobody else knows them when it ends here."""
    _at_end.append(tidy_up)


def watch(limit: float = LIMIT_S) -> None:
    threading.Thread(target=_watch, args=(limit,), daemon=True).start()


def _watch(limit: float) -> None:
    while (left := _now["since"] + limit - time.monotonic()) > 0:
        time.sleep(left)
    try:
        for act in (lambda: _tell(limit), *_at_end):
            try:
                act()
            except Exception:  # noqa: BLE001 - the rest has to happen all the same
                traceback.print_exc()
    finally:
        os._exit(EXIT_CODE)


def _tell(limit: float) -> None:
    print(f"nothing moved for {limit:g} s in: {_now['step']}", file=sys.stderr, flush=True)
    faulthandler.dump_traceback(file=sys.stderr, all_threads=True)
    for task in asyncio.all_tasks(_now["loop"]) if _now["loop"] else ():
        task.print_stack(file=sys.stderr)
    sys.stderr.flush()
