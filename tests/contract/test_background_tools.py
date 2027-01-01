"""The tools of test_background_work.py that a server without a clock line never uses, on their own."""
from __future__ import annotations

import subprocess
import sys
import time

import pytest

from background_evidence import problems
from background_world import HOOKS
from harness import build_env, free_port

FRAMES = """import json, sys
import inside_server
inside_server.install(sys.argv[1])
json.loads('{"type": "fire", "key": "k", "attempt": 1}')
print("read", flush=True)
json.dumps({"type": "outcome", "key": "k", "outcome": {}})
print("sent", flush=True)
"""
FINE = {"job": "viec", "known": True, "still due": False, "must report": True, "repeats": False, "bell": 1, "chat": 1,
        "tool": 1, "turns": 1, "script": 0, "record": {"status": "done"}}


def _wait(path) -> None:
    deadline = time.monotonic() + 20
    while not path.exists():
        assert time.monotonic() < deadline, f"no {path.name}"
        time.sleep(0.01)


@pytest.mark.parametrize("moment, said", [("got fire", b""), ("says outcome", b"read"), ("got kept", b"read sent")])
def test_it_stands_still_at_a_frame(tmp_path, moment, said):
    control = tmp_path / "control"
    control.mkdir()
    (control / "hold").write_text(moment, encoding="utf-8")
    env = {**build_env(tmp_path, free_port()), "PYTHONPATH": str(HOOKS)}
    process = subprocess.Popen([sys.executable, "-c", FRAMES, str(control)], env=env, stdout=subprocess.PIPE)
    try:
        if moment == "got kept":                    # never comes: the program goes through
            assert process.wait(20) == 0
        else:
            _wait(control / "held")
            time.sleep(0.2)
            assert process.poll() is None
            process.kill()
        assert process.stdout.read().split() == said.split()
    finally:
        process.kill()
        process.wait()


@pytest.mark.parametrize("change, word", [
    ({"bell": 0}, "lost"), ({"still due": True}, "lost"), ({"known": False}, "lost"),
    ({"record": {"status": "pending"}}, "lost"),
    ({"bell": 2}, "twice"), ({"chat": 2}, "twice"), ({"tool": 2}, "twice"), ({"turns": 2}, "too often"),
    ({"script": 2}, "too often")])
def test_each_kind_of_problem_is_named(change, word):
    assert not problems(FINE)
    assert [word in problem for problem in problems({**FINE, **change})] == [True]
