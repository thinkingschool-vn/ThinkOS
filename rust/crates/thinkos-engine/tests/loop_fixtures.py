"""Whole turns of the two Python loops against a scripted provider. Used by make_fixtures.py."""
import asyncio
import json
import os
import random
import re
import socket
import ssl
import struct
import sys
import types

import httpx

fixtures = sys.modules["__main__"]
engine, LANG = fixtures.engine, fixtures.LANG

LABEL = "Nhà Đá"
NETWORK = re.compile(r": (ReadError|RemoteProtocolError|ConnectError).*?( \(đã thử| \(retried|$)", re.S)
CALL_ID = re.compile(r"call_[0-9a-f]{12}")
EVENT_ID = re.compile(r'"event_id": "[0-9a-f]{32}"')


# ---------------------------------------------------------------- the provider
async def serve(replies, seen):
    """Answers request after request from the script. A reply: status, headers, pieces of the body, how it ends."""
    left = iter(replies)

    async def one(reader, writer):
        try:
            while True:
                head = await reader.readuntil(b"\r\n\r\n")
                headers = dict(line.split(": ", 1) for line in head.decode().split("\r\n")[1:] if ": " in line)
                headers = {key.lower(): value for key, value in headers.items()}
                body = await reader.readexactly(int(headers["content-length"]))
                seen.append([headers.get("anthropic-beta"), json.loads(body)])
                status, kind, extra, pieces, end = next(left)
                if end != "silent":
                    lines = [f"HTTP/1.1 {status} X", f"content-type: {kind}", "transfer-encoding: chunked",
                             *(f"{key}: {value}" for key, value in extra.items())]
                    writer.write(("\r\n".join(lines) + "\r\n\r\n").encode())
                    for piece in pieces:
                        raw = piece.encode()
                        writer.write(f"{len(raw):x}\r\n".encode() + raw + b"\r\n")
                        await writer.drain()
                if end != "ok":
                    await asyncio.sleep(0.05)   # what was written arrives before the cut
                    if end == "reset":
                        writer.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh", 1, 0))
                    return
                writer.write(b"0\r\n\r\n")
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()

    return await asyncio.start_server(one, "127.0.0.1", 0)


def split(rng, text):
    cuts = sorted(rng.randrange(len(text) + 1) for _ in range(rng.choice([0, 1, 4]))) if text else []
    return [text[a:b] for a, b in zip([0, *cuts], [*cuts, len(text)]) if a != b]


def sse(rng, events, end="[DONE]"):
    newline = rng.choice(["\n\n", "\r\n\r\n", "\n"])
    lines = []
    for event in events:
        if rng.random() < .1:
            lines.append(rng.choice([": keep-alive", "event: x", "data: {broken", "data: [1]", "data:"]))
        lines.append("data:" + rng.choice(["", " "]) + json.dumps(event, ensure_ascii=rng.random() < .5))
    if end:
        lines.append("data: " + end)
    return fixtures.mended(newline.join(lines) + rng.choice([newline, ""]))


STREAM = "text/event-stream; charset=utf-8"
SPEECH = ["Xin chào", " đơn", " 😀", "\n", " xong.", " \ud83d", "a"]
ARGS = ['{"q": "đơn"}', '{"b": 1, "a": [1.5, 1e20]}', "{}", "", "{hỏng", '{"q": "\\ud83d"}', "[1]"]


def usage(rng):
    return rng.choice([None, {"prompt_tokens": rng.randint(0, 99), "completion_tokens": rng.randint(0, 9)}, {"prompt_tokens": None}])


def cc_calls(rng):
    calls = []
    for i in range(rng.choice([1, 1, 2, 3])):
        call = {"id": rng.choice([f"c{i}", f"c{i}", f"c{i}", ""]), "type": "function",
                "function": {"name": rng.choice(["tra", "doc", "tra", "tra"]), "arguments": rng.choice(ARGS[:1] * 4 + ARGS)}}
        if rng.random() < .2:
            call["extra_content"] = {"google": {"thought_signature": "s"}}
        calls.append(call)
    return calls


def cc_stream(rng, kind):
    events, finish = [], "stop"
    if rng.random() < .3:
        events.append({"id": "r", "choices": [{"delta": {"role": "assistant", rng.choice(["reasoning", "reasoning_content"]): "nghĩ"}}]})
    if kind == "text" or rng.random() < .2:
        events += [{"id": "r", "choices": [{"index": 0, "delta": {"content": rng.choice(SPEECH)}}]} for _ in range(rng.randint(1, 4))]
    if kind == "calls":
        finish = "tool_calls"
        indexed = rng.random() < .7
        for i, call in enumerate(cc_calls(rng)):
            args, name = call["function"]["arguments"], call["function"]["name"]
            cut = rng.randint(0, len(args))
            first = {**call, "function": {"name": name, "arguments": args[:cut]}}
            second = {"function": {"arguments": args[cut:], **rng.choice([{}, {}, {"name": name}, {"name": "_x"}])}}
            if not indexed and rng.random() < .5 and call["id"]:
                second["id"] = call["id"]
            for piece in (first, second):
                if indexed:
                    piece["index"] = i
                events.append({"choices": [{"index": 0, "delta": {"tool_calls": [piece]}}]})
    if rng.random() < .1:
        events.append({"choices": [{"index": 1, "delta": {"content": "người khác"}}]})
    events.append({"choices": [{"index": 0, "delta": {}, "finish_reason": rng.choice([finish, finish, None, "length"])}]})
    use = usage(rng)
    events.append({"choices": [], **rng.choice([{"usage": use}, {"x_groq": {"usage": use}}])})
    if kind == "failed":
        events.insert(rng.randint(0, len(events)), {"error": rng.choice(
            [{"message": fixtures.words(rng, 2), "code": rng.choice([429, 503, "x"])}, "gãy", {"type": "overloaded_error", "x": 1.0}])})
    return events


def cc_whole(rng, kind):
    message = {"role": "assistant", "content": rng.choice([None, "", "Xin chào", "đ"])}
    if kind == "calls":
        message["tool_calls"] = cc_calls(rng)
    if rng.random() < .3:
        message["reasoning_content"] = "nghĩ"
    return {"id": "r", "choices": [{"message": message, "finish_reason": "stop"}], "usage": usage(rng)}


def claude_blocks(rng, kind):
    blocks = []
    if rng.random() < .4:
        blocks.append({"type": "thinking", "thinking": "nghĩ đã", "signature": "ký"})
    if kind == "text" or rng.random() < .3:
        blocks.append({"type": "text", "text": "".join(rng.choice(SPEECH) for _ in range(rng.randint(0, 3)))})
    if kind == "calls":
        for i in range(rng.choice([1, 1, 2])):
            blocks.append({"type": "tool_use", "id": f"t{i}", "name": rng.choice(["tra", "doc"]),
                           "input": rng.choice([{"q": "đơn"}, {"q": "đơn"}, {}, {"b": 1, "a": 2.0}])})
    return blocks


def claude_usage(rng):
    return {"input_tokens": rng.randint(0, 50), "output_tokens": rng.randint(0, 5),
            **rng.choice([{}, {"cache_read_input_tokens": 7, "cache_creation_input_tokens": None}])}


def claude_whole(rng, kind):
    stop = "tool_use" if kind == "calls" else "end_turn"
    return {"id": "m", "type": "message", "role": "assistant", "content": claude_blocks(rng, kind),
            "stop_reason": rng.choice([stop] * 9 + ["max_tokens"]), "usage": claude_usage(rng)}


def claude_stream(rng, kind):
    whole = claude_whole(rng, kind)
    events = [{"type": "message_start", "message": {"id": "m", "usage": whole["usage"]}}]
    for i, block in enumerate(whole["content"]):
        kind_of = block["type"]
        empty = {"text": {"text": ""}, "thinking": {"thinking": "", "signature": ""}, "tool_use": {"input": {}}}[kind_of]
        events.append({"type": "content_block_start", "index": i, "content_block": {**block, **empty}})
        if kind_of == "text":
            deltas = [{"type": "text_delta", "text": char} for char in block["text"]]
        elif kind_of == "thinking":
            deltas = [{"type": "thinking_delta", "thinking": block["thinking"]}, {"type": "signature_delta", "signature": "ký"}]
        else:
            raw = json.dumps(block["input"]) if rng.random() < .9 else "{hỏng"
            cut = rng.randint(0, len(raw))
            deltas = [{"type": "input_json_delta", "partial_json": part} for part in (raw[:cut], raw[cut:])]
        events += [{"type": "content_block_delta", "index": i, "delta": delta} for delta in deltas]
        events.append({"type": "content_block_stop", "index": i})
    events.append({"type": "message_delta", "delta": {"stop_reason": whole["stop_reason"]},
                   "usage": {"output_tokens": 3, "input_tokens": None}})
    if kind == "failed":
        events.insert(rng.randint(0, len(events)), {"type": "error", "error": {"type": rng.choice(
            ["overloaded_error", "rate_limit_error", "x"]), "message": "Overloaded đ"}})
    return events + [{"type": "message_stop"}]


REFUSALS = [
    (400, "stream is not supported"), (422, "stream_options: extra field"), (401, "invalid key"), (307, ""), (503, "high demand"),
    (429, "Rate limit reached on tokens per minute (TPM): Limit 12000, Used 8812, Requested 4701. Please try again in 0.1s"),
    (413, "Request too large on tokens per minute (TPM): Limit 12000, Requested 15447")]
OF_WIRE = {
    "cc": [(400, "service_tier is not allowed"), (400, "thinking mode needs reasoning_content"), (400, "tool_use_failed: bad"),
           (400, "failed_generation"), (400, "tool_choice: only required is allowed"), (422, "tool_choice")],
    "anthropic": [(400, "speed: unknown field"), (529, "Overloaded"), (400, "block_binding: unknown field"),
                  (400, "messages: thinking is bound to a different conversation"),
                  (400, "Invalid `signature` in thinking block"), (400, "thinking: unsupported")]}


def reply(rng, wire, streaming, kind=None):
    roll = 1 if kind else rng.random()
    if roll < .16:
        status, text = rng.choice(rng.choice([REFUSALS, OF_WIRE[wire]]))
        body = json.dumps({"error": {"message": text, "type": "invalid_request_error"}}) if rng.random() < .7 else text
        return [status, "application/json", rng.choice([{}, {}, {"retry-after": "3"}]), split(rng, body), "ok"]
    if roll < .165:
        return [200, "text/html", {}, rng.choice([[], ["<html>"], ["\n x"]]), "ok"]
    if roll < .175:
        return [200, "x", {}, [], "silent"]
    kind = kind or rng.choices(["text", "calls", "empty", "failed"], [1, 7, .2, .2])[0]
    if not streaming or rng.random() < .1:
        whole = (cc_whole if wire == "cc" else claude_whole)(rng, kind)
        return [200, "application/json", {}, split(rng, fixtures.mended(json.dumps(whole, ensure_ascii=rng.random() < .5))), "ok"]
    events = (cc_stream if wire == "cc" else claude_stream)(rng, kind)
    text = sse(rng, events, rng.choice(["[DONE]", ""]) if wire == "cc" else "")
    return [200, STREAM, {}, split(rng, text), rng.choices(["ok", "close", "reset"], [40, 1, 1])[0]]


# ---------------------------------------------------------------- one turn
TOOLS = [{"fn": "tra", "description": "Tra đơn", "schema": {"type": "object", "properties": {"q": {"type": "string"}}}},
         {"fn": "doc", "description": "", "schema": None}]


def scenario(rng, wire):
    job = {"wire": wire, "label": LABEL, "url": "", "headers": [["X-Api-Key", "k"]], "net": {}, "tools": [], "system": "", "extra": {},
           "stream": rng.random() < .8, "max_rounds": rng.choice([1, 6, 12, 25]), "budget_chars": rng.choice([0, 3000, 9000]),
           "repeat_refs": rng.random() < .8, "lang": rng.choice(["vi", "en"]), "observe": rng.random() < .3,
           "owner_turn": rng.random() < .5}
    history = [{"role": "user", "content": "hỏi trước"}, {"role": "assistant", "content": "đáp"}]
    if wire == "cc":
        job |= {"provider": LABEL, "model": "m-1", "required_tool": rng.choice([None, None, None, "required", "tra"]),
                "retry_empty_stream": rng.random() < .4}
        if rng.random() < .3:
            job["extra"] = {"reasoning_effort": "high", "service_tier": "fast"}
        elif rng.random() < .3:
            job |= {"extra": {"thinking": {"type": "enabled"}}, "thinking_fallback": {"thinking": {"type": "disabled"}}}
            history[1]["reasoning_content"] = "cũ"
            if job["required_tool"]:   # Python has settled this before the cut
                job |= {"extra": job["thinking_fallback"], "thinking_fallback": None}
        job["messages"] = [{"role": "system", "content": "Luật"}, *history, {"role": "user", "content": "đơn hôm nay?"}]
    else:
        job |= {"provider": rng.choice(["anthropic", "anthropic", "anthropic-compat"]), "system": rng.choice(["", "Luật"]),
                "model": rng.choice(["claude-opus-5", "claude-sonnet-4-6", ""]), "thinking_binding": True}
        history[1]["content"] = [{"type": "thinking", "thinking": "cũ", "signature": "s"}, {"type": "text", "text": "đáp"}]
        job["label"] = "Anthropic Compatible" if "compat" in job["provider"] else "Anthropic"
        job["messages"] = [*history, {"role": "user", "content": "đơn hôm nay?"}]
        if job["provider"] == "anthropic" and rng.random() < .4:
            job |= {"fast_headers": [["anthropic-beta", "fast-1"]], "fast_body": {"speed": "fast"}}
        job["reasoning"] = rng.choice(["off", "high"])
    streaming = job["stream"] and not job.get("required_tool")
    replies = [reply(rng, wire, streaming) for _ in range(80)]
    if rng.random() < .3:   # the model goes round in circles
        circle = [reply(rng, wire, streaming, "calls") for _ in range(rng.choice([1, 2, 3]))]
        replies[1:] = [circle[i % len(circle)] for i in range(79)]
    if rng.random() < .25:   # the same refusal again and again, until the loop finds a way around or gives up
        status, text = rng.choice(OF_WIRE[wire])
        times = rng.choice([1, 2, 3])
        replies[:times] = [[status, "application/json", {}, [json.dumps({"error": {"message": text}})], "ok"]] * times
    long = "đơn hàng " * 150
    results = [rng.choice(["ok", long, long, "x" * rng.choice([799, 2600, 5000])]) for _ in range(rng.choice([1, 2, 7]))]
    steers = [rng.choice(["", "", "", "\n\n[ThinkOS] nhắn thêm"]) for _ in range(10)]
    return job, replies, results, steers


class Told(set):
    """A memory of the process that says when it learns something."""

    def __init__(self, tell):
        super().__init__()
        self.tell = tell

    def add(self, name):
        super().add(name)
        self.tell(name)


def prepared(job, tools):
    """The parts of the job that Python computes before the cut."""
    if job["wire"] == "cc":
        job["tools"] = engine._mcp_to_openai_tools(tools)
        return
    job["extra"] = engine._anthropic_reasoning(job["model"], job["reasoning"])
    job["tools"] = [{"name": t["fn"], "description": t["description"] or t["fn"],
                     "input_schema": t["schema"] or {"type": "object", "properties": {}}} for t in tools]
    job["tools"][-1]["cache_control"] = {"type": "ephemeral"}


def patched(job, log, results, steers):
    """Stands in for everything around the loop."""
    def note(what, **about):
        log.append(["note", what, about])

    async def call(_route, name, args):
        log.append(["call", name or "", args])
        return results[(sum(entry[0] == "call" for entry in log) - 1) % len(results)]

    async def no_gate(*_a):
        return None

    async def no_sleep(_seconds):
        return None

    def steer():
        log.append(["steer"])
        return steers[(sum(entry[0] == "steer" for entry in log) - 1) % len(steers)]

    def limit(provider, model, fact):
        note("limit", provider=provider, model=model, kind=fact.kind, limit=fact.limit, requested=fact.requested,
             source=fact.source, used=fact.used, retry_after=fact.retry_after, raw=fact.raw)

    engine._call_tool_for_model = call
    engine.schedule_cancel_gateway = no_gate
    engine._schedule_tool_allowed = lambda *_a: True
    engine._tool_requirement = lambda *_a: job.get("required_tool")
    engine._jittered_backoff = lambda _n: 0
    engine.asyncio = types.SimpleNamespace(sleep=no_sleep, iscoroutine=asyncio.iscoroutine)
    engine.steer_inbox = types.SimpleNamespace(INBOX=types.SimpleNamespace(take_note_current=steer))
    engine.limit_learner.remember = limit
    engine.fast_mode.remember = lambda provider, state, reason="": note("fast", provider=provider, state=state, reason=reason)
    fast = (dict(job.get("fast_headers", [])), job.get("fast_body", {}))
    engine.fast_mode.anthropic_params = lambda *_a: fast
    engine._KHONG_STREAM_VONG = Told(lambda name: note("no_stream", provider=name))
    engine._THINKING_BINDING_OFF = Told(lambda name: note("binding_off", provider=name))
    engine.tool_result_reuse.repeat_refs_on = lambda: job["repeat_refs"]
    engine.tool_result_reuse.note_saving = lambda kind, tool, raw, sent: note(
        "saving", kind=kind, tool=tool, raw_chars=raw, sent_chars=sent)
    engine.anthropic_headers = lambda *_a: dict(job["headers"])
    os.environ.update(JAVIS_API_STREAM_TOOLS=str(int(job["stream"])), JAVIS_TOOL_LOOP_BUDGET_CHARS=str(job["budget_chars"]),
                      JAVIS_MAX_TOOL_ROUNDS=str(job["max_rounds"]), JAVIS_MAX_TOOL_ROUNDS_CODING=str(job["max_rounds"]))
    engine.TEAM_REQUEST_OBSERVER.set((lambda event: note("request", **event)) if job["observe"] else None)
    engine._PHIEN_CODING.set(job["owner_turn"])
    LANG.set(job["lang"])


def turn(job, url):
    messages = json.loads(json.dumps(job["messages"]))
    if job["wire"] == "cc":
        return engine._cc_tool_loop(url, dict(job["headers"]), job["model"], messages, TOOLS, {}, dict(job["extra"]), job["label"],
                                    thinking_fallback=job.get("thinking_fallback"),
                                    retry_empty_stream=job["retry_empty_stream"])
    engine.ANTHROPIC_URL = url
    engine.anthropic_compat_url = lambda: url
    if job["system"]:
        messages.insert(0, {"role": "system", "content": job["system"]})
    engine.vision_input = types.SimpleNamespace(to_anthropic=lambda content: content)
    return engine.anthropic_chat_with_mcp("k", job["model"], messages, job["reasoning"], TOOLS, {},
                                          compat="compat" in job["provider"])


async def play(job, replies, results, steers):
    log, seen = [], []
    patched(job, log, results, steers)
    server = await serve(replies, seen)
    url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/"
    async for event in turn(job, url):
        announced = event["type"] == "tool_call" and "input" in event
        if not announced and event["type"] != "meta":
            log.append(["event", event])
    server.close()
    return log, seen


def plain(log):
    """Without what differs from run to run or from one operating system to the next."""
    text = json.dumps(log, ensure_ascii=False)
    text = EVENT_ID.sub('"event_id": "#"', text)
    text = re.sub(r" <- StopIteration\(\d+\)", "", text)   # how the json module works inside tells nobody anything
    log = json.loads(text)
    for entry in log:
        if entry[0] == "event" and entry[1]["type"] == "error":
            entry[1]["content"] = NETWORK.sub(r": NETWORK\2", entry[1]["content"])
    return log


def small(requests):
    """Requests without what the one before already said: the history grows by a few messages a round."""
    out, last = [], [None, {"messages": []}]
    for beta, body in requests:
        messages, old = body["messages"], last[1]["messages"]
        same = next((i for i, (a, b) in enumerate(zip(messages, old)) if a != b), min(len(messages), len(old)))
        rest = {**body, "messages": None}
        out.append([beta, None if rest == {**last[1], "messages": None} and list(rest) == list(last[1]) else rest,
                    same, messages[same:]])
        last = [beta, body]
    return out


async def loops():
    out = {}
    # A client per request would read the root certificates every time, for a provider without TLS.
    context = ssl.create_default_context()
    httpx._transports.default.create_ssl_context = lambda **_k: context
    for wire in ("cc", "anthropic"):
        rng, cases = random.Random("loop " + wire), []
        for _ in range(320):
            job, replies, results, steers = scenario(rng, wire)
            prepared(job, TOOLS)
            log, seen = await asyncio.wait_for(play(dict(job), replies, results, steers), 60)
            if not seen:
                raise SystemExit("the scripted provider saw no request: this machine is busy, run me again")
            pool = []
            order = [pool.index(one) if one in pool else pool.append(one) or len(pool) - 1 for one in replies[:len(seen)]]
            cases.append({"job": job, "replies": pool, "order": order, "results": results, "steers": steers,
                          "log": plain(log), "requests": small(json.loads(CALL_ID.sub("call_#", json.dumps(seen))))})
        out[wire] = cases
    return out
