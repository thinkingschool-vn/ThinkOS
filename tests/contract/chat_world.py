"""A server whose brain is the fake provider and whose connections are the fake MCP servers, and a page that talks to
it over /ws. The settings go in the way a user puts them in, except for one connection that is in place from the start."""
from __future__ import annotations

import json
import re
import secrets
import sys
import threading
import time
import uuid
from pathlib import Path

import httpx
import psutil
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect as ws_connect

import fake_stdio_mcp
from conftest import SESSION_COOKIE
from fake_mcp import FakeMcp
from fake_provider import MODELS, FakeProvider, Script
from harness import ServerProcess, remove_root, temp_root

WAIT_S = 30
PROVIDER = "openai-compat"
FULL, WATCH, NOTES, ODD = "banhang", "chixem", "google-keep", "la"      # the name in front of the tools of each connection
OWNER = {"username": "owner-contract", "password": secrets.token_urlsafe(16)}
# Frames of one turn that only the page which sent the message gets.
OWN_FRAMES = {"chat_ack", "steer_ack"}


def until(what, wait: float = WAIT_S, why: str = "what was waited for did not happen"):
    """The first true value of `what()`."""
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        found = what()
        if found:
            return found
        time.sleep(0.03)
    raise AssertionError(f"{why}, within {wait} s")


class Page:
    """One open dashboard. `frames` holds everything it was sent."""

    def __init__(self, world: "World"):
        self.frames, self._news = [], threading.Condition()
        url = "ws" + world.server.base_url[len("http"):] + "/ws"
        self._socket = ws_connect(url, additional_headers=world.cookie, open_timeout=WAIT_S, close_timeout=1, max_size=None)
        threading.Thread(target=self._read, daemon=True).start()
        self.hello = self.wait(lambda f: f["type"] == "hello")

    def __enter__(self) -> "Page":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def close(self) -> None:
        self._socket.close()

    def _read(self) -> None:
        try:
            for message in self._socket:
                with self._news:
                    self.frames.append(json.loads(message))
                    self._news.notify_all()
        except ConnectionClosed:
            pass

    def send(self, **frame) -> None:
        self._socket.send(json.dumps(frame))

    def say(self, chat: str, text: str) -> str:
        """Type a message into a chat. Gives the id a page waits for in `chat_ack`."""
        sent = uuid.uuid4().hex
        self.send(message=text, session_id=chat, brain="brain", client_msg_id=sent)
        return sent

    def wait(self, wanted, wait: float = WAIT_S) -> dict:
        deadline = time.monotonic() + wait
        with self._news:
            while True:
                found = next((frame for frame in self.frames if wanted(frame)), None)
                if found is not None:
                    return found
                if not self._news.wait(deadline - time.monotonic()):
                    raise AssertionError(f"not within {wait} s. Got: {[f['type'] for f in self.frames]}")

    def wait_for(self, kind: str, chat: str) -> dict:
        return self.wait(lambda f: f["type"] == kind and f.get("session_id") == chat)

    def turn(self, chat: str) -> list:
        """The frames of this chat so far."""
        with self._news:
            return [frame for frame in self.frames if frame.get("session_id") == chat]


def kinds(frames: list) -> list:
    """The types of the frames in order, several of one kind in a row as one."""
    out = []
    for frame in frames:
        if not out or out[-1] != frame["type"]:
            out.append(frame["type"])
    return out


def _stdio_connection(log: Path, flag: str, **fields) -> dict:
    return {"transport": "stdio", "url": "", "command": sys.executable, "args": [fake_stdio_mcp.__file__, str(log), flag],
            "headers": {}, "env": {}, "secrets": {}, "config": {}, "auth": "apikey", "enabled": True, "deny_tools": [],
            "is_default": True, **fields}


def _install_programs(notes: Path, odd: Path):
    """The Google Keep connection, with a fake program: its catalog entry says which tools are dangerous, and the
    dashboard itself would only accept the real program. And a connection with a level that no version knows, which Python
    takes for full."""
    def prepare(state: Path, _brains: Path) -> None:
        connections = [
            _stdio_connection(notes, "--keep", id="giulaighichu", connector_id=NOTES, label="Ghi chú", slug="ghi-chu",
                              perm="safe"),
            _stdio_connection(odd, "--odd", id="mucquyenla", connector_id="custom", label="Lạ", slug=ODD, perm="sieu-quyen")]
        (state / "mcp_servers.json").write_text(json.dumps({"version": 2, "connections": connections}), encoding="utf-8")
    return prepare


_MARK = re.compile(r"\[play-[0-9a-f]{10}]")


def _asks(body: dict, mark: str) -> bool:
    """Whether this turn is about `mark`. A turn is also told what was just said in other chats, before its own words."""
    return _MARK.findall(json.dumps(body.get("messages")))[-1:] == [mark]


class World:
    extra = {}          # further variables for the server

    def __init__(self):
        self.root = temp_root()
        self.provider, self.full, self.watch = FakeProvider(), FakeMcp(), FakeMcp(sse=True)
        self._notes_log, self._odd_log = self.root / "notes-calls.jsonl", self.root / "odd-calls.jsonl"
        self._process, self.server, self.owner, self.cookie = None, None, None, {}

    def __enter__(self) -> "World":
        try:
            self.start(_install_programs(self._notes_log, self._odd_log))
            self._settle_in()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_exc) -> None:
        self.kill()
        for fake in (self.provider, self.full, self.watch):
            fake.__exit__()
        remove_root(self.root)

    def start(self, prepare=None) -> None:
        self._process = self._new_process(prepare)
        self.server = self._process.start()
        # Windows may pick a port that a connection of a moment ago still holds: then try another.
        self.owner = self.server.client(transport=httpx.HTTPTransport(retries=5))
        step = "login" if prepare is None else "setup"
        answer = self.owner.post(f"/auth/{step}", data=OWNER)
        assert answer.status_code == 200, answer.text
        self.cookie = {"Cookie": f"{SESSION_COOKIE}={self.owner.cookies[SESSION_COOKIE]}"}

    def _new_process(self, prepare) -> ServerProcess:
        return ServerProcess(prepare=prepare, root=self.root, extra=self.extra)

    def kill(self) -> None:
        """The server ends without a chance to put anything in order."""
        if self.owner is not None:
            self.owner.close()
        if self._process is not None:
            self._process.stop()

    def _settle_in(self) -> None:
        self._post("/provider/openai-compat/connect", {"base": self.provider.url + "/v1", "key": "khoa-gia"})
        self._post("/provider/anthropic-compat/connect",
                   {"base": self.provider.url, "key": "khoa-gia", "models": list(MODELS)})
        self.think_with(PROVIDER)
        for name, mcp, perm in ((FULL, self.full, "full"), (WATCH, self.watch, "readonly")):
            self._post("/mcp/add", {"name": name, "url": mcp.url, "transport": "http", "perm": perm})

    def think_with(self, provider: str) -> None:
        main = {"main": {"provider": provider, "model": MODELS[0]}}
        answer = self.owner.post("/settings", data={"section": "model", "data": json.dumps(main)})
        assert answer.json().get("ok"), answer.text

    def _post(self, path: str, body: dict) -> None:
        answer = self.owner.post(path, json=body)
        assert answer.status_code == 200 and answer.json().get("ok"), (path, answer.text)

    def page(self) -> Page:
        return Page(self)

    def script(self, *answers) -> tuple:
        """(the script, words to put into the message that it answers). Only the tool loop gets its answers: a title or
        a summary made from the same message is asked for without tools."""
        mark = f"[play-{uuid.uuid4().hex[:10]}]"      # ASCII: it is looked for in the bytes of the request
        return self.provider.play(*answers, marker=mark, when=lambda body: bool(body.get("tools")) and _asks(body, mark)), mark

    def stored(self, chat: str) -> list:
        """[(role, content)] of a chat, as the dashboard reads it."""
        answer = self.owner.get(f"/sessions/{chat}/messages", params={"tools": 0})
        assert answer.status_code == 200, answer.text
        return [(message["role"], message["content"]) for message in answer.json()["messages"]]

    def noted(self) -> list:
        """[tool, arguments] of every call the stdio server got."""
        return _calls_in(self._notes_log)

    def odd_calls(self) -> list:
        """The same for the connection with the odd level."""
        return _calls_in(self._odd_log)

    def above_notes(self) -> list:
        """The command lines of the processes from the stdio server up to the server under test."""
        process, found = psutil.Process(int(Path(f"{self._notes_log}.pid").read_text("utf-8"))), []
        while process.pid != self.server.pid:
            process = process.parent()
            found.append(" ".join(process.cmdline()))
        return found


def _calls_in(log: Path) -> list:
    return [json.loads(line) for line in log.read_text("utf-8").splitlines()] if log.exists() else []


def new_chat() -> str:
    return uuid.uuid4().hex


def tool_results(script: Script) -> list:
    """What the model was told its calls returned, in the last request."""
    return [m["content"] for m in script.requests[-1].body["messages"] if m["role"] == "tool"]
