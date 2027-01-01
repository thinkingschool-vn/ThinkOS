"""`claude` and `codex` in the Rust server (docs/dev/rust/dot-4-dac-ta.md, section 6), with stand-ins for both programs.

Each scene runs with the engines of server/ against the real Rust program, and where it says so also with the process in
Python, which has to give the same. Whether something still runs is asked of the operating system.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from harness import build_env, remove_root, temp_root

COMMAND = os.environ.get("THINKOS_CONTRACT_SERVER_CMD", "").strip()
PLAYER = Path(__file__).with_name("cli_player.py")
POSIX = os.name != "nt"
SCENE_S = 120
NO_PORT = 1          # it is in the environment of the programs, which two runs compare

needs_rust = pytest.mark.skipif(not COMMAND, reason="needs THINKOS_CONTRACT_SERVER_CMD")
ADOPTED = [True] if POSIX else []      # only Unix has background work that ThinkOS takes over


def play(scene: str, side: str = "rust") -> dict:
    root = temp_root()
    try:
        env = {**build_env(root, NO_PORT), "THINKOS_RUST_ENGINE": "process", "THINKOS_CONTRACT_SERVER_CMD": COMMAND,
               "JAVIS_CLAUDE_FIRST_TIMEOUT": "60"}
        done = subprocess.run([sys.executable, str(PLAYER), scene, side, str(root)], env=env, cwd=root, timeout=SCENE_S,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        said = re.search(r"^RESULT (.*)$", done.stdout, re.MULTILINE)
        assert said, done.stdout[-2000:] + done.stderr[-4000:]
        result = json.loads(said[1])
        assert (result["lines"] > 0) == (side == "rust"), "who held the processes?"
        return {**result, "log": done.stderr[-4000:]}
    finally:
        remove_root(root)


def told(events: list) -> list:
    """Events without numbers that differ each time."""
    return [{key: value for key, value in event.items() if key not in ("id", "session_id", "tool_use_id", "item")}
            for event in events]


def kinds(result: dict) -> list:
    return [event["type"] for event in result["events"]]


def launches(result: dict) -> list:
    """Command line, folder and environment of each start."""
    out = []
    for start in (note for note in result["notes"] if note["what"] == "start"):
        text = re.sub(r"javis-sysprompt-\w+", "PROMPT", json.dumps(
            {"argv": start["argv"], "cwd": start["cwd"], "env": start["env"]}))
        out.append(json.loads(re.sub(r"(X-Javis-Turn\W+)[\w-]+", r"\1KEY", text)))
    return out


def both(scene: str) -> tuple:
    return play(scene), play(scene, "python")


@needs_rust
@pytest.mark.parametrize("scene", ["claude_turn", "claude_gated", "codex_turn"])
def test_a_turn_is_the_same_wherever_the_process_runs(scene):
    rust, python = both(scene)
    assert told(rust["events"]) == told(python["events"])
    assert launches(rust) == launches(python) and launches(rust)
    others = [[note for note in side["notes"] if note["what"] != "start"] for side in (rust, python)]
    assert others[0] == others[1]


@needs_rust
def test_hooks_and_permissions_are_asked_in_python():
    result = play("claude_gated")
    outcomes = [(note["outcome"], note["hooks"] > 0) for note in result["notes"] if note["what"] == "tool"]
    assert outcomes == [("denied", True), ("allowed", True)]


@needs_rust
@pytest.mark.parametrize("scene", ["claude_exit", "claude_missing", "claude_long", "codex_exit"])
def test_a_failure_reads_the_same(scene):
    rust, python = both(scene)
    assert told(rust["events"]) == told(python["events"])
    assert "error" in kinds(rust)
    assert rust.get("whole") is python.get("whole") is not False


@needs_rust
@pytest.mark.parametrize("scene", ["claude_leaves", "codex_leaves"])
def test_what_a_finished_turn_left_running_lives_on(scene):
    result = play(scene)
    assert kinds(result)[-1] == "final"
    assert result["ended"] and result["left"]
    assert result.get("adopted", ADOPTED) == ADOPTED


@needs_rust
def test_an_interrupted_turn_ends_politely():
    rust, python = both("claude_interrupted")
    assert told(rust["events"]) == told(python["events"])
    for result in (rust, python):
        assert result["stopped"] == 1 and result["heard"] and result["ended"] and result["left"]


@needs_rust
def test_a_claude_that_does_not_leave_is_ended_with_all_it_started():
    result = play("claude_deaf")
    assert result["ended"] and not result["left"]


@needs_rust
def test_a_stopped_codex_goes_with_all_it_started():
    result, python = both("codex_stopped")
    assert result["ended"] and not result["left"]
    assert told(result["events"]) == told(python["events"]) and "final" not in kinds(result)
    assert (result["stopped"], result["registered"]) == (1, 0)


@needs_rust
def test_a_codex_out_of_time_goes_with_all_it_started():
    result = play("codex_times_out")
    assert result["ended"] and not result["left"] and not result["registered"]
    assert kinds(result) == ["session", "progress", "error"]
    assert "JAVIS_CLAUDE_TOOL_TIMEOUT" in result["events"][-1]["content"]


@needs_rust
@pytest.mark.parametrize("scene", ["claude_server_dies", "codex_server_dies"])
def test_nothing_survives_the_rust_server(scene):
    result = play(scene)
    assert result["ended"]
    assert "final" not in kinds(result)


@needs_rust
def test_a_warm_process_serves_two_turns_and_its_background_work_is_adopted():
    result = play("claude_warm")
    assert result["starts"] == 1
    assert [e["warm"] for e in result["events"] if e["type"] == "warm"] == [False, True]
    assert [e["content"] for e in result["events"] if e["type"] == "final"] == ["one", "two"]
    assert (result["held"], result["still_held"]) == (True, False)
    assert result["nice"] == [10, 10]
    assert result["adopted"] == ADOPTED
    assert result["ended"] and result["left"]


@needs_rust
def test_codex_app_server_runs_there_too():
    rust, python = both("codex_app_server")
    assert told(rust["events"]) == told(python["events"])
    assert launches(rust) == launches(python)
    assert rust["ended"] and rust["left"]
