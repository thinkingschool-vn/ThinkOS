"""A run of the test tools must not stand still: neither in the sockets of a new event loop, nor without saying where."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent

# The connection that an event loop makes to itself gets two ports whose last connection ended a moment ago. Windows then
# refuses it, and only after `connect` has returned.
_USED_PORTS = '''
import asyncio, socket
import harness

listener = socket.create_server(("127.0.0.1", 0))
near = socket.create_connection(listener.getsockname())
far, _ = listener.accept()
ports = {"bind": listener.getsockname()[1], "connect": near.getsockname()[1]}
near.close(); far.recv(1); far.close(); listener.close()

class Steered(socket.socket):
    def bind(self, address):
        super().bind((address[0], ports.pop("bind", 0)))
    def connect(self, address):
        if "connect" in ports:
            super().bind(("127.0.0.1", ports.pop("connect")))
        super().connect(address)

socket.socket = Steered
asyncio.run(asyncio.sleep(0))
assert not ports, ports
print("through")
'''

_STANDS_STILL = '''
import asyncio, threading
import standstill

async def waits_for_nothing():
    standstill.step("the turn that hangs")
    await asyncio.Event().wait()

standstill.at_end(lambda: print("tidied up", flush=True))
standstill.watch(0.5)
asyncio.run(waits_for_nothing())
'''


def _python(code: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", code], cwd=HERE, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=60)


@pytest.mark.skipif(os.name != "nt", reason="elsewhere the system makes the pair of sockets")
def test_a_new_event_loop_survives_a_pair_of_ports_that_was_just_used():
    done = _python(_USED_PORTS)
    assert done.stdout.strip() == "through", done.stderr


def test_a_run_that_stands_still_ends_and_says_where():
    done = _python(_STANDS_STILL)
    assert done.returncode not in (0, None) and done.stdout.strip() == "tidied up", done.stderr
    assert "the turn that hangs" in done.stderr
    assert "run_forever" in done.stderr             # the stack of the thread
    assert "waits_for_nothing" in done.stderr       # the task that waits
