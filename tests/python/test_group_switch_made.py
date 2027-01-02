"""Jobs that reach a team with people from elsewhere: the repository work of its chat, and what an assistant that woke
by itself made earlier (a Kanban job, a reminder, a loop).

    python tests/run.py group_switch_made      (no network, no model call)

1. Repository: the owner's next job and the owner's "Fix them" go through; only the automatic round is refused, and the
   chat says why. A next job the team could not take keeps its place and is tried again.
2. What a self-woken turn makes is stamped, the stamp reaches the turn it starts and what that turn makes, and a stamped
   turn gives no job to a team with people.
3. Who is in cannot be read: its own words, never "there are people". 4. Adding people, what stops. 5. A very short
   visit still pauses the mandate.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import importlib.util
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace

_TMP = Path(tempfile.mkdtemp(prefix="javis-group-made-"))
SHARED = _TMP / "brains" / "Shared"
for d in (_TMP / "state", SHARED / "agents"):
    d.mkdir(parents=True)
for slug, name in (("viet-bai", "Viết bài"), ("kiem-tra", "Kiểm tra")):
    (SHARED / "agents" / f"{slug}.md").write_text(f"---\nname: {name}\nrole: Member\n---\nYou are {name}.\n",
                                                  encoding="utf-8", newline="\n")
os.environ["JAVIS_STATE_DIR"] = str(_TMP / "state")
os.environ["BRAINS_DIR"] = str(_TMP / "brains")

import github_repos         # noqa: E402
import github_work as GW    # noqa: E402
import main                 # noqa: E402
import self_woken_turn      # noqa: E402
import team_api             # noqa: E402
import team_dispatch        # noqa: E402
import turn_context         # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:500]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


async def _noop(*_a, **_k):
    return None


run = asyncio.run
api, ss, tasks = main._TEAM_API, main.get_store(), main.tasks_feature
api.deps.spawn = lambda coro: coro.close()
api.deps.broadcast = lambda ev: _noop()
main._bo_vao_hom_thu = _noop
main.cfgmod.gate_active = lambda: False
B = str(SHARED)
web = TestClient(main.app, base_url="http://127.0.0.1")
H = {"origin": "http://127.0.0.1"}
team = web.post("/teams", params={"brain": B}, headers=H, json={
    "name": "Nội dung", "members": ["viet-bai", "kiem-tra"], "leader_slug": "viet-bai"}).json()["team"]
TID, SID = team["team_id"], team["session_id"]
store, runner = api.teams(), api.runner()
LEAD = team["leader_key"]


def waiting():
    return [t["intent"] for t in tasks.store.team_queue(TID)["waiting"]]


def said(n=3):
    return "\n".join(m["content"] for m in ss.team_messages_after(SID, 0, 500)[-n:])


def broken(*_a, **_k):
    raise RuntimeError("database is locked")


# ---- 1. the repository of the team's chat ----
S, REPO = GW.st(), "acme/app"
FOUND = [{"file": "a.py", "line": 1, "problem": "PROBLEM"}]
S.ensure(SID, REPO, head_sha="h1", pr_number=7, integ="pr_open", ci="red", gate={"review_open": FOUND, "review_head": "h1"})
api.add_person(TID, "ha")
ok = run(GW.request_fix(S.get(SID, REPO), "CI đỏ", "FAILED x", "k1"))
row = S.get(SID, REPO)
check("1. the automatic round is not handed to a team with people", ok is False and waiting() == [], waiting())
check("1. the chat says there are people and the owner gives it as a job, not that the server restarted",
      ("có người" in said(1) or "people" in said(1)) and "khởi động lại" not in said(1) and "restart" not in said(1)
      and ("có người" in row["stuck_reason"] or "people" in row["stuck_reason"]), said(1))
try:
    run(GW.review_fix(SID, REPO))
    err = ""
except github_repos.RepoError as ex:
    err = str(ex)
check("1. the owner's Fix them goes through", err == "" and len(waiting()) == 1 and "PROBLEM" in waiting()[0], (err, waiting()))

S.update(SID, REPO, integ="merged", post_merge="green")
qid = S.queue_add(SID, "NEXT-JOB-1")
ok = run(GW.maybe_next(SID))
check("1. the next job the owner queued goes through", ok is True and len(waiting()) == 2 and "NEXT-JOB-1" in waiting()[1]
      and S.queue_list(SID) == [], waiting())
S.queue_add(SID, "NEXT-JOB-2")
submit = runner.submit
runner.submit = broken
for _ in range(2):
    ok = run(GW.maybe_next(SID))
check("1. a next job the team could not take keeps its place", ok is False
      and [q["text"] for q in S.queue_list(SID)] == ["NEXT-JOB-2"], S.queue_list(SID))
n = [m for m in ss.team_messages_after(SID, 0, 500) if "NEXT-JOB-2" in m["content"]]
check("1. and the chat says so once, without asking for words that start nothing", len(n) == 1
      and "làm tiếp" not in n[0]["content"] and "go on" not in n[0]["content"], [m["content"] for m in n])
run(GW.retry_refused())
check("1. still refused: still waiting", len(S.queue_list(SID)) == 1)
runner.submit = submit
run(GW.retry_refused())
run(GW.retry_refused())
check("1. the watcher hands it over once the team takes it", S.queue_list(SID) == []
      and sum("NEXT-JOB-2" in x for x in waiting()) == 1, (S.queue_list(SID), waiting()))
S.queue_add(SID, "NEXT-JOB-3")
runner.submit = broken
run(GW.maybe_next(SID))
runner.submit = submit
store.update(TID, status="archived")
asked, start = [], GW._start_turn
GW._start_turn = lambda *a: (asked.append(a), start(*a))[1]
run(GW.retry_refused())
GW._start_turn = start
check("1. an archived team is not asked again and again; its job keeps its place", asked == []
      and [q["text"] for q in S.queue_list(SID)] == ["NEXT-JOB-3"], (asked, S.queue_list(SID)))
store.update(TID, status="active")
run(GW.retry_refused())
check("1. open again, it gets the job", S.queue_list(SID) == [] and sum("NEXT-JOB-3" in x for x in waiting()) == 1)
S.queue_add("plain", "NOT-REFUSED")
S.ensure("plain", REPO, integ="merged")
run(GW.retry_refused())
check("1. a job that only waits for its turn is left alone by that", len(S.queue_list("plain")) == 1)
store.has_people = broken
run(GW.request_fix(S.update(SID, REPO, integ="pr_open", fix_rounds=0), "CI đỏ", "FAILED y", "k2"))
check("3. when it cannot be read, the automatic round waits and says that", "FAILED y" not in str(waiting())
      and ("Chưa kiểm tra được" in said(1) or "Could not check" in said(1)), said(1))
del store.has_people


# ---- 2. what a self-woken turn makes ----
def load(name):
    spec = importlib.util.spec_from_file_location("p_" + name.replace("-", "_"), ROOT / "system" / "plugins" / name / "plugin.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sched, taskp = load("javis-schedule"), load("javis-task")
taskp._feature = lambda: (tasks, "")
posted = []


async def post_reminder(payload, brain_name=""):
    """What POST /reminders does, without a server."""
    posted.append(payload)
    r = web.post("/reminders", headers=H, json=dict(payload, brain=B)).json()
    return str(r)


sched._post_reminder = post_reminder
CTX = SimpleNamespace(vault_root=B)
PULSE, OWNER = turn_context.make("pulse", job="pulse:1"), turn_context.make("dashboard", la_chu=True, session_id="s1")


def make_all(turn, tag):
    """A Kanban job, a reminder and a loop, made by the two tools inside `turn`. Returns their stored rows."""
    tok = turn_context.bind(turn)
    try:
        taskp._them({"title": f"K {tag}", "intent": "x", "chat_id": "web:s1"}, CTX)
        run(sched._do_create(B, {"name": f"R {tag}", "prompt": "x", "schedule": "0 7 * * *", "allow_no_channel": True}))
        run(sched._do_create(B, {"name": f"L {tag}", "prompt": "x", "schedule": "2 tiếng"}))
    finally:
        turn_context.reset(tok)
    job = next(t for t in tasks.store.list_tasks(str(main._brain_root(B))) if t["title"] == f"K {tag}")
    rem = next(r for r in main.reminders_feature._load(B)["reminders"] if r["label"] == f"R {tag}")
    return tasks.store.get_task(job["id"]), rem, main.loop_feature.get_loop(B, f"l-{tag}")


seen = []


async def capture(*_a, **_k):
    seen.append(turn_context.current())
    raise asyncio.CancelledError()


def turns_of(made):
    """The turns the three rows start, up to the point where a model would run."""
    job, rem, loop = made
    seen.clear()
    saved = (tasks._execute, main.reminders_feature._run_task, main.loop_feature._run_cycle_inner)
    tasks._execute = main.reminders_feature._run_task = main.loop_feature._run_cycle_inner = capture
    try:
        for coro in (tasks._run_localized_worker(dict(job, capability="general"), "w"),
                     main.reminders_feature._task_turn(B, rem, "job", {}),
                     main.loop_feature.run_round(B, loop["slug"], loop, "manual")):
            try:
                run(coro)
            except asyncio.CancelledError:
                pass
    finally:
        tasks._execute, main.reminders_feature._run_task, main.loop_feature._run_cycle_inner = saved
    return list(seen)


def dispatched(turn, text):
    try:
        return bool(team_dispatch.dispatch(team_api.current(), B, store.get(TID), text, team_dispatch.check_caller(turn)))
    except team_dispatch.DispatchError as ex:
        return str(ex)


own, woken = make_all(OWNER, "owner"), make_all(PULSE, "pulse")
own_turns, woken_turns = turns_of(own), turns_of(woken)
check("control: each row starts its own kind of turn", [t["kenh"] for t in own_turns] == ["kanban", "reminder", "loop"]
      and [t["kenh"] for t in woken_turns] == ["kanban", "reminder", "loop"], (own_turns, woken_turns))
check("2. what the owner had made starts turns without the stamp", not any(map(self_woken_turn.self_woken, own_turns)))
check("2. what a self-woken turn made starts turns with it", all(map(self_woken_turn.self_woken, woken_turns)), woken_turns)
again = turns_of(make_all(woken_turns[2], "child"))          # a loop's own turn makes more
check("2. and what those make carries it on", len(again) == 3 and all(map(self_woken_turn.self_woken, again)), again)
got = [dispatched(t, f"OWN-{i}") for i, t in enumerate(own_turns[:2])]
check("2. the owner's Kanban job and reminder give the team a job", got == [True, True], got)
got = [dispatched(t, f"WOKEN-{i}") for i, t in enumerate(woken_turns[:2] + again[:2] + [PULSE])]
check("2. stamped ones do not, in so many words", all(isinstance(x, str) and "có người" in x for x in got)
      and "WOKEN" not in str(waiting()), got)
store.has_people = broken
got = dispatched(woken_turns[0], "WOKEN-x")
check("3. when it cannot be read, the tool says that", isinstance(got, str) and "Chưa kiểm tra được" in got, got)
del store.has_people
loop = main.loop_feature.toggle(B, woken[2]["slug"])
check("2. a loop keeps the stamp when it is switched on or edited", main.loop_feature.get_loop(B, loop["slug"])["self_woken"])
bot = dict(turn_context.make("kanban", job="k"), by_bot="bot_x")
check("control: a chatbot's job is refused as before", "chủ" in str(dispatched(bot, "BOT")))
# A self-woken turn that rewrites the owner's job makes its words.
rid, lid = own[1]["id"], own[2]["slug"]


async def update_reminder(_root, r, fields):
    return str(web.post("/reminders/update", headers=H, data=dict({"id": r, "brain": B}, **fields)).json())


sched._update_reminder = update_reminder
for turn, text, want in ((OWNER, "new words", False), (PULSE, "", False), (PULSE, "words of its own", True)):
    tok = turn_context.bind(turn)
    for ident in (rid, lid):
        run(sched._do_update(B, dict({"id": ident, "name": "N"}, **({"prompt": text} if text else {}))))
    turn_context.reset(tok)
    rem = next(r for r in main.reminders_feature._load(B)["reminders"] if r["id"] == rid)
    got = [bool(rem.get("self_woken")), bool(main.loop_feature.get_loop(B, lid).get("self_woken"))]
    check(f"2. an edit stamps the owner's job only when a self-woken turn rewrites it ({want}, {bool(text)})",
          got == [want, want], got)



def stamps():
    rem = next(r for r in main.reminders_feature._load(B)["reminders"] if r["id"] == rid)
    return bool(rem.get("self_woken")), bool(main.loop_feature.get_loop(B, lid).get("self_woken"))


def save_loop(body, every="180"):
    """The Edit form of the Tasks page, which sends the text back whether or not it changed."""
    return web.post("/loops", headers=H, data={"name": "N", "slug": lid, "body": body, "interval_min": every, "brain": B})


def edit(**fields):
    return web.post("/reminders/update", headers=H, data=dict({"id": rid, "brain": B}, **fields))


edit(cron="0 9 * * *", text="words of its own")
web.post("/reminders/pause", headers=H, data={"id": rid, "brain": B, "paused": "1"})
save_loop("words of its own\r\n")
main.loop_feature.toggle(B, lid)
check("2. the owner changing only the time or the switch leaves the stamp", stamps() == (True, True), stamps())
edit(text="the owner's words")
save_loop("the owner's words")
check("2. what the owner rewrote on the page is the owner's again", stamps() == (False, False), stamps())
for turn, want in ((PULSE, True), (OWNER, False)):
    tok = turn_context.bind(turn)
    for ident in (rid, lid):
        run(sched._do_update(B, {"id": ident, "prompt": f"rewritten {want}"}))
    turn_context.reset(tok)
    check(f"2. rewritten through the tool: by whose turn it was ({want})", stamps() == (want, want), stamps())

# ---- 3. who is in cannot be read ----
store.has_people = broken
sub = runner.submit(TID, "Alo", client_msg_id="u1")
check("3. the owner's message says it could not be checked", sub["notes"] == ["people_unknown"] and not sub["replies"], sub)
r = web.post(f"/teams/{TID}/mandate/status", params={"brain": B}, headers=H, json={"status": "active"})
check("3. so does turning the mandate on", r.status_code == 409 and ("Chưa kiểm tra được" in r.text or "Could not check" in r.text),
      r.text)
try:
    runner.retry_reply(TID, 1, LEAD)
    err = ""
except team_api.TeamError as ex:
    err = str(ex)
check("3. and try again", "Chưa kiểm tra được" in err or "Could not check" in err, err)
del store.has_people
check("3. the state has three answers", (runner.people_state(TID), runner.people_state("tm_none")) == ("in", "none"))

# ---- 4. adding people ----
MANDATE = {"outcome": "x", "metrics": ["m"], "sources": ["folder:a"], "scope": "x", "cadence_min": 60,
           "budget": {"observe_per_day": 1, "jobs_per_day": 1}, "autonomy": {"act": ["file_changed"]}}
api.mandates().put(TID, MANDATE, status="active")
api.add_person(TID, "an")
check("4. the mandate is paused again on every add", api.mandates().get(TID)["status"] == "paused")
store.remove_person(TID, "an")
store.remove_person(TID, "ha")
api.mandates().set_status(TID, "active")
stops = api.will_stop(TID)
check("4. the list names the waiting jobs that go on too", stops.get("waiting_jobs") == len(waiting()) > 0
      and stops["first"] is True, stops)
real = store.drop_open_replies
store.drop_open_replies = broken
try:
    api.add_person(TID, "ha")
except RuntimeError:
    pass
store.drop_open_replies = real
check("4. a failure half way never leaves the mandate on", api.mandates().get(TID)["status"] == "paused"
      and store.has_people(TID))

# ---- 5. a visit so short that the tick comes after it ----
def visit():
    """"an" comes in while what has to stop cannot be stopped, and is out again before the next tick."""
    real_arrived, runner.person_arrived = runner.person_arrived, broken
    try:
        api.add_person(TID, "an")
    finally:
        runner.person_arrived = real_arrived
    store.remove_person(TID, "an")


def mandate_now():
    return api.mandates().get(TID)["status"]


store.remove_person(TID, "ha")
api.mandates().set_status(TID, "active")
visit()
check("5. setup: nobody is in, and the mandate was never paused", not store.has_people(TID) and mandate_now() == "active")
dropped, real = [], store.drop_open_replies
store.drop_open_replies = lambda *a, **k: dropped.append(a) or []
real_mandates, runner._mandates = runner._mandates, broken
api._late_arrivals()
check("5. a pause that fails again is still owed", mandate_now() == "active" and TID in api._arrivals_due)
runner._mandates = real_mandates
api._late_arrivals()
check("5. the next tick pauses it, with nobody in any more", mandate_now() == "paused" and TID not in api._arrivals_due)
check("5. replies the owner asks for in the empty group are left alone", dropped == [], dropped)
store.drop_open_replies = real
for name, turn_on in (("the switch", lambda: web.post(f"/teams/{TID}/mandate/status", params={"brain": B}, headers=H,
                                                      json={"status": "active"})),
                      ("a new version", lambda: web.put(f"/teams/{TID}/mandate", params={"brain": B}, headers=H,
                                                        json=dict(MANDATE, status="active")))):
    api.mandates().set_status(TID, "active")
    visit()
    r = turn_on()
    api._late_arrivals()
    check(f"5. turned on by the owner after the visit, it stays on ({name})", r.status_code == 200
          and mandate_now() == "active", r.text[:200])
visit()
web.put(f"/teams/{TID}/mandate", params={"brain": B}, headers=H, json=MANDATE)
api._late_arrivals()
check("5. editing its words is not turning it on", mandate_now() == "paused")

print("\nALL OK" if not _fails else f"\n{len(_fails)} FAILED: {_fails}")
raise SystemExit(1 if _fails else 0)
