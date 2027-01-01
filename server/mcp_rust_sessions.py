"""MCP sessions that the Rust server holds (docs/dev/rust/dot-4-dac-ta.md, section 5).

`mcp_client.SessionPool` uses these like its own sessions: same attributes, same errors. Finding npx, the environment, the
npx cache, sign-in and the texts stay in Python; the process or the HTTP client, and the last permission check before a
tool call, are in Rust. A session that Rust does not take runs in Python, decided before anything was sent.

Frames are `McpFrame` and `McpAnswer` of rust/crates/thinkos-types/src/line.rs. An answer
with `tools_changed` also says that the MCP server announced a new list of tools since the last one.
"""
from __future__ import annotations

import asyncio
import builtins
import os
from urllib.parse import urlsplit

import httpx

import mcp_client
import thinkos_line
from mcp_client import McpHttpError, McpHttpSession, McpStdioSession

_GRACE_S = 15              # the Rust server keeps the time of a request; this is for one that does not answer at all
_HTTP_SILENCE_S = 60       # the longest a server behind a URL may say nothing, as in McpHttpSession
_HTTP_WHOLE_S = 3600       # the Rust server gives up then, however alive the server looks (WHOLE_LIMIT in http.rs)
_CLOSE_WAIT_S = 30.0
_SESSION_ENDED = 0         # the id of a frame that answers no request: the process has ended by itself
# After these the pool sends a tool call again, so they may only mean that nothing went out.
_NOTHING_SENT = (httpx.ConnectError, httpx.ConnectTimeout, ConnectionError)


class Denied(Exception):
    """The last check said no. Nothing was sent."""


# What is wrong with one call only. Raised further, the pool would close the session with every other call on it.
# ValueError: arguments that do not fit on the line, or an answer that nobody can read.
_ONE_CALL = (Denied, ValueError)


def stays_in_python(spec) -> bool:
    """A personal Zalo account allows one socket, which the Zalo channel watches through the process itself."""
    words = [spec.get("command"), *(spec.get("args") or [])]
    return "zalo" in " ".join(str(w) for w in words).lower()


def _error(kind: str, message: str, sent: bool) -> Exception:
    """The error that the Python session would have raised: the pool and the texts go by its class."""
    if kind == "McpHttpError":
        return McpHttpError(message)
    cls = getattr(httpx, kind, None) or getattr(builtins, kind, None)
    if not (isinstance(cls, type) and issubclass(cls, (httpx.TransportError, OSError, RuntimeError, ValueError))):
        cls, message = RuntimeError, f"{kind}: {message}"
    error = cls(message)
    if sent and isinstance(error, _NOTHING_SENT):
        return RuntimeError(f"{kind}: {message} (connection lost)")
    return error


def _reply(answer: dict) -> dict:
    """An answer as the JSON-RPC reply it stands for, or its error."""
    outcome = answer.get("outcome")
    if outcome == "ok":
        return {"result": answer.get("result")}
    if outcome == "rpc_error":
        return {"error": answer.get("error")}
    if outcome == "denied":
        raise Denied(str(answer.get("why") or ""))
    raise _error(str(answer.get("kind") or "RuntimeError"), str(answer.get("message") or ""),
                 answer.get("sent") is not False)


def _call(name, arguments) -> dict:
    """The fields of a tool call, with the gate the hub has set for it (mcp_client, `SENT_GATE`)."""
    gate = mcp_client.SENT_GATE.get()
    if gate is mcp_client.UNSAID:
        raise Denied("lời gọi công cụ này chưa qua bước xét quyền của ThinkOS nên không được gửi đi.")
    return {"tool": name, "args": arguments or {}, "gate": gate}


class _Lane:
    """One line with its MCP session, shared by every call of the connection. One task reads the answers, which come in
    any order, and hands each to the call that waits for it."""

    def __init__(self, line):
        self.line = line
        self.ended = ""             # why the process behind it has left, once it has
        self._id = 0
        self._waiting = {}          # id -> the future of the call that waits
        self._reading = asyncio.ensure_future(self._read())

    @property
    def lost(self) -> bool:
        return bool(self.ended) or self._reading.done() or self.line.lost

    async def _read(self) -> None:
        try:
            while True:
                answer = await self.line.receive()
                if answer.get("id") == _SESSION_ENDED:
                    self.ended = str(answer.get("message") or "process chết")
                waiting = self._waiting.pop(answer.get("id"), None)     # None: its caller has left
                if waiting is not None and not waiting.done():
                    waiting.set_result(answer)
        except thinkos_line.LineLost:
            pass
        finally:
            for waiting in self._waiting.values():
                if not waiting.done():
                    waiting.set_exception(thinkos_line.LineLost())
            self._waiting.clear()

    async def ask(self, ask: str, limit: float, wait: float, **fields) -> dict:
        """The answer, as it came. LineLost when the line broke on the way, ConnectionError when nothing went out.

        A caller that leaves says so: what the Rust server has not sent stays unsent, and an HTTP request is dropped. A
        call that a stdio server already has runs on there, as a write that is under way should."""
        if self.lost:
            raise ConnectionError(self.ended or "mất kết nối với máy chủ ThinkOS, lời gọi chưa được gửi đi")
        self._id += 1
        number = self._id
        try:
            frame = thinkos_line.encode({"id": number, "ask": ask, "timeout_ms": int(limit * 1000), **fields})
        except ValueError as exc:
            raise ValueError("tham số có giá trị mà ThinkOS không chuyển đi nguyên vẹn được, lời gọi chưa được gửi đi "
                             f"({exc})") from None
        answer = self._waiting[number] = asyncio.get_running_loop().create_future()
        try:
            await self.line.send_line(frame)
            return await asyncio.wait_for(answer, wait)
        except asyncio.TimeoutError:
            raise TimeoutError(f"tool không phản hồi sau {wait:g}s") from None
        finally:
            if self._waiting.pop(number, None) is not None and not self.lost:
                self.line.post({"id": number, "ask": "cancel"})

    async def finish(self) -> None:
        """Returns once the Rust server has ended the process and everything it started, or after _CLOSE_WAIT_S."""
        self.line.say_goodbye()
        try:
            await asyncio.wait([self._reading], timeout=_CLOSE_WAIT_S)
        finally:
            self.close()

    def close(self) -> None:
        self.line.close()
        self._reading.cancel()


# "connection lost" is for once_ledger.py: it then notes the call as unknown, and a job that runs again does not repeat it.
_BROKEN_CALL = "mất kết nối với máy chủ ThinkOS giữa chừng (connection lost), không rõ yêu cầu đã tới nơi chưa"
_BROKEN = "mất kết nối với máy chủ ThinkOS trước khi gọi công cụ"


def _broken(ask) -> RuntimeError:
    return RuntimeError(_BROKEN_CALL if ask == "call_tool" else _BROKEN)


class RustStdioSession(McpStdioSession):
    """The handshake and the locks are the ones of McpStdioSession; only the process and its pipes are elsewhere."""

    _lane = None

    def alive(self):
        return not self._lane.lost if self._lane is not None else super().alive()

    async def _spawn(self, argv, env):
        self._lane = None
        line = await thinkos_line.open_line("mcp", {
            "transport": "stdio", "label": self.label, "program": str(argv[0]), "args": [str(a) for a in argv[1:]],
            "env": [[str(k), str(v)] for k, v in env.items()], "cwd": os.getcwd()})
        if line is None:
            return await super()._spawn(argv, env)
        if self._closed:            # while the line was being opened: nobody would close it again
            await line.finish(_CLOSE_WAIT_S)
            raise ConnectionError("phiên đã đóng")
        self._lane = _Lane(line)

    async def _rpc(self, method, params=None, notify=False, timeout=120):
        if self._lane is None:
            return await super()._rpc(method, params, notify=notify, timeout=timeout)
        if notify:
            return None             # notifications/initialized: part of `initialize` there
        if method == "tools/call":
            ask, fields = "call_tool", _call(params["name"], params["arguments"])
        else:
            ask, fields = ("initialize" if method == "initialize" else "list_tools"), {}
        try:
            answer = await self._lane.ask(ask, timeout, timeout + _GRACE_S, **fields)
        except thinkos_line.LineLost:
            raise _broken(ask) from None
        self.tools_changed = self.tools_changed or answer.get("tools_changed") is True
        return _reply(answer)

    async def call_tool(self, name, arguments):
        try:
            return await super().call_tool(name, arguments)
        except _ONE_CALL as exc:
            return f"ERROR: {exc}"

    async def _discard_process(self):
        if self._lane is None:
            return await super()._discard_process()
        await self._lane.finish()
        self._lane = None

    async def close(self):
        if self._lane is None:
            return await super().close()
        self._closed = True
        ending = mcp_client._ENDING.setdefault(self.key, set())
        ending.add(self)
        try:
            await self._lane.finish()
        finally:
            self._gone.set()
            ending.discard(self)
            if not ending and mcp_client._ENDING.get(self.key) is ending:
                mcp_client._ENDING.pop(self.key)


class RustHttpSession(McpHttpSession):
    """The handshake and its lock are the ones of McpHttpSession. All calls run side by side over one line, with one
    MCP session, as they do over one httpx client."""

    _lane = None

    def __init__(self, url, headers=None):
        super().__init__(url, headers)
        self._closed = False

    def _new_client(self):
        return None                 # only when the session stays in Python

    async def _open(self) -> bool:
        """False when the Rust server does not take the session."""
        if self._closed:
            raise ConnectionError("phiên đã đóng")
        if self._client is not None:
            return False
        if self._lane is not None and not self._lane.lost:
            return True
        line = await thinkos_line.open_line("mcp", {
            "transport": "http", "label": urlsplit(self.url).hostname or "", "url": self.url,
            "headers": [[str(k), str(v)] for k, v in self.base_headers.items()]})
        if self._closed:            # while the line was being opened: nobody would close it again
            if line is not None:
                line.close()
            raise ConnectionError("phiên đã đóng")
        if line is None:
            self._client = super()._new_client()
            return False
        self._lane, self._opened_with = _Lane(line), dict(self.base_headers)
        return True

    async def ensure_init(self):
        if self._lane is not None and self._lane.lost:
            self._init_done = False         # the next line starts with a handshake of its own
        await super().ensure_init()

    async def _rpc(self, method, params=None, notify=False, cho_lam_moi=True):
        # Only the handshake opens a line: a call without one would go out on a session nobody has greeted.
        in_rust = await self._open() if method == "initialize" else self._client is None
        if not in_rust:
            return await super()._rpc(method, params, notify=notify, cho_lam_moi=cho_lam_moi)
        if notify:
            return None                     # notifications/initialized: part of `initialize` there
        if method == "tools/call":
            ask, fields = "call_tool", _call(params["name"], params["arguments"])
        else:
            ask, fields = ("initialize" if method == "initialize" else "list_tools"), {}
        if self.base_headers != self._opened_with:
            fields["headers"] = [[str(k), str(v)] for k, v in self.base_headers.items()]
        try:
            answer = await self._lane.ask(ask, _HTTP_SILENCE_S, _HTTP_WHOLE_S + _GRACE_S, **fields)
        except thinkos_line.LineLost:
            raise _broken(ask) from None
        return _reply(answer)

    async def call_tool(self, name, arguments):
        try:
            return await super().call_tool(name, arguments)
        except _ONE_CALL as exc:
            return f"ERROR: {exc}"

    async def close(self):
        self._closed = True
        if self._lane is not None:
            self._lane.close()
        if self._client is not None:
            await super().close()
