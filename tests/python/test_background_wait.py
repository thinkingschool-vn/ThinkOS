"""Waiting for background work ends, also when every job is done and only its clean-up callback has not run yet.

asyncio.gather of finished tasks never gives control back, so a loop on "is the set empty" then spins for ever and the
callback that empties the set never runs. A spin blocks the event loop, so no timeout inside it can end it: each wait
runs in a process of its own, which is stopped from outside.
"""
import subprocess
import sys
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parents[2] / "server"
WAIT = """
import asyncio, sys
sys.path.insert(0, {server!r})
from {module} import {cls}

async def run():
    async def job(seconds):
        await asyncio.sleep(seconds)
    feature = {cls}.__new__({cls})
    done = asyncio.create_task(job(0))
    await done
    running = asyncio.create_task(job(0.05))
    feature._viec_nen = {{done}}
    asyncio.get_running_loop().call_soon(lambda: feature._viec_nen.discard(done))
    await feature.cho_viec_nen()
    feature._viec_nen = {{done, running}}
    await feature.cho_viec_nen()
    assert running.done(), "it must still wait for what runs"

asyncio.run(run())
print("ended")
"""


@pytest.mark.parametrize("module, cls", [("reminders", "RemindersFeature"), ("self_improve", "LoopFeature")])
def test_waiting_ends_when_all_work_is_done(module, cls):
    code = WAIT.format(server=str(SERVER), module=module, cls=cls)
    try:
        run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=40)
    except subprocess.TimeoutExpired:
        pytest.fail(f"{cls}.cho_viec_nen never ended")
    assert run.stdout.strip() == "ended", run.stderr[-800:]


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
