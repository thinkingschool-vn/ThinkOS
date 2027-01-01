"""A staff account's turns stop at its daily spending limit, on the three ways a turn can run.

    python tests/run.py account_spend_turns     (no network: the fake model provider runs on localhost)

Contract:
1. A capped account past its limit is refused before anything is stored or sent to a model: dashboard, channel chat
   and background work.
2. Under a limit the turn runs through the real tool loop: every round is recorded once, the turn stops between
   rounds at the limit, keeps what was written and says why (blank line between them; the reason alone when nothing
   was written). Background work says it as an error, then gives the kept text, and marks the engine.
3. A turn stopped by hand still counts the rounds it paid for. A model call made inside a tool counts too.
4. An account with no limit gets no meter. The account is told once when it is close to its limit.
5. A turn stopped before the provider said what it used, or a provider that never says, is counted as an estimate.
6. A card with no picked model is asked about and recorded under the model it really runs.
7. A picture described by another model is paid for: the limit is asked again before the main model starts.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import contextlib
import io
import json
import os
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-spend-turns-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
for d in (_STATE, _BRAINS / "Work"):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)
os.environ.pop("JAVIS_API_STREAM_TOOLS", None)

import access               # noqa: E402
import account_background   # noqa: E402
import account_spend        # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import engine               # noqa: E402
import identity             # noqa: E402
import inbox                # noqa: E402
import main                 # noqa: E402
import round_meter          # noqa: E402
import usage_store          # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


USED_UP = "Bạn đã dùng hết hạn mức hôm nay. Hạn mức mở lại lúc 0 giờ, hoặc nhờ chủ máy nâng."
SAID = "Đang xem số liệu."
ROUND_USD = 0.11                      # 100 tokens in and 10 out at the price below

cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
LIMITS = {"empty": 0, "stop": 0.1, "mute": 0.1, "cut": 100, "full": 100, "free": True, "tool": 0.3, "bg": 0.1,
          "warn": 0.12, "halt": 1000, "silent": 0.1, "plain": 1000, "fail": 100, "name": 1000, "pic": 0.1}
for uid in LIMITS:
    accounts.create(uid, uid.title())


def provider(q):
    if q.get("kind") == "spend":
        return LIMITS.get(q.get("user_id"))
    return q.get("kind") in ("brain", "socket", "channel")


access.clear_provider()
access.set_provider(provider, "test-spend-turns", kinds=["spend"])
usage_store._prices = lambda: {"test-model": {"in": 1000, "out": 1000}}
main._chat_provider = lambda mcfg: ("groq", "api", "test-key", "test-model")
work = _BRAINS / "Work"
main._member_default_brain = lambda uid: str(work)
store = main.get_store()
MADE = []                             # chats created
_real_create = store.create_session


def spy_create(**kw):
    MADE.append(_real_create(**kw))
    return MADE[-1]


store.create_session = spy_create

# ---- the fake model provider and the one tool ----
PLAN, SEEN, TOOL_RUNS = [], [], []
TOOL = {"hook": None}
RELEASE = threading.Event()           # lets a held answer go


class _Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        SEEN.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        reply = PLAN.pop(0) if PLAN else {}
        if isinstance(reply, str):        # a streamed answer whose end never comes
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(b"data: " + json.dumps({"choices": [{"index": 0, "delta": {"content": reply}}]}).encode()
                             + b"\n\n")
            self.wfile.flush()
            RELEASE.wait(10)
            return
        raw = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


_srv = ThreadingHTTPServer(("127.0.0.1", 0), _Fake)
threading.Thread(target=_srv.serve_forever, daemon=True).start()
engine.GROQ_URL = f"http://127.0.0.1:{_srv.server_address[1]}/v1/chat/completions"


def a_round(text="", tool=None):
    msg = {"role": "assistant", "content": text}
    if tool:
        msg["tool_calls"] = [{"id": tool, "type": "function",
                              "function": {"name": "look_up", "arguments": json.dumps({"id": tool})}}]
    return {"choices": [{"message": msg}], "usage": {"prompt_tokens": 100, "completion_tokens": 10}}


def three():
    return [a_round(SAID, "t1"), a_round("Thêm chút.", "t2"), a_round("Xong.")]


async def look_up(args):
    TOOL_RUNS.append(args.get("id"))
    if TOOL["hook"] is not None:
        await TOOL["hook"](args.get("id"))
    return "found"


NO_TOOLS = []


async def discover(*a, **kw):
    return ([], {}) if NO_TOOLS else ([{"fn": "look_up", "server": "javis", "name": "look_up", "description": "look up",
              "schema": {"type": "object", "properties": {"id": {"type": "string"}}}}],
            {"look_up": {"call": look_up}})


main.mcp_hub.discover_all = discover

METERS = []
_real_bind = round_meter.bind


def spy_bind(fn):
    METERS.append(fn)
    return _real_bind(fn)


round_meter.bind = spy_bind

FRAMES = []


STOP_AT = []                          # text that, once on the page, makes the person press Stop


async def member_send(uid, frame):
    FRAMES.append(frame)
    if STOP_AT and frame.get("type") == "stream" and STOP_AT[0] in frame["content"]:
        main._MEMBER_RUNNING[frame["session_id"]]["task"].cancel()


main._member_send = member_send

LEFT = []                             # was a meter still bound when the turn's answer was over, in the turn itself
_real_answer = main._member_answer


async def spy_answer(*a, **kw):
    try:
        return await _real_answer(*a, **kw)
    finally:
        LEFT.append(round_meter.active())


main._member_answer = spy_answer


def script(replies, hook=None):
    PLAN[:] = replies
    SEEN.clear()
    TOOL_RUNS.clear()
    METERS.clear()
    FRAMES.clear()
    TOOL["hook"] = hook


def spent(uid):
    return account_spend.spent_today(uid)


def log_lines(uid):
    path = _STATE / "usage-events.jsonl"
    if not path.exists():
        return []
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    return [r for r in rows if (r.get("who") or {}).get("user") == uid]


def stored(sid):
    return [(m["role"], m["content"]) for m in store.get_messages(sid)]


async def send(uid, sid, text="xem giúp"):
    """A message on the dashboard, run to the end of its turn. Returns what the sending page got."""
    got = []

    async def reply(frame):
        got.append(frame)

    await main._member_message(identity.user(uid, "session"),
                               {"message": text, "session_id": sid, "brain": str(work), "client_msg_id": "c-" + sid},
                               reply)
    run = main._MEMBER_RUNNING.get(sid)
    if run and run.get("task"):
        with contextlib.suppress(asyncio.CancelledError):
            await run["task"]
    return got


async def background(uid, eng=None):
    eng = eng or account_background.AccountEngine(uid, str(work), "full", "account")
    return eng, [ev async for ev in eng.query("đếm hàng")]


async def run():
    # ---- 1. refused before anything happens ----
    script(three())
    got = await send("empty", "empty-1")
    reply = next((f for f in got if f.get("type") == "error"), {})
    check("1. dashboard: refused before the message is stored", reply.get("content") == USED_UP and stored("empty-1") == []
          and store.get_session("empty-1") is None, got)
    check("1. dashboard: the message is acked as rejected",
          any(f.get("type") == "chat_ack" and f.get("rejected") for f in got), got)
    answer = await main._member_channel_turn("empty", "telegram", "555", "chào")
    check("1. channel: the reason is the answer", answer == USED_UP, answer)
    check("1. channel: no chat is made", MADE == [], MADE)
    eng, evs = await background("empty")
    check("1. background: nothing reaches the model", SEEN == [] and eng.spend_stopped is True, (SEEN, evs))
    check("1. background: one error with the reason", evs == [{"type": "error", "content": USED_UP}], evs)

    # ---- 2. the limit between rounds ----
    script(three())
    await send("stop", "stop-1")
    saved = stored("stop-1")
    check("2. stopped between rounds keeps the text and says why",
          saved[-1:] == [("assistant", SAID + "\n\n" + USED_UP)], saved)
    check("2. the model is not asked again and that round's tool does not run", len(SEEN) == 1 and TOOL_RUNS == [],
          (len(SEEN), TOOL_RUNS))
    responses = [f["content"] for f in FRAMES if f.get("type") == "response"]
    streamed = "".join(f["content"] for f in FRAMES if f.get("type") == "stream")
    check("2. it is a normal answer for the page", responses == [SAID + "\n\n" + USED_UP]
          and not [f for f in FRAMES if f.get("type") == "error"], FRAMES)
    check("2. the page sees the reason while streaming, the text once", streamed == SAID + "\n\n" + USED_UP, streamed)
    check("2. the round is counted once", abs(spent("stop") - ROUND_USD) < 1e-9 and len(log_lines("stop")) == 1,
          (spent("stop"), log_lines("stop")))

    script([a_round("", "t1"), a_round("Xong.")])
    answer = await main._member_channel_turn("mute", "telegram", "556", "chào")
    check("2. nothing written: the reason alone", answer == USED_UP, answer)
    sid = MADE[-1]
    check("2. ... and it is kept in the channel's chat", stored(sid)[-1:] == [("assistant", USED_UP)], stored(sid))

    script(three())
    eng, evs = await background("bg")
    check("2. background stopped mid-way: the reason as an error, then the kept text",
          [e for e in evs if e["type"] in ("error", "final")]
          == [{"type": "error", "content": USED_UP}, {"type": "final", "content": SAID}], evs)
    check("2. ... and the engine says so", eng.spend_stopped is True)
    check("2. ... counted once", abs(spent("bg") - ROUND_USD) < 1e-9 and len(log_lines("bg")) == 1, spent("bg"))
    LIMITS["bg"] = 100
    script([a_round("Xong.")])
    eng, evs = await background("bg", eng)
    check("2. the mark is cleared at the next run", eng.spend_stopped is False
          and evs[-1] == {"type": "final", "content": "Xong."}, evs)

    # ---- 3. everything paid for is counted ----
    script(three())
    await send("full", "full-1")
    check("3. a whole turn is counted once", abs(spent("full") - 3 * ROUND_USD) < 1e-9 and len(log_lines("full")) == 3,
          (spent("full"), log_lines("full")))
    check("3. ... and answers as before", stored("full-1")[-1] == ("assistant", "Xong."), stored("full-1"))

    async def hang(tool):
        if tool == "t2":
            main._MEMBER_RUNNING["cut-1"]["task"].cancel()
            await asyncio.sleep(5)

    LEFT.clear()
    script(three(), hang)
    await send("cut", "cut-1")
    check("3. Stop after two rounds still counts both", abs(spent("cut") - 2 * ROUND_USD) < 1e-9, spent("cut"))
    check("3. the meter goes with a cancelled turn", LEFT == [False] and len(METERS) == 1, (LEFT, METERS))

    async def broken_stream(*a, **kw):
        LEFT.append(round_meter.active())
        raise RuntimeError("engine broke")
        yield

    LEFT.clear()
    real_stream, main._member_stream = main._member_stream, broken_stream
    try:
        await send("fail", "fail-1")
    finally:
        main._member_stream = real_stream
    check("3. ... and with a failed one", LEFT == [True, False], LEFT)

    async def inner_call(tool):
        usage_store.record("groq", "test-model", 100, 10)     # a model a tool asks on its own

    script([a_round(SAID, "t1"), a_round("Xong.")], inner_call)
    await send("tool", "tool-1")
    check("3. a model call inside a tool is the account's, counted once", len(log_lines("tool")) == 3
          and abs(spent("tool") - 3 * ROUND_USD) < 1e-9, (spent("tool"), log_lines("tool")))
    got = await send("tool", "tool-2")
    check("3. ... so the next question is refused", any(f.get("content") == USED_UP for f in got), got)

    # ---- 4. no limit, and the warning ----
    script(three())
    await send("free", "free-1")
    check("4. an account with no limit gets no meter", METERS == [], METERS)
    check("4. ... its turn is recorded as before, once", len(log_lines("free")) == 1
          and abs(spent("free") - 3 * ROUND_USD) < 1e-9, log_lines("free"))

    script([a_round("Xong.")])
    await send("warn", "warn-1")
    notes = [n for n in inbox.danh_sach(user="warn") if n.get("source") == "account_spend"]
    check("4. the account is told that it is close to its limit", len(notes) == 1
          and notes[0].get("level") == "important" and notes[0].get("user_id") == "warn", notes)
    LIMITS["warn"] = 0.27                 # raised: the next turn passes the warning line a second time
    script([a_round("Xong.")])
    await send("warn", "warn-2")
    notes = [n for n in inbox.danh_sach(user="warn") if n.get("source") == "account_spend"]
    check("4. ... once a day, however often the line is passed", len(notes) == 1
          and abs(spent("warn") - 2 * ROUND_USD) < 1e-9, (notes, spent("warn")))

    # ---- 5. no usage numbers ----
    long_answer = "x" * 4000

    async def stop_after_text(uid, sid):
        RELEASE.clear()
        script([long_answer])
        STOP_AT[:] = [long_answer]
        try:
            return await send(uid, sid)
        finally:
            STOP_AT.clear()
            RELEASE.set()

    await stop_after_text("halt", "halt-1")
    one = spent("halt")
    check("5. an answer stopped after all its text is counted", one > 1.0 and len(log_lines("halt")) == 1,
          (one, log_lines("halt")))
    LIMITS["halt"] = one * 2.5
    await stop_after_text("halt", "halt-2")
    await stop_after_text("halt", "halt-3")
    check("5. ... each one once", len(log_lines("halt")) == 3, log_lines("halt"))

    class SlowToClose:
        """An engine whose stop takes a while, and the person presses Stop again meanwhile."""

        def __init__(self, stream):
            self.stream = stream

        def __aiter__(self):
            return self.stream.__aiter__()

        async def aclose(self):
            asyncio.current_task().cancel()
            await asyncio.sleep(1)

    LIMITS["cut"] = 1000
    before, real_stream = len(log_lines("cut")), main._member_stream
    main._member_stream = lambda *a, **kw: SlowToClose(real_stream(*a, **kw))
    LEFT.clear()
    try:
        await stop_after_text("cut", "cut-2")
    finally:
        main._member_stream = real_stream
    check("5. Stop pressed twice still counts it", len(log_lines("cut")) == before + 1 and LEFT == [False],
          (log_lines("cut"), LEFT))
    got = await send("halt", "halt-4")
    check("5. ... and three of them close the limit", any(f.get("content") == USED_UP for f in got), got)
    await stop_after_text("free", "free-2")
    check("5. an account with no limit records a stopped answer as before (nothing)", len(log_lines("free")) == 1,
          log_lines("free"))

    def no_usage(reply):
        return {k: v for k, v in reply.items() if k != "usage"}

    script([no_usage(r) for r in three()])
    await send("silent", "silent-1")
    check("5. a gateway that never sends usage reaches the limit too", len(SEEN) == 1
          and stored("silent-1")[-1] == ("assistant", SAID + "\n\n" + USED_UP), stored("silent-1"))

    NO_TOOLS.append(True)
    try:
        await stop_after_text("plain", "plain-1")
        check("5. without tools a stopped answer is counted too", spent("plain") > 1.0
              and len(log_lines("plain")) == 1, (spent("plain"), log_lines("plain")))
        RELEASE.set()                     # the same answer, ended without usage
        script([long_answer])
        eng, evs = await background("plain")
        check("5. ... and one that ends without usage, in background work", len(log_lines("plain")) == 2
              and log_lines("plain")[-1]["out"] == 1000, (log_lines("plain"), evs))
        script([long_answer])
        await send("free", "free-3")
        check("5. ... not for an account with no limit", len(log_lines("free")) == 1, log_lines("free"))
    finally:
        NO_TOOLS.clear()

    # ---- 6. a card with no picked model ----
    default = engine.GROQ_DEFAULT_MODEL
    real_provider, real_prices = main._chat_provider, usage_store._prices
    main._chat_provider = lambda mcfg: ("groq", "api", "test-key", "")
    usage_store._prices = lambda: {default: {"in": 1000, "out": 1000}}
    try:
        script([a_round("Xong.")])
        await send("name", "name-1")
        script([a_round("Xong.")])
        await main._member_channel_turn("name", "telegram", "557", "chào")
        script([a_round("Xong.")])
        await background("name")
        check("6. recorded under the default the card runs: dashboard, channel, background",
              [r["model"] for r in log_lines("name")] == [default] * 3
              and abs(spent("name") - 3 * ROUND_USD) < 1e-9, (log_lines("name"), spent("name")))
        script([a_round("Xong.")])
        await send("free", "free-4")
        check("6. ... by the usage event too", log_lines("free")[-1]["model"] == default, log_lines("free")[-1])
    finally:
        main._chat_provider, usage_store._prices = real_provider, real_prices

    # ---- 7. a picture ----
    import vision_input
    looks = []

    async def look(*a, **kw):
        looks.append(round_meter.active())
        usage_store.record("groq", "test-model", 100, 10)
        return "a shelf", "other", ""

    real = vision_input.supported, vision_input.upload_image_paths, main._bot_xem_ho
    vision_input.supported, vision_input.upload_image_paths = (lambda p: False), (lambda *a: ["shelf.png"])
    main._bot_xem_ho = look
    try:
        script([a_round("Xong.")])
        await send("pic", "pic-1")
    finally:
        vision_input.supported, vision_input.upload_image_paths, main._bot_xem_ho = real
    check("7. the look used the limit up: the main model is not asked", SEEN == []
          and stored("pic-1")[-1] == ("assistant", USED_UP), (len(SEEN), stored("pic-1")))
    check("7. the look has another price, so the turn's meter does not hear it", looks == [False], looks)


with contextlib.redirect_stderr(io.StringIO()) as _err:
    asyncio.run(run())
_srv.shutdown()
if _fails:
    print(_err.getvalue()[-3000:])
    print(f"\n{len(_fails)} FAIL: {_fails}")
    raise SystemExit(1)
print("\nALL OK")
