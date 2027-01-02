"""Connections, group messages and background work per person, as numbers (ThinkOS Business stage 3, 2027-01-02).

    python tests/run.py activity_counts      (no network)

Contract:
1. account_activity.connection_counts: reads, writes and failures apart, per person, day and connection, from both files
   of the hub's log. Only accounts `since` names, from their mark on; never the owner. `covers_from` once the log turned
   over, and a log that turns over while it is read is counted once.
2. account_activity.group_activity: messages staff wrote, per day and person, in the groups of the teams asked for, and
   the owner's with people in them when asked. Messages of an account that is gone are under "". An archived group only
   with messages in the window.
3. work_counts.background_counts: jobs by what they wait for, and loops that stopped themselves after errors. One
   reading of each store for everybody.
4. None of them names a title, a text, an argument or an error, raises for a store it cannot read (readable False), or
   answers an ordinary plugin.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import contextlib
import io
import json
import os
import sqlite3
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

_TMP = Path(tempfile.mkdtemp(prefix="javis-activity-counts-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
for d in (_STATE, _BRAINS / "Shop" / "Javis" / "loops", _BRAINS / "Kho"):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)

import account_activity as activity  # noqa: E402
import account_background  # noqa: E402
import accounts         # noqa: E402
import config as c      # noqa: E402
import localefmt        # noqa: E402
import plugin_api       # noqa: E402
import plugins_host     # noqa: E402
import self_improve     # noqa: E402
import sessions         # noqa: E402
import task_store       # noqa: E402
import team_store       # noqa: E402
import work_counts      # noqa: E402

_fails = []
SECRET = "SECRET-WORDS"


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:600]}" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


NOISE = io.StringIO()


def quiet(fn, *a, **kw):
    with contextlib.redirect_stderr(NOISE):
        return fn(*a, **kw)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
PEOPLE = ["an", "ha", "binh"] + [f"nv{i}" for i in range(47)]
for uid in PEOPLE:
    accounts.create(uid, uid.title())
MADE = {uid: accounts.since(uid) for uid in PEOPLE}
ANSWERS = []

# ---- 1. connections ----
HN = timezone(timedelta(hours=7))
REAL_NOW, REAL_TZ = localefmt.now, localefmt.tz
CLOCK = {"now": datetime(2026, 12, 31, 12, 0, tzinfo=HN).timestamp(), "tz": HN}
localefmt.tz = lambda: CLOCK["tz"]
localefmt.now = lambda: datetime.fromtimestamp(CLOCK["now"], CLOCK["tz"])
AUDIT, BEFORE = _STATE / "mcp_audit.jsonl", _STATE / "mcp_audit.jsonl.1"


def at(day, hour=9, minute=0, second=0, month=12, year=2026):
    return int(datetime(year, month, day, hour, minute, second, tzinfo=HN).timestamp())


def call(ts, uid="an", conn="sales", cls="read", ok=True, label="Bán hàng", **extra):
    """A line as mcp_hub writes it: the time of the machine without a zone."""
    return {"ts": datetime.fromtimestamp(ts).isoformat(timespec="seconds"), "conn_id": conn, "connector": "pos",
            "label": label, "tool": SECRET, "mode": "full", "cls": cls, "ok": ok, "ms": 3,
            "err": "" if ok else SECRET, "args_keys": [SECRET], **({"user_id": uid} if uid else {}), **extra}


def log(path, *records):
    path.write_bytes(b"".join((r if isinstance(r, bytes) else json.dumps(r).encode()) + b"\n" for r in records))


def counts(since=None, days=7):
    out = quiet(activity.connection_counts, {"an": 0, "ha": 0} if since is None else since, days)
    ANSWERS.append(out)
    return out


D31, D30 = "2026-12-31", "2026-12-30"
log(AUDIT, call(at(30, 23, 59), label="Cũ"), call(at(31, 0, 0)), call(at(31, 9)), call(at(31, 9, 1), cls="write"),
    call(at(31, 9, 2), ok=False), call(at(31, 9, 3), cls="danger", ok=False), call(at(31, 9, 4), cls="", ok=False),
    call(at(31, 9, 5), conn="mail", label="Thư", cls="danger"),
    call(at(31, 9, 6), conn="old", cls=""))
people = counts()["people"]
day = people.get("an", {}).get(D31, {})
check("1. reads, writes and failures apart", day.get("sales") == {"label": "Bán hàng", "reads": 2, "writes": 1, "failed": 3}, day)
check("1. a dangerous call that went through is a write", day.get("mail") == {"label": "Thư", "reads": 0, "writes": 1,
                                                                            "failed": 0}, day)
check("1. a call that went through without a class is a write", day.get("old", {}).get("writes") == 1, day)
check("1. one name per connection, the newest", people["an"].get(D30, {}).get("sales", {}).get("label") == "Bán hàng")
check("1. each call on its day", people["an"].get(D30, {}).get("sales", {}).get("reads") == 1, people)
log(AUDIT, call(at(31, 9), cls="", ok=False))
refused = {k: v for k, v in counts()["people"]["an"][D31]["sales"].items() if k != "label"}
check("1. a refused call is a failure and nothing else", refused == {"reads": 0, "writes": 0, "failed": 1}, refused)
log(AUDIT, call(at(31, 8)), call(at(31, 9), uid=""), call(at(31, 9), uid="owner"), call(at(31, 9), uid="-"),
    call(at(31, 9), uid="ha"), call(at(31, 9), uid="binh"), call(at(31, 10), conn=""),
    call(at(31, 10), conn="javis-terminal", cmd=SECRET), call(at(31, 10)))
people = counts({"an": at(31, 9, 30), "ha": at(31, 9, 30), "owner": 0, "binh": None})["people"]
check("1. calls of the owner, of nobody and from before the account are not there", set(people) == {"an"}
      and people["an"][D31] == {"sales": {"label": "Bán hàng", "reads": 1, "writes": 0, "failed": 0}}, people)
log(AUDIT, call(at(31, 9)), call(at(31, 9), conn="mail", label="Thư của chủ", uid="owner"), call(at(31, 10), uid="owner",
    label="Tên mới"))
people = counts({"an": at(31, 9)})["people"]
check("1. a renamed connection has its newest name, whoever called it last; one only the owner used is not there",
      people == {"an": {D31: {"sales": {"label": "Tên mới", "reads": 1, "writes": 0, "failed": 0}}}}, people)
check("1. a call at the moment the account was made is its own", people["an"][D31]["sales"]["reads"] == 1)
check("1. nobody asked for: nobody there", counts({})["people"] == {})

log(AUDIT, b'{"ts": "2026-12-', call(at(31, 9)), b"[]", b"\xff\xfe", {**call(at(31, 9)), "ts": "soon"},
    {**call(at(31, 9)), "ts": "0001-01-01T00:00:00"}, {**call(at(31, 9)), "ts": 10 ** 400}, b"[" * 100000,
    b'{"ts": "2026-12-31T09:00:00", "x": ' + b"[" * 100000 + b"]" * 100000 + b"}", {**call(at(31, 9)), "ts": None}, {**call(at(31, 9)), "label": None}, call(at(4, 9, month=1, year=2027)),
    call(at(1, 9, month=1, year=2020)), call(at(20, 9)), call(at(31, 9, 5)))
u = counts()
check("1. damaged lines and a wrong clock cost their own lines only", u["readable"]
      and u["people"]["an"] == {D31: {"sales": {"label": "Bán hàng", "reads": 3, "writes": 0, "failed": 0}}}, u)

log(AUDIT, call(at(25, 9)), call(at(31, 9)))
fresh = counts()
log(BEFORE, b'{"ts": "20', call(at(30, 9)), call(at(30, 10)))
turned = counts()
check("1. log_from: the first day of what there is, turned over or not", (bool(fresh["log_from"]), turned["log_from"]) == (True, D30),
      (fresh["log_from"], turned["log_from"]))
check("1. covers_from only after the log turned over", (fresh["covers_from"], turned["covers_from"]) == ("", D30), turned)
check("1. and both files are counted", sum(d["sales"]["reads"] for d in turned["people"]["an"].values()) == 4, turned)
gone_name = [call(at(31, 9), label=""), call(at(31, 9, 1), label=None)]
for newest in gone_name:
    log(AUDIT, newest)
    u = counts()["people"]["an"]
    check("1. the name of a deleted connection does not come back from the older file",
          {d["sales"]["label"] for d in u.values()} == {""}, u)
log(AUDIT, call(at(29, 9)), call(at(31, 9)))
log(BEFORE, b"", b'{"ts": "20')
check("1. an older file nobody can read: what is there begins with the newer one", counts()["covers_from"] == "2026-12-29")
log(AUDIT, b"[]")
check("1. nothing readable in either: nothing is covered before today", counts()["covers_from"] == D31)
log(BEFORE, call(at(30, 9)), call(at(30, 10)))
AUDIT.unlink()
check("1. right after it turned over there is only the older file", counts()["people"]["an"][D30]["sales"]["reads"] == 2
      and counts()["covers_from"] == D30)

# The log turns over between the reading of the one file and of the other.
log(AUDIT, call(at(31, 9)), call(at(31, 10)))
real_lines, turned_over = activity._lines_of, []


def turning(fh):
    yield from real_lines(fh)
    if not turned_over:
        turned_over.append(1)
        fh.close()                      # Windows lets nobody rename an open file
        os.replace(AUDIT, BEFORE)
        log(AUDIT, call(at(31, 11)))


activity._lines_of = turning
u = counts()
activity._lines_of = real_lines
check("1. a log that turns over while it is read is not counted twice",
      u["people"]["an"] == {D31: {"sales": {"label": "Bán hàng", "reads": 2, "writes": 0, "failed": 0}}}, u)
BEFORE.unlink()

log(AUDIT, *[call(at(1, 1)) for _ in range(20000)], call(at(31, 9)))
parsed, loads = [0], json.loads


def counting(text, *a, **kw):
    parsed[0] += 1
    return loads(text, *a, **kw)


json.loads = counting
u = counts()
json.loads = loads
check("1. it is read from its end and left early", parsed[0] < 200 and u["people"]["an"][D31]["sales"]["reads"] == 1, parsed)

CLOCK.update(now=float(at(31, 6)), tz=timezone(timedelta(hours=-5)))
log(AUDIT, call(at(31, 5)))
check("1. the day is that of the configured time zone", list(counts()["people"]["an"]) == [D30])
CLOCK.update(now=float(at(31, 12)), tz=HN)
AUDIT.unlink()
log(AUDIT, b"[]", b"\xff\xfe")
unread = counts()
log(AUDIT, b"", b"  ")
blank = counts()
AUDIT.unlink()
check("1. a log with nothing in it that can be read is not read; an empty one is no log", (unread["readable"], blank["readable"],
      blank["log_from"]) == (False, True, ""), (unread, blank))
check("1. no log: nothing, readable, and no first day", counts() == {"readable": True, "covers_from": "", "log_from": "", "people": {}})
localefmt.tz, localefmt.now = REAL_TZ, REAL_NOW

# ---- 2. group messages ----
check("2. no store of groups yet: none, readable", activity.group_activity(["bt_a"], 7) == {"readable": True, "groups": []})
store, teams = sessions.get_store(), team_store.TeamStore(_STATE / "team.sqlite3")
NOW = time.time()
DAY = localefmt.today_str()


def group(name, business="", people=("an",), brain=str(_BRAINS / "Shop")):
    sid = store.create_session(brain=brain, channel="team:x", title=SECRET, user_id="owner")
    return teams.create_team(brain, name, SECRET, sid, business_team=business, business_team_name=business, people=people)


def say(g, uid="an", ago=0.0, kind="member", role="user", **kw):
    mid = store.append_team_message(g["session_id"], role, SECRET, author_kind=kind, author_ref=uid, **kw)[0]
    if ago:
        store._write(lambda conn: conn.execute("UPDATE messages SET ts=? WHERE id=?", (NOW - ago, mid)))


def groups(*a, **kw):
    out = quiet(activity.group_activity, *a, **kw)
    ANSWERS.append(out)
    return out["groups"]


_since = accounts.since        # "an" and "ha" were made long ago, as far as the messages below can tell
accounts.since = lambda uid: NOW - 90 * 86400 if uid in ("an", "ha") else _since(uid)
ga = group("A", "bt_a", ("an", "ha"))
for args in (("an",), ("an",), ("ha",)):
    say(ga, *args)
say(ga, "owner", kind="owner")
say(ga, "ag_1", kind="agent", role="assistant")
say(ga, "ag_1", kind=sessions.GROUP_ANSWER, role=sessions.GROUP_ANSWER, meta={"asker": "an"})
say(ga, "", kind="system", role="system")
g = groups(["bt_a"], 7)[0]
check("2. only messages staff wrote", g["days"] == {DAY: {"an": 2, "ha": 1}}, g)
teams.add_person(ga["team_id"], "binh")
teams.remove_person(ga["team_id"], "binh")
g = groups(["bt_a"], 7)[0]
check("2. who was taken out is not one of its people", g["people"] == 2, g)
check("2. what a group says of itself", {k: v for k, v in g.items() if k not in ("days", "last")}
      == {"team_id": ga["team_id"], "name": "A", "business_team": "bt_a", "brain": "Shop", "status": "active",
          "people": 2}, g)
check("2. when the last one was", abs(g["last"] - time.time()) < 60)
own, empty = group("Của chủ"), group("Chỉ trợ lý", people=())
names_without, names_with = ([x["name"] for x in groups(["bt_a"], 7, owner_groups=flag)] for flag in (False, True))
check("2. the owner's groups only when asked, and only with people in", (names_without, sorted(names_with))
      == (["A"], ["A", "Của chủ"]), (names_without, names_with))
check("2. an unknown or empty team id matches no group", groups([""], 7) == [] and groups(["bt_zz"], 7) == []
      and groups([None, 5], 7) == [] and groups([], 7) == [])
check("2. and with the owner's asked for, only those", [x["name"] for x in groups([""], 7, True)] == ["Của chủ"])

gb = group("B", "bt_b")
say(gb, "an", ago=10 * 86400)
old = groups(["bt_b"], 7)[0]
check("2. a message before the window is no number, and still the last", old["days"] == {}
      and abs(old["last"] - (NOW - 10 * 86400)) < 2, old)
check("2. a window that holds it", sum(sum(x.values()) for x in groups(["bt_b"], 30)[0]["days"].values()) == 1)
quiet_group = group("C", "bt_b")
check("2. a group nobody wrote in", next(x for x in groups(["bt_b"], 7) if x["name"] == "C")["last"] is None)
teams.update(gb["team_id"], status="archived")
check("2. an archived group only with messages in the window", ([x["name"] for x in groups(["bt_b"], 7)],
      sorted(x["name"] for x in groups(["bt_b"], 30))) == (["C"], ["B", "C"]))
say(quiet_group, "binh", ago=3600)          # this "binh" was made a moment ago
say(quiet_group, "khoa")                    # no such account
say(quiet_group, "binh")
d = {}
for x in next(x for x in groups(["bt_b"], 7) if x["name"] == "C")["days"].values():
    for who, n in x.items():
        d[who] = d.get(who, 0) + n
check("2. messages of an account that is gone are not the new one's", d == {"": 2, "binh": 1}, d)

# ---- 3. background work ----
tasks = task_store.TaskStore(_STATE / "kanban.sqlite3")
SHOP = str((_BRAINS / "Shop").resolve())


def atomic(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")


loops = self_improve.LoopFeature.__new__(self_improve.LoopFeature)
loops.deps = SimpleNamespace(brain_root=lambda b: b, atomic_write_text=atomic)
account_background.bind(loops=loops, tasks=SimpleNamespace(store=tasks),
                        brains=lambda: [SHOP, str(_BRAINS / "Shop"), str(_BRAINS / "Kho")])
made = [0]


def job(uid, status, kind="", lane=""):
    made[0] += 1
    tid = tasks.enqueue(brain_root=SHOP, title=f"{SECRET} {made[0]}", intent=SECRET, user_id=uid)
    with tasks._lock:
        tasks._db.execute("UPDATE tasks SET status=?, block_kind=?, block_reason=?, lane=? WHERE id=?",
                          (status, kind, SECRET, lane, tid))
        tasks._db.commit()


def loop(slug, uid, since=None, enabled=True):
    fp = _BRAINS / "Shop" / "Javis" / "loops" / f"{slug}.md"
    who = f"account: {{id: {uid}, since: {MADE[uid] if since is None else since}}}\n" if uid else ""
    fp.write_text(f"---\nname: {SECRET}\nenabled: {str(enabled).lower()}\n{who}---\n{SECRET}\n", encoding="utf-8")


def background(ids):
    out = quiet(work_counts.background_counts, ids)
    ANSWERS.append(out)
    return out


accounts.since = _since
job("an", "running")
job("an", "ready")
job("an", "blocked", "handover")
job("an", "blocked", "failed")
job("an", "blocked", "needs_input")
job("an", "done")
job("an", "team_blocked", "failed", lane="team")
job("", "running")
job("nv1", "blocked", "capability")
job("nv1", "blocked", task_store.ACCEPTANCE_FAILED)
job("nv1", "blocked", "limit")
job("nv1", "review")
job("nv2", "blocked", "handover")
job("nv2", "ready", "spend")
job("nv2", "triage")
job("nv2", "todo")
job("nv2", "cancelled", "cancelled")
loop("a", "an")
state = {}
for _ in range(3):              # what three rounds that failed leave behind
    state.update(loops._next_state(state, {"failed": True, "day": DAY, "ended_at": 1.0, "summary": SECRET, "verify": ""}))
held = {"auto_paused_reason": SECRET, "fail_streak": 0}
loop("b", "an")                 # paused because a right was taken back, not for an error
loop("c", "an", enabled=False)  # switched off since
loop("d", "ha", since=1)        # of an earlier "ha"
loop("e", "")                   # the owner's
loop("f", "nv1")                # fails, and still goes on
loop("g", "nv1")                # switched on again by hand
atomic(_BRAINS / "Shop" / "Javis" / "loop-state.json", json.dumps({
    "a": state, "b": held, "c": state, "d": state, "e": state, "f": {"fail_streak": 2, "auto_paused_reason": ""},
    "g": {"fail_streak": 3, "auto_paused_reason": ""}}))
out = background(["an", "ha", "nv1", "nv2", "owner", "nobody!"])
b = out["people"]
check("3. blocked jobs by their reason", b["an"] == {"running": 1, "waiting": 2, "failed": 1, "asks": 1,
                                                     "stopped_loops": 1}, b)
check("3. a question, a right, a result to approve, a job the limit stopped for good: they wait for a person", b["nv1"] == {
    "running": 0, "waiting": 0, "failed": 0, "asks": 4, "stopped_loops": 0}, b)
check("3. the queue, with or without the limit, and a handover: waiting", b["nv2"] == {
    "running": 0, "waiting": 4, "failed": 0, "asks": 0, "stopped_loops": 0}, b)
check("3. a loop of an earlier person with this id is not theirs", b["ha"]["stopped_loops"] == 0, b)
check("3. whoever is asked for is there, and nobody else", set(b) == {"an", "ha", "nv1", "nv2"} and out["readable"], b)

reads, real_read = {}, Path.read_text
queries = []
Path.read_text = lambda self, *a, **kw: (reads.__setitem__(self.name, reads.get(self.name, 0) + 1)
                                         if self.parent.name in ("loops", "Javis") else None) or real_read(self, *a, **kw)
tasks._db.set_trace_callback(queries.append)
out = background(PEOPLE)
tasks._db.set_trace_callback(None)
Path.read_text = real_read
check("3. one sweep for fifty people", len(out["people"]) == 50 and max(reads.values()) == 1
      and {"a.md", "f.md"} <= set(reads) and len(queries) == 1, (reads, queries))
check("3. nobody asked for", background([]) == {"readable": True, "people": {}})

# ---- 4. nothing that says what the work is; stores that cannot be read; who may ask ----
leaks = [a for a in ANSWERS if SECRET in json.dumps(a, ensure_ascii=False)]
check("4. no title, text, argument or error anywhere", len(ANSWERS) > 20 and leaks == [], (len(ANSWERS), leaks[:1]))

NOISE.truncate(0)
states = []
AUDIT.mkdir()
states.append(quiet(activity.connection_counts, {"an": 0}, 7)["readable"])
AUDIT.rmdir()
log(AUDIT, call(int(time.time())))
BEFORE.mkdir()
half = quiet(activity.connection_counts, {"an": 0}, 7)
BEFORE.rmdir()
real_path, bad = activity._state_dir, _TMP / "bad"
bad.mkdir()
(bad / "team.sqlite3").write_bytes(SECRET.encode() * 400)
activity._state_dir = lambda: bad
states.append(quiet(activity.group_activity, ["bt_a"], 7)["readable"])
activity._state_dir = real_path


def torn(*_a):
    raise sqlite3.DatabaseError(SECRET)


real_groups, team_store.TeamStore.staff_groups = team_store.TeamStore.staff_groups, torn
quiet(activity.group_activity, ["bt_a"], 7)
team_store.TeamStore.staff_groups = real_groups
real_counts = tasks.counts_by_user
tasks.counts_by_user = torn
states.append(quiet(work_counts.background_counts, ["an"])["readable"])
tasks.counts_by_user = real_counts
check("4. a store that cannot be read: readable False, no exception", states == [False, False, False], states)
check("4. one of the two files is not enough", half == {"readable": False, "covers_from": "", "log_from": "", "people": {}}, half)
real_state = loops.read_state


def closed(brain):
    raise PermissionError(SECRET)


loops.read_state = closed
check("4. nor is half of the background work", quiet(work_counts.background_counts, ["an"]) == {"readable": False, "people": {}})
loops.read_state = real_state
account_background._FEATURES["brains"] = torn
check("4. nor a list of brains that fails", quiet(work_counts.background_counts, ["an"])["readable"] is False)
kept = account_background._FEATURES.pop("tasks")
check("4. a store this process does not have", quiet(work_counts.background_counts, ["an"])["readable"] is False)
account_background._FEATURES["tasks"] = kept
check("4. arguments that make no sense", [quiet(fn, *a)["readable"] for fn, a in (
    (activity.connection_counts, (5, 7)), (activity.connection_counts, ({"an": 0}, "x")),
    (activity.group_activity, (["bt_a"], "x")), (activity.group_activity, (5, 7)))] == [False] * 4)
check("4. the logs hold no such words either", SECRET not in NOISE.getvalue() and NOISE.getvalue(), NOISE.getvalue()[:300])


def refused_by(source):
    ctx = plugins_host.PluginContext("made-up", source, _STATE, None)
    out = []
    for ask in (lambda: ctx.connection_counts({"an": 0}, 7), lambda: ctx.group_activity(["bt_a"], 7),
                lambda: ctx.background_counts(["an"])):
        try:
            ask()
            out.append(False)
        except PermissionError:
            out.append(True)
    return out


account_background._FEATURES["brains"] = lambda: [SHOP]
refused_plugin = refused_by("vault") == [True] * 3 and refused_by("user") == [True] * 3
check("4. an ordinary plugin may not ask", refused_plugin)
check("4. a bundled one and one of a pack may", refused_by("bundled") + refused_by("pack") == [False] * 6)
ctx = plugins_host.PluginContext("made-up", "bundled", _STATE, None)
check("4. through ctx the same answers", ctx.group_activity(["bt_a"], 7, owner_groups=True)["groups"]
      and ctx.background_counts(["an"])["people"]["an"]["running"] == 1
      and ctx.connection_counts({"an": 0}, 7)["people"]["an"])
check("4. VERSION is unchanged and the keys are promised", plugin_api.VERSION == 1
      and {"connection_count_keys", "group_keys", "background_keys"} <= set(plugin_api.contract()["activity"]))
tasks.close()

print(f"\n{'FAILED: ' + ', '.join(_fails) if _fails else 'all good'}")
raise SystemExit(1 if _fails else 0)
