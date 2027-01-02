"""What switches off in a team when people are in it, held by the team runner, the judge and the mandate engine.

    python tests/run.py group_switch      (no network, no model call)

With a person in the team nothing starts a turn with the owner's rights except a job the owner gave. Every source is
checked twice: where the path is chosen, and again right before a model call or a post, because a person can arrive in
between ("late" checks: the person is put in by the fake engine, or by a step just before the call).

1. A team that never had a person: the same calls in the same order.
2. The owner's message and job with a person in.
3. The first person joins a busy team.
4. Every other source, early and late: leader, router, judge, volunteer, related, judge wait, retry, restart.
5. The mandate. 6. The last person leaves. 7. In doubt, as with people.
"""
import os
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-group-switch-")
os.environ.pop("JAVIS_RESONANCE_CALL_CEILING", None)

from _judge_world import World, batch, check, finish, keys_in  # noqa: E402
import asyncio  # noqa: E402
import json  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402

import team_mandate as TM  # noqa: E402
import team_runner as TR  # noqa: E402

ROLES = {"lan": "Điều phối", "minh": "Quảng cáo", "hoa": "Kho hàng"}
ALL = "Mọi người ơi tuần này ưu tiên gì?"


def speaks(w, who="minh"):
    return lambda p: batch(**{k: (("speak", 0.9) if k == w.k(who) else ("silent", 0.1)) for k in keys_in(p)})


def world(label, **kw):
    w = World(label, roles=ROLES, **kw)
    w.jeng.decide = speaks(w)
    return w


def join(w, uid="ha", tell=True):
    """Put a person in, the way the owner's route does it; `tell=False`: only the row, as if the runner was not told."""
    with w.runner.people_lock(w.team_id):
        w.tm.add_person(w.team_id, uid)
        if tell:
            w.runner.person_arrived(w.team_id)


def calls(w):
    return [(w.slug_of[c["agent"]], c["role"]) for c in w.eng.calls]


def models(w):
    return len(w.eng.calls) + len(w.jeng.prompts)


def agent_posts(w):
    return [m["content"] for m in w.messages() if m["author_kind"] == "agent"]


def submit(w, text, mentions=(), **kw):
    w._cm += 1
    return w.runner.submit(w.team_id, text, mentions=[w.k(m) for m in mentions], client_msg_id=f"s{w._cm}", **kw)


def go(w, *coros):
    async def body():
        w.runner._bind_loop()
        for make in coros:
            await make()
        await w.runner.wait_background()
    asyncio.run(asyncio.wait_for(body(), 30))


def row(w, sub, who):
    return w.tm.reply(w.team_id, sub["message_id"], w.k(who)) or {}


def hook(w, before):
    """Run `before(role)` at the start of every team turn's model call."""
    inner = w.eng.engine_for

    def engine_for(team, key, role):
        eng, model, run = inner(team, key, role)

        async def wrapped(req):
            await asyncio.to_thread(before, role)
            return await run(req)
        return eng, model, wrapped
    w.runner.engine_for = engine_for


# ═════ 1. a team that never had a person ═════
w = world("never")
trace = []
hook(w, lambda role: trace.append(role))
judge_says = w.jeng.decide


def traced(p):
    trace.append("judge")
    return judge_says(p)


async def route(team, prompt):
    trace.append("router")
    return json.dumps({"to": 3, "effort": "low"})


w.jeng.decide = traced
s1 = w.send(ALL)
s2 = w.send("Hoa ơi, mọi người thấy sao?", mentions=["hoa"])
w.runner.router = route
s3 = w.send("Kho còn bao nhiêu?")
w.runner.router = None
s4 = submit(w, "Viết bài", as_job=True)
go(w, lambda: w.runner.dispatch_once())
check("1. a group that never had people: the same calls in the same order", trace == [
    "leader_reply", "judge", "member_volunteer", "member_reply", "judge", "member_volunteer", "router", "member_reply",
    "plan"], trace)
check("1. and the same answers to the owner", [s["notes"] for s in (s1, s2, s3, s4)] == [[]] * 4
      and len(agent_posts(w)) == 6 and w.ts.get_task(s4["task_id"])["status"] == "done",
      (len(agent_posts(w)), w.ts.get_task(s4["task_id"])["status"]))

# ═════ 2. the owner writes with a person in ═════
w = world("owner-writes")
join(w)
s = w.send(ALL)
check("2. the owner asks nobody: stored, no model call, told why", (models(w), s["notes"]) == (0, ["people_no_mention"])
      and w.messages()[-1]["content"] == ALL and s["created"] and not s["replies"] and not s.get("judge"), (models(w), s))
s = w.send("Minh ơi?", mentions=["minh"])
check("2. a host with no lane for groups: stored, nobody answers", (models(w), s["notes"], s["replies"])
      == (0, ["people_no_mention"], []) and w.tm.replies_of(w.team_id, s["message_id"]) == [], s)


class Lane:
    """Stands for GroupQueue: what it is asked, and whether the message was stored by then, under the lock."""
    places = 10

    def __init__(self, w):
        self.w, self.asked = w, []

    def room(self, team_id, n):
        return n <= self.places

    def add(self, team, mid, asker, keys):
        taken = []
        t = threading.Thread(target=lambda: taken.append(self.w.runner.accept_lock.acquire(blocking=False)))
        t.start()
        t.join()
        self.w.tm.queue_group_replies(team["team_id"], mid, keys, asker)
        self.asked.append((asker, [self.w.slug_of[k] for k in keys], self.w.messages()[-1]["id"] == mid, taken == [False]))


lane = Lane(w)
w.runner.group_lane = lambda: lane
s = w.send("Minh ơi?", mentions=["minh"])
check("2. the owner asks with @: the group lane, in the same hold of the lock as the message", (
    models(w), s["notes"], s["replies"], lane.asked) == (0, [], [], [("owner", ["minh"], True, True)]), (s, lane.asked))
lane.places, n = 0, len(w.messages())
try:
    w.send("Lan ơi?", mentions=["lan"])
    said = ""
except TR.TeamError as ex:
    said = type(ex).__name__
check("2. no room: refused, nothing stored", (said, len(w.messages())) == ("GroupFull", n), said)
s = submit(w, "Viết bài tuần", as_job=True)
go(w, lambda: w.runner.dispatch_once())
check("2. the owner's job runs as before and is posted", w.ts.get_task(s["task_id"])["status"] == "done"
      and calls(w) == [("lan", "plan")] and agent_posts(w) == [f"{w.k('lan')} plan trả lời"], calls(w))
check("2. and wakes nobody else", w.jeng.prompts == [] and w.decisions(kind="related") == [])

# ═════ 3. the first person joins a busy team ═════
w = world("busy")
started, release = threading.Event(), threading.Event()
inner_for = w.eng.engine_for


def slow_for(team, key, role):
    eng, model, run = inner_for(team, key, role)

    async def slow(req):
        out = await run(req)
        started.set()
        while not release.is_set():
            await asyncio.sleep(0.01)
        return out
    return eng, model, slow


w.runner.engine_for = slow_for
box = {}


async def busy():
    w.runner._bind_loop()
    job = submit(w, "Việc của chủ", as_job=True)
    await w.runner.dispatch_once(wait=False)
    while not started.is_set():
        await asyncio.sleep(0.01)
    started.clear()
    # "lan" is busy with the job, so her reply waits; "minh" is writing his.
    a = submit(w, "Minh ơi?", mentions=["minh"])
    b = submit(w, "Lan ơi?", mentions=["lan"])
    turns = [asyncio.ensure_future(w.runner.run_message(x)) for x in (a, b)]
    while not started.is_set():
        await asyncio.sleep(0.01)
    c = submit(w, "Hoa ơi?", mentions=["hoa"])          # queued, nobody took it yet
    await asyncio.to_thread(join, w)
    box["now"] = [row(w, x, k) for x, k in ((a, "minh"), (b, "lan"), (c, "hoa"))]
    done, _ = await asyncio.wait([turns[0]], timeout=10)
    box["cut"] = len(done)
    release.set()
    await asyncio.gather(*turns)
    await w.runner.run_message(c)
    await w.runner.wait_jobs()
    box.update(job=job, rows=[row(w, x, k) for x, k in ((a, "minh"), (b, "lan"), (c, "hoa"))])


asyncio.run(asyncio.wait_for(busy(), 60))
check("3. the running job ends by itself", w.ts.get_task(box["job"]["task_id"])["status"] == "done")
check("3. replies waiting or being written are dropped at once, with the reason",
      [(r.get("status"), r.get("reason")) for r in box["now"]] == [("error", "people_joined")] * 3, box["now"])
check("3. and stay so", [(r.get("status"), r.get("reason")) for r in box["rows"]] == [("error", "people_joined")] * 3,
      box["rows"])
check("3. the answer being written is stopped, not awaited", box["cut"] == 1)
check("3. a reply already being written is not posted by the owner's lane",
      agent_posts(w) == [f"{w.k('lan')} plan trả lời"] and w.jeng.prompts == [], agent_posts(w))
check("3. no turn is left open and nobody is left busy", w.tm.open_turns() == [] and not w.tm.busy_keys())

w = world("lanes")
s = submit(w, ALL)
w.tm.queue_group_replies(w.team_id, 999, [w.k("minh")], "an")
n_open = w.tm.open_replies(w.team_id)
join(w)
check("3. only the owner's lane is counted and dropped, an answer of the group's own lane is not", n_open == 1
      and row(w, s, "lan").get("reason") == "people_joined"
      and w.tm.reply(w.team_id, 999, w.k("minh"))["status"] == "queued", n_open)

# An answer posted just before the person came in is an answer, not a dropped one.
w = world("just-before")
settle = w.runner._settle_reply_out


def settle_late(*a, **k):
    if not w.tm.people(w.team_id):
        join(w)
    return settle(*a, **k)


w.runner._settle_reply_out = settle_late
s = w.send("Minh ơi?", mentions=["minh"])
check("3. an answer posted just before is kept as answered", row(w, s, "minh").get("status") == "done"
      and row(w, s, "minh").get("result_msg_id") and len(agent_posts(w)) == 1, row(w, s, "minh"))

# ═════ 4. every other source ═════
for tell in (True, False):
    how = "told" if tell else "only the row"
    w = world(f"leader-{tell}")
    s = submit(w, ALL)
    join(w, tell=tell)
    go(w, lambda: w.runner.run_message(s))
    check(f"4. leader, person in before the turn ({how})", models(w) == 0 and agent_posts(w) == []
          and row(w, s, "lan").get("reason") == "people_joined", (models(w), row(w, s, "lan")))

    w = world(f"leader-late-{tell}")
    hook(w, lambda role: join(w, tell=tell))
    s = w.send(ALL)
    check(f"4. leader, person in during the call ({how}): not posted, no judge", agent_posts(w) == []
          and w.jeng.prompts == [] and row(w, s, "lan").get("reason") == "people_joined", (calls(w), row(w, s, "lan")))

w = world("leader-slot")
mark = w.runner._prepare


def prepare_then_join(*a, **k):
    out = mark(*a, **k)
    join(w, tell=False)
    return out


w.runner._prepare = prepare_then_join
s = w.send(ALL)
check("4. leader, person in between the prompt and the call: no call, the turn is given back", models(w) == 0
      and row(w, s, "lan").get("reason") == "people_joined" and w.tm.open_turns() == []
      and w.tm.count_team_turns(w.team_id, 0) == 0, (models(w), row(w, s, "lan")))

w = world("leader-settle")
settle_turn = w.runner._settle_turn


def settle_then_join(*a, **k):
    settle_turn(*a, **k)
    join(w, tell=False)


w.runner._settle_turn = settle_then_join
w.send(ALL)
check("4. leader, person in between the answer and the post: not posted", agent_posts(w) == [], agent_posts(w))

w = world("post-lock")
append, held = w.ss.append_team_message, []


def try_lock():
    got = w.runner.accept_lock.acquire(blocking=False)
    if got:
        w.runner.accept_lock.release()
    held.append(not got)


def append_watched(sid, role, text, **k):
    if k.get("author_kind") == "agent":
        t = threading.Thread(target=try_lock)
        t.start()
        t.join()
    return append(sid, role, text, **k)


w.ss.append_team_message = append_watched
w.send("Minh ơi?", mentions=["minh"])
check("4. a chat answer is checked and posted under one lock, the one people are added under", held and all(held), held)

w = world("router")
asked = []


async def router(team, prompt):
    asked.append(prompt)
    return json.dumps({"to": 2, "effort": "low"})


w.runner.router = router
s = submit(w, "Ai lo ads?")
check("control: the router would be asked", s.get("route") is True)
join(w, tell=False)
go(w, lambda: w.runner.run_message(s))
check("4. router, person in before it is asked", asked == [] and models(w) == 0)


async def router_late(team, prompt):
    asked.append(prompt)
    await asyncio.to_thread(join, w2)
    return json.dumps({"to": 2, "effort": "low"})


w2 = world("router-late")
w2.runner.router = router_late
w2.send("Ai lo ads?")
check("4. router, person in while it picks: nobody answers", len(asked) == 1 and models(w2) == 0 and agent_posts(w2) == [])

w = world("judge")
s = submit(w, "Hoa ơi, mọi người thấy sao?", mentions=["hoa"])
s["replies"] = []
join(w, tell=False)
go(w, lambda: w.runner.run_message(s))
check("4. judge, person in before the batch", w.jeng.prompts == [] and w.eng.calls == [])

w = world("judge-slot")
s = submit(w, "Hoa ơi, mọi người thấy sao?", mentions=["hoa"])
s["replies"] = []
label = w.judge.engine_label
w.judge.engine_label = lambda: (w.tm.people(w.team_id) or join(w, tell=False), label())[1]
go(w, lambda: w.runner.run_message(s))
check("4. judge, person in between its prompt and its call: no call, the call is given back", w.jeng.prompts == []
      and [c["status"] for c in w.judge_calls()] == ["refunded"], w.judge_calls())

for tell in (True, False):
    w = world(f"volunteer-{tell}")

    def decide_late(p):
        join(w, tell=tell)
        return json.dumps({"decisions": [{"agent_key": k, "verdict": "speak", "score": 0.9, "reason": "x", "react": "like"}
                                         for k in keys_in(p)]})
    w.jeng.decide = decide_late
    w.send("Hoa ơi, mọi người thấy sao?", mentions=["hoa"])
    check(f"4. volunteer, person in while the judge reads ({tell}): no turn, no emoji",
          calls(w) == [("hoa", "member_reply")]
          and not any(w.tm.agent_reactions_for(w.team["session_id"], [m["id"]]).get(m["id"]) for m in w.messages()),
          calls(w))

w = world("volunteer-late")
hook(w, lambda role: role == "member_volunteer" and join(w))
s = w.send(ALL)
check("4. volunteer, person in during its call: not posted", calls(w)[0] == ("lan", "leader_reply")
      and agent_posts(w) == [f"{w.k('lan')} leader_reply trả lời"]
      and row(w, s, "minh").get("reason") == "people_joined", (calls(w), row(w, s, "minh")))

w = world("related")
ask = '<!-- JAVIS_TEAM: {"op": "ask_peer", "agent_key": "hoa"} -->'
w.eng.script[(w.k("minh"), "member_reply")] = ["Xong " + ask, "Xong " + ask]
w.send("Minh ơi?", mentions=["minh"])
check("control: a teammate asked to look is judged", len(w.decisions(kind="related")) == 1, w.decisions(kind="related"))
w = world("related-job")
join(w)
w.eng.script[(w.k("minh"), "work")] = ["Xong " + ask]
s = submit(w, "Làm ads", mentions=["minh"], as_job=True)
go(w, lambda: w.runner.dispatch_once())
check("4. related, from a job's result: nobody is woken", ("minh", "work") in calls(w) and w.jeng.prompts == []
      and w.decisions(kind="related") == [], (calls(w), w.decisions(kind="related")))
w = world("related-late")
w.eng.script[(w.k("minh"), "member_reply")] = ["Xong " + ask]
spawned_related = w.runner._run_related


async def related_late(*a, **k):
    await asyncio.to_thread(join, w, tell=False)
    return await spawned_related(*a, **k)


w.runner._run_related = related_late
before = len(w.jeng.prompts)
w.jeng.decide = lambda p: batch(**{k: ("silent", 0.1) for k in keys_in(p)})
w.send("Minh ơi?", mentions=["minh"])
check("4. related, person in after it was planned", w.decisions(kind="related") == [], w.decisions(kind="related"))

for kind, event in (("released", "owner_message"), ("expired", "speaker_done")):
    w = world(f"wait-{kind}")
    w.jeng.decide = lambda p: batch(**{k: (("wait", 0.7, [event], "Ưu tiên gì?") if k == w.k("minh") else ("silent", 0.1))
                                       for k in keys_in(p)})
    w.send(ALL)
    n = models(w)
    check(f"control: a wait is open ({kind})", [x["status"] for x in w.js.waits_of(w.k("minh"))] == ["waiting"])
    join(w)
    w.now[0] += 30 if kind == "released" else 1801
    if kind == "released":
        w.send("Bổ sung: còn 5 triệu.")
    else:
        w.do(w.runner.judge_tick)
    check(f"4. judge wait {kind}: closed without a call", models(w) == n
          and w.js.waits_of(w.k("minh"))[0]["status"] not in ("waiting", "released"), w.js.waits_of(w.k("minh")))

w = world("proactive")
join(w)
d = asyncio.run(w.judge.judge_proactive(agent_key=w.k("minh"), context_ref=w.ctx, draft="Nhắc ads", source_event="p:1"))
check("4. a message an assistant wants to post by itself is not even judged", (d["verdict"], w.jeng.prompts)
      == ("silent", []), d)
d = asyncio.run(w.judge.judge_proactive(agent_key=w.k("minh"), context_ref=f"dm:{w.k('minh')}", draft="Nhắc ads",
                                        source_event="p:2"))
check("4. in the private chat it still is", len(w.jeng.prompts) == 1, d)

w = world("retry")
w.runner.engine_for = lambda *a: (_ for _ in ()).throw(RuntimeError("no engine"))
s = w.send("Minh ơi?", mentions=["minh"])
check("control: a failed reply", row(w, s, "minh").get("status") == "error")
w.runner.engine_for = w.eng.engine_for
with w.runner.people_lock(w.team_id):
    w.tm.add_person(w.team_id, "ha")
n = models(w)
try:
    w.runner.retry_reply(w.team_id, s["message_id"], w.k("minh"))
    said = ""
except TR.TeamError as ex:
    said = str(ex)
check("4. try again is refused with a sentence, the row stays", len(said) > 20
      and row(w, s, "minh").get("status") == "error", said)
w.tm.queue_replies(w.team_id, s["message_id"], [w.k("hoa")])
w.runner.started_at = time.time() + 5
rep = w.runner.recover()
go(w, lambda: w.runner.retry_cut_replies(rep["replies"]))
check("4. a restart runs no cut reply again", models(w) == n and row(w, s, "hoa").get("status") == "error",
      row(w, s, "hoa"))

w = world("self-made")
join(w)
w.runner.grant_authority(w.team_id, {"caps": {}, "ceilings": {}})
w.eng.script[(w.k("lan"), "plan")] = [
    'Kế hoạch <!-- JAVIS_TEAM: {"op": "open_job", "title": "Việc tự mở", "brief": "x"} -->']
s = submit(w, "Việc của chủ", as_job=True)
go(w, lambda: w.runner.dispatch_once())
q = w.ts.team_queue(w.team_id)
names = [t["title"] for t in q["running"] + q["waiting"] + q["blocked"] + w.ts.team_history(w.team_id, 50)]
check("4. a leader with full authority opens no job of its own", "Việc tự mở" not in names and "Việc của chủ" in names, names)

# Each first check by itself (above, the second one would hold too).
w = world("first-checks")
s = submit(w, ALL)
mid = s["message_id"]
join(w, tell=False)
r, minh, hoa = w.runner, w.k("minh"), w.k("hoa")
check("4. first check: judge batch", r._judge_message_ctx(w.team_id, mid, ALL, []) is None)
check("4. first check: the router's pick is not applied", r._route_apply(w.team_id, mid, ALL, {
    "agent_key": minh, "effort": "low"}) is None and [x["agent_key"] for x in w.tm.replies_of(w.team_id, mid)] == [w.k("lan")])
did = w.js.add_decision({"agent_key": minh, "context_ref": w.ctx, "source_event": f"msg:{mid}", "root_ref": f"msg:{mid}",
                         "kind": "message", "verdict": "speak", "address": "none", "volunteer": True, "features": {}})
go(w, lambda: r._run_volunteers(w.team_id, mid, [{"decision_id": did, "agent_key": minh, "volunteer": True}], kind="message"))
check("4. first check: a volunteer gets no place in the queue", w.tm.reply(w.team_id, mid, minh) is None
      and w.js.get_decision(did)["silence_code"] == "turn_blocked", w.js.get_decision(did))
r._judge_after_accept(w.team_id, minh, "member_reply", None, None, mid,
                      {"message_id": mid, "applied": True, "ask_peer": [hoa]}, {})
check("4. first check: no teammate gets a reason to look", w.wake.reasons(agent_key=hoa, code="related_review") == [])
wait = {"id": 1, "decision_id": did, "agent_key": minh, "context_ref": w.ctx, "root_ref": f"msg:{mid}",
        "source_event": f"msg:{mid}", "payload": {"message_id": mid}}
check("4. first check: a wait is not read again", r._judge_wait_ctx(w.team_id, [{"wait": wait}]) is None)
ask_id = w.js.add_decision({"agent_key": hoa, "context_ref": w.ctx, "source_event": f"msg:{mid}", "root_ref": f"msg:{mid}",
                            "kind": "message", "verdict": "wait", "address": "none", "ask_clarify": "Ưu tiên gì?",
                            "features": {}})
out = asyncio.run(r._judge_wait_expired(dict(wait, decision_id=ask_id, agent_key=hoa)))
check("4. first check: an expired wait asks nothing", [d["kind"] for d in out] == ["wait"], out)
check("4. first check: a chat turn is not even prepared",
      r._prepare(w.team_id, minh, "member_reply", None, None, "x", "t") == {"pre": "people_joined"})
asyncio.run(w.judge.judge_proactive(agent_key=minh, context_ref=w.ctx, draft="Nhắc ads", source_event="p:9"))
check("4. first check: a message of its own takes no place in the judge's budget", w.judge_calls() == [])
check("4. and none of that called a model", models(w) == 0)

# ═════ 5. the mandate ═════
MANDATE = {"outcome": "Báo cáo đúng hạn", "metrics": [], "sources": ["folder:bao-cao"], "scope": "", "cadence_min": 60,
           "budget": {"observe_per_day": 100, "jobs_per_day": 9}, "autonomy": {"act": ["file_changed"]}}


class Deps:
    def __init__(self, w):
        self.w, self.opened, self.before_open = w, [], None

    def brain_root(self, team):
        if self.before_open:
            self.before_open()
        return self.w.dir

    def clock(self):
        return self.w.now[0]

    def open_job(self, team, title, intent, source_ref, blocked_kind=""):
        self.opened.append(title)
        return self.w.ts.enqueue_team(team["brain_id"], team["team_id"], title, intent, source_ref=source_ref,
                                      chat_id=f"team:{team['team_id']}", created_by="mandate")


def mandate_world(label):
    w = world(label)
    (w.dir / "bao-cao").mkdir()
    st, deps = TM.MandateStore(w.tm.path, clock=w.clock), Deps(w)
    eng = TM.MandateEngine(st, w.runner, deps)
    st.put(w.team_id, MANDATE, status="active")
    eng.tick()

    def change():
        w.now[0] += 2 * 3600
        (w.dir / "bao-cao" / f"{int(w.now[0])}.md").write_text("x", encoding="utf-8")
        return eng.tick()
    return w, st, deps, change


w, st, deps, change = mandate_world("mandate")
check("control: the mandate opens a job", change() and len(deps.opened) == 1, deps.opened)
join(w)
check("5. the mandate is paused when the first person comes in", st.get(w.team_id)["status"] == "paused")
check("5. the job it opened before stays in the queue", len(w.ts.team_queue(w.team_id)["waiting"]) == 1)
n_obs = len(st.observations(w.team_id))
st.set_status(w.team_id, "active")
check("5. a mandate switched on by hand in the store opens nothing", change() == [] and len(deps.opened) == 1
      and len(st.observations(w.team_id)) == n_obs, deps.opened)
check("5. and is paused again", st.get(w.team_id)["status"] == "paused")
w.tm.remove_person(w.team_id, "ha")
check("5. the last person out: it stays paused until the owner turns it on",
      st.get(w.team_id)["status"] == "paused" and change() == [])
st.set_status(w.team_id, "active")
change()
check("5. turned on by the owner, it works again", change() and len(deps.opened) >= 2, deps.opened)
w, st, deps, change = mandate_world("mandate-late")
deps.before_open = lambda: w.tm.people(w.team_id) or w.tm.add_person(w.team_id, "ha")
change()
check("5. a person in while it reads its sources: no job, no proposal", deps.opened == []
      and [m for m in w.messages() if m["author_kind"] == "system"] == [], deps.opened)

# ═════ 6. the last person leaves ═════
w = world("left")
join(w)
w.runner.post_member(w.team_id, "ha", "HA-SAYS", client_msg_id="h1")
w.send("Chủ nói")
w.tm.remove_person(w.team_id, "ha")
s = w.send(ALL)
check("6. the last person out: the leader answers as before", calls(w)[0] == ("lan", "leader_reply") and s["notes"] == []
      and len(w.jeng.prompts) == 1, calls(w))
check("6. after that their old words still reach no owner prompt",
      not any("HA-SAYS" in p for p in [c["prompt"] for c in w.eng.calls] + w.jeng.prompts))

# ═════ 7. in doubt, as with people ═════
w = world("unreadable")


def broken(*_a):
    raise RuntimeError("database is locked")


s0 = submit(w, ALL)
w.tm.has_people = broken
go(w, lambda: w.runner.run_message(s0))
s = w.send(ALL)
check("7. when it cannot be read, the team counts as one with people", models(w) == 0
      and s["notes"] == ["people_unknown"], (models(w), s))

finish()
