"""What switches off in a team when people are in it, through the server: the owner's routes, the pulse, lesson messages
and repository fix rounds (the runner itself: test_group_switch.py).

    python tests/run.py group_switch_main      (no network, no model call)

1. The store: has_people and latest_join. A group answer without who asked is refused.
2. GET /teams/{id}/people says what stops and who may be added.
3. The owner's route adds the first person: the mandate pauses, replies waiting are dropped, 409 on turning it on.
4. Pulse, lesson message, self-made job, fix round: silent, checked where chosen and right before the call and the post.
5. A locked account still counts. 6. The last person leaves.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile
import threading
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-group-switch-main-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
SHARED = _BRAINS / "Shared"
for d in (_STATE, SHARED / "agents"):
    d.mkdir(parents=True)
for slug, name in (("viet-bai", "Viết bài"), ("kiem-tra", "Kiểm tra")):
    (SHARED / "agents" / f"{slug}.md").write_text(f"---\nname: {name}\nrole: Member\n---\nYou are {name}.\n",
                                                  encoding="utf-8", newline="\n")
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)

import access               # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import main                 # noqa: E402
import sessions             # noqa: E402
import team_api             # noqa: E402
import team_dispatch        # noqa: E402
import team_runner          # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


api, ss = main._TEAM_API, main.get_store()


async def _noop():
    return None


api.deps.spawn = lambda coro: coro.close()
api.deps.broadcast = lambda ev: _noop()


async def no_answer(ask):
    """The group's own lane is test_group_routes.py's and test_group_app.py's: here it never reaches a model."""
    return main.group_turn.GroupResult(False, reason="engine")


api.deps.group_answer = no_answer
B = str(SHARED)
OWNER_PW = "matkhau-chu-1"
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(OWNER_PW)))}
c.write_settings(cfg)
H = {"host": "localhost", "origin": "http://localhost"}
web = TestClient(main.app, base_url="http://localhost")
check("setup: the owner signs in",
      web.post("/auth/login", data={"username": "admin", "password": OWNER_PW}, headers=H).status_code == 200)
for uid, name in (("an", "An"), ("ha", "Hà"), ("khoa", "Khoa")):
    accounts.create(uid, name, f"matkhau-{uid}-1")
GRANT = {"an", "ha"}
access.set_provider(lambda q: (q.get("kind") == "brain" and q.get("user_id") in GRANT)
                    or (q.get("kind") in ("route", "socket") and q.get("need") == access.MEMBER), "test-switch")

r = web.post("/teams", params={"brain": B}, headers=H,
             json={"name": "Nội dung", "members": ["viet-bai", "kiem-tra"], "leader_slug": "viet-bai"})
team = r.json()["team"]
TID, SID, CTX = team["team_id"], team["session_id"], f"team:{team['team_id']}"
keys = {m["slug_at_join"]: m["agent_key"] for m in api.teams().members(TID)}
LEAD, OTHER = keys["viet-bai"], keys["kiem-tra"]
runner, store = api.runner(), api.teams()


def get(path):
    return web.get(path, params={"brain": B}, headers=H)


def post(path, body):
    return web.post(path, params={"brain": B}, headers=H, json=body)


def add(uid):
    return post(f"/teams/{TID}/people", {"user_id": uid})


def remove(uid):
    return web.delete(f"/teams/{TID}/people/{uid}", params={"brain": B}, headers=H)


def count():
    return len(ss.team_messages_after(SID, 0, 500))


# ---- 1. the store ----
old = store.create_team(B, "Khác", "", ss.create_session(brain=B, channel="team:x"))
OTHER_TID = old["team_id"] if isinstance(old, dict) else old
check("1. nobody anywhere", (store.has_people(), store.has_people(TID), store.latest_join(TID)) == (False, False, 0.0))
first = store.add_person(OTHER_TID, "an")
check("1. a person counts for their own team only", (store.has_people(), store.has_people(TID),
                                                     store.has_people(OTHER_TID)) == (True, False, True))
time.sleep(0.01)
newest = store.add_person(OTHER_TID, "ha")
check("1. the newest join of those who are in", store.latest_join(OTHER_TID) == newest["joined_at"] > first["joined_at"])
store.remove_person(OTHER_TID, "ha")
check("1. one who left no longer counts", store.latest_join(OTHER_TID) == first["joined_at"])
store.remove_person(OTHER_TID, "an")
check("1. all left: as with nobody", (store.has_people(OTHER_TID), store.latest_join(OTHER_TID)) == (False, 0.0))
for meta in (None, {}, {"asker": ""}, {"asker": "  "}):
    try:
        ss.append_team_message(SID, sessions.GROUP_ANSWER, "x", author_kind=sessions.GROUP_ANSWER, author_ref=LEAD,
                               meta=meta)
        ok = False
    except ValueError:
        ok = True
    check(f"1. a group answer that does not say who asked is refused ({meta})", ok)
check("1. and nothing was stored", count() == 0)

# ---- 2. what stops, who may come ----
MANDATE = {"outcome": "Báo cáo đúng hạn", "metrics": ["có trước thứ Hai"], "sources": ["folder:bao-cao"], "scope": "x",
           "cadence_min": 60, "budget": {"observe_per_day": 10, "jobs_per_day": 3}, "autonomy": {"act": ["file_changed"]}}
r = web.put(f"/teams/{TID}/mandate", params={"brain": B}, headers=H, json=dict(MANDATE, status="active"))
check("control: with nobody in, the owner turns the mandate on", r.status_code == 200
      and r.json()["mandate"]["status"] == "active", r.text[:200])
asked = [runner.submit(TID, f"Câu {i}", mentions=[k], client_msg_id=f"q{i}") for i, k in enumerate((LEAD, OTHER))]
store.claim_reply(TID, asked[0]["message_id"], LEAD)
job = runner.submit(TID, "Việc của chủ", as_job=True, client_msg_id="job1")["task_id"]
main.tasks_feature.store.claim_team_next(TID, "w", task_id=job)
got = get(f"/teams/{TID}/people").json()
check("2. the list of what stops", got.get("will_stop") == {"first": True, "mandate": True, "waiting_replies": 2,
                                                            "running_jobs": 1, "waiting_jobs": 0}, got.get("will_stop"))
check("2. who may be added: accounts that may open the brain", got.get("candidates") == [
    {"user_id": "an", "name": "An"}, {"user_id": "ha", "name": "Hà"}], got.get("candidates"))
scan = main._pulse_contexts(LEAD)
check("control: the pulse covers the team", CTX in scan, scan)
check("control: an assistant may speak there by itself", main._pulse_team_live(LEAD, CTX) is not None)

# ---- 3. the first person, through the route ----
check("3. the owner adds somebody", add("ha").status_code == 200)
got = get(f"/teams/{TID}/people").json()
check("3. nothing more stops for the next person", got.get("will_stop") == {
    "first": False, "mandate": False, "waiting_replies": 0, "running_jobs": 1, "waiting_jobs": 0}, got.get("will_stop"))
check("3. who is in is no longer offered", [x["user_id"] for x in got.get("candidates") or []] == ["an"])
rows = [store.reply(TID, a["message_id"], k) for a, k in zip(asked, (LEAD, OTHER))]
check("3. waiting replies are dropped", [(x["status"], x["reason"]) for x in rows] == [("error", "people_joined")] * 2, rows)
check("3. the job goes on", main.tasks_feature.store.get_task(job)["status"] == "team_running")
check("3. the mandate is paused", get(f"/teams/{TID}/mandate").json()["mandate"]["status"] == "paused")
r = post(f"/teams/{TID}/mandate/status", {"status": "active"})
check("3. and cannot be turned on with people in", r.status_code == 409 and len(r.json()["error"]) > 20, r.text[:200])
r = web.put(f"/teams/{TID}/mandate", params={"brain": B}, headers=H, json=dict(MANDATE, status="active"))
check("3. nor by writing it anew", r.status_code == 409
      and get(f"/teams/{TID}/mandate").json()["mandate"]["status"] == "paused", r.text[:200])
check("3. the owner may still edit it", web.put(f"/teams/{TID}/mandate", params={"brain": B}, headers=H,
                                               json=MANDATE).json()["mandate"]["status"] == "paused")
r = post(f"/teams/{TID}/messages/{asked[0]['message_id']}/replies/{LEAD}/retry", {})
check("3. try again goes to the group's own lane", r.json().get("retried") is True
      and store.reply(TID, asked[0]["message_id"], LEAD)["asker"] == "owner", r.text[:200])
n = count()
r = post(f"/teams/{TID}/messages", {"text": "Mọi người ơi", "client_msg_id": "w1"})
check("3. the owner's message is stored and told why nobody answers", r.json().get("notes") == ["people_no_mention"]
      and count() == n + 1, r.text[:300])


# ---- 4. what speaks or works by itself ----
def silent(where):
    n, jobs = count(), len(main.tasks_feature.store.team_queue(TID)["waiting"])
    out = (main._pulse_post(LEAD, CTX, "PULSE", {}), main._pulse_send(LEAD, CTX, "PULSE", {}),
           main._pulse_propose(LEAD, CTX, {"title": "T"}, "s"), main._pulse_enqueue(LEAD, CTX, {"title": "T"}, "s"),
           main._learn_send(LEAD, CTX, "LESSON", {}),
           main._judge_send({"agent_key": LEAD, "context_ref": CTX}, {"draft": "DRAFT"}, "send"))
    check(f"4. pulse, lesson message and a job of its own: nothing posted or opened ({where})",
          out == (None,) * 6 and (count(), len(main.tasks_feature.store.team_queue(TID)["waiting"])) == (n, jobs), out)


marks = []
real_engine_for = main._team_engine_for


def fake_engine_for(team_, key, role):
    async def execute(req):
        await req["engine_started"]()
        marks.append(req["context_ref"])
        return {"text": "none"}
    return "fake", "fake", execute


main._team_engine_for = fake_engine_for


def scan_reaches_model(ctx, purpose="scan"):
    before, told = len(marks), []

    async def started(*_a):
        told.append(1)
    _e, _m, run = main._pulse_engine_for(LEAD, ctx, purpose)
    try:
        asyncio.run(run({"engine_started": started, "context_ref": ctx}))
    except RuntimeError:
        pass
    return len(marks) - before, len(told)


silent("a person in")
check("4. the pulse no longer covers the team", CTX not in main._pulse_contexts(LEAD)
      and f"dm:{LEAD}" in main._pulse_contexts(LEAD), main._pulse_contexts(LEAD))
check("4. a wake that began before never reaches its model, and its turn is given back",
      [scan_reaches_model(CTX, p) for p in ("scan", "reaction_review")] == [(0, 0)] * 2)
check("4. in the private chat it does", scan_reaches_model(f"dm:{LEAD}") == (1, 1))
check("4. the judge of the server knows", main._agent_judge().quiet(CTX) is True
      and main._agent_judge().quiet(f"dm:{LEAD}") is False)


def fix_round(text):
    try:
        return asyncio.run(main._github_team_fix(store.get(TID), text))
    except main.github_work.TurnRefused:
        return "refused"


waiting = len(main.tasks_feature.store.team_queue(TID)["waiting"])
check("4. a fix round of a repository is not handed to the team: the owner is asked",
      fix_round("Fix the build") == "refused"
      and len(main.tasks_feature.store.team_queue(TID)["waiting"]) == waiting)



def dispatched(kenh, text, **turn):
    try:
        return bool(team_dispatch.dispatch(team_api.current(), B, store.get(TID), text, dict({"kenh": kenh}, **turn)))
    except team_dispatch.DispatchError:
        return False


check("4. an assistant that woke by itself gives the team no job from its private chat either",
      dispatched("pulse", "Việc tự nghĩ ra", job="pulse:1") is False
      and len(main.tasks_feature.store.team_queue(TID)["waiting"]) == waiting)
check("4. a job the owner gives through the main chat is taken",
      dispatched("dashboard", "Việc của chủ 2", la_chu=True, session_id="s1", message_id=1) is True)

lock_free = []
append = ss.append_team_message


def try_lock():
    got = runner.accept_lock.acquire(blocking=False)
    if got:
        runner.accept_lock.release()
    lock_free.append(got)


def append_watched(*a, **k):
    t = threading.Thread(target=try_lock)
    t.start()
    t.join()
    return append(*a, **k)


# ---- 5. a locked account ----
accounts.set_status("ha", accounts.LOCKED)
check("5. a locked person still counts as a person", store.has_people(TID) and runner.people_in(TID))
silent("the only person is locked")
check("5. the owner's plain message still gets no answer",
      post(f"/teams/{TID}/messages", {"text": "Alo", "client_msg_id": "w2"}).json().get("notes") == ["people_no_mention"])

# ---- 6. the last person leaves ----
check("6. the owner takes them out", remove("ha").status_code == 200 and not store.has_people(TID))
check("6. the mandate stays paused", get(f"/teams/{TID}/mandate").json()["mandate"]["status"] == "paused")
check("6. until the owner turns it on", post(f"/teams/{TID}/mandate/status", {"status": "active"}).status_code == 200
      and get(f"/teams/{TID}/mandate").json()["mandate"]["status"] == "active")
check("6. the pulse covers the team again", CTX in main._pulse_contexts(LEAD) and scan_reaches_model(CTX) == (1, 1))
ss.append_team_message = append_watched
check("6. and an assistant may speak by itself", main._pulse_post(LEAD, CTX, "PULSE", {}) is not None
      and main._learn_send(LEAD, CTX, "LESSON", {}) is not None)
ss.append_team_message = append
check("6. checked and posted under the lock people are added under", lock_free == [False, False], lock_free)
sub = post(f"/teams/{TID}/messages", {"text": "Chào", "client_msg_id": "w3"}).json()
check("6. the leader answers again", sub.get("replies") == [LEAD] and sub.get("notes") == [], sub)
check("6. a fix round is handed over again", fix_round("Fix the build") is True)


def broken(*_a):
    raise RuntimeError("database is locked")


store.has_people = broken
silent("the store cannot be read")
del store.has_people
main._team_engine_for = real_engine_for
check("control: the error class is the runner's", issubclass(team_runner.PeopleJoined, RuntimeError))

print("\nALL OK" if not _fails else f"\n{len(_fails)} FAILED: {_fails}")
raise SystemExit(1 if _fails else 0)
