"""An AI provider for tests, on 127.0.0.1: OpenAI Chat Completions and Anthropic Messages, streamed or not.

A test hands it a script: what to answer to the first request, to the second, and so on. Every request is kept, so that
two engines given the same script can be compared by what they sent. `Say` is an answer by meaning, written in the format
the request asks for; `Reply` is an answer by bytes, for everything a well behaved provider does not do.
"""
from __future__ import annotations

import collections
import itertools
import json
import os
import socket
import struct
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GATE_WAIT_S = 30    # a gate nobody opens must not hang the run
MODELS = ("gia-lap-1", "gia-lap-2")
SSE, JSON = "text/event-stream; charset=utf-8", "application/json"
SCRIPT_OVER = "(the script is over)"
NO_SCRIPT = "ok"


def dumps(value) -> bytes:
    """As providers write it: characters as they are, except a lone surrogate, which only an escape can carry."""
    try:
        return json.dumps(value, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        return json.dumps(value).encode("ascii")


@dataclass(frozen=True)
class Reply:
    """`parts` go out one by one: bytes, a number of seconds to wait, or a threading.Event to wait for.

    `cut`: "before" hangs up without a word, "after" hangs up after the parts with the answer unfinished, "reset" does
    the same the hard way (TCP reset)."""
    parts: tuple = ()
    status: int = 200
    kind: str = JSON
    headers: tuple = ()
    cut: str = ""

    def split_every(self, size: int, pause: float = 0.0) -> "Reply":
        """The same bytes in packets of `size`, which cuts through lines and through characters."""
        whole = b"".join(self.parts)
        packets = [whole[i:i + size] for i in range(0, len(whole), size)]
        parts = [item for packet in packets for item in ((packet, pause) if pause else (packet,))]
        return Reply(tuple(parts), self.status, self.kind, self.headers, self.cut)

    def cut_after(self, count: int, how: str = "after") -> "Reply":
        return Reply(self.parts[:count], self.status, self.kind, self.headers, how)


HANG_UP = Reply(cut="before")


def error(status: int, body, **headers) -> Reply:
    """`body`: text as it is, or a value to send as JSON."""
    raw = body.encode("utf-8") if isinstance(body, str) else dumps(body)
    return Reply((raw,), status, headers=tuple((k.replace("_", "-"), str(v)) for k, v in headers.items()))


def openai_error(status: int, message: str, kind: str = "error", code=None, **headers) -> Reply:
    return error(status, {"error": {"message": message, "type": kind, "code": code}}, **headers)


def anthropic_error(status: int, message: str, kind: str = "invalid_request_error", **headers) -> Reply:
    return error(status, {"type": "error", "error": {"type": kind, "message": message}}, **headers)


def events(*items, done: bool = True, named: bool = False, kind: str = SSE) -> Reply:
    """A stream. An item is a value sent as `data: {...}`, or bytes sent as they are."""
    parts = []
    for item in items:
        if isinstance(item, bytes):
            parts.append(item)
            continue
        name = f"event: {item.get('type')}\n".encode() if named else b""
        parts.append(name + b"data: " + dumps(item) + b"\n\n")
    if done:
        parts.append(b"data: [DONE]\n\n")
    return Reply(tuple(parts), kind=kind)


def plain(value) -> Reply:
    return Reply((dumps(value),))


# ---- answers by meaning ----

@dataclass(frozen=True)
class Call:
    """A tool call. `args`: a dict, or a string sent as it is. `shape`: how a Chat Completions stream spells it."""
    name: str
    args: object = field(default_factory=dict)
    id: str = "c1"
    shape: str = "pieces"
    extra: dict = field(default_factory=dict)            # further keys of the call (Gemini's `extra_content`)
    function_extra: dict = field(default_factory=dict)

    @property
    def text(self) -> str:
        return self.args if isinstance(self.args, str) else json.dumps(self.args, ensure_ascii=False)


SHAPES = ("pieces", "whole", "no_index", "no_index_pieces", "dict_args", "no_id", "name_grows", "name_parts")


@dataclass(frozen=True)
class Say:
    """One answer of the model. `text`: a string, or the pieces it is streamed in."""
    text: object = ""
    calls: tuple = ()
    usage: tuple = (10, 3)
    thinking: str = ""
    signature: str = "sig=="
    finish: str | None = None
    reasoning_key: str = "reasoning_content"
    cache: tuple = (0, 0)      # Anthropic: tokens read from and written to its cache

    @property
    def pieces(self) -> list:
        return [self.text] if isinstance(self.text, str) else list(self.text)

    def reply(self, path: str, body: dict) -> Reply:
        if path.endswith("/messages"):
            return _anthropic_stream(self, body) if body.get("stream") else plain(anthropic_message(self, body))
        return _cc_stream(self, body) if body.get("stream") else plain(cc_message(self, body))


def _thirds(text: str) -> list:
    size = max(1, len(text) // 3 + 1)
    return [text[i:i + size] for i in range(0, len(text), size)] or [""]


def _cc_call(call: Call, arguments) -> dict:
    return {"id": call.id, "type": "function", **call.extra,
            "function": {"name": call.name, "arguments": arguments, **call.function_extra}}


def call_deltas(call: Call, index: int) -> list:
    """The `tool_calls` entries of a stream, one list of them for each chunk."""
    whole = {"index": index, **_cc_call(call, call.text)}
    unindexed = {k: v for k, v in whole.items() if k != "index"}
    if call.shape == "whole":
        return [whole]
    if call.shape == "no_index":
        return [unindexed]
    if call.shape == "dict_args":
        return [{"index": index, **_cc_call(call, call.args)}]
    if call.shape == "no_id":
        return [{k: v for k, v in whole.items() if k != "id"}]
    rest = [{"index": index, "function": {"arguments": part}} for part in _thirds(call.text)]
    first = {"index": index, **_cc_call(call, "")}
    if call.shape == "no_index_pieces":
        return [{k: v for k, v in part.items() if k != "index"} for part in [first, *rest]]
    if call.shape in ("name_grows", "name_parts"):
        half = len(call.name) // 2
        first["function"] = {**first["function"], "name": call.name[:half]}
        second = call.name if call.shape == "name_grows" else call.name[half:]
        return [first, {"index": index, "function": {"name": second}}, *rest]
    return [first, *rest]


def _chunk(delta: dict, finish=None, **more) -> dict:
    return {"id": "gen-1", "object": "chat.completion.chunk",
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}], **more}


def _cc_usage(say: Say) -> dict:
    return {"prompt_tokens": say.usage[0], "completion_tokens": say.usage[1]} if say.usage else {}


def _cc_stream(say: Say, body: dict) -> Reply:
    chunks = [_chunk({"role": "assistant"}, model=body.get("model"))]
    if say.thinking:
        chunks += [_chunk({say.reasoning_key: part}) for part in _thirds(say.thinking)]
    chunks += [_chunk({"content": piece}) for piece in say.pieces if piece]
    for index, call in enumerate(say.calls):
        chunks += [_chunk({"tool_calls": [delta]}) for delta in call_deltas(call, index)]
    chunks.append(_chunk({}, say.finish or ("tool_calls" if say.calls else "stop")))
    if say.usage:
        chunks.append({"id": "gen-1", "choices": [], "usage": _cc_usage(say)})
    return events(*chunks)


def cc_message(say: Say, body: dict) -> dict:
    message = {"role": "assistant", "content": "".join(say.pieces) or None}
    if say.thinking:
        message[say.reasoning_key] = say.thinking
    if say.calls:
        message["tool_calls"] = [_cc_call(call, call.text) for call in say.calls]
    finish = say.finish or ("tool_calls" if say.calls else "stop")
    return {"id": "gen-1", "model": body.get("model"), "usage": _cc_usage(say),
            "choices": [{"index": 0, "message": message, "finish_reason": finish}]}


def _input_of(call: Call) -> dict:
    return call.args if isinstance(call.args, dict) else {}


def _anthropic_usage(say: Say) -> dict:
    read, written = say.cache
    return {"input_tokens": say.usage[0], "cache_read_input_tokens": read, "cache_creation_input_tokens": written}


def anthropic_message(say: Say, body: dict) -> dict:
    content = []
    if say.thinking:
        content.append({"type": "thinking", "thinking": say.thinking, "signature": say.signature})
    if "".join(say.pieces):
        content.append({"type": "text", "text": "".join(say.pieces)})
    content += [{"type": "tool_use", "id": call.id, "name": call.name, "input": _input_of(call)} for call in say.calls]
    return {"id": "msg-1", "type": "message", "role": "assistant", "model": body.get("model"), "content": content,
            "stop_reason": say.finish or ("tool_use" if say.calls else "end_turn"),
            "usage": {**_anthropic_usage(say), "output_tokens": say.usage[1]}}


def _anthropic_stream(say: Say, body: dict) -> Reply:
    out = [{"type": "message_start", "message": {"id": "msg-1", "type": "message", "role": "assistant", "content": [],
                                                 "model": body.get("model"), "usage": _anthropic_usage(say)}},
           {"type": "ping"}]
    index = itertools.count()

    def block(start: dict, deltas: list) -> None:
        at = next(index)
        out.append({"type": "content_block_start", "index": at, "content_block": start})
        out.extend({"type": "content_block_delta", "index": at, "delta": delta} for delta in deltas)
        out.append({"type": "content_block_stop", "index": at})

    if say.thinking:
        block({"type": "thinking", "thinking": "", "signature": ""},
              [*({"type": "thinking_delta", "thinking": part} for part in _thirds(say.thinking)),
               {"type": "signature_delta", "signature": say.signature}])
    if "".join(say.pieces):
        block({"type": "text", "text": ""}, [{"type": "text_delta", "text": piece} for piece in say.pieces if piece])
    for call in say.calls:
        block({"type": "tool_use", "id": call.id, "name": call.name, "input": {}},
              [{"type": "input_json_delta", "partial_json": part} for part in _thirds(call.text)])
    stop = say.finish or ("tool_use" if say.calls else "end_turn")
    out.append({"type": "message_delta", "delta": {"stop_reason": stop}, "usage": {"output_tokens": say.usage[1]}})
    out.append({"type": "message_stop"})
    return events(*out, done=False, named=True)


# ---- the server ----

@dataclass
class Request:
    """What a caller sent. `hung_up`: it left before the answer was out. `raw`: the body as text."""
    path: str
    headers: dict
    body: object
    raw: str
    at: float
    hung_up: bool = False


class Script:
    """The answers for the requests that carry `marker` (ASCII), in order. An answer may also be a function of the request."""

    def __init__(self, marker: str, answers, when=None):
        self.marker, self._answers, self._when = marker, collections.deque(answers), when
        self.requests = []

    def takes(self, request: Request) -> bool:
        return self.marker in request.raw and (self._when is None or self._when(request.body))

    def next(self):
        return self._answers.popleft() if self._answers else Say(SCRIPT_OVER)

    @property
    def left(self) -> int:
        return len(self._answers)


class _QuietServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass    # a caller that hangs up is part of the tests


class FakeProvider:
    """Use as a context manager. `url` is the address without a path."""

    def __init__(self):
        self.requests, self._scripts, self._lock = [], [], threading.Lock()
        self.reads_up_to = 0        # a longer request is answered by its head and never read
        self._http = _QuietServer(("127.0.0.1", 0), _handler(self))
        self.url = f"http://127.0.0.1:{self._http.server_address[1]}"
        threading.Thread(target=self._http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def __enter__(self) -> "FakeProvider":
        return self

    def __exit__(self, *_exc) -> None:
        self._http.shutdown()
        self._http.server_close()

    def play(self, *answers, marker: str = "", when=None) -> Script:
        """A further script. The latest one that takes a request answers it."""
        script = Script(marker, answers, when)
        with self._lock:
            self._scripts.insert(0, script)
        return script

    def clear(self) -> None:
        with self._lock:
            self.requests, self._scripts = [], []

    def take(self, request: Request):
        with self._lock:
            self.requests.append(request)
            script = next((s for s in self._scripts if s.takes(request)), None)
            if script is None:
                return Say(NO_SCRIPT)
            script.requests.append(request)
            return script.next()


def _handler(provider: FakeProvider):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        disable_nagle_algorithm = True

        def log_message(self, *_args):
            pass

        def do_GET(self):
            listing = {"object": "list", "data": [{"id": name, "object": "model"} for name in MODELS]}
            send_reply(self, plain(listing) if self.path.endswith("/models") else error(404, "not here"))

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            unread = 0 < provider.reads_up_to < size
            self.close_connection = self.close_connection or unread
            raw = "" if unread else self.rfile.read(size).decode("utf-8", "replace")
            try:
                body = json.loads(raw)
            except ValueError:
                body = None
            request = Request(self.path, {k.lower(): v for k, v in self.headers.items()}, body, raw, time.monotonic())
            answer = provider.take(request)
            if callable(answer):
                answer = answer(request)
            if isinstance(answer, Say):
                answer = answer.reply(self.path.split("?")[0], body or {})
            request.hung_up = not send_reply(self, answer)
            if unread:
                time.sleep(0.05)    # closing throws away what the caller has not read yet

    return Handler


def send_reply(handler: BaseHTTPRequestHandler, reply: Reply) -> bool:
    """False when the caller had gone."""
    try:
        if reply.cut == "before":
            handler.close_connection = True
            return True
        handler.send_response(reply.status)
        handler.send_header("Content-Type", reply.kind)
        handler.send_header("Transfer-Encoding", "chunked")
        for name, value in reply.headers:
            handler.send_header(name, value)
        handler.end_headers()
        for part in reply.parts:
            if isinstance(part, threading.Event):
                part.wait(GATE_WAIT_S)
            elif isinstance(part, (int, float)):
                time.sleep(part)
            elif part:
                handler.wfile.write(b"%x\r\n%s\r\n" % (len(part), part))
        if reply.cut:
            handler.close_connection = True
            if reply.cut == "reset":
                time.sleep(0.05)    # a reset throws away what the other side has not read yet
                linger = struct.pack("hh" if os.name == "nt" else "ii", 1, 0)
                handler.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
                socket.close(handler.connection.detach())
        else:
            handler.wfile.write(b"0\r\n\r\n")
        return True
    except OSError:
        handler.close_connection = True
        return False
