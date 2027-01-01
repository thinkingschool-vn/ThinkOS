"""An API turn reports what each model round used, and a meter can stop it between rounds.

    python tests/run.py round_meter     (no network: the fake provider runs on localhost)
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-meter-")
os.environ.pop("JAVIS_API_STREAM_TOOLS", None)

import engine  # noqa: E402
import round_meter  # noqa: E402
import thinkos_line  # noqa: E402

fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        fails.append(name)


SEEN = []   # request bodies received
PLAN = []   # one reply per request: (content_type, body bytes)


def as_json(obj):
    return "application/json", json.dumps(obj).encode()


def as_sse(events):
    raw = b"".join(b"data: " + json.dumps(e).encode() + b"\n\n" for e in events)
    return "text/event-stream", raw + b"data: [DONE]\n\n"


class _Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        SEEN.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        reply = PLAN.pop(0) if PLAN else as_json({})
        if isinstance(reply, _Held):
            return reply.send(self)
        status, ctype, raw = reply if len(reply) == 3 else (200, *reply)
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


_srv = ThreadingHTTPServer(("127.0.0.1", 0), _Fake)
threading.Thread(target=_srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{_srv.server_address[1]}"
engine.OPENAI_URL = BASE + "/v1/chat/completions"
engine.ollama_local_url = lambda: BASE + "/ollama/v1/chat/completions"
engine.ANTHROPIC_URL = BASE + "/v1/messages"
engine.GROQ_URL = BASE + "/groq/v1/chat/completions"
engine.OPENROUTER_URL = BASE + "/or/v1/chat/completions"

TOOLS = [{"fn": "look_up", "server": "javis", "name": "look_up", "description": "look up",
          "schema": {"type": "object", "properties": {"id": {"type": "string"}}}}]
CALLS = []


async def _call(args):
    CALLS.append(args.get("id"))
    return "found"


ROUTE = {"look_up": {"call": _call}}
ASK = [{"role": "user", "content": "hello there"}]


def cc_round(text="", tool=None, tin=100, tout=10):
    msg = {"role": "assistant", "content": text}
    if tool:
        msg["tool_calls"] = [{"id": tool, "type": "function",
                              "function": {"name": "look_up", "arguments": json.dumps({"id": tool})}}]
    return as_json({"choices": [{"message": msg}], "usage": {"prompt_tokens": tin, "completion_tokens": tout}})


def an_round(text="", tool=None, tin=100, tout=10):
    blocks = [{"type": "text", "text": text}] if text else []
    if tool:
        blocks.append({"type": "tool_use", "id": tool, "name": "look_up", "input": {"id": tool}})
    return as_json({"content": blocks, "stop_reason": "tool_use" if tool else "end_turn",
                    "usage": {"input_tokens": tin, "output_tokens": tout}})


def cc_streamed_tool_round():
    call = {"index": 0, "id": "t1", "type": "function",
            "function": {"name": "look_up", "arguments": json.dumps({"id": "t1"})}}
    return as_sse([{"choices": [{"index": 0, "delta": d}]}
                   for d in ({"content": "look"}, {"content": "ing"}, {"tool_calls": [call]})]
                  + [{"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 10}}])


def an_streamed_tool_round():
    def delta(index, **d):
        return {"type": "content_block_delta", "index": index, "delta": d}

    return as_sse([
        {"type": "message_start", "message": {"usage": {"input_tokens": 100}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        delta(0, type="text_delta", text="look"), delta(0, type="text_delta", text="ing"),
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1,
         "content_block": {"type": "tool_use", "id": "t1", "name": "look_up", "input": {}}},
        delta(1, type="input_json_delta", partial_json=json.dumps({"id": "t1"})),
        {"type": "content_block_stop", "index": 1},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 10}},
        {"type": "message_stop"}])


STREAMED = {"openai": cc_streamed_tool_round, "anthropic": an_streamed_tool_round}

LOOPS = {
    "openai": (cc_round, lambda: engine.openai_chat_with_mcp("k", "gpt-test", ASK, "off", TOOLS, ROUTE)),
    "anthropic": (an_round,
                  lambda: engine.anthropic_chat_with_mcp("k", "claude-test", ASK, "off", TOOLS, ROUTE)),
}


async def turn(run, replies, meter=None):
    PLAN[:] = replies
    SEEN.clear()
    CALLS.clear()
    token = round_meter.bind(meter) if meter else None
    try:
        return [ev async for ev in run()]
    finally:
        if token is not None:
            round_meter.reset(token)


def usages(evs):
    return [(e["input"], e["output"]) for e in evs if e["type"] == "usage"]


def texts(evs):
    return [e["content"] for e in evs if e["type"] == "text"]


def kinds(evs):
    return [e["type"] for e in evs]


def meter(heard, stop_at=0, why="Daily limit reached"):
    def fn(tin, tout):
        heard.append((tin, tout))
        return why if len(heard) == stop_at else ""
    return fn


def three(make):
    return [make(tool="t1"), make(text="looking", tool="t2"), make(text="done")]


def broken(tin, tout):
    raise RuntimeError("ledger is gone")


async def both_loops():
    for name, (make, run) in LOOPS.items():
        evs = await turn(run, three(make))
        check(f"{name}: no meter, one usage event with the whole turn", usages(evs) == [(300, 30)], usages(evs))
        check(f"{name}: no meter, both tools run", CALLS == ["t1", "t2"] and texts(evs) == ["done"], CALLS)

        heard = []
        evs = await turn(run, three(make), meter(heard))
        check(f"{name}: the meter hears every round", heard == [(100, 10)] * 3, heard)
        check(f"{name}: nothing is reported twice", usages(evs) == [], usages(evs))
        check(f"{name}: a meter that never stops changes nothing else",
              CALLS == ["t1", "t2"] and texts(evs) == ["done"] and "spend_stop" not in kinds(evs), kinds(evs))

        evs = await turn(run, three(make), meter([], stop_at=2))
        check(f"{name}: stops before that round's tools run", CALLS == ["t1"], CALLS)
        check(f"{name}: says why, and never asks the model again",
              evs[-1] == {"type": "spend_stop", "content": "Daily limit reached"} and len(SEEN) == 2,
              (evs[-1], len(SEEN)))
        check(f"{name}: the text of the stopped round is still given", texts(evs) == ["looking"], texts(evs))
        check(f"{name}: a stopped turn reports no usage of its own", usages(evs) == [], usages(evs))

        evs = await turn(run, three(make), meter([], stop_at=3))
        check(f"{name}: a finished answer is still given",
              texts(evs) == ["done"] and "spend_stop" not in kinds(evs), kinds(evs))

        evs = await turn(run, [STREAMED[name]()], meter([], stop_at=1))
        shown = [e for e in evs if e["type"] == "text"]
        check(f"{name}: streamed text of a stopped round is marked as already shown",
              "".join(e["content"] for e in evs if e["type"] == "delta") == "looking"
              and shown == [{"type": "text", "content": "looking", "streamed": True}]
              and evs[-1]["type"] == "spend_stop" and CALLS == [], (kinds(evs), shown))

        # A gateway that sends no `usage`: another turn may still have used the limit up.
        heard = []
        evs = await turn(run, [make(tool="t1", tin=0, tout=0), make(text="done")], meter(heard))
        sent, call = len(json.dumps(SEEN[0], ensure_ascii=False)) / 4, len(json.dumps({"id": "t1"})) / 4
        check(f"{name}: a round without usage is noted as an estimate",
              len(heard) == 2 and abs(heard[0][0] - sent) < 30 and call <= heard[0][1] < call + 1
              and heard[1] == (100, 10), (heard, sent))
        evs = await turn(run, [make(tool="t1", tin=0, tout=0), make(text="done")], meter([], stop_at=1))
        check(f"{name}: a round without usage can stop the turn",
              CALLS == [] and evs[-1]["type"] == "spend_stop" and len(SEEN) == 1, (kinds(evs), CALLS))

        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            evs = await turn(run, three(make), broken)
        check(f"{name}: a meter that fails stops the turn",
              CALLS == [] and evs[-1]["type"] == "spend_stop" and bool(evs[-1]["content"]), evs[-1])
        check(f"{name}: and says so on stderr",
              "[round meter] RuntimeError: ledger is gone" in errors.getvalue(), errors.getvalue())

        if name == "openai":   # only this loop asks again when a required tool is ignored
            real_requirement = engine._tool_requirement
            engine._tool_requirement = lambda *a: "required"
            try:
                evs = await turn(run, [make(text="no tool"), make(text="again")], meter([], stop_at=1))
            finally:
                engine._tool_requirement = real_requirement
            check("openai: a rejected answer is not asked again past the limit",
                  kinds(evs)[-1] == "spend_stop" and len(SEEN) == 1 and texts(evs) == [], (kinds(evs), len(SEEN)))


async def tools_run_without_the_meter():
    """A tool may call a model of its own: its price is another, and it is recorded on its own path."""
    inside, later, in_meter, spawned = [], [], [], []
    turn_over = asyncio.Event()

    async def afterwards():
        await turn_over.wait()
        later.append(round_meter.active())

    async def tool(args):
        inside.append(round_meter.active())
        spawned.append(asyncio.get_running_loop().create_task(afterwards()))
        return "found"

    def watch(tin, tout):
        in_meter.append(round_meter.active())
        return ""

    async def finish():
        turn_over.set()
        await asyncio.gather(*spawned)
        turn_over.clear()

    real_route = dict(ROUTE)
    ROUTE["look_up"] = {"call": tool}
    try:
        for name, (make, run) in LOOPS.items():
            for seen in (inside, later, in_meter, spawned):
                seen.clear()
            await turn(run, three(make), watch)
            await finish()
            check(f"{name}: no meter inside a tool", inside == [False, False], inside)
            check(f"{name}: no meter in a task the tool started", later == [False, False], later)
            check(f"{name}: the meter is back for the next round", in_meter == [True] * 3, in_meter)

        # The Chat Completions loop also runs the schedule tool itself, before the first round.
        make, run = LOOPS["openai"]
        real = engine._tool_requirement, engine._schedule_read_request, engine.schedule_cancel_gateway

        async def gateway(*a):
            inside.append(round_meter.active())

        inside.clear()
        ROUTE["javis_schedule"] = {"call": tool}
        engine._tool_requirement = lambda *a: "javis_schedule"
        engine._schedule_read_request = lambda *a: True
        engine.schedule_cancel_gateway = gateway
        try:
            await turn(run, [make(text="done")], watch)
        finally:
            engine._tool_requirement, engine._schedule_read_request, engine.schedule_cancel_gateway = real
        await finish()
        check("openai: nor in the schedule gate and read run ahead of the rounds", inside == [False, False], inside)
    finally:
        ROUTE.clear()
        ROUTE.update(real_route)


async def ollama_empty_retry():
    def run():
        return engine.ollama_local_chat_with_mcp("k", "llama-test", ASK, "off", TOOLS, ROUTE)

    empty = as_sse([{"choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": "stop"}]},
                    {"choices": [], "usage": {"prompt_tokens": 40, "completion_tokens": 1}}])
    evs = await turn(run, [empty, cc_round(text="done")])
    check("ollama: no meter, the empty try is added to the turn", usages(evs) == [(140, 11)], usages(evs))

    heard = []
    evs = await turn(run, [empty, cc_round(text="done")], meter(heard))
    check("ollama: the meter hears the empty try too", heard == [(40, 1), (100, 10)], heard)
    check("ollama: nothing is reported twice", usages(evs) == [] and texts(evs) == ["done"], usages(evs))

    evs = await turn(run, [empty, cc_round(text="done")], meter([], stop_at=1))
    check("ollama: no retry past the limit", kinds(evs)[-1] == "spend_stop" and len(SEEN) == 1,
          (kinds(evs), len(SEEN)))


class _Held:
    """A reply that sends its bytes and then keeps the connection open, as a provider still writing does. `after`
    "drop" cuts the connection instead."""

    def __init__(self, raw=None, after="hold"):
        self.raw, self.after = raw, after

    def send(self, handler):
        if self.raw is None:
            ARRIVED.set()
            RELEASE.wait(10)
            return
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream")
        if self.after == "drop":
            handler.send_header("Content-Length", str(len(self.raw) + 1000))
        handler.end_headers()
        handler.wfile.write(self.raw)
        handler.wfile.flush()
        if self.after == "hold":
            RELEASE.wait(10)


ARRIVED, RELEASE = threading.Event(), threading.Event()
LONG = "x" * 4000


def partial(name, usage=False, think=""):
    """The start of a streamed answer: its text has arrived, its end has not."""
    if name == "openai":
        events = [{"choices": [{"index": 0, "delta": {"reasoning_content": think, "reasoning": think}}]}] if think else []
        events.append({"choices": [{"index": 0, "delta": {"content": LONG}}]})
        if usage:
            events.append({"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 10}})
    else:
        events = [{"type": "message_start", "message": {"usage": {"input_tokens": 70, "output_tokens": 1}}}]
        if think:
            events.append({"type": "content_block_delta", "index": 0,
                           "delta": {"type": "thinking_delta", "thinking": think}})
        events.append({"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": LONG}})
        if usage:
            events.append({"type": "message_delta", "delta": {}, "usage": {"output_tokens": 10}})
    return b"".join(b"data: " + json.dumps(e).encode() + b"\n\n" for e in events)


async def stopped(run, reply, how, on_delta=True):
    """One metered turn that ends early: what the meter heard once it is taken off."""
    heard = []
    PLAN[:] = [reply]
    SEEN.clear()
    ARRIVED.clear()
    RELEASE.clear()
    here = asyncio.Event()

    async def one():
        token = round_meter.bind(meter(heard))
        gen = run()
        try:
            async for ev in gen:
                if ev["type"] in ("delta", "text"):
                    here.set()
                    if how == "close":
                        break
        finally:
            await gen.aclose()
            round_meter.reset(token)

    task = asyncio.create_task(one())
    if how == "cancel":
        if on_delta:
            await asyncio.wait_for(here.wait(), 10)
            await asyncio.sleep(0.2)          # whatever follows the text in the same reply is read too
        else:
            await asyncio.to_thread(ARRIVED.wait, 10)
        task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    RELEASE.set()
    return heard


async def rounds_that_do_not_end():
    plain = {"openai": lambda: engine.groq_stream("k", "llama-test", ASK, "off"),
             "anthropic": lambda: engine.anthropic_stream("k", "claude-test", ASK, "off"),
             "openrouter": lambda: engine.openrouter_stream("k", "m/x", ASK, "off")}
    ways = [(name, name, run) for name, (_make, run) in LOOPS.items()]
    ways += [(f"{name} without tools", "anthropic" if name == "anthropic" else "openai", run)
             for name, run in plain.items()]
    for name, shape, run in ways:
        for how in ("cancel", "close"):
            heard = await stopped(run, _Held(partial(shape)), how)
            tin = 70 if shape == "anthropic" else len(json.dumps(SEEN[0], ensure_ascii=False)) / 4
            check(f"{name}: {how} after the text is noted once, as an estimate",
                  len(heard) == 1 and abs(heard[0][0] - tin) < 30 and heard[0][1] == 1000, (heard, tin))
        heard = await stopped(run, _Held(partial(shape, think="y" * 400)), "cancel")
        check(f"{name}: the thinking is in the estimate, once", [h[1] for h in heard] == [1100], heard)
        heard = await stopped(run, _Held(partial(shape, usage=True)), "cancel")
        check(f"{name}: real numbers that arrived win over the estimate",
              heard == [(70 if shape == "anthropic" else 100, 10)], heard)
        heard = await stopped(run, _Held(), "cancel", on_delta=False)
        check(f"{name}: stopped before the first byte counts what was sent",
              len(heard) == 1 and heard[0][0] > 0 and heard[0][1] == 0, heard)
        heard = []
        await turn(run, [_Held(partial(shape), after="drop")], meter(heard))
        check(f"{name}: an answer cut by the network is noted once", len(heard) == 1 and heard[0][1] == 1000, heard)
        heard = []
        evs = await turn(run, [(400, "application/json", b'{"error": {"message": "bad request"}}')], meter(heard))
        check(f"{name}: a refused request costs nothing", heard == [] and "error" in kinds(evs), (heard, kinds(evs)))
        evs = await turn(run, [_Held(partial(shape, usage=True), after="end")])
        check(f"{name}: without a meter the usage event is as before",
              usages(evs) == [(70 if shape == "anthropic" else 100, 10)], usages(evs))
        heard = []
        evs = await turn(run, [_Held(partial(shape, usage=True), after="end")], meter(heard))
        check(f"{name}: a finished answer is noted with its real numbers, once",
              heard == [(70 if shape == "anthropic" else 100, 10)] and usages(evs) == [], (heard, usages(evs)))

    picture = [{"role": "user", "content": [{"type": "text", "text": "look"}, {
        "type": "image_url", "image_url": {"url": "data:image/png;base64," + "A" * 400_000}}]}]
    for name, run in {"openai": lambda: engine.openai_chat_with_mcp("k", "gpt-test", picture, "off", TOOLS, ROUTE),
                      "anthropic": lambda: engine.anthropic_chat_with_mcp("k", "claude-test", picture, "off", TOOLS,
                                                                          ROUTE)}.items():
        heard = await stopped(run, _Held(), "cancel", on_delta=False)
        check(f"{name}: a picture is not counted as text", len(heard) == 1 and 500 < heard[0][0] < 5000, heard)

    # Nothing was ever sent: no connection, no cost.
    real, heard = engine.GROQ_URL, []
    engine.GROQ_URL = "http://127.0.0.1:1/v1/chat/completions"
    try:
        await turn(plain["openai"], [], meter(heard))
    finally:
        engine.GROQ_URL = real
    check("no connection to the provider costs nothing", heard == [], heard)

    # The provider's own error before any output costs nothing, however often the turn is run again. After some output
    # the round is paid for, and a turn whose broken round used the limit up is not run again.
    def failing(name, shape, first=()):
        err = {"message": "overloaded", "code": 503, "type": "overloaded_error"}
        events = [*first, {"type": "error", "error": err} if shape == "anthropic" else {"error": err}]
        if name.startswith("openrouter"):     # it sends the error next to an empty choice
            events[-1]["choices"] = [{"index": 0, "delta": {"content": ""}, "finish_reason": "error"}]
        return 200, "text/event-stream", b"".join(b"data: " + json.dumps(e).encode() + b"\n\n" for e in events)

    thought = {"openai": {"choices": [{"index": 0, "delta": {"reasoning_content": "y" * 400}}]},
               "anthropic": {"type": "content_block_delta", "index": 0,
                             "delta": {"type": "thinking_delta", "thinking": "y" * 400}}}
    ways.append(("openrouter", "openai",
                 lambda: engine.openrouter_chat_with_mcp("k", "m/x", ASK, "off", TOOLS, ROUTE)))
    real_wait, engine._jittered_backoff = engine._jittered_backoff, lambda *a, **k: 0
    try:
        for name, shape, run in ways:
            def again(run=run):
                return engine.thu_lai_khi_tam_thoi(run)

            heard = []
            with contextlib.redirect_stderr(io.StringIO()):
                evs = await turn(again, [failing(name, shape)] * 3, meter(heard))
            check(f"{name}: an error before any output costs nothing",
                  not any(tin or tout for tin, tout in heard) and kinds(evs)[-1] == "error", (heard, kinds(evs)))
            heard = []
            with contextlib.redirect_stderr(io.StringIO()):
                await turn(run, [failing(name, shape, [thought[shape]])], meter(heard))
            check(f"{name}: an error after some output is an estimate",
                  len(heard) == 1 and heard[0][0] > 0 and heard[0][1] == 100, heard)
        for name, run in {"openai": LOOPS["openai"][1], **{f"{k} without tools": v for k, v in plain.items()}}.items():
            async def again(run=run, by_hand=name.startswith(("anthropic", "openrouter"))):
                # These two do not mark the error as passing, so nothing runs them again: two runs under one meter.
                for _ in range(2 if by_hand else 1):
                    async for ev in run() if by_hand else engine.thu_lai_khi_tam_thoi(run):
                        yield ev

            shape = "anthropic" if name.startswith("anthropic") else "openai"
            with contextlib.redirect_stderr(io.StringIO()):
                evs = await turn(again, [failing(name, shape, [thought[shape]])] * 3, meter([], stop_at=1))
            check(f"{name}: a broken round that reaches the limit is not run again",
                  len(SEEN) == 1 and evs[-1] == {"type": "spend_stop", "content": "Daily limit reached"},
                  (len(SEEN), kinds(evs)))
    finally:
        engine._jittered_backoff = real_wait


async def meter_back_after_a_tool():
    import mcp_client
    real, seen = mcp_client.call_route, []

    async def fails(*a, **k):
        seen.append(round_meter.active())
        raise RuntimeError("tool broke")

    async def hangs(*a, **k):
        seen.append(round_meter.active())
        await asyncio.sleep(10)

    async def one(tool):
        mcp_client.call_route = tool
        token = round_meter.bind(meter([]))
        try:
            await engine._call_tool_for_model(ROUTE, "look_up", {"id": "t1"})
        except (RuntimeError, asyncio.CancelledError) as e:
            return type(e).__name__, round_meter.active()
        finally:
            round_meter.reset(token)

    try:
        got = await one(fails)
        check("the meter is back after a tool raises", got == ("RuntimeError", True) and seen == [False], (got, seen))
        task = asyncio.create_task(one(hangs))
        while len(seen) < 2:
            await asyncio.sleep(0.01)
        task.cancel()
        got = await task
        check("and after it is cancelled", got == ("CancelledError", True) and seen == [False, False], (got, seen))
    finally:
        mcp_client.call_route = real


async def rust_stays_out():
    opened = []

    async def open_line(kind, job):
        opened.append(kind)
        return None

    real = thinkos_line.available, thinkos_line.open_line
    thinkos_line.available, thinkos_line.open_line = (lambda kind: True), open_line
    try:
        # "openai" itself never goes to Rust (its rounds may move to the Responses API); Groq shares the loop
        offered = {"chat completions": (cc_round, lambda: engine.groq_chat_with_mcp(
            "k", "llama-test", ASK, "off", TOOLS, ROUTE)), "anthropic": LOOPS["anthropic"]}
        for name, (make, run) in offered.items():
            opened.clear()
            await turn(run, [make(text="done")])
            check(f"{name}: without a meter the Rust engine is offered the turn", opened == ["engine"], opened)
            opened.clear()
            await turn(run, [make(text="done")], meter([]))
            check(f"{name}: a metered turn stays in Python", opened == [], opened)
    finally:
        thinkos_line.available, thinkos_line.open_line = real


async def main():
    await both_loops()
    await tools_run_without_the_meter()
    await ollama_empty_retry()
    await rounds_that_do_not_end()
    await meter_back_after_a_tool()
    await rust_stays_out()
    check("reset leaves no meter behind", not round_meter.active() and round_meter.note(5, 5) == "")


asyncio.run(main())
_srv.shutdown()

if fails:
    print(f"\nFAIL - {len(fails)} check(s): {fails}")
    sys.exit(1)
print("\nALL OK - test_round_meter")
