"""A `codex` with the two ways ThinkOS runs it: `codex exec --json` and `codex app-server`. See fake_cli.py."""
from __future__ import annotations

import json
import sys

from fake_cli import be_deaf, leave_running, note, say, started, wanted


def play(prompt: str) -> str:
    """Does what the prompt says, up to the answer."""
    note(what="prompt", text=prompt)
    answer = ""
    for word, argument in wanted(prompt):
        if word == "say":
            answer += argument
        elif word == "leave":
            leave_running()
        elif word == "exit":
            print("the fake codex gives up", file=sys.stderr, flush=True)
            raise SystemExit(int(argument))
        elif word in ("hang", "deaf"):
            be_deaf()
    return answer


def execute(arguments: list) -> None:
    thread = arguments[arguments.index("resume") + 1] if "resume" in arguments else "thread-1"
    say({"type": "thread.started", "thread_id": thread})
    say({"type": "item.started", "item": {"id": "c1", "type": "command_execution", "command": "ls"}})
    answer = play(sys.stdin.read())
    say({"type": "item.completed", "item": {"id": "c1", "type": "command_execution", "command": "ls"}})
    say({"type": "item.completed", "item": {"id": "a1", "type": "agent_message", "text": answer}})
    say({"type": "turn.completed", "usage": {"input_tokens": 3, "cached_input_tokens": 1, "output_tokens": 2}})


def serve() -> None:
    for frame in map(json.loads, sys.stdin):
        method, number = frame.get("method"), frame.get("id")
        if number is None:
            continue
        if method == "initialize":
            say({"id": number, "result": {}})
        elif method in ("thread/start", "thread/resume"):
            say({"id": number, "result": {"thread": {"id": frame["params"].get("threadId") or "thread-1"}}})
        elif method == "turn/start":
            say({"id": number, "result": {"turn": {"id": "turn-1"}}})
            here = {"threadId": frame["params"]["threadId"], "turnId": "turn-1"}
            answer = play(frame["params"]["input"][0]["text"])
            say({"method": "item/completed", "params": {**here, "item": {
                "id": "a1", "type": "agentMessage", "text": answer}}})
            say({"method": "turn/completed", "params": {**here, "turn": {"id": "turn-1", "status": "completed"}}})
    note(what="end of input")


def main() -> None:
    arguments = sys.argv[1:]
    if "--version" in arguments:
        print("codex-cli 0.170.0")
    elif "exec" in arguments:
        started()
        execute(arguments)
    elif "app-server" in arguments:
        started()
        serve()
    elif arguments[:2] == ["login", "status"]:
        print("Logged in using ChatGPT")
