"""The routes of a group chat with people and assistants: who may ask, stop and try again, and what each reader gets.

    python tests/run.py group_routes -v      (no network, no model: the lane is a stand-in)

The real app and the real queue of main.py; only the answer itself is a stand-in that waits until it is let go.
1. No lane wired: assistants are ignored. 2. Staff call an assistant: notes, limits, a resend, a full line.
3. Live frames and the message list: what the asker, another person and the owner get. 4. Stop. 5. Try again.
6. The owner writes, names people, gives a job. 7. The owner's own lane and this one. 8. People who go.
9. A "no" that could not be checked ends nothing.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-group-routes-")).resolve()
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
SHARED = _BRAINS / "Shared"
for d in (_STATE, SHARED / "agents"):
    d.mkdir(parents=True)
AGENTS = {"viet-bai": "Viết bài", "kiem-tra": "Kiểm tra", "ke-toan": "Kế toán", "thiet-ke": "Thiết kế"}
for slug, name in AGENTS.items():
    (SHARED / "agents" / f"{slug}.md").write_text(f"---\nname: {name}\nrole: Member\n---\nYou are {name}.\n",
                                                  encoding="utf-8", newline="\n")
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)

import access               # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import group_queue          # noqa: E402
import group_turn           # noqa: E402
import identity             # noqa: E402
import main                 # noqa: E402
import user_prefs           # noqa: E402
from anyio.from_thread import start_blocking_portal  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sessions import GROUP_ANSWER  # noqa: E402

AN, HA, KHOA, OWNER = "an", "ha", "khoa", identity.OWNER_ID
_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:600]}" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


api, ss, B = main._TEAM_API, main.get_store(), str(SHARED)
cfg = c.read_settings()
cfg["auth"] = {"username": "Chủ", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
for uid, name in ((AN, "An"), (HA, "Hà"), (KHOA, "Khoa")):
    accounts.create(uid, name, f"matkhau-{uid}-1")
BRAIN_OK, MAY_USE, BROKEN = {AN, HA, KHOA}, {AN: {"viet-bai", "ke-toan", "thiet-ke"}, HA: set(AGENTS)}, set()


def provider(q):
    if q.get("kind") in BROKEN:
        raise RuntimeError("database is locked")
    if q.get("kind") == "brain":
        return q.get("user_id") in BRAIN_OK
    if q.get("kind") == "agent":
        return q.get("action") == "use" and q.get("item") in MAY_USE.get(q.get("user_id"), ())
    return q.get("kind") in ("route", "socket") and q.get("need") == access.MEMBER


access.set_provider(provider, "test-group-routes", kinds=["agent"])
access.set_loader(None)         # no plugin has a say here, and looking for changed plugins is slow on some disks

# ---- every frame that leaves the server ----
OWNER_FRAMES, FRAMES, NOTICES = [], [], []


async def to_owner(ev):
    OWNER_FRAMES.append(json.loads(json.dumps(ev)))


async def to_person(uid, frame):
    FRAMES.append((uid, json.loads(json.dumps(frame))))


async def notice(uid, text, dedup, urgent=True):
    NOTICES.append((uid, text))


api.deps.broadcast, api.deps.member_publish, api.deps.member_notify = to_owner, to_person, notice
api.deps.group_answer = None

# ---- the lane ----
CALLS, GATES, RESULTS = [], {}, {}


async def lane(ask):
    CALLS.append(ask)
    gate = GATES.setdefault(ask.text, threading.Event())
    present = tuple(group_turn.present(ask.team["team_id"]))
    while not gate.is_set():
        await asyncio.sleep(0.01)
    return group_turn.GroupResult(**{**dict(ok=True, text="re " + ask.text, engine="fake", model="m",
                                            present_then=present), **RESULTS.get(ask.text, {})})


def let(*texts):
    for t in texts:
        GATES.setdefault(t, threading.Event()).set()


def until(what, limit=8.0):
    end = time.monotonic() + limit
    while not what():
        if time.monotonic() > end:
            return False
        time.sleep(0.01)
    return True


portal_cm = start_blocking_portal()
portal = portal_cm.__enter__()


def _stop(kind, error, where):
    """An error must end the test: the thread of the portal would keep the process waiting."""
    traceback.print_exception(kind, error, where)
    sys.stdout.flush()
    os._exit(1)


sys.excepthook = _stop
H = {"host": "localhost", "origin": "http://localhost"}


def sign_in(name, password):
    web = TestClient(main.app, base_url="http://localhost")
    web.portal = portal
    check(f"setup: {name} signs in",
          web.post("/auth/login", data={"username": name, "password": password}, headers=H).status_code == 200)
    return web


boss = sign_in("Chủ", "matkhau-chu-1")
WEB = {u: sign_in(u, f"matkhau-{u}-1") for u in (AN, HA, KHOA)}
team = boss.post("/teams", params={"brain": B}, headers=H, json={
    "name": "Nội dung", "members": list(AGENTS), "leader_slug": "viet-bai"}).json()["team"]
TID, SID = team["team_id"], team["session_id"]
KEY = {m["slug_at_join"]: m["agent_key"] for m in api.teams().members(TID)}
store, runner = api.teams(), api.runner()
N = [0]


def own(method, path, body=None):
    return boss.request(method, path, params={"brain": B}, headers=H, json=body)


def say(uid, text, agents=(), people=(), cmid=None):
    N[0] += 1
    return WEB[uid].post(f"/me/teams/{TID}/messages", headers=H, json={
        "text": text, "client_msg_id": cmid or f"m{N[0]}", "agents": list(agents), "people": list(people)})


def boss_says(text, **body):
    N[0] += 1
    return own("POST", f"/teams/{TID}/messages", {"text": text, "client_msg_id": f"o{N[0]}", **body})


def act(uid, mid, slot, what):
    return WEB[uid].post(f"/me/teams/{TID}/messages/{mid}/answers/{slot}/{what}", headers=H, json={})


def row(mid, slug="viet-bai"):
    return store.reply(TID, mid, KEY[slug]) or {}


def state(mid, slug="viet-bai"):
    return row(mid, slug).get("status"), row(mid, slug).get("reason")


def answers(uid, mid):
    page = WEB[uid].get(f"/me/teams/{TID}/messages", headers=H).json()
    return next((m.get("answers") for m in page["messages"] if m["id"] == mid), "no message")


def stored():
    return len(ss.team_messages_after(SID, 0, 900))


for uid in (AN, HA):
    check(f"setup: {uid} is in the group", own("POST", f"/teams/{TID}/people", {"user_id": uid}).status_code == 200)

# ═════ 1. no lane ═════
n = stored()
r = say(AN, "Chưa nối", ["viet-bai"])
check("1. with no lane wired, assistants are ignored: stored, no turn", (r.status_code, r.json()["notes"], stored() - n,
      store.replies_of(TID, r.json()["message_id"]), api.group_queue()) == (200, [], 1, [], None), r.text)
r = boss_says("Chưa nối", mentions=[KEY["viet-bai"]])
check("1. the same for the owner", r.status_code == 200 and store.replies_of(TID, r.json()["message_id"]) == [], r.text)

api.deps.group_answer = lane
# ═════ 2. staff ask ═════
check("setup: who was added was told", until(lambda: sorted(u for u, _t in NOTICES) == [AN, HA]), NOTICES)
NOTICES.clear()
r = say(AN, "q1", ["viet-bai"], [HA])
MID = r.json().get("message_id")
check("2. staff call an assistant", r.status_code == 200 and r.json() == {"ok": True, "message_id": MID, "created": True,
                                                                          "notes": []}, r.text)
check("2. it runs for them", until(lambda: CALLS) and (CALLS[0].asker, CALLS[0].slug, CALLS[0].text) == (AN, "viet-bai", "q1"))
check("2. main.py knows the queue: a lock or a private chat reaches it", main._GROUP_QUEUE == [api.group_queue()])
check("2. who is named is told", until(lambda: [u for u, _t in NOTICES] == [HA]), NOTICES)

n, calls = stored(), len(CALLS)
r = say(AN, "không được", ["kiem-tra"])
check("2. a call for an agent they may not use keeps the message", r.status_code == 200 and stored() == n + 1
      and r.json()["notes"] == ["Bạn chưa được dùng Kiểm tra."] and store.replies_of(TID, r.json()["message_id"]) == [], r.text)
r = say(AN, "không có", ["ai-do", "<b>"])
check("2. one that is not in the group: a line that repeats nothing", r.status_code == 200 and len(r.json()["notes"]) == 1
      and "ai-do" not in r.text and "<b>" not in r.text, r.text)
n = stored()
r = say(AN, "bốn", list(AGENTS))
check("2. more than three is refused, nothing stored", (r.status_code, stored()) == (400, n) and "3" in r.json()["error"], r.text)
check("2. one called twice is one", say(AN, "q1b", ["viet-bai"] * 5).status_code == 200)
for bad in ("viet-bai", 5, {"a": 1}, [None, 7, {"x": 1}]):
    r = WEB[AN].post(f"/me/teams/{TID}/messages", headers=H, json={"text": "x", "client_msg_id": f"bad{bad}", "agents": bad})
    check(f"2. agents that are no list of names call nobody ({bad!r})",
          r.status_code == 200 and store.replies_of(TID, r.json()["message_id"]) == [], r.text)

n = stored()
first, again = say(AN, "q2", ["ke-toan"], cmid="same"), say(AN, "q2", ["ke-toan", "viet-bai"], cmid="same")
check("2. a resend: one message, one answer", (first.json()["message_id"], again.json()["created"], stored(),
      [x["agent_key"] for x in store.replies_of(TID, first.json()["message_id"])])
      == (again.json()["message_id"], False, n + 1, [KEY["ke-toan"]]), again.text)
# The server stopped between the message and its rows: sending again still calls the assistant, once.
lost, _ = ss.append_team_message(SID, "member", "q3", author_kind="member", author_ref=AN, client_msg_id=f"u:{AN}:lost",
                                 meta={"mentions": [KEY["viet-bai"]]})
say(AN, "q3", ["viet-bai"], cmid="lost")
check("2. a message whose call was lost is asked when it is sent again", len(store.replies_of(TID, lost)) == 1)



def fill(places):
    """Questions of Hà that wait, until only `places` more may."""
    for _ in range(20):
        if store.group_waiting(TID) >= group_queue.WAITING_MAX - places:
            return True
        r = say(HA, "đợi", ["viet-bai"])
        time.sleep(0.05)        # two of them start at once
    return r.text


check("setup: one place left", fill(1) is True)
n = stored()
full = say(HA, "hai chỗ", ["viet-bai", "ke-toan"])
check("2. no room: 429, nothing stored", (full.status_code, stored()) == (429, n) and len(full.json()["error"]) > 20, full.text)
got = []
threads = [threading.Thread(target=lambda i=i: got.append(say(HA, f"chỗ cuối {i}", ["viet-bai"]).status_code)) for i in range(4)]
[t.start() for t in threads]
[t.join() for t in threads]
check("2. four at once for the last place: one gets it", sorted(got) == [200, 429, 429, 429]
      and store.group_waiting(TID) == group_queue.WAITING_MAX, got)
check("2. a resend of a stored message is never refused for room", say(AN, "q2", ["ke-toan"], cmid="same").status_code == 200)
check("2. with no assistant called a full line stops nobody", say(HA, "chỉ nói").status_code == 200)
r = boss_says("Chủ hỏi", mentions=[KEY["viet-bai"]])
check("2. the owner waits in the same line", r.status_code == 429, r.text)
api.group_queue().drop_person(HA)
api.group_queue().drop_person(AN)
check("setup: nothing is open", until(lambda: not store.group_open() and not main._MEMBER_RUNNING), store.group_open())

# ═════ 3. what each reader gets ═════
OWNER_FRAMES.clear()
FRAMES.clear()
mid = say(AN, "giá tuần này?", ["viet-bai"]).json()["message_id"]
check("setup: it runs", until(lambda: state(mid)[0] == "running"))


def last_frame(uid, mid):
    got = [f for u, f in FRAMES if u == uid and f["type"] == "team_answers" and f["message_id"] == mid]
    return got[-1] if got else {}


LINE = {"slot": 0, "agent_name": "Viết bài", "asker_name": "An", "status": "running", "text_only": False}
check("3. the asker sees it run, and may stop it", until(lambda: last_frame(AN, mid) == {
    "type": "team_answers", "team_id": TID, "message_id": mid,
    "answers": [{**LINE, "mine": True, "can_stop": True, "can_retry": False}]}), last_frame(AN, mid))
check("3. another person sees who answers whom, and can do nothing", until(lambda: last_frame(HA, mid).get("answers") == [
    {**LINE, "mine": False, "can_stop": False, "can_retry": False}]), last_frame(HA, mid))
check("3. the same in the message list", (answers(AN, mid), answers(HA, mid))
      == (last_frame(AN, mid)["answers"], last_frame(HA, mid)["answers"]), answers(AN, mid))
let("giá tuần này?")
check("3. done", until(lambda: state(mid)[0] == "done"))


def answer_of(frames, mid):
    return [f["message"] for f in frames if f["type"] == "team_message" and f["message"].get("reply_to") == mid]


check("3. staff call an assistant and everybody sees the answer", until(lambda: [
    [m["content"] for m in answer_of(fs, mid)] for fs in ([f for u, f in FRAMES if u == AN], [f for u, f in FRAMES if u == HA],
                                                          OWNER_FRAMES)] == [["re giá tuần này?"]] * 3))
check("3. and the line is done for both", until(lambda: [last_frame(u, mid)["answers"][0]["status"] for u in (AN, HA)]
                                                == ["done"] * 2))
mine = [f for f in OWNER_FRAMES if f["type"] == "team_replies" and f["message_id"] == mid]
check("3. the owner's frame is the rows as before, with who asked", mine and all(
    (x["asker"], x["asker_name"], x["agent_key"]) == (AN, "An", KEY["viet-bai"]) for f in mine for x in f["replies"]), mine[:1])
page = own("GET", f"/teams/{TID}/messages").json()["messages"]
rows = next(m["replies"] for m in page if m["id"] == mid)
check("3. a team opened says there are staff accounts", own("GET", f"/teams/{TID}").json().get("staff") is True)
check("3. and in the owner's list", (rows[0]["asker"], rows[0]["asker_name"]) == (AN, "An"), rows)

RESULTS["hết hạn mức"] = dict(ok=False, text="", reason="limit", detail="Bạn đã dùng hết 20.000 đ hôm nay.")
RESULTS["lỗi model"] = dict(ok=False, text="", reason="engine", engine="grok-cli")
let("hết hạn mức", "lỗi model")
failed = say(AN, "hết hạn mức", ["viet-bai"]).json()["message_id"]
broken = say(AN, "lỗi model", ["viet-bai"]).json()["message_id"]
check("setup: both failed", until(lambda: [state(failed)[0], state(broken)[0]] == ["error"] * 2))
an_sees, ha_sees = answers(AN, failed)[0], answers(HA, failed)[0]
check("3. others see that it failed, not why", (an_sees["status"], an_sees["reason"], ha_sees["status"], "reason" in ha_sees)
      == ("failed", "Bạn đã dùng hết 20.000 đ hôm nay.", "failed", False), (an_sees, ha_sees))
check("3. only the asker may try again", (an_sees["can_retry"], ha_sees["can_retry"]) == (True, False))
check("3. a reason with no words of its own gets the general ones", answers(AN, broken)[0]["reason"]
      == group_turn.reason_text("engine"), answers(AN, broken))
told = {m["id"]: m["replies"][0]["text_only"] for m in own("GET", f"/teams/{TID}/messages").json()["messages"]
        if m["id"] in (broken, failed)}
check("3. the owner is told as well", told == {broken: True, failed: False}, told)
check("3. an engine that had no tools says so", (answers(AN, broken)[0]["text_only"], an_sees["text_only"]) == (True, False))
leaks = [w for w in (*KEY.values(), "audience", '"asker"', "20.000", B.replace("\\", "\\\\"), "agent_key")
         if w in json.dumps([f for u, f in FRAMES if u == HA], ensure_ascii=False)
         + WEB[HA].get(f"/me/teams/{TID}/messages", headers=H).text]
check("3. no key, asker id, audience, path or somebody else's reason reaches staff", leaks == [], leaks)
check("3. a message nobody was called in has no such line", "answers" not in next(
    m for m in WEB[AN].get(f"/me/teams/{TID}/messages", headers=H).json()["messages"] if m["content"] == "chỉ nói"))

# ═════ 4. stop ═════
user_prefs.update(AN, {"ui_lang": "en"})
mid = say(AN, "dừng đi", ["viet-bai", "ke-toan"]).json()["message_id"]
until(lambda: state(mid, "ke-toan")[0] == "running" and state(mid)[0] == "running")
check("4. somebody else may not stop it", (act(HA, mid, 0, "stop").status_code, state(mid)[0]) == (403, "running"))
r = act(AN, mid, 1, "stop")
check("4. the asker stops the one they name", r.json() == {"ok": True, "stopped": True}
      and state(mid, "ke-toan") == ("error", "stopped") and state(mid)[0] == "running", r.text)
check("4. a live frame speaks the language of who reads it", until(lambda: "The answer was stopped." in [
    a.get("reason") for a in last_frame(AN, mid).get("answers") or []]), last_frame(AN, mid))
check("4. a second time there is nothing to stop", act(AN, mid, 1, "stop").json() == {"ok": True, "stopped": False})
r = own("POST", f"/teams/{TID}/messages/{mid}/replies/{KEY['viet-bai']}/stop", {})
check("4. the owner stops any", r.json() == {"ok": True, "stopped": True} and state(mid) == ("error", "stopped"), r.text)
never = WEB[AN].post(f"/me/teams/team_nope/messages/{mid}/answers/0/stop", headers=H, json={})
for what in ("stop", "retry"):
    check(f"4. no such answer: 404 ({what})", [act(AN, mid, 7, what).status_code, act(AN, 999999, 0, what).status_code,
          act(AN, 2 ** 70, 0, what).status_code, act(AN, mid, -1, what).status_code] == [404] * 4)
    r = act(KHOA, mid, 0, what)
    check(f"4. from outside the group: as if it was not there ({what})", (r.status_code, r.json()) == (404, never.json()), r.text)
check("4. the owner's route is the owner's", WEB[AN].post(
    f"/teams/{TID}/messages/{mid}/replies/{KEY['viet-bai']}/stop", params={"brain": B}, headers=H, json={}).status_code == 403)
check("4. and the owner has the Teams page for it", boss.post(f"/me/teams/{TID}/messages/{mid}/answers/0/stop", headers=H,
                                                             json={}).status_code == 400)
check("setup: calm", until(lambda: not main._MEMBER_RUNNING))

# ═════ 5. try again ═════
check("5. somebody else may not", (act(HA, failed, 0, "retry").status_code, state(failed)[0]) == (403, "error"))
r = own("POST", f"/teams/{TID}/messages/{failed}/replies/{KEY['viet-bai']}/retry", {})
check("5. nor the owner: it costs the asker", r.status_code == 403 and state(failed)[0] == "error", r.text)
RESULTS.pop("hết hạn mức")
r = act(AN, failed, 0, "retry")
check("5. the asker does, and gets the answer", r.json() == {"ok": True, "retried": True}
      and until(lambda: state(failed)[0] == "done"), r.text)
check("5. what is answered is not asked again", act(AN, failed, 0, "retry").json() == {"ok": True, "retried": False})
GATES.clear()
check("setup: no place left", fill(0) is True)
check("5. no room: 429, still failed", (act(AN, broken, 0, "retry").status_code, state(broken)[0]) == (429, "error"))
api.group_queue().drop_person(HA)
until(lambda: not store.group_open() and not main._MEMBER_RUNNING)

# ═════ 6. the owner writes ═════
let("Chủ hỏi", "Chủ hỏi ba")
calls, NOTICES[:] = len(CALLS), []
r = boss_says("Mọi người ơi", people=[HA, "nobody", OWNER])
check("6. the owner asks nobody: stored, no model call, told why", (r.json()["notes"], len(CALLS), r.json()["replies"])
      == (["people_no_mention"], calls, []), r.text)
check("6. people they name are told, by the owner's name", until(lambda: len(NOTICES) == 1) and NOTICES[0][0] == HA
      and "Chủ" in NOTICES[0][1], NOTICES)
r = boss_says("Chủ hỏi", mentions=[KEY["viet-bai"]])
mid = r.json()["message_id"]
check("6. the owner asks with @: the group lane", r.json()["notes"] == [] and until(lambda: state(mid)[0] == "done")
      and (CALLS[-1].asker, row(mid)["asker"]) == (OWNER, OWNER), r.text)
check("6. and its answer is a group answer", ss.team_message(SID, row(mid)["result_msg_id"])["author_kind"] == GROUP_ANSWER)
check("6. staff read the owner's name as the asker", until(lambda: (last_frame(AN, mid).get("answers") or [{}])[0].get(
    "asker_name") == "Chủ"), last_frame(AN, mid))
n = stored()
r = boss_says("@all ơi", mention_all=True)
check("6. everybody at once is too many here", (r.status_code, stored()) == (400, n), r.text)
r = boss_says("bốn người", mentions=list(KEY.values()))
check("6. so are four by name", (r.status_code, stored()) == (400, n), r.text)
r = boss_says("Việc của chủ", as_job=True, mentions=[KEY["viet-bai"]], people=[HA])
check("6. a job with an @ stays a job", r.json()["task_id"] and store.replies_of(TID, r.json()["message_id"]) == [], r.text)
runner.cancel_job(r.json()["task_id"], "test")

# ═════ 7. the two lanes ═════
mid = boss_says("bỏ dở").json()["message_id"]
store.queue_replies(TID, mid, [KEY["viet-bai"]])
store.drop_open_replies(TID, "people_joined")
let("bỏ dở")
r = own("POST", f"/teams/{TID}/messages/{mid}/replies/{KEY['viet-bai']}/retry", {})
check("7. a reply dropped when people joined goes on in the group lane", r.json().get("retried") is True
      and r.json()["replies"][0]["asker_name"] == "Chủ" and until(lambda: state(mid)[0] == "done")
      and row(mid)["asker"] == OWNER, r.text)
store.queue_replies(TID, mid, ["__leader__"])
store.drop_open_replies(TID, "people_joined")
r = own("POST", f"/teams/{TID}/messages/{mid}/replies/__leader__/retry", {})
check("7. a place without an assistant is refused with a sentence", r.status_code == 409 and len(r.json()["error"]) > 20, r.text)

# ═════ 8. people who go ═════
GATES.clear()
mid = say(HA, "đang hỏi", ["viet-bai"]).json()["message_id"]
until(lambda: state(mid)[0] == "running")
check("8. taken out while it runs: it stops at once", own("DELETE", f"/teams/{TID}/people/{HA}").status_code == 200
      and state(mid) == ("error", "access") and until(lambda: not main._MEMBER_RUNNING), state(mid))
own("POST", f"/teams/{TID}/people", {"user_id": HA})
check("8. put back in: what was before is not theirs to try again", act(HA, mid, 0, "retry").status_code == 404)
mid = say(HA, "bị khóa", ["viet-bai"]).json()["message_id"]
until(lambda: CALLS[-1].text == "bị khóa")      # not only its row: the rules of its start are asked by then
accounts.set_status(HA, accounts.LOCKED)
check("8. locked while it runs", until(lambda: state(mid) == ("error", "access") and not main._MEMBER_RUNNING), state(mid))
accounts.set_status(HA, accounts.ACTIVE)

# ═════ 9. a no that could not be checked ═════
mid = say(AN, "còn hỏi", ["viet-bai"]).json()["message_id"]
until(lambda: CALLS[-1].text == "còn hỏi")      # the rules of its start are asked by then
queue, tm = api.group_queue(), store.get(TID)
for kind in ("brain", "agent"):
    BROKEN.add(kind)
    try:
        said = api.may_ask(AN, tm, KEY["viet-bai"])
    except Exception as e:  # noqa: BLE001
        said = type(e).__name__
    queue.sweep()
    check(f"9. a provider that fails on {kind} is no answer, and ends nothing", said == "RuntimeError"
          and state(mid)[0] == "running", (said, state(mid)))
    BROKEN.clear()
real = accounts.readable
accounts.readable = lambda: False
BRAIN_OK.discard(AN)
queue.sweep()
check("9. accounts that cannot be read end nothing", state(mid)[0] == "running")
accounts.readable = real
check("9. the rules by themselves", [api.may_ask(OWNER, tm, KEY["viet-bai"]), api.may_ask(AN, tm, KEY["viet-bai"]),
                                     api.may_ask(KHOA, tm, KEY["viet-bai"]), api.may_ask("", tm, KEY["viet-bai"])]
      == ["", "access", "access", "access"])
portal.call(api.tick)
check("9. a brain taken back stops it within one tick", until(lambda: state(mid) == ("error", "access")), state(mid))
BRAIN_OK.add(AN)
real = api.deps.member_agent
api.deps.member_agent = lambda *a: (accounts.set_status(AN, accounts.LOCKED), real(*a))[1]
check("9. locked between the two questions: it is their access that went, not the assistant",
      api.may_ask(AN, tm, KEY["viet-bai"]) == "access")
api.deps.member_agent = real
accounts.set_status(AN, accounts.ACTIVE)
check("9. an assistant they may not use", (api.may_ask(AN, tm, KEY["kiem-tra"]), api.may_ask(AN, tm, "ag_nobody"))
      == ("agent_gone", "agent_gone"))


# ═════ 10. odd ids, and a group that is closed ═════
huge = 2 ** 63
WEB[AN] = sign_in(AN, f"matkhau-{AN}-1")        # the lock above ended the session
k = KEY["viet-bai"]
for what in ("stop", "retry"):
    for odd in (huge, 0, -1):
        r = own("POST", f"/teams/{TID}/messages/{odd}/replies/{k}/{what}", {})
        check(f"10. the owner: no such message ({what}, {odd})", r.status_code == 404 and r.json()["error"], r.text[:200])
closed = say(AN, "trước khi đóng", ["viet-bai"]).json()["message_id"]
until(lambda: CALLS[-1].text == "trước khi đóng")
act(AN, closed, 0, "stop")
mine = boss_says("trước khi đóng, chủ", mentions=[k]).json()["message_id"]
until(lambda: CALLS[-1].text == "trước khi đóng, chủ")
own("POST", f"/teams/{TID}/messages/{mine}/replies/{k}/stop", {})
until(lambda: not main._MEMBER_RUNNING)
own("PATCH", f"/teams/{TID}", {"status": "archived"})
for who, r in (("the asker", act(AN, closed, 0, "retry")),
               ("the owner", own("POST", f"/teams/{TID}/messages/{mine}/replies/{k}/retry", {}))):
    check(f"10. an archived group: {who} reads that it is closed, nothing is queued", r.status_code == 409
          and ("lưu trữ" in r.json()["error"] or "archived" in r.json()["error"]), r.text[:200])
check("10. and the rows stay as they were", [state(closed), state(mine)] == [("error", "stopped")] * 2)

until(lambda: not main._MEMBER_RUNNING)
portal_cm.__exit__(None, None, None)
print("\nALL OK" if not _fails else f"\n{len(_fails)} FAILED: {_fails}")
raise SystemExit(1 if _fails else 0)
