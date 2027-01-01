"""Background work of a staff account waits for its daily spending limit; it does not fail and is not switched off.

    python tests/run.py account_spend_background     (no network: the model stream is a stand-in)

Contract (docs: account_background.spend_wait):
1. A Kanban job waits in `ready` with the reason on its card and starts by itself once there is money. Stopped mid-way
   it goes back to `ready`: no attempt, no failure, no report; an outside action it did is not repeated.
2. A loop skips the round and stays on. Stopped mid-way is no failure either, and the day's count does not move.
3. A repeating reminder moves to its next regular time. A one-off AI reminder keeps its time and fires once when there
   is money. A reminder that only sends text is sent.
4. "Run now" says the reason and changes nothing. A locked account is paused as before.
5. The same with the clock of the Rust server: a skipped time is settled, a waiting one-off is never offered.
6. A model without a price does not pass at midnight: tried again after a rest, with the reason shown.
7. Waiting costs no model run, no notice, no log line and no file write on a tick. The owner's work is never asked about.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import contextlib
import io
import os
import tempfile
import time
import types
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-spend-bg-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
for d in (_STATE, _BRAINS / "Brain Default", _BRAINS / "Shop"):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import access               # noqa: E402
import account_background   # noqa: E402
import account_spend        # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import localefmt            # noqa: E402
import main                 # noqa: E402
import once_ledger          # noqa: E402
import own_sub_brain        # noqa: E402
import reminders            # noqa: E402
import schedule_clock       # noqa: E402
import self_improve         # noqa: E402
import task_store           # noqa: E402
import tasks                # noqa: E402
import thinkos_line         # noqa: E402
import turn_context         # noqa: E402
from schedule_work import LoopWork, ReminderWork   # noqa: E402
from test_thinkos_line import FakeRust, soon       # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


USED_UP_EN = "You have used up today's limit. It opens again at midnight, or ask the owner to raise it."
USED_UP = "Bạn đã dùng hết hạn mức hôm nay. Hạn mức mở lại lúc 0 giờ, hoặc nhờ chủ máy nâng."
HOUR, DAY = 3600.0, 86400.0

cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
for uid in ("job", "loop", "rem", "rust", "price"):
    accounts.create(uid, uid.title())
access.clear_provider()
access.set_loader(None)
ROOTS = {uid: str(own_sub_brain.create(uid, "Shop")["path"]) for uid in ("job", "loop", "rem", "rust", "price")}
SHOP = str((_BRAINS / "Shop").resolve())
LIMIT = {}


def provider(q):
    if q.get("kind") == "spend":
        return LIMIT.get(q.get("user_id"), 1.0)
    return q.get("kind") in ("route", "socket", "channel", "background")


access.set_provider(provider, "test-spend-bg", kinds=["background", "spend"])

# ---- one clock for everything: the day of the limit, the reminders, the loops, the board ----
NOW = {"t": time.time()}
clock = types.SimpleNamespace(**{k: getattr(time, k) for k in dir(time) if not k.startswith("_")})
clock.time = lambda: NOW["t"]
reminders._now = lambda: NOW["t"]
self_improve.time = clock
task_store.now = lambda: NOW["t"]
tasks.time = clock
account_background.time = clock
localefmt.today_str = lambda: time.strftime("%Y-%m-%d", time.gmtime(NOW["t"]))
account_spend._read = lambda uid: 0.0        # a fake day has no usage lines; `account_spend.add` counts

# ---- the model: answers, or spends the rest of the limit and is stopped between two rounds ----
RUNS = []
PLAN = {}                                    # account -> "stop" (next runs stop mid-way) or an async function to run


def fake_stream(prov, api_key, api_model, messages, reasoning, tools, route, root, tag, engine_grant=None, mode="full"):
    uid = (turn_context.current() or {}).get("user_id")
    RUNS.append((uid, tag))

    async def gen():
        act = PLAN.get(uid)
        if callable(act):
            await act()
            act = "stop"
        if act == "stop":
            yield {"type": "text", "content": "Nửa đầu."}
            account_spend.add(uid, 5)
            yield {"type": "spend_stop", "content": account_spend.refusal(uid)}
            return
        yield {"type": "text", "content": "XONG"}
    return gen()


main._member_stream = fake_stream
main._chat_provider = lambda mcfg: ("groq", "api", "test-key", "test-model")
PRICED = {"yes": True}
account_spend.unpriced = lambda provider, model: not PRICED["yes"]

rf, lf, tf = main.reminders_feature, main.loop_feature, main.tasks_feature
SENT, REPORTS, TOLD = [], [], []


async def rec_send(chat_id, text, **kw):
    SENT.append(text)
    return True, ""


async def rec_report(chat, text, **kw):
    REPORTS.append(text)
    return True, ""


async def rec_task(task):
    TOLD.append(task["id"])

rf.deps.send_telegram, lf.deps.report, tf._report = rec_send, rec_report, rec_task


def runs_of(uid):
    return sum(1 for who, _tag in RUNS if who == uid)


def quiet_ticks():
    """What a stretch of ticks wrote to the log."""
    return contextlib.redirect_stderr(io.StringIO())


# ---- the board ----
async def board_pass():
    await tf._dispatch_available()
    await asyncio.gather(*list(tf._workers.values()), return_exceptions=True)


def card(uid, tid):
    return next(x for col in tf.board_view(ROOTS[uid])["columns"].values() for x in col if x["id"] == tid)


def add_job(uid, title, **kw):
    return tf.store.enqueue(ROOTS[uid], title, title, user_id=uid, chat_id="web:x",
                            **{"capability": "files", "status": "ready", **kw})


async def the_board():
    tf._ensure(ROOTS["job"])
    account_spend.add("job", 5)
    tid = add_job("job", "Gom don")
    with quiet_ticks() as log:
        for _ in range(5):
            await board_pass()
    row = tf.store.get_task(tid)
    check("1. a job over the limit waits without a run or a log line",
          row["status"] == "ready" and RUNS == [] and log.getvalue() == "" and tf.store.list_runs(tid) == [],
          (row["status"], RUNS, log.getvalue()))
    check("1. its card says why", card("job", tid).get("held") == USED_UP, card("job", tid))
    held = row["status"]
    mine = account_background.own_items("job")["tasks"]
    check("1. ... and so does its person's own list", mine and mine[0].get("waiting") == USED_UP, mine)

    # Money again. The run does one outside action, then hits the limit.
    NOW["t"] += DAY
    sends = []

    async def send_once():
        async def call(args):
            sends.append(args)
            return "sent"
        await once_ledger.run("send_message", {"to": "a", "text": "b"}, call)
    PLAN["job"] = send_once
    await board_pass()
    row = tf.store.get_task(tid)
    ran = tf.store.list_runs(tid)
    failures = row["attempts"]
    check("1. board job stopped mid-run waits again, no failure counted", (row["status"], failures) == ("ready", 0), row)
    check("1. ... its worker is released and its run closed as waiting", row["claimed_by"] == "" and len(ran) == 1
          and ran[0]["status"] == "waiting" and ran[0]["error"] in (USED_UP, USED_UP_EN) and ran[0]["finished_at"] > 0, ran)
    check("1. ... nobody is told", TOLD == [] and row["block_kind"] == "" and card("job", tid).get("held") == USED_UP,
          (TOLD, row))
    await board_pass()
    check("1. ... and it does not start again the same day", runs_of("job") == 1, RUNS)

    NOW["t"] += DAY

    async def send_then_finish():
        await send_once()
    real = tf.store.claim
    started = []
    tf.store.claim = lambda *a, **k: started.append(real(*a, **k)) or started[-1]
    PLAN["job"] = send_then_finish
    await board_pass()
    later = started[0]["status"] if started else ""
    check("board job waits, then starts by itself", (held, later) == ("ready", "running"), (held, later))
    check("1. an outside action that went through is not repeated", len(sends) == 1, sends)
    NOW["t"] += DAY
    PLAN.clear()
    await board_pass()
    tf.store.claim = real
    row = tf.store.get_task(tid)
    check("1. with money to the end it is done, and told once", row["status"] == "done" and TOLD == [tid], (row, TOLD))

    # A raw goal is specified first: a stop there must not fall back to a guessed plan and run on.
    PLAN["job"] = "stop"
    raw = add_job("job", "Viec moi", capability="auto")
    before = runs_of("job")
    await board_pass()
    row = tf.store.get_task(raw)
    check("1. stopped while it is being specified: it waits, still a raw goal", row["status"] == "ready"
          and row["capability"] == "auto" and row["attempts"] == 0 and runs_of("job") == before + 1, row)
    NOW["t"] += DAY
    PLAN.clear()
    await board_pass()
    check("1. ... then is specified", tf.store.get_task(raw)["capability"] != "auto", tf.store.get_task(raw))
    await tf.cancel(raw, by="test")

    # The check after the work cannot run: the work is done and paid for, it is not done again.
    tid = add_job("job", "Co dieu kien", metadata={"acceptance": ["co tep"]})
    real_query = tf._query

    async def spent_after_work(cli, prompt):
        out = await real_query(cli, prompt)
        account_spend.add("job", 5)
        return out
    tf._query = spent_after_work
    await board_pass()
    tf._query = real_query
    row = tf.store.get_task(tid)
    check("1. only the check was refused: done, marked unverified", row["status"] == "done"
          and (row["metadata"] or {}).get("acceptance_check") == "unverified", row)


# ---- loops ----
def add_loop(uid, slug, **kw):
    lf.save_loop(ROOTS[uid], {"slug": slug, "name": slug, "enabled": True, "goal": "custom", "mode": "suggest",
                              "interval_min": 60, "body": "Doc tin", "account": {"id": uid, "since": accounts.since(uid)},
                              "owner_chat": "web:x", **kw})


def loop_state(uid, slug):
    return lf.read_state(ROOTS[uid]).get(slug, {})


async def loop_tick(brain):
    lf.visited_brains = lambda: [brain]
    await lf.tick()
    await lf.cho_viec_nen()


async def the_loops():
    root = ROOTS["loop"]
    add_loop("loop", "doc-tin")
    lf._update_state(root, "doc-tin", fail_streak=2, last_run=NOW["t"] - 2 * HOUR)
    account_spend.add("loop", 5)
    with quiet_ticks() as log:
        for _ in range(4):
            await loop_tick(root)
    state = {"auto_paused_reason": "", **loop_state("loop", "doc-tin")}
    check("loop skips the round and stays on", state["auto_paused_reason"] == "" and state["fail_streak"] == 2, state)
    check("2. ... says it waits, and counts no round", state["last_status"] == "Chờ hạn mức"
          and USED_UP in state["last_summary"] and state["last_run"] == NOW["t"] and not state.get("runs_today"), state)
    check("2. ... without a run, a report or a log line", runs_of("loop") == 0 and REPORTS == [] and log.getvalue() == ""
          and lf._read_log_entries(root, "doc-tin") == [], (RUNS, REPORTS, log.getvalue()))
    check("2. its person sees why", account_background.own_items("loop")["loops"][0].get("waiting") == USED_UP)
    answer = main_client("POST", "/loops/run-now", {"slug": "doc-tin", "brain": root})
    check("2. run now: told the reason, nothing changed", answer.get("ok") is False and answer.get("error") == USED_UP
          and loop_state("loop", "doc-tin") == {k: v for k, v in state.items() if k in loop_state("loop", "doc-tin")}, answer)
    for _ in range(4):           # a round an hour, all day
        NOW["t"] += HOUR
        await loop_tick(root)
    check("2. a day without money never pauses it", loop_state("loop", "doc-tin")["fail_streak"] == 2
          and not loop_state("loop", "doc-tin").get("auto_paused_reason") and runs_of("loop") == 0)
    NOW["t"] += DAY
    await loop_tick(root)
    rounds_next_day = runs_of("loop")
    state = loop_state("loop", "doc-tin")
    check("loop runs at its next time once there is money", rounds_next_day == 1, RUNS)
    check("2. ... and counts again", state["last_status"] == "ok" and state["runs_today"] == 1 and state["fail_streak"] == 0
          and len(REPORTS) == 1, (state, REPORTS))
    lf._update_state(root, "doc-tin", fail_streak=2)
    NOW["t"] += HOUR
    PLAN["loop"] = "stop"
    await loop_tick(root)
    state_2 = loop_state("loop", "doc-tin")
    check("loop stopped mid-run is not a failure", state_2["fail_streak"] == 2 and not state_2.get("auto_paused_reason")
          and state_2["last_status"] == "Chờ hạn mức" and state_2["runs_today"] == 1, state_2)
    check("2. ... what it wrote is kept, and nothing is reported", state_2["last_summary"].startswith("Nửa đầu.")
          and len(REPORTS) == 1, (state_2, REPORTS))
    accounts.set_status("loop", accounts.LOCKED)
    NOW["t"] += HOUR
    await loop_tick(root)
    check("2. a locked account's loop is paused, as today", "khoá" in loop_state("loop", "doc-tin").get(
        "auto_paused_reason", ""), loop_state("loop", "doc-tin"))
    accounts.set_status("loop", accounts.ACTIVE)
    PLAN.clear()
    lf.delete_loop(root, "doc-tin")

    # The round was done, only its check was refused: done, and it says that it was not checked.
    NOW["t"] += DAY
    add_loop("loop", "co-kiem", mode="auto")
    real_outcome = lf._make_cli

    def spent_before_check(loop, *a, for_verify=False, **k):
        if for_verify:
            account_spend.add("loop", 5)
        return real_outcome(loop, *a, for_verify=for_verify, **k)
    lf._make_cli = spent_before_check
    await loop_tick(root)
    lf._make_cli = real_outcome
    state = loop_state("loop", "co-kiem")
    check("2. only the check was refused: no failure, said to be unchecked", state["fail_streak"] == 0
          and state["last_summary"] == "XONG" and state["last_status"].startswith("Chưa kiểm chứng"), state)
    lf.delete_loop(root, "co-kiem")


# ---- reminders ----
def rem_of(uid, rid):
    return next(r for r in rf._load(ROOTS[uid])["reminders"] if r["id"] == rid)


async def add_reminder(uid, text, **kw):
    made = await rf.create(ROOTS[uid], text, chat_id="web:x", allow_no_channel=True, user_id=uid,
                           user_since=accounts.since(uid), **{"mode": "task", "due_at": NOW["t"] + 60, **kw})
    return made["id"]


async def reminder_tick(uid):
    await rf._tick_brain(ROOTS[uid])
    await rf.cho_viec_nen()


async def the_reminders():
    account_spend.add("rem", 5)
    each = await add_reminder("rem", "Bao cao", repeat_min=60)
    once = await add_reminder("rem", "Tom tat")
    plain = await add_reminder("rem", "Họp lúc 9 giờ", mode="notify")
    due = rem_of("rem", once)["due_at"]
    NOW["t"] += 120
    with quiet_ticks() as log:
        for _ in range(5):
            await reminder_tick("rem")
    now = NOW["t"]
    rem, rem_2 = rem_of("rem", each), rem_of("rem", once)
    sent = [t.replace("⏰ Nhắc bạn: ", "") for t in SENT]
    check("repeating reminder moves to its next time, still pending", rem["status"] == "pending" and rem["due_at"] > now, rem)
    check("3. ... without a failure or a retry, and with the reason", not rem.get("retry_of") and rem["error"] == USED_UP, rem)
    check("text-only reminder is still sent", sent == ["Họp lúc 9 giờ"] and rem_of("rem", plain)["status"] == "done", sent)
    check("3. the one-off keeps its time", rem_2["status"] == "pending" and rem_2["due_at"] == due, rem_2)
    check("3. no run and no log line", runs_of("rem") == 0 and log.getvalue() == "", (RUNS, log.getvalue()))
    check("3. it says why, on both pages", rf._view(rem_2)["error"] == USED_UP and {
        r["id"]: r.get("waiting") for r in account_background.own_items("rem")["reminders"]} == {each: USED_UP, once: USED_UP},
        account_background.own_items("rem"))
    kept = rf._path(ROOTS["rem"]).read_bytes()
    with quiet_ticks():
        for _ in range(3):
            await reminder_tick("rem")
    check("7. a tick writes nothing while it waits", rf._path(ROOTS["rem"]).read_bytes() == kept)
    answers = [await rf.run_now(ROOTS["rem"], rid) for rid in (each, once)]
    check("4. run now: told the reason, nothing changed", all(a == {"ok": False, "error": USED_UP} for a in answers)
          and rf._path(ROOTS["rem"]).read_bytes() == kept, answers)

    # Money for the first half only, then for all of it.
    NOW["t"] += DAY
    rf.cancel(ROOTS["rem"], each)
    PLAN["rem"] = "stop"
    await reminder_tick("rem")
    rem_2 = rem_of("rem", once)
    check("3. a one-off stopped mid-way waits again", rem_2["status"] == "pending" and rem_2["due_at"] == due
          and runs_of("rem") == 1 and len(SENT) == 1, (rem_2, SENT))
    await reminder_tick("rem")
    check("3. ... and does not run again the same day", runs_of("rem") == 1)
    NOW["t"] += DAY
    PLAN.clear()
    for _ in range(3):
        await reminder_tick("rem")
    fired_next_day = runs_of("rem") - 1
    check("one-off AI reminder waits, then fires once", (rem_2["status"], fired_next_day) == ("pending", 1), RUNS)
    check("3. ... and is done, its answer sent", rem_of("rem", once)["status"] == "done" and SENT[1:] == ["XONG"]
          and rem_of("rem", once)["error"] == "", SENT)

    # A repeating one stopped mid-way: the text is kept as its result, the earlier result is not lost by a skip.
    each = await add_reminder("rem", "Bao cao", repeat_min=60)
    NOW["t"] += 120
    PLAN["rem"] = "stop"
    await reminder_tick("rem")
    rem = rem_of("rem", each)
    check("3. a repeating one stopped mid-way moves on and keeps what it wrote", rem["status"] == "pending"
          and rem["due_at"] > NOW["t"] and rem["result"] == "Nửa đầu." and len(SENT) == 2, rem)
    NOW["t"] += HOUR
    await reminder_tick("rem")
    check("3. a skipped time leaves the last result", rem_of("rem", each)["result"] == "Nửa đầu."
          and rem_of("rem", each)["due_at"] > NOW["t"], rem_of("rem", each))
    PLAN.clear()
    third = await add_reminder("rem", "Cua nguoi bi khoa")
    NOW["t"] += 120
    accounts.set_status("rem", accounts.LOCKED)
    with quiet_ticks():
        await reminder_tick("rem")
    rem_3 = rem_of("rem", third)
    check("a locked account is still paused, as today", rem_3["status"] == "paused" and "khoá" in rem_3["paused_reason"], rem_3)
    accounts.set_status("rem", accounts.ACTIVE)


# ---- the clock of the Rust server ----
async def on_the_rust_clock(script):
    closing, over = [], []
    line_clock = schedule_clock.ScheduleClock({"reminder": ReminderWork(rf), "loop": LoopWork(lf)}, lambda: True,
                                              lambda: bool(closing))

    async def serve(peer):
        await script(peer)
        closing.append(True)
        over.append(True)
    async with FakeRust(serve) as rust:
        line_clock.start()
        await soon(lambda: over or rust.failed)
        for task in list(line_clock._tasks):
            task.cancel()
        await asyncio.gather(*list(line_clock._tasks), return_exceptions=True)
    thinkos_line._had_door = False           # the other parts run without the Rust server


async def rust_due(peer, number):
    await peer.say({"type": "ask_due", "id": number})
    return {i["item"]: i for i in (await peer.hear())["items"]}


async def rust_fire(peer, item, key):
    """One firing as the Rust ledger plays it: [what Python said], `kept` after an outcome."""
    await peer.say({"type": "fire", "key": key, "attempt": 1, **{k: item[k] for k in ("kind", "brain", "item", "slot")}})
    heard = []
    while not heard or heard[-1]["type"] == "outcome":
        heard.append(await peer.hear())
        if heard[-1]["type"] == "outcome":
            await peer.say({"type": "kept", "key": key})
    return heard


async def the_rust_clock():
    root = ROOTS["rust"]
    rf._tick_brains = lambda: [root]
    lf.visited_brains = lambda: [root]
    account_spend.add("rust", 5)
    each, once = await add_reminder("rust", "Bao cao", repeat_min=60), await add_reminder("rust", "Tom tat")
    add_loop("rust", "doc-tin")
    NOW["t"] += 120

    async def no_money(peer):
        due = await rust_due(peer, 1)
        check("5. a waiting one-off is not offered, the repeating work is", sorted(due) == sorted([each, "doc-tin"]), due)
        for n, item in enumerate(due.values()):
            said = [f["type"] for f in await rust_fire(peer, item, f"k{n}")]
            check(f"5. {item['kind']}: the skipped time has an outcome and is settled", said == ["outcome", "settled"], said)
        check("5. nothing is due after it", await rust_due(peer, 2) == {})
    await on_the_rust_clock(no_money)
    check("5. the repeating one moved on, the loop waits", rem_of("rust", each)["due_at"] > NOW["t"]
          and loop_state("rust", "doc-tin")["last_status"] == "Chờ hạn mức"
          and not loop_state("rust", "doc-tin").get("fail_streak") and runs_of("rust") == 0)
    rf.cancel(root, each)
    lf.delete_loop(root, "doc-tin")
    NOW["t"] += DAY
    PLAN["rust"] = "stop"

    async def half(peer):
        due = await rust_due(peer, 1)
        said = await rust_fire(peer, due[once], "h1")
        check("5. a one-off stopped mid-way is taken out of the ledger, not settled", [f["type"] for f in said] == ["refused"],
              said)
        check("5. ... and is not offered again that day", await rust_due(peer, 2) == {})
    with quiet_ticks():
        await on_the_rust_clock(half)
    check("5. ... it is pending", rem_of("rust", once)["status"] == "pending" and runs_of("rust") == 1)
    NOW["t"] += DAY
    PLAN.clear()

    async def money(peer):
        due = await rust_due(peer, 1)
        said = [f["type"] for f in await rust_fire(peer, due[once], "h1")]
        check("5. with money it fires", said == ["outcome", "settled"], said)
        check("5. ... once", await rust_due(peer, 2) == {})
    await on_the_rust_clock(money)
    check("5. ... and is done", rem_of("rust", once)["status"] == "done" and runs_of("rust") == 2)


# ---- a model without a price ----
async def the_unpriced_model():
    root = ROOTS["price"]
    PRICED["yes"] = False
    once = await add_reminder("price", "Tom tat")
    add_loop("price", "doc-tin")
    tf._ensure(root)
    tid = add_job("price", "Gom don")
    asked = []
    real = account_spend.unpriced
    account_spend.unpriced = lambda provider, model: asked.append(1) or real(provider, model)
    NOW["t"] += 120
    with quiet_ticks() as log:
        for _ in range(4):
            await reminder_tick("price")
            await board_pass()
            await loop_tick(root)
    rem, job, state = rem_of("price", once), tf.store.get_task(tid), loop_state("price", "doc-tin")
    check("6. each was tried once, no model ran", len(asked) == 3 and runs_of("price") == 0, (len(asked), RUNS))
    check("6. all three wait", rem["status"] == "pending" and job["status"] == "ready" and job["attempts"] == 0
          and state["last_status"] == "Chờ hạn mức" and not state.get("fail_streak"), (job["status"], job["attempts"], state, rem))
    check("6. one log line at most for each", len(log.getvalue().splitlines()) <= 3, log.getvalue())
    mine = account_background.own_items("price")
    said = [str(mine[k][0].get("waiting")) for k in mine] + [rf._view(rem)["error"], card("price", tid).get("held", "")]
    check("6. the reason is on all three", all("bảng giá" in s or "price table" in s for s in said), said)
    PRICED["yes"] = True
    NOW["t"] += account_background.SPEND_REST_S + 1
    await reminder_tick("price")
    await board_pass()
    check("6. after the rest they run", rem_of("price", once)["status"] == "done"
          and tf.store.get_task(tid)["status"] == "done", (rem_of("price", once), tf.store.get_task(tid)))
    mine = account_background.own_items("price")
    check("6. ... and no old reason stays", not any(r.get("waiting") for r in mine["tasks"] + mine["reminders"]), mine)
    account_spend.unpriced = real


# ---- the owner, and an install without limits ----
async def nobody_else_is_touched():
    asked = []
    real = account_spend.refusal
    account_spend.refusal = lambda *a, **k: asked.append(a) or real(*a, **k)
    owner_engine_calls = sum(1 for who, _tag in RUNS if who not in ROOTS)
    check("nothing ran as the owner", owner_engine_calls == 0, RUNS)
    rem = (await rf.create(SHOP, "Viec cua chu", mode="task", due_at=NOW["t"] + 1, chat_id="web:x", allow_no_channel=True))
    tid = tf.store.enqueue(SHOP, "Viec cua chu", "x", capability="files")
    lf.save_loop(SHOP, {"slug": "cua-chu", "name": "x", "enabled": True, "goal": "custom", "interval_min": 60, "body": "x"})
    NOW["t"] += 10
    ready = await rf.ready_now(SHOP)
    view = tf.board_view(SHOP)
    check("7. the owner's work is offered and never asked about", [r["id"] for r in ready] == [rem["id"]]
          and [r[1] for r in lf.due_rounds(SHOP)] == ["cua-chu"] and tf.store.next_candidate(tf._ensure(SHOP))["id"] == tid
          and not any(x.get("held") for col in view["columns"].values() for x in col) and asked == [], asked)
    account_spend.refusal = real
    access.clear_provider()
    access.set_provider(provider, "test-spend-bg", kinds=["background"])
    account_spend.add("rem", 50)
    check("7. a provider without limits: nobody waits", account_background.spend_wait("rem") == ""
          and tasks._account_hold_reason("rem", ROOTS["rem"]) == "")


_owner = []


def main_client(method, url, form):
    from fastapi.testclient import TestClient
    if not _owner:
        _owner.append(TestClient(main.app))
        _owner[0].post("/auth/login", data={"username": "admin", "password": "matkhau-chu-1"}, headers={"host": "localhost"})
    return _owner[0].request(method, url, data=form, headers={"host": "localhost"}).json()


async def run():
    for part in (the_board, the_loops, the_reminders, the_rust_clock, the_unpriced_model, nobody_else_is_touched):
        try:
            await part()
        except Exception as e:  # noqa: BLE001 - the other parts still say what they find
            import traceback
            traceback.print_exc()
            check(f"{part.__name__} ran to its end", False, f"{type(e).__name__}: {e}")
        PLAN.clear()

asyncio.run(run())
print("ALL OK" if not _fails else f"{len(_fails)} FAILED: {_fails}")
raise SystemExit(1 if _fails else 0)
