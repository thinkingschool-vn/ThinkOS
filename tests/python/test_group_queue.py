"""Answers in a group chat wait their turn, and stop when their asker may not ask any more (group_queue.py).

    python tests/run.py group_queue -v      (no network, no model: the lane is a stand-in)

Real stores, the real places for running turns of main.py, a fake answer function that waits until it is let go.
1. Two at once per person, private chats counted; oldest first; nobody holds up somebody else. 2. The room of a group.
3. Two askers, one assistant; resends; what is stored and published. 4. Stop and retry. 5. Access lost at each point.
6. People who join. 7. Restart and orphans. 8. Failures. 9. The context of a turn. 10. Old and new stores.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sqlite3
import tempfile
import threading
import time
import types
from contextlib import closing
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-group-queue-")).resolve()
os.environ["JAVIS_STATE_DIR"] = str(_TMP / "state")
(_TMP / "state").mkdir()

import access               # noqa: E402
import accounts             # noqa: E402
import config               # noqa: E402
import group_queue          # noqa: E402
import group_turn           # noqa: E402
import identity             # noqa: E402
import localefmt            # noqa: E402
import main                 # noqa: E402
import sessions             # noqa: E402
import team_people          # noqa: E402
import team_runner          # noqa: E402
import team_store           # noqa: E402
from group_queue import GroupQueue, WAITING_MAX, turn_key  # noqa: E402
from sessions import GROUP_ANSWER  # noqa: E402

AN, HA, OWNER = "an", "ha", identity.OWNER_ID
A1, A2, A3 = "ag_one", "ag_two", "ag_three"
SALES = {"id": "c-sales", "connector_id": "sales"}
_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:500]}" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = config.read_settings()
cfg["auth"] = {"username": "Chủ", **dict(zip(("password_hash", "salt"), config.hash_password("matkhau-chu-1")))}
config.write_settings(cfg)
for uid, name in ((AN, "An"), (HA, "Hà")):
    accounts.create(uid, name)
GRANTS = {(AN, "c-sales")}
access.set_provider(lambda q: q.get("kind") == "connection" and (q["user_id"], q["connection"]) in GRANTS,
                    "test-group-queue", kinds=["connection"])


class World:
    """One group with An, Hà and three assistants."""
    made = 0

    def __init__(self, people=(AN, HA)):
        World.made += 1
        d = self.dir = _TMP / f"w{World.made}"
        d.mkdir()
        self.teams, self.chat = team_store.TeamStore(d / "team.sqlite3"), sessions.SessionStore(db_path=d / "chat.db")
        self.tid = team_store.new_team_id()
        self.sid = self.chat.create_session(brain=str(d), engine="", channel=f"team:{self.tid}")
        self.team = self.teams.create_team(str(d), "Sales", "", self.sid, team_id=self.tid,
                                           members=[(k, k[3:]) for k in (A1, A2, A3)], leader_key=A1)
        for p in people:
            self.teams.add_person(self.tid, p)
        self.lock = threading.RLock()
        self.events, self.no, self.slugs_gone, self.private = [], {}, set(), set()
        self.calls, self.live, self.most, self.stopped = [], {}, {}, []
        self.gates, self.results, self.seen = {}, {}, {}
        self.auto, self.deaf = False, set()
        self.queue = self.new_queue()
        main._GROUP_QUEUE[:] = [self.queue]
        main._MEMBER_RUNNING.clear()
        group_turn.set_present(self.present)

    def new_queue(self, **kw):
        return GroupQueue(self.teams, self.chat, **{**dict(
            answer=self.answer, may_ask=lambda asker, team, key: self.no.get(asker, ""), present=self.present,
            slug_of=lambda team, key: "" if key in self.slugs_gone else key[3:],
            running=main._group_running, hold=main._group_hold, release=main._group_release,
            publish=self.events.append, view=lambda team, m: dict(m, viewed=True), lock=self.lock), **kw})

    def present(self, team_id):
        return [p["user_id"] for p in self.teams.people(team_id) if access.account_open(p["user_id"])]

    async def answer(self, ask):
        self.calls.append(ask)
        self.seen[ask.text] = (identity.connection(), localefmt.ngon_ngu_giao_dien())
        self.live[ask.asker] = self.live.get(ask.asker, 0) + 1
        mine = len(self.private) if ask.asker == AN else 0        # only An has private chats here
        self.most[ask.asker] = max(self.most.get(ask.asker, 0), self.live[ask.asker] + mine)
        present = tuple(self.present(ask.team["team_id"]))
        try:
            if ask.text in self.deaf:
                await self.deaf_wait(self.gates.setdefault(ask.text, asyncio.Event()))
            elif not self.auto:
                await self.gates.setdefault(ask.text, asyncio.Event()).wait()
            made = self.results.get(ask.text) or {}
            if isinstance(made, Exception):
                raise made
            return group_turn.GroupResult(**{**dict(ok=True, text="re " + ask.text, engine="fake", model="m1",
                                                    present_then=present), **made})
        except asyncio.CancelledError:
            self.stopped.append(ask.text)
            raise
        finally:
            self.live[ask.asker] -= 1

    async def deaf_wait(self, gate):
        while not gate.is_set():
            try:
                await gate.wait()
            except asyncio.CancelledError:
                pass

    def write(self, asker, text, cmid=None):
        kind, ref = ("owner", "") if asker == OWNER else ("member", asker)
        return self.chat.append_team_message(self.sid, "user", text, author_kind=kind, author_ref=ref,
                                             client_msg_id=cmid)

    def ask(self, asker, text, keys=(A1,)):
        mid, _ = self.write(asker, text)
        self.queue.add(self.team, mid, asker, list(keys))
        return mid

    def post(self, asker, text, keys=(A1,), cmid=None):
        """What the route does (Task 5B): room, message and row in one hold of the lock."""
        with self.lock:
            if not self.queue.room(self.tid, len(keys)):
                return 429
            mid, _ = self.write(asker, text, cmid)
            self.queue.add(self.team, mid, asker, list(keys))
            return 200

    def let(self, *texts):
        for t in texts:
            self.gates.setdefault(t, asyncio.Event()).set()

    def row(self, mid, key=A1):
        return self.teams.reply(self.tid, mid, key) or {}

    def state(self, mid, key=A1):
        r = self.row(mid, key)
        return r.get("status"), r.get("reason")

    def posts(self):
        return [m for m in self.chat.get_team_messages_page(self.sid, 100)["messages"]
                if m["author_kind"] == GROUP_ANSWER]

    def asked(self):
        return [a.text for a in self.calls]


async def until(what, limit=5.0):
    end = time.monotonic() + limit
    while not what():
        if time.monotonic() > end:
            return False
        await asyncio.sleep(0.01)
    return True


async def calm(w, turns=12):
    """Long enough for what was wrongly started to show."""
    for _ in range(turns):
        await asyncio.sleep(0.02)


def go(body):
    async def limited():
        return await asyncio.wait_for(body, 40)
    return asyncio.run(limited())


async def thread(fn, *a, **kw):
    return await asyncio.to_thread(fn, *a, **kw)


# ═════ 1. places ═════
async def places():
    w = World()
    w.private.add("s1")
    main._MEMBER_RUNNING["s1"] = {"user": AN, "task": None, "tag": "member:s1", "text": "", "own": True}
    for q in ("q1", "q2", "q3"):
        w.ask(AN, q)
    w.ask(HA, "h1")
    await until(lambda: len(w.calls) >= 2)
    await calm(w)
    check("one private chat and one answer are two", sorted(w.asked()) == ["h1", "q1"], w.asked())
    w.private.clear()
    main._member_turn_over("s1")
    check("the end of the private chat starts the next one", await until(lambda: "q2" in w.asked()), w.asked())
    await calm(w)
    check("... and only one", "q3" not in w.asked(), w.asked())
    check("the places are seen by the private chats", main._group_running(AN) == 2, main._MEMBER_RUNNING)
    w.let("q1")
    check("the third runs by itself when one ends", await until(lambda: "q3" in w.asked()), w.asked())
    w.let("q2", "q3", "h1")
    await until(lambda: len(w.posts()) == 4)
    check("two at once per person, private chat counted", w.most == {AN: 2, HA: 1}, w.most)
    order = [q for q in w.asked() if q != "h1"]
    check("the oldest first", order == ["q1", "q2", "q3"], order)
    check("one person's queue does not hold up another", w.asked().index("h1") < w.asked().index("q3"))
    await until(lambda: not main._MEMBER_RUNNING)
    check("every place is given back", main._MEMBER_RUNNING == {} and w.queue._turns == {}, main._MEMBER_RUNNING)
    # the owner: group answers only
    mids = [w.ask(OWNER, f"o{i}") for i in range(3)]
    await until(lambda: len(w.calls) == 6)
    await calm(w)
    check("the owner has two at once as well", sorted(w.asked()[4:]) == ["o0", "o1"], w.asked())
    w.let("o0", "o1", "o2")
    await until(lambda: all(w.state(m)[0] == "done" for m in mids))
    check("... and the third follows", [w.state(m)[0] for m in mids] == ["done"] * 3)
    mid = w.ask(HA, "both", (A1, A2, A3))
    await until(lambda: len(w.calls) == 9)
    check("three assistants of one message: the first two called run first",
          sorted(a.agent_key for a in w.calls[7:]) == sorted([A1, A2]) and [r["seq"] for r in w.teams.replies_of(w.tid, mid)] == [0, 1, 2],
          [a.agent_key for a in w.calls])
    check("tags and answer ids are their own", len({a.tag for a in w.calls}) == len({a.answer_id for a in w.calls}) == 9
          and all(a.tag.startswith("group:") for a in w.calls))
    w.let("both")
    await until(lambda: len(w.teams.group_open()) == 0)


go(places())


# ═════ 2. room ═════
async def room():
    w = World()
    for s in ("s1", "s2"):
        main._MEMBER_RUNNING[s] = {"user": AN, "task": None, "tag": s, "text": "", "own": True}
    codes = [await thread(w.post, AN, f"w{i}") for i in range(11)]
    stored = len(w.chat.get_team_messages_page(w.sid, 100)["messages"])
    check("ten wait, the eleventh is refused and its message is not stored", (codes, stored) == ([200] * 10 + [429], 10),
          (codes, stored))
    check("a message with three needs three places", not w.queue.room(w.tid, 3) and w.queue.room(w.tid, 0))
    other = World()
    for s in ("s1", "s2"):
        main._MEMBER_RUNNING[s] = {"user": AN, "task": None, "tag": s, "text": "", "own": True}
    got = await asyncio.gather(*[thread(other.post, AN, f"r{i}", (A1, A2, A3)) for i in range(8)])
    check("sent together, they never take more than ten", sorted(got) == [200] * 3 + [429] * 5
          and other.teams.group_waiting(other.tid) == 9 <= WAITING_MAX, got)


go(room())


# ═════ 3. what is asked, stored and published ═════
async def asking():
    w = World()
    q_an, q_ha = w.ask(AN, "an?"), w.ask(HA, "ha?")
    await until(lambda: len(w.calls) == 2)
    ask = next(a for a in w.calls if a.asker == AN)
    check("the question goes to the lane whole", (ask.agent_key, ask.slug, ask.asker, ask.message_id, ask.text,
                                                  ask.team["team_id"]) == (A1, "one", AN, q_an, "an?", w.tid), ask)
    w.let("ha?", "an?")
    await until(lambda: w.state(q_an)[0] == w.state(q_ha)[0] == "done" and not w.queue._turns)
    posts = w.posts()
    check("two people, one assistant, at once: two answers, each under its own question",
          {p["reply_to"]: p["content"] for p in posts} == {q_an: "re an?", q_ha: "re ha?"}, posts)
    p = next(p for p in posts if p["reply_to"] == q_an)
    check("stored as a group answer", (p["role"], p["author_ref"], p["meta"]) == (GROUP_ANSWER, A1, {"asker": AN}), p)
    r = w.row(q_an)
    check("the row names its message, engine and model", (r["result_msg_id"], r["engine"], r["model"]) == (p["id"], "fake", "m1"), r)
    told = [e for e in w.events if e["type"] == "team_message"]
    check("published through the view, once each", len(told) == 2 and all(e["message"]["viewed"] for e in told), told)
    steps = [e["replies"][0]["status"] for e in w.events if e["type"] == "team_replies" and e["message_id"] == q_an]
    check("the pages hear of every step", steps == ["queued", "running", "done"], steps)
    # resends
    for _ in range(3):
        await thread(w.post, AN, "again?", (A1,), "c1")
    w.let("again?")
    await until(lambda: len(w.posts()) == 3)
    await thread(w.post, AN, "again?", (A1, A2), "c1")
    await calm(w)
    same = [m for m in w.chat.get_team_messages_page(w.sid, 100)["messages"] if m["content"] == "again?"]
    check("a resend after a lost answer: one message, one turn", (len(same), w.asked().count("again?")) == (1, 1), w.asked())
    check("... and it calls nobody new", len(w.teams.replies_of(w.tid, same[0]["id"])) == 1)
    w.write(AN, "crash?", "c2")
    w.let("crash?")
    await thread(w.post, AN, "crash?", (A1,), "c2")
    await until(lambda: len(w.posts()) == 4)
    check("a resend after a crash between message and turn still gets its answer", w.asked().count("crash?") == 1)
    for bad in ("", None):
        try:
            w.teams.queue_group_replies(w.tid, 1, [A1], bad)
            check("no asker, no row", False)
        except ValueError:
            check("no asker, no row", True)
    # somebody else's message
    mid, _ = w.write(HA, "not mine")
    w.queue.add(w.team, mid, AN, [A1])
    await until(lambda: w.state(mid)[0] == "error")
    check("nobody asks with the message of another", w.state(mid) == ("error", "access") and "not mine" not in w.asked())


go(asking())


# ═════ 4. stop and retry ═════
async def stop_and_retry():
    w = World()
    mid = w.ask(AN, "s1")
    await until(lambda: w.calls)
    stops = []
    try:
        await thread(w.queue.stop, w.tid, mid, A1, HA)
    except PermissionError:
        stops.append(PermissionError)
    stops.append(await thread(w.queue.stop, w.tid, mid, A1, AN))
    await until(lambda: w.stopped)
    mid2 = w.ask(AN, "s2")
    await until(lambda: len(w.calls) == 2)
    stops.append(await thread(w.queue.stop, w.tid, mid2, A1, OWNER))
    check("Ha cannot stop An's turn; An and the owner can", stops == [PermissionError, True, True], stops)
    await until(lambda: len(w.stopped) == 2 and not main._MEMBER_RUNNING)
    check("the engine is stopped and nothing is posted", w.stopped == ["s1", "s2"] and w.posts() == [], w.stopped)
    check("the row says it was stopped", w.state(mid) == ("error", "stopped") == w.state(mid2), w.state(mid))
    check("a second stop does nothing", await thread(w.queue.stop, w.tid, mid, A1, AN) is False)
    check("a stop of nothing does nothing", await thread(w.queue.stop, w.tid, 999, A1, AN) is False)
    # Ha waits behind nothing; a waiting one is stopped without ever running
    for q in ("b1", "b2"):
        w.ask(HA, q)
    waits = w.ask(HA, "b3")
    await until(lambda: len(w.calls) == 4)
    check("a waiting answer is stopped too", await thread(w.queue.stop, w.tid, waits, A1, HA) is True)
    w.let("b1", "b2")
    await until(lambda: len(w.posts()) == 2)
    await calm(w)
    check("... and never runs", "b3" not in w.asked(), w.asked())
    # retry
    w.let("s1")
    w.calls.clear()
    retries = [await thread(w.queue.retry, w.tid, mid, A1, who) for who in (AN, HA, OWNER)]
    check("only the asker tries again, the owner not for them", retries == [True, False, False], retries)
    await until(lambda: w.state(mid)[0] == "done")
    check("the retry is a second attempt of the same answer", w.row(mid)["attempt"] == 2 and w.asked() == ["s1"])
    check("a finished one is not asked again", await thread(w.queue.retry, w.tid, mid, A1, AN) is False)
    got = [await thread(w.queue.retry, w.tid, mid2, A1, AN) for _ in range(2)]
    check("pressed twice, asked once", got == [True, False], got)
    w.let("s2")
    await until(lambda: w.state(mid2)[0] == "done")
    # the line is full
    for s in ("p1", "p2"):
        main._MEMBER_RUNNING[s] = {"user": AN, "task": None, "tag": s, "text": "", "own": True}
    stopped = w.ask(AN, "f0")
    await thread(w.queue.stop, w.tid, stopped, A1, AN)
    for i in range(10):
        await thread(w.post, AN, f"f{i + 1}")
    check("a retry respects the room", await thread(w.queue.retry, w.tid, stopped, A1, AN) is False
          and w.state(stopped) == ("error", "stopped"))
    w.auto = True
    main._MEMBER_RUNNING.clear()
    w.queue.pump()
    await until(lambda: not w.teams.group_open())
    # the two lanes keep out of each other's rows
    own, _ = w.write(OWNER, "own")
    w.teams.queue_replies(w.tid, own, [A1])
    await calm(w)
    check("the queue leaves the owner's own replies alone", w.state(own)[0] == "queued")
    att = w.teams.claim_reply(w.tid, own, A1)
    w.teams.settle_reply(w.tid, own, A1, "error", attempt=att, reason="people_joined")
    check("staff cannot take the owner's reply over", await thread(w.queue.retry, w.tid, own, A1, AN) is False)
    check("the owner's dropped reply goes on in this lane", await thread(w.queue.retry, w.tid, own, A1, OWNER) is True)
    await until(lambda: w.state(own)[0] == "done")
    check("... as the owner's", w.row(own)["asker"] == OWNER and w.calls[-1].asker == OWNER)
    w.teams.queue_group_replies(w.tid, 7777, [A1], AN)
    check("the owner's lane takes no row of the group's", w.teams.claim_reply(w.tid, 7777, A1) is None
          and w.teams.retry_reply(w.tid, 7777, A1, stuck_after_s=-1) is None)
    empty = World(people=())
    o, _ = empty.write(OWNER, "alone")
    empty.teams.queue_replies(empty.tid, o, [A1])
    empty.teams.settle_reply(empty.tid, o, A1, "error", attempt=empty.teams.claim_reply(empty.tid, o, A1), reason="cap")
    check("with nobody in the group the owner's reply stays in the owner's lane",
          await thread(empty.queue.retry, empty.tid, o, A1, OWNER) is False)


go(stop_and_retry())


# ═════ 5. access lost ═════
async def access_lost():
    w = World()
    mid, wait1 = w.ask(AN, "l1"), None
    w.ask(AN, "l2")
    wait1 = w.ask(AN, "l3")
    h = w.ask(HA, "h")
    await until(lambda: len(w.calls) == 3)
    t0 = time.monotonic()
    await thread(accounts.set_status, AN, accounts.LOCKED)
    await until(lambda: len(w.stopped) == 2 and w.state(wait1)[0] == "error")
    took = time.monotonic() - t0
    w.let("l1", "l2", "l3")
    await calm(w)
    check("locked mid-turn: stopped at once, nothing posted",
          (w.state(mid), w.posts(), sorted(w.stopped)) == (("error", "access"), [], ["l1", "l2"]) and took < 2,
          (w.state(mid), w.stopped, took))
    check("... the waiting one is dropped, never run", w.state(wait1) == ("error", "access") and "l3" not in w.asked())
    check("... the others go on", w.state(h)[0] == "running")
    accounts.set_status(AN, accounts.ACTIVE)
    w.let("h")
    await until(lambda: len(w.posts()) == 1)

    w = World()
    mid, mid_ha = w.ask(AN, "t1"), w.ask(HA, "t2")
    await until(lambda: len(w.calls) == 2)
    check("a sweep with nothing wrong ends nothing", await thread(w.queue.sweep) == 0 and w.stopped == [])
    w.no[AN] = "access"
    ended = await thread(w.queue.sweep)
    await until(lambda: w.stopped)
    w.let("t1")
    await calm(w)
    check("out of the business team mid-turn: stopped by the next tick, nothing posted",
          (w.state(mid), w.posts(), ended, w.stopped) == (("error", "access"), [], 1, ["t1"]), (w.state(mid), ended))
    w.no[HA] = "agent_gone"
    w.let("t2")
    await until(lambda: w.state(mid_ha)[0] == "error")
    check("lost between two ticks: asked again before the post", (w.state(mid_ha), w.posts()) == (("error", "agent_gone"), []))
    w.no.clear()
    for label, lose, back, want in (
            ("the assistant left the group mid-turn", lambda: w.teams.remove_member(w.tid, A2), None, "agent_gone"),
            ("the assistant was deleted mid-turn", lambda: w.slugs_gone.add(A3), w.slugs_gone.clear, "agent_gone"),
            ("the group was archived mid-turn", lambda: w.teams.update(w.tid, status="archived"),
             lambda: w.teams.update(w.tid, status="active"), "access"),
            ("the group was paused mid-turn", lambda: w.teams.update(w.tid, status="paused"),
             lambda: w.teams.update(w.tid, status="active"), "team_paused")):
        key = A2 if "left" in label else A3
        n = len(w.calls)
        mid = w.ask(AN, label, (key,))
        await until(lambda: len(w.calls) > n)
        lose()
        w.let(label)
        await until(lambda: w.state(mid, key)[0] == "error")
        check(label, (w.state(mid, key), w.posts()) == (("error", want), []), w.state(mid, key))
        if back:
            back()
    # while it waits
    w.no[AN] = "access"
    mid = w.ask(AN, "late")
    await until(lambda: w.state(mid)[0] == "error")
    check("lost before its turn: never run", w.state(mid) == ("error", "access") and "late" not in w.asked())
    w.no.clear()

    def broken(asker, team, key):
        raise RuntimeError("provider down")
    for label, rule in (("an answer that cannot be told", broken), ("an answer that is no answer", lambda *a: None)):
        w.queue._may_ask = rule
        mid = w.ask(AN, label)
        await until(lambda: w.state(mid)[0] == "error")
        check(f"{label} is a no", w.state(mid) == ("error", "access") and label not in w.asked(), w.state(mid))
    # taken out of this group, not of another
    w, other = World(), None
    mid = w.ask(AN, "out")
    await until(lambda: w.calls)
    await thread(w.queue.drop_person, AN, "tm_other")
    await calm(w)
    check("dropped from another group: goes on here", w.state(mid)[0] == "running" and not w.stopped)
    w.queue.drop_person(AN, w.tid)            # on the loop
    await until(lambda: w.stopped and w.state(mid)[0] == "error")
    check("dropped from this group: stopped", w.state(mid) == ("error", "access"), w.state(mid))
    await until(lambda: not main._MEMBER_RUNNING)


go(access_lost())


# ═════ 6. people who join ═════
async def joining():
    w = World(people=(AN,))
    w.results["sales?"] = {"used": (SALES,)}
    mid = w.ask(AN, "sales?")
    await until(lambda: w.calls)
    w.teams.add_person(w.tid, HA)
    w.let("sales?")
    await until(lambda: w.state(mid)[0] == "error")
    check("somebody without sales joins after the data was read: dropped",
          (w.state(mid)[1], w.posts()) == ("not_shared", []), w.state(mid))
    GRANTS.add((HA, "c-sales"))
    w.results["sales2"] = {"used": (SALES,)}
    mid = w.ask(AN, "sales2")
    w.let("sales2")
    await until(lambda: w.state(mid)[0] == "done")
    got = w.posts()[-1]["meta"]
    check("everybody holds it: posted, for those who are there", sorted(got["audience"]) == [AN, HA] and got["asker"] == AN, got)
    GRANTS.discard((HA, "c-sales"))

    w = World(people=(HA,))
    w.results["o"] = {"used": (SALES,)}
    accounts.set_status(HA, accounts.LOCKED)
    mid = w.ask(OWNER, "o")
    w.let("o")
    await until(lambda: w.state(mid)[0] == "done")
    accounts.set_status(HA, accounts.ACTIVE)
    check("the only person is locked: the owner's answer is not for them later", w.posts()[0]["meta"] == {
        "asker": OWNER, "audience": []} and not team_people.may_read_answer(w.posts()[0], HA), w.posts())

    w = World(people=(AN,))
    w.results["p"] = {"used": (SALES,)}
    mid = w.ask(AN, "p")
    await until(lambda: w.calls)
    who = [[AN], [AN, HA]]
    w.queue._present = lambda tid: who.pop(0) if who else [AN, HA]
    w.let("p")
    await until(lambda: w.state(mid)[0] == "error")
    check("who is there changes while it is asked: dropped", (w.state(mid)[1], w.posts()) == ("not_shared", []), w.state(mid))

    race_results = set()
    w = World(people=(AN,))
    for i in range(24):
        w.teams.remove_person(w.tid, HA)
        q, n = f"race{i}", len(w.posts())
        w.results[q] = {"used": (SALES,)}
        mid = w.ask(AN, q)
        await until(lambda: q in w.asked())

        def join():
            time.sleep((i % 8) * 0.002)
            with w.lock:
                w.teams.add_person(w.tid, HA)
        joined = asyncio.ensure_future(thread(join))
        w.let(q)
        await joined
        await until(lambda: w.state(mid)[0] in ("done", "error"))
        posts = w.posts()[n:]
        race_results.add("dropped" if not posts and w.state(mid)[1] == "not_shared" else
                         "not for them" if posts and not team_people.may_read_answer(posts[0], HA) else "WRONG")
    check("somebody joins while the post is being written: one order or the other",
          race_results <= {"dropped", "not for them"}, race_results)


go(joining())


async def stop_race():
    bad = []
    w = World()
    for i in range(24):
        q, n = f"x{i}", len(w.posts())
        mid = w.ask(AN, q)
        await until(lambda: q in w.asked())

        def stop():
            time.sleep((i % 8) * 0.001)
            return w.queue.stop(w.tid, mid, A1, AN)
        job = asyncio.ensure_future(thread(stop))
        w.let(q)
        said = await job
        await until(lambda: not w.queue._turns)
        if said is not (len(w.posts()) == n) or w.state(mid)[0] != ("error" if said else "done"):
            bad.append((said, w.state(mid)))
    check("a stop against the post: stopped and unposted, or posted and not stopped", bad == [], bad)


go(stop_race())


# ═════ 7. restart ═════
async def restart():
    w = World()
    mid, waiting = w.ask(AN, "r1", (A1,)), None
    w.ask(AN, "r2")
    waiting = w.ask(AN, "r3")
    await until(lambda: len(w.calls) == 2)
    return w, mid, waiting


w, mid, waiting = go(restart())
check("the server stops: the rows stay open", (w.state(mid)[0], w.state(waiting)[0]) == ("running", "queued"))
check("... and no place stays taken", main._MEMBER_RUNNING == {}, main._MEMBER_RUNNING)
owner_mid, _ = w.write(OWNER, "mine")
w.teams.queue_replies(w.tid, owner_mid, [A1])
crash_mid, _ = w.write(HA, "crashed")
w.teams.queue_group_replies(w.tid, crash_mid, [A1], HA)
w.teams.claim_reply(w.tid, crash_mid, A1, asker=HA)
crash_post, _ = w.chat.append_team_message(
    w.sid, GROUP_ANSWER, "there", author_kind=GROUP_ANSWER, author_ref=A1, reply_to=crash_mid,
    client_msg_id=f"group-answer:{crash_mid}:{A1}", meta={"asker": HA})
w.calls.clear()
time.sleep(0.05)
runner = team_runner.TeamRunner(
    teams=w.teams, tasks=types.SimpleNamespace(team_running_tasks=lambda: [], team_tasks_by_status=lambda s: []),
    sessions=w.chat, engine_for=lambda *a: None, agent_info=lambda *a: None)
runner._recover_acceptance_decisions = lambda *a, **k: None
runner.reconcile_ceiling = lambda *a, **k: None
told = []
runner._publish = told.append
owner_resumed = runner.recover()["replies"]


check("a crash between the post and its row: done after the restart, not cut",
      (w.state(crash_mid), w.row(crash_mid)["result_msg_id"]) == (("done", ""), crash_post), w.row(crash_mid))
check("... and the pages are told", [e["replies"][0]["status"] for e in told if e["message_id"] == crash_mid] == ["done"], told)


async def after_restart(w):
    q = w.queue = w.new_queue()
    main._GROUP_QUEUE[:] = [q]
    q.pump()
    await calm(w)
    await thread(q.sweep)
    await calm(w)

go(after_restart(w))
check("after a restart: cut, never run again by itself",
      (w.row(mid)["reason"], w.row(waiting)["reason"], len(w.calls)) == ("restart", "restart", 0), w.calls)
check("the owner's own replies still resume after a restart",
      owner_resumed == [{"team_id": w.tid, "message_id": owner_mid, "agent_key": A1}], owner_resumed)


async def retry_after(w):
    w.auto = True
    ok = await thread(w.queue.retry, w.tid, waiting, A1, AN)
    w.queue.pump()
    await until(lambda: w.state(waiting)[0] == "done")
    return ok

check("... and its asker may ask again", go(retry_after(w)) is True and w.state(waiting)[0] == "done", w.state(waiting))


async def before_recovery():
    w = World()
    old, _ = w.write(AN, "old")
    w.teams.queue_group_replies(w.tid, old, [A1, A2], AN)
    w.teams.claim_reply(w.tid, old, A2, asker=AN)
    await asyncio.sleep(0.05)
    w.queue = w.new_queue()
    w.auto = True
    w.queue.pump()
    await calm(w)
    check("a row of the process before is not started, even before the recovery", w.calls == [] and w.state(old)[0] == "queued")
    n = await thread(w.queue.sweep)
    check("the sweep ends what nobody runs", (n, w.state(old), w.state(old, A2)) == (2, ("error", "restart"), ("error", "restart")))
    # the server died between the message and the row
    mid, _ = w.write(AN, "half")
    w.teams.queue_group_replies(w.tid, mid, [A1], AN)
    w.teams.claim_reply(w.tid, mid, A1, asker=AN)
    w.chat.append_team_message(w.sid, GROUP_ANSWER, "already", author_kind=GROUP_ANSWER, author_ref=A1, reply_to=mid,
                               client_msg_id=f"group-answer:{mid}:{A1}", meta={"asker": AN})
    w.teams.settle_reply(w.tid, mid, A1, "error", attempt=1, reason="restart")
    await thread(w.queue.retry, w.tid, mid, A1, AN)
    await until(lambda: w.state(mid)[0] == "done")
    check("an answer that is in the chat already is not made twice", w.calls == [] and len(w.posts()) == 1, w.asked())


go(before_recovery())


# ═════ 8. failures ═════
async def failures():
    w = World()
    cases = {"limit": dict(ok=False, reason="limit", detail="LIMIT TEXT"), "engine": RuntimeError("SECRET words"),
             "empty": dict(text="  "), "nothing": dict(ok=False)}
    w.results.update(cases)
    w.auto = True
    mids = {k: w.ask(AN, k) for k in cases}
    await until(lambda: all(w.state(m)[0] == "error" for m in mids.values()))
    got = {k: w.state(m)[1] for k, m in mids.items()}
    check("a failed answer: the reason, no post", got == {"limit": "limit", "engine": "engine", "empty": "engine",
                                                         "nothing": "engine"} and w.posts() == [], got)
    check("the detail is kept for the asker, no error text", w.row(mids["limit"])["detail"] == "LIMIT TEXT"
          and w.row(mids["engine"])["detail"] == "")
    # the post fails
    real, calls = w.chat.append_team_message, []

    def broken(*a, **k):
        calls.append(1)
        raise sqlite3.OperationalError("database is locked")
    mid, _ = w.write(AN, "nopost")
    w.chat.append_team_message = broken
    w.queue.add(w.team, mid, AN, [A1])
    await until(lambda: w.state(mid)[0] == "error")
    w.chat.append_team_message = real
    check("the chat cannot be written: failed, may be asked again", w.state(mid) == ("error", "engine") and calls == [1])
    # the row fails after the post
    settle = w.teams.settle_reply
    w.teams.settle_reply = broken
    mid = w.ask(AN, "norow")
    await until(lambda: any(p["reply_to"] == mid for p in w.posts()) and not w.queue._turns)
    w.teams.settle_reply = settle
    await thread(w.queue.sweep)
    check("posted, the row not written: the sweep puts it right", w.state(mid)[0] == "done" and w.row(mid)["result_msg_id"],
          w.state(mid))
    # the store fails at the start: asked again by the next pump, not in a circle
    claim, tries = w.teams.claim_reply, []

    def no_claim(*a, **k):
        tries.append(1)
        raise sqlite3.OperationalError("database is locked")
    w.teams.claim_reply = no_claim
    mid = w.ask(AN, "noclaim")
    await until(lambda: tries)
    await calm(w)
    w.teams.claim_reply = claim
    check("a store that fails is not asked in a circle", len(tries) <= 2 and w.state(mid)[0] == "queued", len(tries))
    w.queue.pump()
    await until(lambda: w.state(mid)[0] == "done")
    check("... and the answer comes with the next tick", w.state(mid)[0] == "done")
    # the row goes away under a running turn
    w.auto = False
    mid = w.ask(AN, "gone")
    await until(lambda: "gone" in w.asked())
    with closing(w.teams._conn()) as c:
        c.execute("UPDATE team_replies SET status='error', reason='people_joined' WHERE message_id=?", (mid,))
    await thread(w.queue.sweep)
    await until(lambda: "gone" in w.stopped)
    check("a row closed by somebody else stops its engine", "gone" in w.stopped and w.state(mid)[1] == "people_joined")
    await until(lambda: not w.queue._turns)


go(failures())


# ═════ 8b. limits, the clock, and what goes wrong between two steps ═════
async def limits():
    group_queue.ANSWER_MAX_S, group_queue.CANCEL_WAIT_S = 0.4, 0.4
    try:
        w = World()
        mid = w.ask(AN, "slow")
        check("an answer has a total limit", await until(lambda: w.state(mid)[0] == "error", 3), w.state(mid))
        check("... the asker reads why", w.state(mid)[1] == "engine" and "too long" in w.row(mid)["detail"], w.row(mid))
        check("... and its engine is stopped", await until(lambda: w.stopped == ["slow"] and not main._MEMBER_RUNNING))
        w.deaf = {"deaf", "deaf2"}
        a, b = w.ask(AN, "deaf"), w.ask(AN, "deaf2")
        await until(lambda: len(w.calls) == 3)
        await thread(w.queue.stop, w.tid, a, A1, AN)
        check("a lane that does not stop gives its place back", await until(lambda: not main._MEMBER_RUNNING, 4),
              main._MEMBER_RUNNING)
        check("... stopped, or too long", (w.state(a)[1], w.state(b)[1]) == ("stopped", "engine"))
        group_queue.ANSWER_MAX_S = 30
        tag = w.calls[1].tag
        await thread(w.queue.retry, w.tid, a, A1, AN)
        await until(lambda: len(w.calls) == 4)
        check("asked again beside the deaf one: a tag of its own", len(w.calls) == 4 and w.calls[3].tag != tag
              and main._MEMBER_RUNNING[turn_key(w.row(a))]["tag"] == w.calls[3].tag)
        w.let("deaf2")
        await calm(w)
        check("a late result is never posted", w.posts() == [] and w.state(b)[0] == "error")
        w.let("deaf")
        await until(lambda: w.state(a)[0] == "done" and not w.queue._turns)
        await calm(w)
        check("only the new attempt is posted", len(w.posts()) == 1 and w.row(a)["attempt"] == 2)
    finally:
        group_queue.ANSWER_MAX_S, group_queue.CANCEL_WAIT_S = 900, 30


async def clock_and_gaps():
    w = World()
    w.auto = True
    real = team_store.time
    team_store.time = types.SimpleNamespace(**{**vars(time), "time": lambda: time.time() - 7200})
    try:
        mid = w.ask(AN, "earlier")
        await thread(w.queue.sweep)
        ok = await until(lambda: w.state(mid)[0] == "done", 3)
    finally:
        team_store.time = real
    check("the clock is set back: questions still run", ok, w.state(mid))

    # stop, then retry, before the first start took the row
    w = World()
    claim, hold_up, waiting = w.teams.claim_reply, threading.Event(), threading.Event()

    def slow_claim(*a, **k):
        waiting.set()
        hold_up.wait(5)
        return claim(*a, **k)
    w.teams.claim_reply = slow_claim
    mid = w.ask(AN, "twice")
    await until(waiting.is_set)
    await thread(w.queue.stop, w.tid, mid, A1, AN)
    check("stopped and asked again before it began", await thread(w.queue.retry, w.tid, mid, A1, AN))
    hold_up.set()
    w.let("twice")
    await until(lambda: w.state(mid)[0] in ("done", "error"))
    check("... the new attempt runs, without the old stop", w.state(mid)[0] == "done" and w.row(mid)["attempt"] == 2
          and len(w.calls) == 1, w.state(mid))

    # a drop whose writes fail
    w = World()
    first = w.ask(AN, "d1")
    w.ask(AN, "d2")
    third = w.ask(AN, "d3")
    await until(lambda: len(w.calls) == 2)
    settle, failed = w.teams.settle_reply, []

    def fails_twice(*a, **k):
        if len(failed) < 2:
            failed.append(1)
            raise sqlite3.OperationalError("database is locked")
        return settle(*a, **k)
    w.teams.settle_reply, w.no[AN] = fails_twice, "access"
    await thread(w.queue.drop_person, AN)
    await until(lambda: len(w.stopped) == 2 and not w.queue._turns)
    await thread(w.queue.sweep)
    await until(lambda: not w.teams.group_open())
    check("a drop whose write fails: the engines stop, every row ends, nothing is posted",
          failed == [1, 1] and w.state(first) == w.state(third) == ("error", "access") and w.posts() == []
          and "d3" not in w.asked(), (w.state(first), w.state(third), w.asked()))

    # one failed read
    w = World()
    mid = w.ask(AN, "paid")
    await until(lambda: w.calls)
    rule = w.queue._may_ask

    def broken(*a):
        raise sqlite3.OperationalError("database is locked")
    w.queue._may_ask = broken
    ended = await thread(w.queue.sweep)
    await calm(w)
    check("one failed read does not end a running answer", ended == 0 and w.state(mid)[0] == "running" and not w.stopped)
    w.let("paid")
    await until(lambda: w.state(mid)[0] == "error")
    check("... but nothing is posted on a check that failed", w.state(mid)[1] == "access" and w.posts() == [])
    w.queue._may_ask = rule
    # told to stop when its answer is in already, before it is posted
    w = World()
    finish = w.queue._finish
    w.queue._finish = lambda turn, *a: (setattr(turn, "cut", "access"), finish(turn, *a))
    mid = w.ask(AN, "late cut")
    w.let("late cut")
    await until(lambda: w.state(mid)[0] not in ("queued", "running"))
    check("a turn that was cut posts nothing, whatever its answer", w.state(mid) == ("error", "access") and w.posts() == [])
    settle_ok, failed = w.teams.settle_reply, []

    def fails_once(*a, **k):
        if not failed:
            failed.append(1)
            raise sqlite3.OperationalError("database is locked")
        return settle_ok(*a, **k)
    w.teams.settle_reply = fails_once
    mid = w.ask(AN, "late cut 2")
    w.let("late cut 2")
    await until(lambda: w.state(mid)[0] not in ("queued", "running"))
    check("... and says why it was cut, also when the first write fails", failed and w.state(mid) == ("error", "access"),
          w.state(mid))
    # open, run by nobody, and not from before
    mid, _ = w.write(AN, "orphan")
    w.teams.queue_group_replies(w.tid, mid, [A1], AN)
    w.teams.claim_reply(w.tid, mid, A1, asker=AN)
    await thread(w.queue.sweep)
    check("a row this process lost is not called a restart", w.state(mid) == ("error", "engine"), w.state(mid))
    # who is present is asked a fixed number of times
    w = World(people=(AN,))
    many = tuple({"id": f"c-{i}", "connector_id": "sales"} for i in range(10))
    GRANTS.update((AN, c["id"]) for c in many)
    w.results["many"], asked = {"used": many}, []
    group_turn.set_present(lambda t: asked.append(1) or w.present(t))
    mid = w.ask(AN, "many")
    w.let("many")
    await until(lambda: w.state(mid)[0] == "done")
    check("ten connections, one question who is there", len(asked) == 1 and w.state(mid)[0] == "done", len(asked))


go(limits())
go(clock_and_gaps())


# ═════ 9. the context, and what the socket of a person shows ═════
async def context():
    w = World()
    w.auto = True
    token = identity.bind_connection(identity.user(AN, "session"))
    lang = localefmt.dat_ngon_ngu_yeu_cau("vi")
    try:
        w.ask(HA, "whose?")
        w.ask(OWNER, "owner?")
    finally:
        localefmt.bo_ngon_ngu_yeu_cau(lang)
        identity.reset_connection(token)
    await until(lambda: len(w.posts()) == 2)
    check("an answer never runs as whoever woke the queue", w.seen["whose?"][0] is None and w.seen["owner?"][0] is None, w.seen)
    want = localefmt.job_languages(HA)["interface"]
    check("the lane speaks the asker's language", w.seen["whose?"][1] == want, w.seen)
    check("a key of an answer is never that of a chat", main._group_turn_key(turn_key(w.teams.replies_of(w.tid, 1)[0] if
          w.teams.replies_of(w.tid, 1) else {"team_id": "t", "message_id": 1, "agent_key": "a"}))
          and not main._group_turn_key(main.member_chat.new_chat_id("group:t:1:a")))
    # a person's chat socket
    w.auto = False
    mid = w.ask(HA, "hidden?")
    await until(lambda: "hidden?" in w.asked())
    main._MEMBER_RUNNING["chat1"] = {"user": HA, "task": None, "tag": "member:chat1", "text": "", "own": True}
    key, sent = turn_key(w.row(mid)), []
    frames = [json.dumps({"action": "stop", "session_id": key})]

    async def send(text):
        sent.append(json.loads(text))

    async def receive():
        if not frames:
            raise main.WebSocketDisconnect()
        return frames.pop(0)
    real_cancel, cancelled = main.cancel_all, []
    main.cancel_all = cancelled.append
    await main._member_chat_socket(types.SimpleNamespace(send_text=send, receive_text=receive), identity.user(HA, "session"))
    await calm(w)
    main.cancel_all = real_cancel
    check("a person's page lists their private chats only", [r["session_id"] for r in sent[0]["running"]] == ["chat1"], sent[0])
    check("the chat's own stop does not reach an answer", w.state(mid)[0] == "running" and not w.stopped
          and cancelled == [], cancelled)
    main._MEMBER_RUNNING.pop("chat1")
    w.let("hidden?")
    await until(lambda: not w.queue._turns)
    # from a thread, before it ever ran on a loop
    q = w.new_queue()
    await thread(q.pump)
    check("woken from a thread before the first tick: waits for it", q._pumping is None)


go(context())


# ═════ 10. old stores ═════
OLD = """CREATE TABLE team_replies(
  team_id TEXT NOT NULL, message_id INTEGER NOT NULL, agent_key TEXT NOT NULL, seq INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'queued', reason TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT '',
  attempt INTEGER NOT NULL DEFAULT 1, turn_id TEXT, result_msg_id INTEGER, engine TEXT NOT NULL DEFAULT '',
  model TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, updated_at REAL NOT NULL,
  PRIMARY KEY(team_id, message_id, agent_key));"""
OLD_INSERT = ("INSERT OR IGNORE INTO team_replies(team_id,message_id,agent_key,seq,status,created_at,updated_at) "
              "VALUES('t',?,'a',0,'queued',1,1)")
path = _TMP / "old.sqlite3"
with closing(sqlite3.connect(path)) as c, c:
    c.executescript(OLD)
    c.execute(OLD_INSERT, (1,))
store = team_store.TeamStore(path)
first = store.reply("t", 1, "a")
store.queue_group_replies("t", 2, ["a"], AN)
with closing(sqlite3.connect(path)) as c, c:
    c.execute(OLD_INSERT, (3,))
    old_reads = c.execute("SELECT message_id, status FROM team_replies ORDER BY message_id").fetchall()
store = team_store.TeamStore(path)
roundtrip_ok = (first["asker"] == "" and old_reads == [(1, "queued"), (2, "queued"), (3, "queued")]
                and [store.reply("t", i, "a")["asker"] for i in (1, 2, 3)] == ["", AN, ""])
check("an old store opens, and the old version reads it back", roundtrip_ok, (first, old_reads))

print(f"\n{len(_fails)} FAIL: {_fails}" if _fails else "\nALL OK")
raise SystemExit(1 if _fails else 0)
