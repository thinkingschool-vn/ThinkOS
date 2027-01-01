"""Chat turns on /ws whose engine is a stand-in for `claude` (fake_claude.py). The same against Python alone and against
THINKOS_CONTRACT_SERVER_CMD; with THINKOS_RUST_ENGINE=api,mcp,process the Rust server holds the program."""
from __future__ import annotations

import json
import os
import uuid

import psutil
import pytest

import fake_claude
from chat_world import World, new_chat, until
from fake_cli import install, notes

pytestmark = pytest.mark.skipif(bool(os.environ.get("THINKOS_CONTRACT_BASE_URL", "").strip()),
                                reason="starts a server of its own: use THINKOS_CONTRACT_SERVER_CMD")
IN_RUST = (bool(os.environ.get("THINKOS_CONTRACT_SERVER_CMD", "").strip())
           and "process" in os.environ.get("THINKOS_RUST_ENGINE", ""))


class ClaudeWorld(World):
    """The server is told where `claude` is, so it cannot find a real one on this machine."""

    def _settle_in(self) -> None:
        super()._settle_in()
        main = {"main": {"provider": "anthropic-cli", "model": "opus"}}
        answer = self.owner.post("/settings", data={"section": "model", "data": json.dumps(main)})
        assert answer.json().get("ok"), answer.text

    def start(self, prepare=None) -> None:
        self.claude = install(self.root / "programs", "claude", fake_claude.__file__)
        self.extra = {"JAVIS_CLAUDE_CLI": str(self.claude), "JAVIS_CLAUDE_BIN": str(self.claude)}
        super().start(prepare)

    def turn_of(self, mark: str) -> tuple:
        """(its start, what it noted after the prompt with this mark), when the program has got that prompt."""
        log = notes(self.claude)
        at = next((n for n, note in enumerate(log) if note["what"] == "prompt" and mark in note["text"]), None)
        if at is None:
            return ()
        return [note for note in log[:at] if note["what"] == "start"][-1], log[at:]


@pytest.fixture(scope="module")
def world():
    with ClaudeWorld() as made:
        yield made


def alive(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def _mark() -> str:
    return f"(play {uuid.uuid4().hex[:10]})"


def test_a_turn_and_the_next_one_on_the_same_process(world):
    chat, first, second = new_chat(), _mark(), _mark()
    with world.page() as page:
        page.say(chat, f"{first} [bash ls] [say  một]")
        assert page.wait_for("turn_done", chat)["turn_status"] == "completed"
        start, after = world.turn_of(first)
        assert [(note["hooks"] > 0, note["outcome"]) for note in after if note["what"] == "tool"] == [(True, "not asked")]
        family = [process.pid for process in psutil.Process(start["pid"]).parents()]
        assert world.server.pid in family
        python = [p for p in psutil.Process(world.server.pid).children() if "thinkos_bridge" in " ".join(p.cmdline())]
        if IN_RUST:
            assert python and python[0].pid not in family, "Python holds it"
        page.frames.clear()
        page.say(chat, f"{second} [say hai]")
        page.wait_for("turn_done", chat)
    assert [text for role, text in world.stored(chat) if role == "assistant"] == ["not asked một", "hai"]
    assert world.turn_of(second)[0]["pid"] == start["pid"]


def test_the_stop_button_interrupts_and_the_program_leaves(world):
    chat, mark = new_chat(), _mark()
    with world.page() as page:
        page.say(chat, f"{mark} [hang]")
        until(lambda: world.turn_of(mark))
        page.wait(lambda f: f["type"] == "stream" and f.get("session_id") == chat and "I wait" in f["content"])
        page.send(action="stop", session_id=chat)
        assert page.wait_for("turn_done", chat)["turn_status"] == "cancelled"
    start, _ = world.turn_of(mark)
    until(lambda: not alive(start["pid"]), why="the program should have left")


@pytest.mark.skipif(not IN_RUST, reason="only the Rust server takes the tree with it")
def test_nothing_is_left_when_the_server_is_killed(world):
    """Last in this file."""
    chat, mark = new_chat(), _mark()
    with world.page() as page:
        page.say(chat, f"{mark} [leave] [deaf]")
        left = until(lambda: [note["pid"] for note in (world.turn_of(mark) or ((), ()))[1] if note["what"] == "left"])
        start, _ = world.turn_of(mark)
        assert alive(start["pid"]) and alive(left[0])
        psutil.Process(world.server.pid).kill()     # alone: whatever it started has to go without help
        until(lambda: not alive(start["pid"]) and not alive(left[0]), why="the tree outlived the server")
