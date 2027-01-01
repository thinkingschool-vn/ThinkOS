"""A `claude` that speaks the stream-json control protocol of the Agent SDK. See fake_cli.py for what it plays."""
from __future__ import annotations

import json
import os
import sys
import uuid

from fake_cli import be_deaf, leave_running, note, say, started, wanted

HELP = "--include-hook-events --include-partial-messages --effort --fork-session --no-session-persistence"


class Claude:
    def __init__(self, arguments: list):
        self.session = next((arguments[at + 1] for at, a in enumerate(arguments) if a == "--resume"), None) or next(
            (a.partition("=")[2] for a in arguments if a.startswith("--resume=")), None) or str(uuid.uuid4())
        self.asks = any("permission-prompt-tool" in a for a in arguments)
        self.hooks, self.asked = {}, 0

    def run(self) -> None:
        for frame in map(json.loads, sys.stdin):
            if frame["type"] == "control_request":
                self.control(frame)
            elif frame["type"] == "user":
                self.turn(frame["message"]["content"])
        note(what="end of input")

    def control(self, frame: dict) -> str:
        request = frame["request"]
        if request["subtype"] == "initialize":
            self.hooks = request.get("hooks") or {}
        say({"type": "control_response", "response": {
            "subtype": "success", "request_id": frame["request_id"], "response": {"commands": []}}})
        return request["subtype"]

    def ask(self, **request) -> dict:
        self.asked += 1
        number = f"ask-{self.asked}"
        say({"type": "control_request", "request_id": number, "request": request})
        for frame in map(json.loads, sys.stdin):
            if frame["type"] == "control_response" and frame["response"]["request_id"] == number:
                return frame["response"].get("response") or {}
            if frame["type"] == "control_request":
                self.control(frame)
        raise SystemExit(1)

    def message(self, role: str, *content) -> None:
        say({"type": role, "message": {"id": f"m-{uuid.uuid4().hex[:6]}", "role": role, "model": "fake",
                                       "content": list(content), "stop_reason": None},
             "parent_tool_use_id": None, "session_id": self.session})

    def turn(self, content) -> None:
        prompt = content if isinstance(content, str) else " ".join(part.get("text", "") for part in content)
        note(what="prompt", text=prompt)
        say({"type": "system", "subtype": "init", "session_id": self.session, "tools": [], "mcp_servers": [],
             "model": "fake", "cwd": os.getcwd(), "claude_code_version": "2.1.358"})
        answer, error = "", False
        for word, argument in wanted(prompt):
            if word == "say":
                answer += argument
            elif word == "bash":
                answer += self.tool({"command": argument})
            elif word == "leave":
                leave_running()
            elif word == "exit":
                print("the fake claude gives up", file=sys.stderr, flush=True)
                raise SystemExit(int(argument))
            elif word == "deaf":
                self.message("assistant", {"type": "text", "text": "I am deaf."})
                be_deaf()
            elif word == "hang":
                self.message("assistant", {"type": "text", "text": "I wait."})
                error = self.until_interrupted()
        if answer:
            self.message("assistant", {"type": "text", "text": answer})
        say({"type": "result", "subtype": "error_during_execution" if error else "success", "is_error": error,
             "duration_ms": 1, "duration_api_ms": 1, "num_turns": 1, "session_id": self.session, "result": answer,
             "total_cost_usd": 0.0, "usage": {"input_tokens": 3, "output_tokens": 2}})

    def until_interrupted(self) -> bool:
        for frame in map(json.loads, sys.stdin):
            if frame["type"] == "control_request" and self.control(frame) == "interrupt":
                note(what="interrupt")
                return True
        raise SystemExit(0)

    def tool(self, arguments: dict) -> str:
        """Hooks first, then the question, as Claude Code does."""
        call = f"t-{uuid.uuid4().hex[:6]}"
        self.message("assistant", {"type": "tool_use", "id": call, "name": "Bash", "input": arguments})
        said = [self.ask(subtype="hook_callback", callback_id=number, tool_use_id=call, input={
                    "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": arguments,
                    "session_id": self.session, "cwd": os.getcwd()})
                for matcher in self.hooks.get("PreToolUse") or [] for number in matcher["hookCallbackIds"]]
        refused = [s["hookSpecificOutput"] for s in said
                   if (s.get("hookSpecificOutput") or {}).get("permissionDecision") == "deny"]
        asked = {} if refused or not self.asks else self.ask(
            subtype="can_use_tool", tool_name="Bash", input=arguments, permission_suggestions=[], tool_use_id=call)
        outcome = "refused by a hook" if refused else {"allow": "allowed", "deny": "denied"}.get(
            asked.get("behavior"), "not asked")
        note(what="tool", hooks=len(said), outcome=outcome)
        say({"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": call, "content": outcome, "is_error": outcome != "allowed"}]},
            "parent_tool_use_id": None, "session_id": self.session})
        return outcome


def main() -> None:
    arguments = sys.argv[1:]
    if "--version" in arguments or "-v" in arguments:
        print("2.1.358 (Claude Code)")
    elif "--help" in arguments:
        print(HELP)
    elif arguments[:2] == ["auth", "status"]:
        print(json.dumps({"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "max"}))
    elif "--input-format" in arguments or "--input-format=stream-json" in arguments:
        started()
        Claude(arguments).run()
