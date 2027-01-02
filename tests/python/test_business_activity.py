"""ThinkOS Business: the two routes of the Activity tab, over logs written by hand.

    python tests/run.py business_activity      (no network, no vendor sign-in)

1. The numbers are those of the log: periods, the time before, somebody in two teams, people who left, a reused id.
2. A manager sees the teams they run, each person from when they came into that team, days and no times, the connections
   and group chats of the team only. Comparing numbers, asking again and being moved tell nothing more.
3. Somebody not told yet has no number anywhere, and the page is told how many they are.
4. Each rule of "needs attention", one below and one at its threshold, and where its button leads.
5. A log that cannot be read is said, never shown as 0. A new install is empty and no error.
6. One reading of the logs for all who ask within a minute; rights count at once.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import contextlib
import io
import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import _business            # noqa: E402

env = _business.boot()
accounts, store, STATE = env.accounts, env.store, env.state

import account_activity     # noqa: E402
import account_background   # noqa: E402
import localefmt            # noqa: E402
import mcp_store            # noqa: E402
import sessions             # noqa: E402
import team_store           # noqa: E402

attention, dates, live, readings, told = (_business.part(name) for name in (
    "attention", "dates", "live", "readings", "told"))
_fails = []
PAGE = "/ext/thinkos-business/"
HN = timezone(timedelta(hours=7))
TODAY = datetime(2026, 12, 30, 12, 0, tzinfo=HN)
localefmt.tz, localefmt.now = lambda: HN, lambda: TODAY
dates.now = TODAY.timestamp
SECRET = "chuyen-bi-mat"
ANSWERS = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(detail)[:700]}]" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


def ago(days, hour=9.0):
    """Epoch seconds of an hour of the day `days` days ago."""
    return (TODAY.replace(hour=0) - timedelta(days=days) + timedelta(hours=hour)).timestamp()


def day(days):
    return (TODAY - timedelta(days=days)).strftime("%Y-%m-%d")


def get(uid, route, **params):
    r = env.client(uid).get(PAGE + route, params=params)
    ANSWERS.append((uid, r.text))
    return r


def overview(uid="", days=7):
    return get(uid, "api/activity", days=days).json()


def team(uid, tid, days=7, **more):
    return get(uid, "api/activity-team", id=tid, days=days, **more).json()


def by_name(answer):
    return {t["name"]: t for t in answer["teams"]}


def row_of(answer, uid):
    return next((p for p in answer["people"] if p["id"] == uid), None)


def post(route, **body):
    r = env.client("").post(PAGE + route, json={"rev": store.read()["rev"], **body})
    assert r.status_code == 200, r.text
    return r.json()


def fresh():
    """Forget the numbers kept for a minute."""
    live.of(SimpleNamespace(data_dir=store.path.parent)).readings._kept = (None, 0.0, None)


def account(uid, name, teams=(), made=80, role="member", since=None, joined=True, is_told=True, **more):
    """An account made `made` days ago, in each team since then or since `since` {team: days ago}."""
    if accounts.get(uid) is None:
        accounts.create(uid, name, "mat-khau-thu-1" if joined else "")
    created = ago(made, 8)
    records = accounts._read_to_change()
    records[uid] = {**records[uid], "created": created}
    accounts._write(records)
    record = {"since": created, "joined": joined, "role": role, "teams": list(teams), "grants": {}, "spend_usd": "unlimited",
              "team_since": {t: ago(since[t], 10) if since and t in since else created for t in teams}, **more}
    if is_told:
        record["told"] = created
    store.change(lambda doc: {**doc, "people": {**doc["people"], uid: record}})


def patch(uid, **more):
    store.change(lambda doc: {**doc, "people": {**doc["people"], uid: {**doc["people"][uid], **more}}})


def use(uid, days, turn="", cost=0.5, group="", provider="openrouter", hour=9.0):
    ts = ago(days, hour)
    who = {k: v for k, v in (("user", uid), ("ai_turn", turn), ("group", group)) if v}
    return {"ts": int(ts), "day": day(days), "provider": provider, "model": "m/x", "in": 1, "out": 1, "cost": cost,
            "who": who}


def called(uid, days, conn, cls="read", ok=True, label="ten cu"):
    return {"ts": datetime.fromtimestamp(ago(days)).isoformat(timespec="seconds"), "user_id": uid, "conn_id": conn,
            "label": label, "tool": SECRET, "cls": cls, "ok": ok, "error": SECRET, "args_keys": [SECRET]}


def log(name, *records):
    (STATE / name).write_text("".join(json.dumps(r) + "\n" for r in sorted(records, key=lambda r: str(r["ts"]))),
                              encoding="utf-8")
    fresh()


def usage(*records):
    log("usage-events.jsonl", *records)


def audit(*records):
    log("mcp_audit.jsonl", *records)


JOBS = []       # (user id, status, why it is blocked, how many)
account_background.bind(tasks=SimpleNamespace(store=SimpleNamespace(counts_by_user=lambda: list(JOBS))),
                        loops=account_background._FEATURES.get("loops") or SimpleNamespace(), brains=lambda: [])

for brain in ("Cong-ty", "Shop", "Kho"):
    (env.brains / brain / "Javis").mkdir(parents=True)

# ---- 5. a new install ----
empty = overview()
check("5. a new install: nothing, readable, no comparison", empty["teams"] == [] and not empty["compare"]
      and all(empty["readable"].values()) and empty["attention"] == [] and empty["attention_more"] == 0
      and empty["total"]["asks"] == 0 and empty["total"]["asks_before"] is None, empty)

post("api/setup", company_brain="Cong-ty")
POS, _ = mcp_store.add_connection("custom", {"label": "Bán hàng", "url": "http://x.example/mcp"})
BOOKS, _ = mcp_store.add_connection("custom", {"label": "Kế toán", "url": "http://x.example/mcp"})
kd = post("api/team", name="Kinh doanh", grants={"brains": {"Shop": "view"}, "connections": {POS: "safe"}})["id"]
nd = post("api/team", name="Nội dung", grants={"connections": {BOOKS: "readonly"}})["id"]
account("ql", "Quản", [kd], role="manager")
account("ql2", "Quản Hai", [kd, nd], role="manager")
account("an", "An", [kd])
account("ha", "Hà", [kd, nd])
account("binh", "Bình", [nd])
account("cu", "Cúc")
store.change(lambda doc: {**doc, "teams": {**doc["teams"], kd: {**doc["teams"][kd], "managers": ["ql", "ql2"]},
                                           nd: {**doc["teams"][nd], "managers": ["ql2"]}}})

# ---- 1. the numbers ----
LOG = [use("an", 70), use("an", 6, "t1"), use("an", 6, "t1"), use("an", 0, "t2", provider="anthropic-cli", cost=None),
       use("an", 7, "t3"), use("an", 13, "t4"), use("an", 14, "t5"),
       use("ha", 1), use("ha", 1), use("ha", 2), use("ha", 3, cost=None), use("ha", 4),
       use("nghi", 2, cost=2.0), use("nghi", 9), use("", 1)]
usage(*LOG)
week = overview()
BY_HAND = {"id": kd, "name": "Kinh doanh", "members": 4, "active": 2, "asks": 7, "asks_before": 2, "cost_usd": 3.0,
           "cost_before": 1.0, "estimated": True, "plan_asks": 1, "unpriced_asks": 1, "held_back": False}
check("1. numbers equal a log counted by hand", by_name(week)["Kinh doanh"] == BY_HAND, by_name(week)["Kinh doanh"])
check("1. a person in two teams is in both, and once in the total",
      (by_name(week)["Kinh doanh"]["asks"], by_name(week)["Nội dung"]["asks"], week["total"]["asks"],
       week["total"]["members"]) == (7, 5, 7, 6), week)
check("1. who is in no team, and who left", (week["loose"]["members"], week["loose"]["asks"], week["gone"])
      == (1, 0, {"asks": 1, "cost_usd": 2.0}), week)
check("1. the period", (week["days"], week["from"], week["to"], week["compare"], week["untold"])
      == (7, day(6), day(0), True, 0), week)
check("1. no percent when there was nothing before", by_name(week)["Nội dung"]["asks_before"] is None
      and by_name(week)["Nội dung"]["cost_before"] is None and week["loose"]["asks_before"] is None)
month = overview(days=30)
check("1. thirty days", (month["from"], by_name(month)["Kinh doanh"]["asks"]) == (day(29), 10), month)
check("1. without a period: seven days", get("", "api/activity").json()["days"] == 7)
usage(*LOG, use("an", 30), use("an", 59), use("an", 60))
check("1. thirty days before those", by_name(overview(days=30))["Kinh doanh"]["asks_before"] == 2)
usage(*[r for r in LOG if r["ts"] > ago(12)])
short = overview()
check("1. no percent when the log begins after the time before", (short["compare"], by_name(short)["Kinh doanh"]["asks_before"])
      == (False, None), short)
usage(*LOG)
detail = team("", kd)
check("1. a team day by day", [(d["day"], d["asks"]) for d in detail["days"]]
      == [(day(6), 1), (day(5), 0), (day(4), 1), (day(3), 1), (day(2), 1), (day(1), 2), (day(0), 1)], detail["days"])
check("1. one person of it", {k: row_of(detail, "an")[k] for k in ("asks", "cost_usd", "plan_asks", "unpriced_asks", "last_day",
      "last_at", "also_elsewhere")} == {"asks": 2, "cost_usd": 1.0, "plan_asks": 1, "unpriced_asks": 0, "last_day": day(0),
      "last_at": int(ago(0)), "also_elsewhere": False}, row_of(detail, "an"))
check("1. in alphabetical order, never by how much", [p["id"] for p in detail["people"]] == ["an", "ha", "ql", "ql2"], detail)
check("1. work outside this team is said", row_of(detail, "ha")["also_elsewhere"] is True)
mine = team("", kd, person="ha")
check("1. one person alone: their row, days and connections", [p["id"] for p in mine["people"]] == ["ha"]
      and sum(d["asks"] for d in mine["days"]) == 5 and "groups" not in mine, mine)
check("1. nobody's team", [p["id"] for p in team("", "")["people"]] == ["cu"] and team("", "")["name"] == "")

records = accounts._read_to_change()
accounts._write({**records, "an": {**records["an"], "created": ago(0, 10)}})
patch("an", since=ago(0, 10), team_since={kd: ago(0, 10)}, joined_at=ago(0, 10))
again = team("", kd)
check("1. an id given out again begins at 0", (row_of(again, "an")["asks"], row_of(again, "an")["last_day"],
      row_of(again, "an")["last_at"]) == (0, None, None), row_of(again, "an"))
check("1. ... and the earlier person's work is with those who left", overview()["gone"] == {"asks": 3, "cost_usd": 3.0})
account("an", "An", [kd])

account("cu", "Cúc", made=59)
young = row_of(team("", ""), "cu")["none_in_days"]
account("cu", "Cúc", made=80, joined_at=ago(5))
late = row_of(team("", ""), "cu")["none_in_days"]
account("cu", "Cúc", made=80, joined_at=ago(61))
check("1. no use in the days that were read: how many, when they were here before that; else it is a never",
      (young, late, row_of(team("", ""), "cu")["none_in_days"], row_of(team("", kd), "an")["none_in_days"]) == (0, 0, 60, 0),
      (young, late, row_of(team("", ""), "cu")))
account("cu", "Cúc")

# ---- 2. what a manager sees ----
seen = overview("ql")
EXPECTED = {"ok", "days", "from", "to", "readable", "compare", "untold", "untold_locked", "teams", "attention", "attention_more"}
check("2. a manager gets only teams they run, no loose, gone or total", set(seen) == EXPECTED
      and list(by_name(seen)) == ["Kinh doanh"], seen)
check("2. ... all of theirs", list(by_name(overview("ql2"))) == ["Kinh doanh", "Nội dung"])
accounts.create("khoa", "Khóa", "mat-khau-thu-1")
account("khoa", "Khóa", [kd], role="manager")
locked = env.client("khoa")
accounts.set_status("khoa", accounts.LOCKED)
account("bo", "Bỏ", [kd], role="member")
codes = [get("ql", "api/activity-team", id=nd).status_code, get("ql", "api/activity-team", id="khong-co").status_code,
         get("bo", "api/activity").status_code, get("an", "api/activity-team", id=kd).status_code,
         locked.get(PAGE + "api/activity").status_code, get(None, "api/activity").status_code]
check("2. another team, no team, no longer a manager, a member, locked, signed out",
      codes[:4] == [404, 404, 403, 403] and codes[4] in (401, 403) and codes[5] == 401, codes)
not_mine, none = (env.client("ql").get(PAGE + "api/activity-team", params={"id": tid}).text for tid in (nd, "khong-co"))
check("2. ... a team that is not theirs is answered like no team", not_mine == none and nd not in not_mine, (not_mine, none))
check("2. people in no team are the owner's", get("ql", "api/activity-team", id="").status_code == 404)
check("2. somebody of another team is nobody", get("ql", "api/activity-team", id=kd, person="binh").status_code == 404)
for uid in ("khoa", "bo"):
    accounts.remove(uid)
    store.change(lambda doc: {**doc, "people": {k: v for k, v in doc["people"].items() if k != uid}})

patch("ha", team_since={kd: ago(3, 10), nd: accounts.get("ha")["created"]})
audit(called("ha", 3, POS), called("ha", 2, POS), called("ha", 1, BOOKS), called("ha", 1, BOOKS, cls="write"),
      called("an", 1, POS, cls="write"), called("an", 1, POS, ok=False))
ha = row_of(team("ql", kd), "ha")
check("2. work from before they came into this manager's team is not shown", (ha["asks"], ha["seen_from"]) == (3, day(2)), ha)
check("2. ... nor from the day they came in, nor in days, sums or connections",
      [d["asks"] for d in team("ql", kd)["days"]] == [1, 0, 0, 0, 1, 2, 1]
      and by_name(overview("ql"))["Kinh doanh"]["asks"] == 5 and ha["calls"] == 1, ha)
flags = {(who, days): [t["held_back"] for t in overview(who, days)["teams"]] for who, days in (("", 7), ("ql", 7), ("ql2", 7))}
check("2. ... which the overview says, by team and only to the manager", flags
      == {("", 7): [False, False], ("ql", 7): [True], ("ql2", 7): [True, False]}, flags)
check("2. ... and the row of the person", [(row_of(team(who, kd), uid)["held_back"]) for who, uid in (("ql", "ha"), ("ql", "an"), ("", "ha"))]
      == [True, False, False])
patch("ha", team_since={kd: ago(10, 10), nd: accounts.get("ha")["created"]})
check("2. came in before the period: the period is whole, their time before that is still held back", (by_name(overview("ql"))
      ["Kinh doanh"]["held_back"], row_of(team("ql", kd), "ha")["held_back"], row_of(team("ql", kd), "ha")["seen_from"]) == (False, True, ""))
patch("ha", team_since={kd: ago(3, 10), nd: accounts.get("ha")["created"]})
both = by_name(overview("ql2"))
check("2. in two teams of one manager: a start for each", (both["Kinh doanh"]["asks"], both["Nội dung"]["asks"]) == (5, 5), both)
check("2. a time before that is partly hidden is no comparison", (both["Kinh doanh"]["asks_before"],
      by_name(overview())["Kinh doanh"]["asks_before"]) == (None, 2), both)
patch("ha", team_since={kd: ago(0, 8), nd: accounts.get("ha")["created"]})
ha = row_of(team("ql", kd), "ha")
check("2. moved into the team today: nothing yet, no last day, no jobs", (ha["asks"], ha["last_day"], ha["jobs"],
      ha["seen_from"]) == (0, None, None, day(-1)), ha)
patch("ha", team_since={nd: accounts.get("ha")["created"]})
check("2. nobody knows since when: nothing yet either", row_of(team("ql", kd), "ha")["asks"] == 0)
patch("ha", team_since={kd: accounts.get("ha")["created"], nd: accounts.get("ha")["created"]})

full, part = team("", kd), team("ql", kd)
ha = row_of(part, "ha")
check("2. other connections: a yes, no name, no number", (ha["other_connections"], ha["calls"]) == (True, 2)
      and part["connections"] == [{"label": "Bán hàng", "reads": 2, "writes": 1, "failed": 1}], part)
check("2. the owner has every name, as it is now", [c["label"] for c in full["connections"]] == ["Bán hàng", "Kế toán"]
      and row_of(full, "ha")["calls"] == 4 and row_of(full, "ha")["other_connections"] is False, full["connections"])
check("2. granted to another team of theirs is not granted to this one",
      (row_of(team("ql2", kd), "ha")["other_connections"], [c["label"] for c in team("ql2", nd)["connections"]])
      == (True, ["Kế toán"]))
check("2. nobody used another: a no", row_of(part, "an")["other_connections"] is False)
store.change(lambda doc: {**doc, "teams": {**doc["teams"], kd: {**doc["teams"][kd], "grants": {"brains": {"Shop": "view"}}}}})
check("2. a grant taken back hides the name at once", team("ql", kd)["connections"] == []
      and row_of(team("ql", kd), "an")["other_connections"] is True)
store.change(lambda doc: {**doc, "teams": {**doc["teams"], kd: {**doc["teams"][kd], "grants": {
    "brains": {"Shop": "view"}, "connections": {POS: "safe"}}}}})

# Group chats.
chats, groups = sessions.get_store(), team_store.TeamStore(STATE / "team.sqlite3")
UID = {t: store.read()["teams"][t]["uid"] for t in (kd, nd)}


def group(name, business, people=("an", "ha"), brain="Shop"):
    root = str(env.brains / brain)
    sid = chats.create_session(brain=root, channel="team:x", title=SECRET, user_id="owner")
    return groups.create_team(root, name, SECRET, sid, business_team=business, business_team_name=business, people=people)


def say(g, uid, days):
    mid = chats.append_team_message(g["session_id"], "user", SECRET, author_kind="member", author_ref=uid)[0]
    chats._write(lambda conn: conn.execute("UPDATE messages SET ts=? WHERE id=?", (ago(days), mid)))


weekly, lost = group("Nội dung tuần", UID[kd], ("an", "ha", "binh")), group("Nhóm ở kho", UID[kd], brain="Kho")
theirs, own = group("Chuyện riêng team kia", UID[nd]), group("Của chủ", "", people=("cu",))
for g, uid, n in ((weekly, "an", 2), (weekly, "an", 9), (weekly, "ha", 1), (weekly, "nghi", 0), (lost, "an", 1), (theirs, "ha", 1), (weekly, "binh", 3),
                  (own, "cu", 5)):
    say(g, uid, n)
usage(*LOG, use("an", 2, "g1", group=weekly["team_id"]))
part, full = team("ql", kd), team("", kd)
check("2. a group of another team or a brain the team lost is not there",
      part["groups"] == [{"name": "Nội dung tuần", "messages": 2, "asks": 1, "last_day": day(1)}], part["groups"])
check("2. the owner sees all groups of the team, and their own with the people in no team",
      sorted(g["name"] for g in full["groups"]) == ["Nhóm ở kho", "Nội dung tuần"]
      and [(g["name"], g["messages"]) for g in team("", "")["groups"]] == [("Của chủ", 1)], full["groups"])
check("2. ... with what somebody wrote who is not in the team; a manager without", [g["messages"] for g in full["groups"]
      if g["name"] == "Nội dung tuần"] == [4] and part["groups"][0]["messages"] == 2, full["groups"])
usage(*LOG, use("an", 2, "g1", group=weekly["team_id"]), use("nghi", 1, "g2", group=weekly["team_id"]))
check("2. ... and of somebody who left: for the owner in every number of the group, for a manager in none",
      [next({k: g[k] for k in ("messages", "asks", "last_day")} for g in team(who, kd)["groups"] if g["name"] == "Nội dung tuần")
       for who in ("", "ql")] == [{"messages": 4, "asks": 2, "last_day": day(0)}, {"messages": 2, "asks": 1, "last_day": day(1)}],
      (team("", kd)["groups"], team("ql", kd)["groups"]))
records = accounts._read_to_change()
accounts._write({**records, "an": {**records["an"], "created": ago(0, 11)}})
patch("an", since=ago(0, 11), team_since={kd: ago(0, 11)}, told=ago(0, 11))
fresh()
check("2. ... the same for the earlier person of an id given out again", [[g["messages"] for g in team(who, kd)["groups"]
      if g["name"] == "Nội dung tuần"] for who in ("", "ql")] == [[4], [1]] and row_of(team("", kd), "an")["asks"] == 0)
account("an", "An", [kd])
check("2. a message alone is use", overview()["loose"]["active"] == 1 and row_of(team("", ""), "cu")["last_day"] == day(5)
      and row_of(team("", ""), "cu")["last_at"] is None, team("", ""))
usage(*LOG, use("an", 2, "g1", group=weekly["team_id"]), use("cu", 6))
check("2. ... and when that was later than the last use of AI, its hour is not known",
      [row_of(team("", ""), "cu")[k] for k in ("asks", "last_day", "last_at")] == [1, day(5), None], team("", ""))
usage(*LOG, use("an", 2, "g1", group=weekly["team_id"]))
patch("ha", team_since={kd: ago(1, 10), nd: accounts.get("ha")["created"]})
check("2. messages from before they came in are not counted", team("ql", kd)["groups"][0]["messages"] == 1)
patch("ha", team_since={kd: accounts.get("ha")["created"], nd: accounts.get("ha")["created"]})
with contextlib.closing(groups._conn()) as c, c:
    c.execute("UPDATE teams SET status='archived' WHERE team_id=?", (theirs["team_id"],))
check("2. an archived group only while something was written there in the period",
      [g["name"] for g in team("", nd)["groups"]] == ["Chuyện riêng team kia"])
chats._write(lambda conn: conn.execute("UPDATE messages SET ts=? WHERE session_id=?", (ago(9), theirs["session_id"])))
fresh()
check("2. ... not later", (team("", nd)["groups"], len(team("", nd, 30)["groups"])) == ([], 1), team("", nd)["groups"])
groups.detach_business_team(weekly["team_id"])
check("2. a group taken from the team is gone at once, within the minute", team("ql", kd)["groups"] == [])
with contextlib.closing(groups._conn()) as c, c:
    c.execute("UPDATE teams SET business_team=? WHERE team_id=?", (UID[kd], weekly["team_id"]))
store.change(lambda doc: {**doc, "teams": {**doc["teams"], nd: {**doc["teams"][nd], "uid": UID[kd]}}})
check("2. two teams with one uid: no groups for either", [team(who, t)["groups"] for who in ("", "ql2") for t in (kd, nd)]
      == [[]] * 4)
store.change(lambda doc: {**doc, "teams": {**doc["teams"], nd: {**doc["teams"][nd], "uid": UID[nd]}}})
check("2. ... and back", len(team("ql", kd)["groups"]) == 1)

# Somebody who is moved about, asked about again and again.
before = json.dumps(team("ql", kd), sort_keys=True)
patch("an", teams=[nd], team_since={nd: TODAY.timestamp()})
check("2. moved away: not in any number of the old team, nor of the new one yet",
      by_name(overview("ql"))["Kinh doanh"]["asks"] == 5 and by_name(overview("ql2"))["Nội dung"]["asks"] == 5
      and get("ql", "api/activity-team", id=kd, person="an").status_code == 404)
account("an", "An", [kd])
check("2. nothing else changed", json.dumps(team("ql", kd), sort_keys=True) == before)

# ---- 3. not told yet ----
notify, told._notify = told._notify, lambda *_: False
patch("ha", told=None)
JOBS[:] = [("ha", "blocked", "error", 1)]
say(weekly, "ha", 1)
fresh()
hidden, inside, line = overview(), team("", kd), team("", kd, person="ha")
check("3. somebody not told yet: no number of theirs, and the page knows",
      (hidden["untold"], hidden["total"]["asks"], by_name(hidden)["Kinh doanh"]["asks"], row_of(inside, "ha"), inside["untold"],
       [g["messages"] for g in inside["groups"] if g["name"] == "Nội dung tuần"]) == (1, 3, 3, None, 1, [3]), hidden)
check("3. ... and alone", (line["people"], line["untold"], line["connections"]) == ([], 1, []), line)
check("3. ... for a manager too", (overview("ql")["untold"], row_of(team("ql", kd), "ha")) == (1, None))
check("3. ... and in no line of what needs attention", "ha" not in {x["person"]["id"] for x in hidden["attention"]})
patch("binh", told=None)
check("3. ... who is told only of people of their own teams", (overview("ql")["untold"], overview("ql2")["untold"],
      overview()["untold"]) == (1, 2, 2), (overview("ql"), overview("ql2")))
patch("binh", told=accounts.get("binh")["created"])
accounts.set_status("ha", accounts.LOCKED)
check("3. locked before they could be told: hidden too, but that is not waited for",
      (overview()["untold"], overview()["total"]["asks"], row_of(team("", kd), "ha")) == (0, 3, None))
patch("binh", told=None)
accounts.set_status("binh", accounts.LOCKED)
check("3. ... and counted on their own, a manager's only in their teams", ([overview(who)["untold_locked"] for who in ("", "ql", "ql2")],
      team("ql", kd)["untold_locked"], team("", kd, person="ha")["untold_locked"], team("", kd, person="an")["untold_locked"])
      == ([2, 1, 2], 1, 1, 0), overview("ql"))
patch("binh", told=accounts.get("binh")["created"])
accounts.set_status("binh", accounts.ACTIVE)
check("3. ... not who was told and is locked", overview()["untold_locked"] == 1)
accounts.set_status("ha", accounts.ACTIVE)
told._notify = notify
check("3. the next request tells them, and shows their numbers", (overview()["untold"], told.is_told(
    store.read()["people"]["ha"]), row_of(team("", kd), "ha")["asks"]) == (0, True, 5))
accounts.create("la", "Lạ", "mat-khau-thu-1")
fresh()
check("3. an account without a record is not waited for, only counted", (overview()["untold"], overview()["no_record"]) == (0, 1))
accounts.remove("la")

# ---- 4. needs attention ----
T = day(0)


def facts(**kw):
    return attention.Facts(**{"id": "an", "name": "An", "team": "kd", "today": T, "seen_from": day(60), **kw})


def kinds(**kw):
    return [(x["kind"], x.get("count"), x.get("since")) for x in attention.lines([facts(**kw)], True)[0]]


came = {"came_in": day(40), "use_known": True}
RULES = [
    (dict(limit=1.0, costs={T: 0.99}), []), (dict(limit=1.0, costs={T: 1.0}), [("limit_today", None, None)]),
    (dict(limit=1.0, costs={day(1): 1.0, day(2): 5.0}), []),
    (dict(limit=1.0, costs={day(1): 1.0, day(2): 5.0, day(3): 1.0}), [("limit_days", 3, None)]),
    (dict(limit=0.0, costs={T: 0.0, day(1): 0.0, day(2): 0.0}), []), (dict(limit=None, costs={T: 99.0}), []),
    (dict(limit=1.0, costs=None), []), (dict(jobs=0), []), (dict(jobs=1), [("jobs", 1, None)]), (dict(jobs=None), []),
    (dict(connections=(("x", 4, 4),)), []), (dict(connections=(("x", 10, 5),)), []),
    (dict(connections=(("x", 9, 5),)), [("connection", 5, None)]),
    (dict(invited=day(3)), []), (dict(invited=day(4)), [("not_joined", None, day(4))]),
    (dict(came_in=day(6), use_known=True), []), (dict(came_in=day(7), use_known=True), [("never_used", None, day(7))]),
    (dict(came_in=day(7), use_known=False), []),
    (dict(came, last_day=day(13)), []), (dict(came, last_day=day(14)), [("quiet", 14, day(14))]),
    (dict(came, seen_from=day(13)), []), (dict(came, seen_from=day(14)), [("quiet", None, None)]),
]
got = [kinds(**given) for given, _ in RULES]
check("4. each rule, one below and one at its threshold", got == [want for _, want in RULES],
      [(given, g) for (given, want), g in zip(RULES, got) if g != want])
many = [facts(id=f"p{n}", name=f"P{n}", jobs=n) for n in range(1, 10)] + [facts(id="x", limit=1.0, costs={T: 2.0}),
                                                                          facts(id="y", invited=day(9)), facts(id="z", invited=day(9))]
found, more = attention.lines(many, False)
check("4. ten lines, the heaviest first, and how many more", (len(found), more, [x["kind"] for x in found][:2], found[1]["count"])
      == (10, 2, ["limit_today", "jobs"], 9), found)

account("moi", "Mới", [kd], made=5, joined=False, is_told=False, spend_usd=None)
account("kin", "Kín", [kd, nd], made=30, is_told=True)
account("ql", "Quản", [kd], role="manager", made=30, spend_usd=0)
JOBS[:] = [("an", "blocked", "error", 2), ("an", "running", "", 1), ("an", "review", "", 1), ("binh", "ready", "", 4)]
audit(*[called("binh", 1, BOOKS, ok=False)] * 5, *[called("ha", 1, BOOKS, ok=False)] * 6, *[called("an", 1, POS, ok=False)] * 5)
usage(use("an", 70), *[use("an", n, cost=1.0) for n in (0, 1)], use("ha", 1, cost=3.0), use("ha", 2, cost=3.0), use("ha", 3, cost=3.0),
      use("binh", 1), use("ql2", 20), use("moi", 1, cost=40.0))
patch("an", spend_usd=1.0)
patch("ha", spend_usd=3.0)


def told_of(uid, days=7):
    return [(x["kind"], x["person"]["id"], x["action"], x.get("connection")) for x in overview(uid, days)["attention"]]


OWNER_SEES = [("limit_today", "an", "limit", None), ("limit_days", "ha", "limit", None), ("jobs", "an", "person", None),
              ("connection", "ha", "person", "Kế toán"), ("connection", "an", "person", "Bán hàng"),
              ("connection", "binh", "person", "Kế toán"), ("not_joined", "moi", "new_link", None),
              ("never_used", "kin", "person", None), ("never_used", "ql", "person", None), ("quiet", "ql2", "person", None)]
check("4. an account made in the period and put into the team that day holds nothing back", by_name(overview("ql"))["Kinh doanh"]["held_back"]
      is False and row_of(team("ql", kd), "moi")["seen_from"] == day(5), team("ql", kd))
check("4. who never came in is not waited for to be told, and has no numbers", overview()["untold"] == 0
      and row_of(team("", kd), "moi")["asks"] == 0 and overview()["total"]["cost_usd"] < 40)
check("4. what the owner is shown", told_of("") == OWNER_SEES, told_of(""))
check("4. calls that did not go through are in the row of the person, for a manager those of the team's connections only",
      [(row_of(team(who, kd), uid)["calls"], row_of(team(who, kd), uid)["failed"]) for who, uid in (("", "an"), ("", "ha"), ("ql", "an"),
      ("ql", "ha"))] == [(0, 5), (0, 6), (0, 5), (0, 0)], team("ql", kd)["people"])
check("4. a manager: a connection only when their team was granted it", told_of("ql") == [
    ("limit_today", "an", "person", None), ("limit_days", "ha", "person", None), ("jobs", "an", "person", None),
    ("connection", "an", "person", "Bán hàng"), ("not_joined", "moi", "new_link", None), ("never_used", "kin", "person", None),
    ("never_used", "ql", "person", None), ("quiet", "ql2", "person", None)], told_of("ql"))
check("4. ... of a team the person is in", ("connection", "ha", "person", "Kế toán") in told_of("ql2"))
check("4. limit 0 is never called used up", not any(who == "ql" and kind.startswith("limit") for kind, who, *_ in told_of("")))
patch("moi", teams=[kd, nd])
check("4. a link can be made only by who may", {who: dict((x[0], x[2]) for x in told_of(who))["not_joined"]
      for who in ("", "ql", "ql2")} == {"": "new_link", "ql": "person", "ql2": "new_link"})
patch("moi", teams=[kd], spend_usd=2.0)
check("4. ... not when the owner gave them more than the team", ("not_joined", "moi", "person", None) in told_of("ql"))
patch("an", spend_usd=None)
store.change(lambda doc: {**doc, "teams": {**doc["teams"], kd: {**doc["teams"][kd], "spend_usd": 0.5}}})
check("4. the limit of the team counts", ("limit_today", "an", "limit", None) in told_of(""))
store.change(lambda doc: {**doc, "teams": {**doc["teams"], kd: {**doc["teams"][kd], "spend_usd": None}}, "default_spend_usd": 50})
check("4. else the common one, as it is now", not any(x[:2] == ("limit_today", "an") for x in told_of("")))
patch("an", spend_usd=1.0, team_since={kd: ago(0, 8)})
check("4. a manager is told nothing from before they came in", not any(x[1] == "an" for x in told_of("ql")), told_of("ql"))
account("an", "An", [kd], spend_usd=1.0)
accounts.set_status("an", accounts.LOCKED)
patch("ha", leaving=True)
check("4. nobody locked or being let go", not {"an", "ha"} & {x[1] for x in told_of("")})
accounts.set_status("an", accounts.ACTIVE)
account("ha", "Hà", [kd, nd], spend_usd=3.0)
say(own, "kin", 1)
fresh()
check("4. writing in a group chat is use", ("never_used", "kin", "person", None) not in told_of(""))

# ---- 5. what cannot be read, and wrong questions ----
codes_bad = [get("", "api/activity", days="8").status_code, get("", "api/activity", days="x").status_code,
             env.client("").get(PAGE + "api/activity-team?id=%FF%FE").status_code, get("", "api/activity-team").status_code,
             get("", "api/activity-team", id="a" * 500).status_code, get("", "api/activity-team", id=kd, person="").status_code]
check("5. days=8, days=x, an id that is no text, none, too long, an empty person", codes_bad == [400] * 6, codes_bad)
check("5. a member learns nothing from a wrong question", get("an", "api/activity", days="8").status_code == 403)


@contextlib.contextmanager
def broken(*names):
    kept = {name: getattr(account_activity, name) for name in names}

    def torn(*_a, **_k):
        raise OSError(SECRET)
    for name in names:
        setattr(account_activity, name, torn)
    fresh()
    try:
        with contextlib.redirect_stderr(NOISE):
            yield
    finally:
        for name, fn in kept.items():
            setattr(account_activity, name, fn)
        fresh()


NOISE = io.StringIO()
with broken("_audit_paths"):
    answer, lines = team("", kd), told_of("")
row = row_of(answer, "an")
check("5. a log that cannot be read is said, not shown as nothing", answer["readable"]["connections"] is False
      and row["calls"] is None and row["failed"] is None and row["other_connections"] is None and answer["connections"] is None and row["asks"] == 2, answer)
check("5. ... its rules say nothing, the others go on", {"connection"} & {x[0] for x in lines} == set() and lines, lines)
with broken("_scan_usage"):
    answer, top = team("", kd), overview()
row = row_of(answer, "an")
check("5. the same for usage", (row["asks"], row["cost_usd"], row["last_day"], answer["days"][0]["asks"], top["total"]["asks"],
      top["total"]["active"], top["gone"]["asks"], top["compare"]) == (None, None, None, None, None, None, None, False)
      and {x["kind"] for x in top["attention"]} <= {"jobs", "connection", "not_joined"}, top)
with broken("_by_author"):
    answer, top = team("", kd), overview()
check("5. the same for group chats", (answer["groups"], row_of(answer, "an")["last_day"], top["total"]["active"]) == (None, None, None)
      and not {"quiet", "never_used"} & {x["kind"] for x in top["attention"]} and row_of(answer, "an")["asks"] == 2, top)
kept_jobs, account_background._FEATURES["tasks"] = account_background._FEATURES["tasks"], None
fresh()
with contextlib.redirect_stderr(NOISE):
    answer, top = team("", kd), overview()
account_background._FEATURES["tasks"] = kept_jobs
check("5. the same for background work", row_of(answer, "an")["jobs"] is None
      and "jobs" not in {x["kind"] for x in top["attention"]})
fresh()
check("5. jobs by state", row_of(team("ql", kd), "an")["jobs"]
      == {"running": 1, "waiting": 0, "failed": 2, "asks": 1, "stopped_loops": 0}, row_of(team("ql", kd), "an"))
staff_groups = team_store.TeamStore.staff_groups
overview()
team_store.TeamStore.staff_groups = lambda *_a, **_k: [][1]
with contextlib.redirect_stderr(NOISE):
    check("5. whose a group is cannot be told: none is shown", team("ql", kd)["groups"] is None)
team_store.TeamStore.staff_groups = staff_groups
log("mcp_audit.jsonl.1", called("an", 3, POS))
late = team("", kd)["connections_from"], team("", kd, 30)["connections_from"]
log("mcp_audit.jsonl.1", called("an", 20, POS))
check("5. from when on connections are known, only when that is inside the period",
      (late, team("", kd)["connections_from"]) == ((day(3), day(3)), ""), late)
(STATE / "mcp_audit.jsonl.1").unlink()
audit(called("", 3, POS))
check("5. a log that only begins inside the period says so too: an earlier one may have been deleted",
      (team("", kd)["connections_from"], team("", kd)["connections_log"]) == (day(3), True))
(STATE / "mcp_audit.jsonl").unlink()
fresh()
gone = team("", kd), team("ql", kd), team("ql", kd, person="an")
check("5. no log at all, by hand or not yet: said, where a connection was given", [(a["connections_log"], a["connections_from"],
      a["readable"]["connections"]) for a in gone] == [(False, "", True)] * 3, gone[0])
store.change(lambda doc: {**doc, "teams": {**doc["teams"], kd: {**doc["teams"][kd], "grants": {"brains": {"Shop": "view"}}}}})
check("5. ... not to a manager whose team was given none", (team("ql", kd)["connections_log"], team("", kd)["connections_log"]) == (True, False))
store.change(lambda doc: {**doc, "teams": {**doc["teams"], kd: {**doc["teams"][kd], "grants": {
    "brains": {"Shop": "view"}, "connections": {POS: "safe"}}}}})
audit(called("", 3, POS))
store.change(lambda doc: {**doc, "teams": {**doc["teams"], kd: {**doc["teams"][kd], "grants": {"brains": {"Shop": "view"}}}}})
check("5. since when calls are known is nothing to a manager whose team was given no connection", (team("ql", kd)["connections_from"],
      team("", kd)["connections_from"]) == ("", day(3)))
store.change(lambda doc: {**doc, "teams": {**doc["teams"], kd: {**doc["teams"][kd], "grants": {
    "brains": {"Shop": "view"}, "connections": {POS: "safe"}}}}})
audit(called("an", 1, POS))
readable = accounts.readable
accounts.readable = lambda: False
check("5. accounts that cannot be read: an error, not everybody gone", get("", "api/activity").status_code == 500)
accounts.readable = readable


def breaks(*_a, **_k):
    raise OSError(SECRET)


PRINTED = io.StringIO()
read_state, store.read = store.read, breaks
with contextlib.redirect_stderr(PRINTED):
    wrong = [get("", route, **params).json()["code"] for route, params in (("api/activity", {}), ("api/activity-team", {"id": kd}))]
store.read = read_state
check("5. an unexpected error: the log gets its kind and never its text", wrong == ["not_saved"] * 2
      and PRINTED.getvalue().count("OSError") == 2 and SECRET not in PRINTED.getvalue(), (wrong, PRINTED.getvalue()))
scrubbed = called("an", 1, "da-xoa", label=" ")
audit(scrubbed)
check("5. a deleted connection whose name was taken out: an empty name, and the page has words for it",
      team("", kd)["connections"] == [{"label": "", "reads": 1, "writes": 0, "failed": 0}], team("", kd)["connections"])

usage(use("binh", 1))
audit(called("binh", 1, BOOKS))
account("xa", "Xa", [kd], since={kd: 20})
recent = row_of(team("ql", kd), "xa")
patch("xa", team_since={kd: ago(65, 10)})
long = row_of(team("ql", kd), "xa")
check("5. the same for a manager, from when the person came into the team", [(r["last_day"], r["held_back"], r["none_in_days"])
      for r in (recent, long)] == [(None, True, 0), (None, True, 60)], (recent, long))
accounts.remove("xa")
store.change(lambda doc: {**doc, "people": {k: v for k, v in doc["people"].items() if k != "xa"}})

# ---- 6. one reading ----
READS = []
scan, scan_calls = account_activity._scan_usage, account_activity._Calls.scan
account_activity._scan_usage = lambda *a: (READS.append("usage"), scan(*a))[1]
account_activity._Calls.scan = lambda self, path, skip=None: (READS.append(path.name), scan_calls(self, path, skip))[1]
people = [f"nv{n:02}" for n in range(50)]
made = ago(70)
records = accounts._read_to_change()
blank = records["an"]
accounts._write({**records, **{uid: {**blank, "id": uid, "name": uid, "created": made} for uid in people}})
store.change(lambda doc: {**doc, "people": {**doc["people"], **{uid: {
    "since": made, "joined": True, "role": "member", "teams": [kd if n % 2 else nd], "grants": {}, "spend_usd": None, "told": made,
    "team_since": {kd if n % 2 else nd: made}} for n, uid in enumerate(people)}}})
rows = []
for n in range(200_000):
    rows.append(use(people[n % 50], 59 - n * 60 // 200_000, f"t{n // 3}", hour=1 + (n % 3333) / 400))
(STATE / "usage-events.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
env.client("")      # signed in before the clock starts
fresh()
READS.clear()
spent, results = [], []


def ask(uid, days):
    browser = env.client(uid)
    t = time.perf_counter()
    r = browser.get(PAGE + "api/activity", params={"days": days})
    spent.append(time.perf_counter() - t)
    results.append(r.status_code)


threads = [threading.Thread(target=ask, args=a) for a in (("", 7), ("", 30), ("ql", 7), ("ql2", 30))]
for t in threads:
    t.start()
for t in threads:
    t.join()
first, reads_first = max(spent), list(READS)
READS.clear()
spent.clear()
for a in (("", 7), ("", 30), ("ql", 30)):
    ask(*a)
t = time.perf_counter()
team("", kd, 30)
spent.append(time.perf_counter() - t)
print(f"     first answer {first:.2f} s (four at once), within the minute at most {max(spent):.3f} s")
check("6. fifty people, 200,000 lines, four at once: one reading of the log, the next answers read nothing",
      (sorted(reads_first), READS, set(results)) == (["mcp_audit.jsonl", "mcp_audit.jsonl.1", "usage"], [], {200}),
      (reads_first, READS, results))
check("6. in time (the target is 3 s and 0.2 s here; a busy machine gets more)", first < 15 and max(spent) < 2, (first, spent))
overview("ql")
READS.clear()
store.change(lambda doc: {**doc, "teams": {**doc["teams"], kd: {**doc["teams"][kd], "managers": ["ql2"]}}})
after = get("ql", "api/activity-team", id=kd).status_code, list(by_name(overview("ql"))), READS
check("6. a right taken away counts at once, also within the minute", after == (404, [], []), after)
store.change(lambda doc: {**doc, "teams": {**doc["teams"], kd: {**doc["teams"][kd], "managers": ["ql", "ql2"]}}})
scan_then = account_activity._scan_usage


def taken_meanwhile(*a):
    scan_then(*a)
    store.change(lambda doc: {**doc, "teams": {**doc["teams"], kd: {**doc["teams"][kd], "managers": ["ql2"], "name": "Tên mới"}}})


account_activity._scan_usage = taken_meanwhile
fresh()
check("6. ... and when it is taken away while the logs are read", overview("ql")["teams"] == [])
store.change(lambda doc: {**doc, "teams": {**doc["teams"], kd: {**doc["teams"][kd], "name": "Kinh doanh"}}})
fresh()
check("6. ... the whole answer is from the register after that", "Tên mới" in by_name(overview()))
account_activity._scan_usage = scan_then


def reused_meanwhile(*a):
    scan_then(*a)
    now = accounts._read_to_change()
    accounts._write({**now, "ha": {**now["ha"], "created": ago(0, 11)}})
    patch("ha", since=ago(0, 11), team_since={kd: ago(0, 11)})


usage(use("ha", 0, hour=10))
account_activity._scan_usage = reused_meanwhile
check("6. an id given out again while the logs are read: nothing of the earlier person's",
      row_of(team("", kd), "ha")["asks"] == 0)
account_activity._scan_usage = scan_then
overview()
READS.clear()
clock = readings.time.monotonic
readings.time = SimpleNamespace(monotonic=lambda: clock() + 30)
overview()
check("6. half a minute later it does not read", READS == [], READS)
readings.time = SimpleNamespace(monotonic=lambda: clock() + 61)
overview()
check("6. after a minute it reads again", "usage" in READS, READS)
readings.time = time
background, account_background._FEATURES["tasks"] = account_background._FEATURES["tasks"], None
fresh()
with contextlib.redirect_stderr(NOISE):
    overview()
account_background._FEATURES["tasks"] = background
held = overview()["readable"]["background"]
readings.time = SimpleNamespace(monotonic=lambda: clock() + 6)
check("6. what could not be read is tried again after seconds, not at every request",
      (held, overview()["readable"]["background"]) == (False, True))
readings.time = time

TRIES, by_writer = [], readings._by_writer


def raises(*_a):
    TRIES.append(1)
    raise ValueError(SECRET)


readings._by_writer = raises
fresh()
with contextlib.redirect_stderr(NOISE):
    held = [get("", "api/activity") for _ in range(20)]
check("6. a reading that raises is remembered: twenty who ask do not read twenty times",
      (len(TRIES), {r.status_code for r in held}, {r.json()["code"] for r in held}) == (1, {500}, {"failed"}), (len(TRIES), held[0].text))
readings._by_writer = by_writer
readings.time = SimpleNamespace(monotonic=lambda: clock() + 6)
check("6. ... for seconds only", get("", "api/activity").status_code == 200)
readings.time = time

# ---- nothing secret anywhere ----
texts = {who: " ".join(text for uid, text in ANSWERS if uid == who) for who in ("", "ql", "ql2")}
leaks = [(who, word) for who, words in {
    "": [SECRET], "ql": [SECRET, "Kế toán", BOOKS, "Chuyện riêng", "Nhóm ở kho", "Của chủ", "Bình", UID[kd], "last_at", "ten cu"],
    "ql2": [SECRET, "Nhóm ở kho", "Của chủ", UID[nd], "last_at"]}.items() for word in words if word in texts[who]]
check("none of the secret words in any answer", leaks == [], leaks)
check("... nor in what the server prints", SECRET not in NOISE.getvalue(), NOISE.getvalue()[:300])
check("no epoch in an answer to a manager", not re.search(r"\b1[67]\d{8}\b", texts["ql"] + texts["ql2"])
      and not re.search(r"\d{2}:\d{2}", texts["ql"] + texts["ql2"]))

print("ALL OK" if not _fails else f"{len(_fails)} FAILED: {_fails}")
raise SystemExit(1 if _fails else 0)
