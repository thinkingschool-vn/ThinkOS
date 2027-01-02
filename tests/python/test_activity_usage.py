"""Usage per person counts answers, not model calls (ThinkOS Business stage 3, 2027-01-02, account_activity.usage_for).

    python tests/run.py activity_usage      (no network)

Contract:
1. `asks`: one run of the AI for a person, however many model calls it made, on the day it began. A line without a turn
   id is one ask. `plan_asks` ran on a plan only, `unpriced_asks` hold a call without a price. `groups` per day.
2. Every line of a person's tracked turn carries `who.ai_turn`, with or without a noted AI account.
3. `since` gives each account the lines from its mark on. The rest, and lines of ids it does not name, are in `gone`;
   the owner's never are. An id given out again starts at 0, also when the earlier person's run ends after the mark.
4. `log_from` is the first day of the log; a log that is not there is empty and readable, one that cannot be opened is
   not readable.
5. Without `since` every older key has its old value. With it, days follow the time zone as it is set now.
6. Damaged lines and a clock that was wrong for a while cost their own lines only.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import contextlib
import io
import json
import os
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="javis-activity-usage-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)

import account_activity as activity  # noqa: E402
import account_spend    # noqa: E402
import ai_accounts      # noqa: E402
import identity         # noqa: E402
import localefmt        # noqa: E402
import plugin_api       # noqa: E402
import plugins_host     # noqa: E402
import turn_context     # noqa: E402
import usage_store      # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:600]}" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


LOG = _STATE / "usage-events.jsonl"
REAL_NOW, REAL_TZ = localefmt.now, localefmt.tz
HN = timezone(timedelta(hours=7))
CLOCK = {"now": datetime(2026, 12, 30, 12, 0, tzinfo=HN).timestamp(), "tz": HN}
localefmt.tz = lambda: CLOCK["tz"]
localefmt.now = lambda: datetime.fromtimestamp(CLOCK["now"], CLOCK["tz"])


def at(day, hour=9, minute=0, second=0, month=12, year=2026):
    return int(datetime(year, month, day, hour, minute, second, tzinfo=HN).timestamp())


def line(ts, user="an", turn="", *, group="", provider="openrouter", cost=0.01, **extra):
    who = {k: v for k, v in (("user", user), ("ai_turn", turn), ("group", group)) if v}
    return {"ts": ts, "day": datetime.fromtimestamp(ts, HN).strftime("%Y-%m-%d"), "provider": provider, "model": "m/x",
            "in": 100, "out": 20, "cost": cost, "who": who, **extra}


def write(*records):
    LOG.write_bytes(b"".join((r if isinstance(r, bytes) else json.dumps(r).encode()) + b"\n" for r in records))


def quiet(fn, *a, **kw):
    with contextlib.redirect_stderr(io.StringIO()):
        return fn(*a, **kw)


def day_of(answer, user, day):
    return answer["accounts"][user]["days"].get(day) or {}


D30, D29, D28 = "2026-12-30", "2026-12-29", "2026-12-28"

# ---- 1. asks ----
write(line(at(30, 9, 0), turn="t1"), line(at(30, 9, 1), turn="t1"), line(at(30, 9, 2), turn="t1"))
d = day_of(activity.usage_for(["an"]), "an", D30)
check("1. three model calls of one answer: one ask, three turns", (d.get("asks"), d["turns"]) == (1, 3), d)

write(line(at(30, 9)), line(at(30, 10)))
d = activity.usage_for(["an"])["accounts"]["an"]["total"]
check("1. an old line without an id is one ask each", d.get("asks") == 2, d)

write(line(at(29, 23, 58), turn="t1"), line(at(30, 0, 3), turn="t1"), line(at(30, 0, 9), turn="t1"))
days = activity.usage_for(["an"])["accounts"]["an"]["days"]
check("1. one ask over midnight is counted on the day it began, once",
      {k: v.get("asks") for k, v in days.items()} == {D29: 1, D30: 0} and days[D30]["turns"] == 2, days)
one = activity.usage_for(["an"], days=1)["accounts"]["an"]
check("1. an ask that began before the window is not one of the window's", one["total"].get("asks") == 0
      and one["total"]["turns"] == 2, one)
write(line(at(29, 20), turn="t1"), *[line(at(29, 21, m), user="ha") for m in range(40)], line(at(30, 0, 9), turn="t1"))
check("1. also when it began hours before, behind other people's lines",
      activity.usage_for(["an"], days=1)["accounts"]["an"]["total"].get("asks") == 0)

write(line(at(30, 9), turn="t1"), line(at(30, 9, 1), "ha", turn="t1"))
u = activity.usage_for(["an", "ha"])
check("1. a turn id is a person's own", [u["accounts"][x]["total"].get("asks") for x in ("an", "ha")] == [1, 1])

write(line(at(30, 9), turn="p1", provider="codex"), line(at(30, 9, 1), turn="p1", provider="codex"),
      line(at(30, 10), turn="x1", cost=None), line(at(30, 10, 1), turn="x1"),
      line(at(30, 11), turn="m1", provider="codex"), line(at(30, 11, 1), turn="m1"),
      line(at(30, 11, 30), provider="codex"))
d = day_of(activity.usage_for(["an"]), "an", D30)
check("1. asks on a plan, and asks with a call that has no price",
      (d.get("asks"), d.get("plan_asks"), d.get("unpriced_asks")) == (4, 2, 1), d)

write(line(at(30, 9), turn="l1", provider="ollama-local"), line(at(30, 9, 1), provider="ollama-local"),
      line(at(30, 9, 2), turn="l2", provider="ollama-local"), line(at(30, 9, 3), turn="l2"),
      line(at(30, 9, 4), turn="l3", provider="ollama-local"), line(at(30, 9, 5), turn="l3", provider="codex"))
d = day_of(activity.usage_for(["an"]), "an", D30)
check("1. a local model is no plan; with calls on a plan the ask is the plan's", (d["asks"], d["plan_asks"]) == (4, 1), d)

write(line(at(30, 9), turn="g1", group="tm_a"), line(at(30, 9, 1), turn="g1", group="tm_a"),
      line(at(30, 10), turn="g2", group="tm_b"), line(at(30, 11), turn="p"), line(at(29, 9), turn="q"))
u = activity.usage_for(["an"])
check("1. two answers in groups: under their group", day_of(u, "an", D30).get("groups") == {"tm_a": 1, "tm_b": 1}, u)
check("1. a day without one has no such key", "groups" not in day_of(u, "an", D29))

# ---- 2. every line of a person's turn names it ----
LOG.unlink()


def record_as(principal, *, calls=1, track=True, note=""):
    turn = identity.stamp_turn(turn_context.make("dashboard", session_id="s", chat_id="s", la_chu=principal.is_owner),
                               principal, "")
    token, box = turn_context.bind(turn), ai_accounts.track() if track else None
    try:
        if note:
            ai_accounts.note("openrouter", note)
        for _ in range(calls):
            usage_store.record("openrouter", "m/x", 100, 20)
    finally:
        if box is not None:
            ai_accounts.untrack(box)
        turn_context.reset(token)


def written():
    return [json.loads(x)["who"] for x in LOG.read_text(encoding="utf-8").splitlines()]


record_as(identity.user("an", "session"), calls=3)
record_as(identity.user("an", "session"), calls=2, note="acc_1")
record_as(identity.user("ha", "system"))
lines = written()
check("2. a line with a person always names its turn", len(lines) == 6 and all(w.get("ai_turn") for w in lines), lines)
check("2. one id per turn", len({w.get("ai_turn") for w in lines}) == 3)
check("2. an AI account only where one was noted", [bool(w.get("ai_account")) for w in lines] == [False] * 3 + [True] * 2
      + [False], lines)
record_as(identity.owner("session"))
check("2. a turn of the owner that happens inside another's box takes no id", "ai_turn" not in written()[-1], written()[-1])

# ---- 3. since: an account that took over an id ----
made = at(30, 9)
write(line(at(28, 9), turn="o1"), line(at(30, 8), turn="o2"), line(at(30, 8, 30)),      # the earlier "an"
      line(at(30, 8), "binh", turn="b1", group="tm_a"), line(at(30, 8, 1), "binh", turn="b1", group="tm_a"),  # removed
      line(at(30, 8), "ha", turn="h1"), line(at(30, 8), "owner", turn="w1"), line(at(30, 8), ""))
u = activity.usage_for(["an", "ha"], since={"an": made, "ha": at(20)})
new, gone = u["accounts"]["an"], u.get("gone") or {"days": {}, "total": {}}
check("3. lines from before the account was made are not its own",
      new["total"].get("asks") == 0 and new["total"]["turns"] == 0 and not new["days"] and new["last_used"] is None, new)
check("3. they and removed ids are in gone; the owner never is",
      (gone["total"].get("asks"), gone["total"].get("turns"), "owner" in str(gone)) == (4, 5, False), gone)
check("3. gone by day", {k: v["asks"] for k, v in gone["days"].items()} == {D28: 1, D30: 3}, gone)
check("3. gone names nobody", not any(x in json.dumps(gone) for x in ("an\"", "binh", "ha\"")))
check("3. the others keep theirs", u["accounts"]["ha"]["total"].get("asks") == 1)
check("3. without since there is no gone", "gone" not in activity.usage_for(["an"]))
u = activity.usage_for(None, since={"an": made})
check("3. nobody asked for by name: the accounts since names, and the owner",
      set(u["accounts"]) == {"owner"} and u["gone"]["total"]["asks"] == 5, u)
u = activity.usage_for(["an", "binh"], since={"an": "no time", "binh": None})
check("3. a mark that is no time: nothing is theirs",
      [u["accounts"][x]["total"]["asks"] for x in ("an", "binh")] == [0, 0], u)
u = activity.usage_for(["an"], since={"an": 0})
check("3. a mark of 0: all of it is theirs", u["accounts"]["an"]["total"]["asks"] == 3)
u = activity.usage_for([], since={"an": made})
check("3. nobody asked for: gone is still counted", u["accounts"] == {} and u["gone"]["total"]["asks"] == 5, u)

write(line(made - 1), line(made))
check("3. a line of the moment the account was made is its own", [x["total"]["asks"] for x in (
    lambda u: (u["accounts"]["an"], u["gone"]))(activity.usage_for(["an"], since={"an": made}))] == [1, 1])
write(line(at(30, 8, 59), turn="late", group="tm_a"), line(at(30, 9, 5), turn="late"), line(at(30, 9, 9), turn="mine"))
u = activity.usage_for(["an"], since={"an": made})
check("3. a run of the earlier person that ends after the mark is not the new one's",
      (u["accounts"]["an"]["total"]["asks"], u["accounts"]["an"]["total"]["turns"]) == (1, 1)
      and (u["gone"]["total"]["asks"], u["gone"]["total"]["turns"]) == (1, 2), u)
u = activity.usage_for(["an"], days=1, since={"an": at(29, 12)})
check("3. a mark before the window", u["accounts"]["an"]["total"]["asks"] == 2 and u["gone"]["total"]["asks"] == 0, u)

_chat = activity._last_chat
activity._last_chat = lambda uid: float(at(29))
u = activity.usage_for(["an"], since={"an": made + 7200})
check("3. a chat from before the mark is not the last use", u["accounts"]["an"]["last_used"] is None, u)
activity._last_chat = lambda uid: float(made + 7300)
u = activity.usage_for(["an"], since={"an": made + 7200})
check("3. one after it is", u["accounts"]["an"]["last_used"] == made + 7300, u)
check("3. last_used=False asks no chat", activity.usage_for(["an"], since={"an": made + 7200}, last_used=False)
      ["accounts"]["an"]["last_used"] is None)
activity._last_chat = _chat

# ---- 4. the log itself ----
write(b'{"ts": 17', line(at(20, 9), "ha"), line(at(30, 9)))
u = activity.usage_for(["an"])
check("4. the log's first day", u.get("log_from") == "2026-12-20" and u.get("readable") is True, u)
write(line(at(1, 9, month=1, year=2000)), line(at(1, 9, month=1, year=1971)), line(at(20, 9)), line(at(30, 9)))
check("4. lines of a clock not set yet are not where the log begins", activity.usage_for(["an"])["log_from"] == "2026-12-20")
write(line(at(1, 9, month=3)), line(at(30, 9)))
check("4. months without use are", activity.usage_for(["an"])["log_from"] == "2026-03-01")
LOG.unlink()
empty = activity.usage_for(["an"], since={"an": 0})
check("4. no log: nothing, readable", (empty.get("readable"), empty.get("log_from")) == (True, "")
      and empty["accounts"]["an"]["total"]["asks"] == 0 and empty["gone"]["days"] == {}, empty)
LOG.write_bytes(b"")
check("4. an empty log is the same", activity.usage_for(["an"])["log_from"] == "")
LOG.unlink()
LOG.mkdir()                      # there, and cannot be opened
said = io.StringIO()
with contextlib.redirect_stderr(said):
    broken = activity.usage_for(["an"])
check("4. only the kind of the error is logged", "Error" in said.getvalue() and LOG.name not in said.getvalue(),
      said.getvalue())
check("4. a log that cannot be opened says so", broken.get("readable") is False and broken["accounts"] == {}
      and broken["from"] == "", broken)
check("4. also when nobody is asked for", quiet(activity.usage_for, []).get("readable") is False)
LOG.rmdir()
check("4. since that is no mapping: not readable, no exception",
      quiet(activity.usage_for, ["an"], since=5).get("readable") is False)

# ---- 5. older keys, days ----
OLD_DAY = ("turns", "tokens_in", "tokens_out", "cost_usd", "estimated", "plan_turns", "unpriced_turns", "ai_accounts")


def old_keys(answer):
    def cut(b):
        return {k: v for k, v in b.items() if k in OLD_DAY}
    return {"from": answer["from"], "to": answer["to"], "accounts": {
        uid: {"days": {k: cut(v) for k, v in e["days"].items()}, "total": cut(e["total"]), "last_used": e["last_used"]}
        for uid, e in answer["accounts"].items()}}


write(line(at(20, 9)), line(at(29, 23, 59), turn="t1", ai="x"), line(at(30, 0, 1), turn="t1"),
      {**line(at(30, 9), turn="t2"), "who": {"user": "an", "ai_turn": "t2", "ai_account": "openrouter|a"}},
      {**line(at(30, 9, 1), turn="t2"), "who": {"user": "an", "ai_turn": "t2", "ai_account": "openrouter|a"}},
      line(at(30, 9, 2), event_id="e1"), line(at(30, 9, 3), event_id="e1", cost=0.02),
      line(at(30, 9, 4), event_kind="execution"), line(at(30, 9, 5), provider="codex"), line(at(30, 9, 6), cost=None))
old_answer = {"from": "2026-12-24", "to": D30, "accounts": {"an": {"last_used": at(30, 9, 6), "days": {
    D29: {"turns": 1, "tokens_in": 100, "tokens_out": 20, "cost_usd": 0.01, "estimated": True, "plan_turns": 0,
          "unpriced_turns": 0},
    D30: {"turns": 6, "tokens_in": 600, "tokens_out": 120, "cost_usd": 0.05, "estimated": True, "plan_turns": 1,
          "unpriced_turns": 1, "ai_accounts": {"openrouter|a": 1}}},
    "total": {"turns": 7, "tokens_in": 700, "tokens_out": 140, "cost_usd": 0.06, "estimated": True, "plan_turns": 1,
              "unpriced_turns": 1}}}}
new_answer = activity.usage_for(["an"])
check("5. every older key has its old value", old_keys(new_answer) == old_answer, old_keys(new_answer))
check("5. and the same with since", old_keys(activity.usage_for(["an"], since={"an": 0})) == old_answer)

# The zone moves west: 2026-12-30 06:00 in Hanoi is still the 29th in New York, where the lines say the 30th.
CLOCK["now"] = float(at(30, 6))
write(line(at(29, 20)), line(at(30, 1)), line(at(30, 5)))
CLOCK["tz"] = timezone(timedelta(hours=-5))
west = activity.usage_for(["an"], since={"an": 0})
w = {k: v["asks"] for k, v in west["accounts"]["an"]["days"].items()}
no_day_twice = west["to"] == D29 and w == {D29: 3} and west["accounts"]["an"]["total"]["asks"] == 3
# And east: lines written in New York on the 29th, read in Hanoi on the 30th.
CLOCK["tz"] = HN
write({**line(at(30, 1)), "day": D29}, {**line(at(30, 5)), "day": D29})
east = activity.usage_for(["an"], days=1, since={"an": 0})
no_day_twice = no_day_twice and {k: v["asks"] for k, v in east["accounts"]["an"]["days"].items()} == {D30: 2}
check("5. the day follows the configured time zone, also when it changes", no_day_twice, (w, east))
CLOCK["now"] = float(at(30, 12))

# ---- 6. damaged lines, a wrong clock ----
good = [line(at(30, 9), turn="a"), line(at(30, 10), turn="b")]
write(good[0], b'{"ts": 1798600000, "who": {"us', b"\xff\xfe\x00", b"[]", b"null", b'{"ts": NaN, "who": {"user": "an"}}',
      {**good[0], "ts": "0001-01-01T00:00:00"}, b"[" * 100000, {**good[0], "ts": 10 ** 400}, b'{"ts": 1e300, "day": "", "who": {"user": "an"}}', {**good[0], "ts": "x"}, {**good[0], "who": "an"}, good[1])
u = activity.usage_for(["an"], since={"an": 0})
check("6. damaged lines are left out, the others counted", u["accounts"]["an"]["total"]["asks"] == 2 and u["readable"], u)
write({**line(at(30, 9), turn="a"), "in": "many", "out": [], "cost": "x", "event_id": ["e"]}, good[1],
      {**line(at(30, 11), turn="c"), "money": {"amount": "much", "provenance": "estimated"}},
      b'{"ts": %d, "provider": "openrouter", "cost": Infinity, "who": {"user": "an"}}' % at(30, 11, 5))
d = activity.usage_for(["an"])["accounts"]["an"]["total"]
check("6. a line whose numbers cannot be read is a call without a price, not a free one",
      (d["asks"], d["unpriced_asks"], d["cost_usd"]) == (4, 3, 0.01), d)
write(line(at(29, 9), turn="a"), line(at(1, 9, month=1, year=2020), turn="z"), line(at(30, 9), turn="b"))
check("6. one line of a wrong clock in the past does not hide what is before it",
      activity.usage_for(["an"], since={"an": 1})["accounts"]["an"]["total"]["asks"] == 2)
write(*[x for i in range(60) for x in (line(at(30, 9, i), turn=f"k{i}"), line(at(1, 9, month=1, year=2020)))])
check("6. nor do many of them, one by one", activity.usage_for(["an"], since={"an": 1})["accounts"]["an"]["total"]["asks"]
      == 60)
write(good[0], b'{"ts": NaN, "day": "2026-12-30", "provider": "openrouter", "who": {"user": "an"}}')
u = quiet(activity.usage_for, ["an"])
check("6. a time that is no number, without since", u["readable"] and u["accounts"]["an"]["total"]["asks"] == 1, u)
write(line(at(30, 9), turn="a"), line(at(4, 9, month=1, year=2027), turn="z"))
u = activity.usage_for(["an"], since={"an": 0})["accounts"]["an"]
check("6. a line of a clock that was ahead is no day of the window", list(u["days"]) == [D30]
      and u["total"]["asks"] == 1, u)

# A very long log is read from its end: the old part is not parsed.
write(*[line(at(1, 1), turn=f"o{i}") for i in range(20000)], line(at(30, 9), turn="a"))
parsed = [0]
loads = json.loads


def counting(text, *a, **kw):
    parsed[0] += 1
    return loads(text, *a, **kw)


json.loads = counting
try:
    u = activity.usage_for(["an"], since={"an": 0})
finally:
    json.loads = loads
check("6. a long log is read from its end and left early", parsed[0] < 500
      and u["accounts"]["an"]["total"]["asks"] == 1 and u["log_from"] == "2026-12-01", parsed)

# ---- the plugin's door, and the limits that read the same log ----
ctx = plugins_host.PluginContext("made-up", "bundled", _STATE, None)
write(*good)
check("7. ctx.usage_for takes since and last_used",
      ctx.usage_for(["an"], 7, {"an": at(30, 9, 30)}, False)["accounts"]["an"]["total"]["asks"] == 1)
check("7. VERSION is unchanged and the new keys are promised", plugin_api.VERSION == 1
      and {"asks", "plan_asks", "unpriced_asks"} <= set(plugin_api.contract()["activity"]["usage_keys"]))
CLOCK["now"] = time.time()
localefmt.tz, localefmt.now = REAL_TZ, REAL_NOW
now = int(time.time())
write({**line(now), "day": localefmt.today_str()})
check("7. the daily limit reads the same total", account_spend.spent_today("an") == 0.01)

print(f"\n{'FAILED: ' + ', '.join(_fails) if _fails else 'all good'}")
raise SystemExit(1 if _fails else 0)
