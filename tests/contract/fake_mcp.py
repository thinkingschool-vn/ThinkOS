"""A streamable HTTP MCP server for tests. Its tools and its stdio twin are in fake_stdio_mcp.py."""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler

from fake_provider import SSE, Reply, _QuietServer, error, plain, send_reply
from fake_stdio_mcp import TOOLS, answer_to

SESSION = "phien-{}"


class FakeMcp:
    """`calls`: every tools/call that arrived, as (tool, arguments). `gates[tool]`: an Event the answer of that tool
    waits for; `started[tool]` is set when the call is in. `results[tool]` replaces its text.

    `sse`: answer as an event stream. `forget_session`: refuse the running session once, as a restarted server does."""

    def __init__(self, sse: bool = False, tools=TOOLS):
        self.tools, self.sse = tools, sse
        self.calls, self.requests, self.results, self.gates = [], [], {}, {}
        self.started = {tool["name"]: threading.Event() for tool in tools}
        self.broken = {}            # tool -> Reply sent instead of an answer
        self._session, self._lock = 0, threading.Lock()
        self._http = _QuietServer(("127.0.0.1", 0), _handler(self))
        self.url = f"http://127.0.0.1:{self._http.server_address[1]}/mcp"
        threading.Thread(target=self._http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def __enter__(self) -> "FakeMcp":
        return self

    def __exit__(self, *_exc) -> None:
        for gate in self.gates.values():
            gate.set()
        self._http.shutdown()
        self._http.server_close()

    def forget_session(self) -> None:
        with self._lock:
            self._session += 1

    def named(self, tool: str) -> list:
        return [args for name, args in list(self.calls) if name == tool]

    def reply(self, message: dict, session: str | None) -> Reply:
        method, params = message.get("method"), message.get("params") or {}
        current = SESSION.format(self._session)
        if method == "initialize":
            return self._answer(message, answer_to(message, self.tools), ("Mcp-Session-Id", current))
        if session != current:
            return error(404, {"jsonrpc": "2.0", "id": message.get("id"),
                               "error": {"code": -32001, "message": "Session not found"}})
        if "id" not in message:
            return Reply(status=202)
        if method == "tools/call":
            tool = params.get("name")
            with self._lock:
                self.calls.append((tool, params.get("arguments")))
            if tool in self.started:
                self.started[tool].set()
            if tool in self.gates:
                self.gates[tool].wait(30)
            if tool in self.broken:
                return self.broken[tool]
        return self._answer(message, answer_to(message, self.tools, self.results))

    def _answer(self, message: dict, answer: dict, *headers) -> Reply:
        if not self.sse:
            return Reply(plain(answer).parts, headers=headers)
        notice = {"jsonrpc": "2.0", "method": "notifications/message", "params": {"level": "info", "data": "working"}}
        lines = b"".join(b"event: message\ndata: " + json.dumps(item).encode() + b"\n\n" for item in (notice, answer))
        return Reply((lines,), kind=SSE, headers=headers)


def _handler(server: FakeMcp):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        disable_nagle_algorithm = True

        def log_message(self, *_args):
            pass

        def do_GET(self):
            send_reply(self, error(405, "no stream here"))

        def do_DELETE(self):
            send_reply(self, Reply(status=200))

        def do_POST(self):
            message = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
            server.requests.append({"at": time.monotonic(), "method": message.get("method"),
                                    "headers": {k.lower(): v for k, v in self.headers.items()}})
            send_reply(self, server.reply(message, self.headers.get("Mcp-Session-Id")))

    return Handler
