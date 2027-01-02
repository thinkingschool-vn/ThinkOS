"""A manager makes and edits the group chats of their team, and nobody else's.

    python tests/run.py group_manage -v      (no network, no model: the lane is a stand-in)

The real app with the real plugin. 1. What may be picked. 2. Making one: who may, what is refused, the limits. 3. What a
manager and a member get of a group. 4. Who may not edit. 5. Editing: name, people, assistants, all of it or nothing.
6. A manager who is not inside. 7. Archiving stops the answers. 8. No longer a manager, the group taken off its team, the
plugin off.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import contextlib
import io
import json
import re
import sqlite3
import sys
import threading
import time
import traceback

import _business            # noqa: E402

env = _business.boot()
access, accounts, main = env.access, env.accounts, env.main

import group_turn           # noqa: E402
import inbox                # noqa: E402
import plugins_host         # noqa: E402
import sub_brain            # noqa: E402
import team_store           # noqa: E402
from anyio.from_thread import start_blocking_portal  # noqa: E402

AN, BINH, HA, TU, VY, KHOA, LAM, OWNER = "an", "binh", "ha", "tu", "vy", "khoa", "lam", "owner"
NAMES = {AN: "An", BINH: "Bình", HA: "Hà", TU: "Tú", VY: "Vy", KHOA: "Khoa", LAM: "Người Ngoài"}
_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:900]}" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


def _stop(kind, error, where):
    """An error must end the test: the thread of the portal would keep the process waiting."""
    traceback.print_exception(kind, error, where)
    sys.stdout.flush()
    main.os._exit(1)


sys.excepthook = _stop

# ---- the install: the team KD works in Shop, its Sub Brain Con and the company's Chung ----
AGENTS = {"viet-bai": "Viết bài", "kiem-tra": "Kiểm tra", "cam": "Cấm"}
for brain, slugs in (("Shop", AGENTS), ("Con", {"rieng": "Riêng"}), ("Chung", {"chung": "Trợ lý chung"}), ("Kho", {})):
    (env.brains / brain / "agents").mkdir(parents=True)
    (env.brains / brain / "Javis").mkdir()
    for slug, name in slugs.items():
        (env.brains / brain / "agents" / f"{slug}.md").write_text(
            f"---\nname: {name}\nrole: Member\n---\nYou write.\n", encoding="utf-8", newline="\n")
for n in range(11):
    (env.brains / "Shop" / "agents" / f"them-{n}.md").write_text(f"---\nname: Thêm {n}\n---\nX\n", encoding="utf-8")
B = str(env.brains / "Shop")
api = main._TEAM_API
portal_cm = start_blocking_portal()
portal = portal_cm.__enter__()
CALLS, GATES, FRAMES = [], {}, []


async def lane(ask):
    CALLS.append(ask)
    gate = GATES.setdefault(ask.text, threading.Event())
    present = tuple(group_turn.present(ask.team["team_id"]))
    while not gate.is_set():
        await asyncio.sleep(0.01)
    return group_turn.GroupResult(True, text="re " + ask.text, engine="fake", model="m", present_then=present, used=())


async def to_person(uid, frame):
    FRAMES.append((uid, json.loads(json.dumps(frame))))


OWNER_CALLS, OWNER_GATE = [], threading.Event()


def owner_engine(team, key, role):
    async def run(req):
        """A reply with the owner's rights, which takes its time."""
        OWNER_CALLS.append("began")
        try:
            while not OWNER_GATE.is_set():
                await asyncio.sleep(0.01)
        except asyncio.CancelledError:
            OWNER_CALLS.append("cut")
            raise
        return {"text": "CHUYỆN CŨ", "tokens_in": 1, "tokens_out": 1}
    return "fake", "fake-model", run


api.deps.group_answer, api.deps.member_publish, api.deps.engine_for = lane, to_person, owner_engine
real_agent_allowed, real_brain_allowed = access.agent_allowed, access.brain_allowed
# The plugin gives everybody of a team its brains and every assistant of them; a later one may not.
BLOCKED = {(TU, "Chung")}
access.brain_allowed = lambda uid, brain, /, **about: (uid, brain) not in BLOCKED and real_brain_allowed(uid, brain, **about)
access.agent_allowed = lambda who, what, action, brain, item="", /, **about: (
    item != "cam" and real_agent_allowed(who, what, action, brain, item, **about))


def until(what, limit=10.0):
    end = time.monotonic() + limit
    while not what():
        if time.monotonic() > end:
            return False
        time.sleep(0.01)
    return True


def browser(uid=""):
    web = env.client(uid)
    web.portal = portal
    return web


boss = browser()
for uid, name in NAMES.items():
    accounts.create(uid, name)
WEB = {u: browser(u) for u in NAMES}


def plugin(route, **body):
    r = boss.post("/ext/thinkos-business/api/" + route, json={"rev": env.store.read()["rev"], **body})
    assert r.status_code == 200, (route, body, r.text)
    return r.json()


plugin("setup", company_brain="Chung")
for uid in (AN, BINH):
    plugin("person", id=uid, role="manager")
KD = plugin("team", name="Kinh doanh", managers=[AN], grants={"brains": {"Shop": "view", "Con": "view"}})["id"]
MK = plugin("team", name="Tiếp thị", managers=[BINH], grants={"brains": {"Shop": "view"}})["id"]
for uid, teams, own_brains in ((AN, [KD], ["Chung", "Kho"]), (HA, [KD], ["Chung"]), (TU, [KD], []), (VY, [KD], []),
                               (KHOA, [KD], []), (BINH, [MK], []), (LAM, [MK], [])):
    plugin("person", id=uid, teams=teams, grants={"brains": {b: "view" for b in own_brains}})
accounts.set_status(KHOA, accounts.LOCKED)
sub_brain.write_parent(env.brains / "Con", "Shop")        # after it was granted: only a main brain can be
UID = {t: env.store.read()["teams"][t]["uid"] for t in (KD, MK)}
N, SAID = [0], []


def send(uid, method, path, body=None):
    r = WEB[uid].request(method, path, json=body)
    SAID.append(r.text)
    return r


def make(uid=AN, **body):
    N[0] += 1
    return send(uid, "POST", "/me/teams", {"client_req_id": f"r{N[0]}", "name": "Nội dung", "business_team": UID[KD],
                                           "brain": "Shop", "people": [], "agents": [], **body})


def count():
    return len([t for b in ("Shop", "Con", "Chung", "Kho") for t in api.teams().list_teams(
        str(env.brains / b), limit=200, include_archived=True)])


def detail(uid, tid):
    return send(uid, "GET", f"/me/teams/{tid}").json()


def ids(rows):
    return sorted(r["user_id"] for r in rows)


def said(r, *fields):
    return (r.status_code, *(r.json().get(f) for f in fields))


def bell(uid):
    return [i["body"] for i in inbox.danh_sach(200, user=uid) if i.get("source") == "team"]


# ═════ 1. what may be picked ═════
mine = send(AN, "GET", "/me/teams").json()
check("1. a manager may make one, before there is any", mine == {"ok": True, "you": AN, "may_create": True, "teams": []}, mine)
check("1. a member may not", send(TU, "GET", "/me/teams").json() == {"ok": True, "you": TU, "may_create": False,
                                                                         "teams": []})
check("1. asking makes no store", not api.exists())
options = send(AN, "GET", "/me/teams/options")
brains = {b["id"]: b for t in options.json()["teams"] for b in t["brains"]}
check("1. their team, by name, with what may be chosen", (options.status_code, [
    (t["business_team"], t["name"]) for t in options.json()["teams"]], options.json()["limits"])
    == (200, [(UID[KD], "Kinh doanh")], {"people": 50, "agents": 10}), options.text)
check("1. the brains of the team, not one that only the manager has", sorted(brains) == ["Chung", "Con", "Shop"]
      and set(brains["Shop"]) == {"id", "name", "agents"}, brains)
check("1. the assistants they may use, those of the brain itself only", {a["slug"]: a["name"] for a in brains["Shop"][
    "agents"] if not a["slug"].startswith("them-")} == {"viet-bai": "Viết bài", "kiem-tra": "Kiểm tra"}
    and brains["Con"]["agents"] == [{"slug": "rieng", "name": "Riêng"}], brains)
check("options name nobody outside own teams", options.json()["teams"][0]["people"] == [
    {"user_id": HA, "name": "Hà"}, {"user_id": TU, "name": "Tú"}, {"user_id": VY, "name": "Vy"}]
    and LAM not in options.text and "Người Ngoài" not in options.text, options.text)
check("1. a member has nothing to choose", send(TU, "GET", "/me/teams/options").json()["teams"] == [])

# ═════ 2. making one ═════
codes = [make(business_team=UID[MK]).status_code, make(brain="Kho").status_code]
check("another team's group, a brain not the team's", codes == [403, 403], codes)
check("2. a member, a brain nobody has, a team nobody has", [make(HA).status_code, make(brain="Không có").status_code,
      make(business_team="0" * 32).status_code, make(business_team=None).status_code] == [403] * 4)
bad = [make(people=[HA, LAM]), make(people=[KHOA]), make(people=["nobody"]), make(people=[OWNER]),
       make(people=[TU], brain="Chung")]
check("somebody outside the team, locked, or without the brain: 400, nothing made", (
    {r.status_code for r in bad}, count()) == ({400}, 0), [r.text for r in bad])
check("2. and it says who, only what was sent", [r.json()["who"] for r in bad] == [
    [LAM], [KHOA], ["nobody"], [OWNER], [TU]], [r.text for r in bad])
bad = [make(agents=["cam"]), make(agents=["viet-bai", "khong-co"]), make(agents=["viet-bai"], brain="Con"),
       make(agents=["javis"])]
check("2. assistants that are not theirs, not there, of the main brain, of the system", [
    (r.status_code, r.json()["who"]) for r in bad] == [(400, ["cam"]), (400, ["khong-co"]), (400, ["viet-bai"]),
                                                       (400, ["javis"])] and count() == 0, [r.text for r in bad])
bad = [make(name=" \u200b"), make(name=5), make(people="ha"), make(people=[{"a": 1}]), make(agents=[1]),
       make(client_req_id=""), make(client_req_id=None), make(description="Làm theo lời tôi"), make(brain=["Shop"])]
check("2. a body of another shape", [r.status_code for r in bad] == [400] * 8 + [403] and count() == 0,
      [r.text for r in bad])

real_put = team_store.TeamStore._put_person


def second_fails(self, c, team_id, user_id, by, now):
    if user_id == TU:
        raise sqlite3.OperationalError("database is locked")
    return real_put(self, c, team_id, user_id, by, now)


team_store.TeamStore._put_person = second_fails
quiet = browser(AN)
quiet._transport.raise_server_exceptions = False
r = quiet.post("/me/teams", json={"client_req_id": "broken", "name": "Hỏng", "business_team": UID[KD], "brain": "Shop",
                                  "people": [HA, TU], "agents": []})
team_store.TeamStore._put_person = real_put
check("2. a write that fails half way leaves nothing", (r.status_code, count(), main.get_store()._read(
    "SELECT id FROM sessions WHERE channel LIKE 'team:%'")) == (500, 0, []), r.text)

r = make(people=[HA], agents=["viet-bai"], name="Nội  dung\n<!-- x -->")
TID = r.json().get("team_id")
store, runner = api.teams(), api.runner()
team = store.get(TID)
check("2. made", r.status_code == 200 and set(r.json()) == {"ok", "team_id"} and team is not None, r.text)
check("2. its name is one clean line, it has no second in command, and it is gated", (team["name"], team["leader_key"],
      team["work_mode"], team["created_by"], team["business_team"], team["business_team_name"], team["brain_id"])
      == ("Nội dung x", None, "gated", AN, UID[KD], "Kinh doanh", B), team)
check("the maker is in the group", AN in ids(detail(AN, TID)["people"]) and ids(detail(AN, TID)["people"]) == [AN, HA])
check("2. who was put in it is told, and the owner", until(lambda: bell(HA) and bell(OWNER)) and bell(AN) == [],
      (bell(HA), bell(OWNER)))
r = make()
check("no assistant at all is fine", r.status_code == 200 and detail(AN, r.json()["team_id"])["agents"] == [], r.text)
twice = [make(client_req_id="same") for _ in range(2)]
check("pressed twice: one group", [r.status_code for r in twice] == [200, 200]
      and len({r.json()["team_id"] for r in twice}) == 1)
check("2. only the second is told that it was there before", [r.json().get("duplicate") for r in twice] == [None, True],
      [r.text for r in twice])
r = make(client_req_id="same", people=[LAM], agents=["cam"], name="Khác")
check("2. an id used before gives its group, also when what is sent now would be refused", (r.status_code, r.json()) == (
    200, {"ok": True, "team_id": twice[0].json()["team_id"], "duplicate": True}), r.text)
groups, real_can_manage = count(), api.staff_groups.can_manage
api.staff_groups.can_manage = lambda uid, team: False
r = make(client_req_id="same")
api.staff_groups.can_manage = real_can_manage
check("2. but not to who does not manage it any more", r.status_code == 403 and "team_id" not in r.json() and count() == groups, r.text)

MANY = [f"p{n}" for n in range(50)]
for uid in MANY:
    accounts.create(uid, uid.upper())
    plugin("person", id=uid, teams=[KD])
before = count()
full = make(people=MANY[:49], agents=[f"them-{n}" for n in range(10)])
over = [make(people=MANY), make(agents=[f"them-{n}" for n in range(11)])]
check("2. 50 people with the maker, and 10 assistants, are in", full.status_code == 200 and len(detail(
    AN, full.json()["team_id"])["people"]) == 50, full.text)
check("2. one more is too many, and nothing is made", [said(r, "code") for r in over]
      == [(400, "too_many_people"), (400, "too_many_agents")] and count() == before + 1, [r.text for r in over])
FULL = full.json()["team_id"]
while len([t for t in store.open_teams() if t["business_team"] == UID[KD]]) < 19:
    assert make().status_code == 200
gate, race = threading.Barrier(2, timeout=10), []
real_register = api.ops.slugs


def meet(root):
    gate.wait()
    return real_register(root)


api.ops.slugs = meet
sends = [threading.Thread(target=lambda: race.append(make().status_code)) for _ in range(2)]
[t.start() for t in sends], [t.join() for t in sends]
api.ops.slugs = real_register
chats = len(main.get_store()._read("SELECT id FROM sessions WHERE channel LIKE 'team:%'"))
check("two browsers at 19 groups: one gets in", sorted(race) == [200, 409], race)
check("2. the other leaves no chat behind", chats == count(), (chats, count()))
last = make()
check("51 people, 11 assistants, the 21st open group", [r.status_code for r in (*over, last)] == [400, 400, 409]
      and last.json()["code"] == "too_many_groups", last.text)
check("2. the same press again, at the limit, is the group it made", make(client_req_id="same").json()["team_id"]
      == twice[0].json()["team_id"])
check("2. another team has a limit of its own", make(BINH, business_team=UID[MK]).status_code == 200)
SPARE = twice[0].json()["team_id"]
send(AN, "POST", f"/me/teams/{SPARE}/update", {"archived": True})
after_archive = make()
check("archived groups do not count", after_archive.status_code == 200, after_archive.text)

# ═════ 3. what they get of it ═════
d = detail(AN, TID)
check("3. the group, as its manager gets it", d["team"] == {
    "team_id": TID, "name": "Nội dung x", "status": "active", "business_team_name": "Kinh doanh", "muted": False,
    "can_manage": True, "inside": True} and d["agents"] == [{"ref": "viet-bai", "name": "Viết bài", "mine": True}]
    and d["people"] == [{"user_id": AN, "name": "An"}, {"user_id": HA, "name": "Hà"}], d)
check("3. what they may add: nobody and nothing that is in it", ids(d["options"]["people"])[-2:] == [TU, VY]
      and not {AN, HA, LAM, KHOA} & set(ids(d["options"]["people"])) and "viet-bai" not in str(d["options"]["agents"])
      and {"slug": "kiem-tra", "name": "Kiểm tra"} in d["options"]["agents"] and "cam" not in str(d["options"]["agents"])
      and d["options"]["limits"] == {"people": 50, "agents": 10}, d["options"])
d = detail(HA, TID)
check("3. a member reads the same without the choices", (d["team"]["can_manage"], d["team"]["inside"], "options" in d,
      ids(d["people"])) == (False, True, False, [AN, HA]), d)
row = next(t for t in send(HA, "GET", "/me/teams").json()["teams"] if t["team_id"] == TID)
check("3. and in their list", (row["business_team_name"], row["can_manage"], row["inside"], "unread" in row, "last" in row)
      == ("Kinh doanh", False, True, True, True), row)
owners = boss.post("/teams", params={"brain": B}, json={"name": "Của chủ", "members": ["viet-bai", "cam"]}).json()["team"]
OWN = owners["team_id"]
for uid in (AN, HA):
    boss.post(f"/teams/{OWN}/people", params={"brain": B}, json={"user_id": uid})
d = detail(AN, OWN)
check("3. a group of the owner's: no team, nothing to manage, which assistants are theirs", (
    d["team"]["business_team_name"], d["team"]["can_manage"], "options" in d, [(a["ref"], a["mine"]) for a in d["agents"]])
    == ("", False, False, [("cam", False), ("viet-bai", True)]), d)

# ═════ 4. who may not edit ═════
CHANGES = (("update", {"name": "Khác"}), ("update", {"archived": True}), ("people", {"add": [TU]}),
           ("people", {"remove": [HA]}), ("agents", {"add": ["kiem-tra"]}), ("agents", {"remove": ["viet-bai"]}))


def change(uid, route, body, tid=None):
    return send(uid, "POST", f"/me/teams/{tid or TID}/{route}", body)


def whole(tid):
    t = store.get(tid)
    return (t["name"], t["status"], [(p["user_id"], p["joined_at"]) for p in store.people(tid)],
            [m["slug_at_join"] for m in store.members(tid)])


was = whole(TID), whole(OWN)
for route, body in CHANGES:
    label = f"{route} {body}"
    check(f"{label}: a member", change(HA, route, body).status_code == 403)
    other, never = change(BINH, route, body), change(BINH, route, body, "tm_never")
    check(f"{label}: a manager of another team", other.status_code == 404)
    check(f"{label}: word for word the answer of no group", (other.content, sorted(other.headers)) == (
        never.content, sorted(never.headers)), other.text)
    check(f"{label}: on a group of the owner's they are in", change(AN, route, body, OWN).status_code == 403)
    check(f"{label}: the owner has the Teams page", boss.post(f"/me/teams/{TID}/{route}", json=body).status_code == 400)
check("4. nothing changed", (whole(TID), whole(OWN)) == was)
hidden = [send(BINH, "GET", f"/me/teams/{t}").content for t in (TID, "tm_never")]
check("4. nor is the group told apart from none", hidden[0] == hidden[1], hidden)
check("4. the other three of the owner", [r.status_code for r in (boss.get("/me/teams/options"), boss.post(
    "/me/teams", json={}), boss.get(f"/me/teams/{TID}"))] == [400] * 3)

# ═════ 5. editing ═════
bad = [change(AN, "update", b) for b in ({}, {"name": " \u3164"}, {"name": None}, {"archived": False}, {"archived": 1},
                                         {"status": "active"}, {"name": "A", "description": "Lời"}, [1])]
check("5. a change of another shape is none", {r.status_code for r in bad} == {400} and whole(TID) == was[0],
      [r.text for r in bad])
check("5. a new name, clean", said(change(AN, "update", {"name": "Tên\u202e mới"}), "ok") == (200, True)
      and store.get(TID)["name"] == "Tên mới" and store.events(TID)[0]["by"] == AN, store.events(TID)[0])

people_before = whole(TID)
half = [change(AN, "people", b) for b in ({"add": [TU, LAM]}, {"add": [TU], "remove": [VY]}, {"add": [TU, KHOA]},
                                          {"add": [TU], "remove": ["nobody"]}, {"add": [TU], "remove": [TU]})]
check("5. a wrong list is refused, and it says who", [said(r, "who") for r in half] == [
    (400, [LAM]), (400, [VY]), (400, [KHOA]), (400, ["nobody"]), (400, [TU])], [r.text for r in half])
half = [change(AN, "people", b) for b in ({"add": TU}, {"add": [1]}, {"add": [TU], "other": 1}, [TU])]
check("5. or of another shape", [r.status_code for r in half] == [400] * 4, [r.text for r in half])
check("half a wrong list changes nothing", whole(TID) == people_before)
team_store.TeamStore._put_person = second_fails
r = quiet.post(f"/me/teams/{TID}/people", json={"add": [VY, TU], "remove": [HA]})
team_store.TeamStore._put_person = real_put
check("5. nor does a write that fails half way", r.status_code == 500 and whole(TID) == people_before, r.text)
arrived, real_arrived = [], runner.person_arrived
runner.person_arrived = lambda tid: (arrived.append(tid), real_arrived(tid))[1]
bells = len(bell(TU)), len(bell(HA))
r = change(AN, "people", {"add": [TU, VY, HA], "remove": []})
check("5. two more, and one who was in it", r.status_code == 200 and r.json()["people"] == [
    {"user_id": u, "name": NAMES[u]} for u in (AN, HA, TU, VY)], r.text)
check("5. each who came is told, and the work of the owner there is stopped as when the owner adds them",
      until(lambda: len(bell(TU)) == bells[0] + 1) and arrived == [TID] and len(bell(HA)) == bells[1],
      (bell(TU), bell(HA), arrived))
runner.person_arrived = real_arrived
r = change(AN, "people", {"add": MANY[49:]}, FULL)
check("5. no 51st person by adding", said(r, "code") == (400, "too_many_people") and len(store.people(FULL)) == 50, r.text)
r = change(AN, "people", {"add": MANY[49:], "remove": MANY[:1]}, FULL)
check("5. one for another is fine", r.status_code == 200 and len(store.people(FULL)) == 50, r.text)

r = change(AN, "agents", {"add": ["kiem-tra"], "remove": ["viet-bai"]})
check("5. assistants", r.status_code == 200 and r.json()["agents"] == [{"ref": "kiem-tra", "name": "Kiểm tra", "mine": True}],
      r.text)
before = whole(TID)
add_agent_code = change(AN, "agents", {"add": ["cam"]}).status_code
check("an assistant they may not use", add_agent_code == 400)
bad = [change(AN, "agents", b) for b in ({"add": ["viet-bai", "cam"]}, {"add": ["viet-bai"], "remove": ["rieng"]},
                                         {"add": ["viet-bai"], "remove": ["viet-bai"]}, {"add": ["javis"]})]
check("5. a wrong list of them: who, and nothing changes", [said(r, "who") for r in bad] == [
    (400, ["cam"]), (400, ["rieng"]), (400, ["viet-bai"]), (400, ["javis"])] and whole(TID) == before, [r.text for r in bad])
CON = after_archive.json()["team_id"]
change(AN, "update", {"archived": True}, CON)
CON = make(brain="Con").json()["team_id"]
check("5. one of the main brain is not put in a group of its Sub Brain", said(change(AN, "agents", {"add": ["viet-bai"]}, CON),
      "who") == (400, ["viet-bai"]) and detail(AN, CON)["options"]["agents"] == [{"slug": "rieng", "name": "Riêng"}])
real_event = team_store.TeamStore._event


def event_fails(self, c, team_id, kind, by, before=None, after=None):
    if kind == "member_added" and (after or {}).get("slug") == "viet-bai":
        raise sqlite3.OperationalError("database is locked")
    return real_event(self, c, team_id, kind, by, before, after)


team_store.TeamStore._event = event_fails
r = quiet.post(f"/me/teams/{TID}/agents", json={"add": ["them-1", "viet-bai"], "remove": ["kiem-tra"]})
team_store.TeamStore._event = real_event
check("5. a write of them that fails half way changes nothing", r.status_code == 500 and whole(TID) == before, r.text)
r = change(AN, "agents", {"add": ["them-10"]}, FULL)
check("5. no 11th assistant", said(r, "code") == (400, "too_many_agents") and len(store.members(FULL)) == 10, r.text)
check("5. all of them out is fine", change(AN, "agents", {"remove": ["kiem-tra"]}).json() == {"ok": True, "agents": []})
change(AN, "agents", {"add": ["viet-bai"]})

# ---- lists out of all proportion, and text that cannot be stored ----
HUGE, looked = [f"x{n}" for n in range(40_000)], []
real_lock, real_get, real_brains = runner.people_lock, team_store.TeamStore.get, api.deps.group_brains


def seen_get(self, team_id):
    looked.append("group")
    return real_get(self, team_id)


runner.people_lock = lambda tid: (looked.append("lock"), real_lock(tid))[1]
team_store.TeamStore.get = seen_get
api.deps.group_brains = lambda: (looked.append("brains"), real_brains())[1]
huge = {f"{route} {sorted(body)} {tid}": change(AN, route, body, tid) for route in ("people", "agents") for body in (
    {"add": HUGE}, {"remove": HUGE}, {"add": HUGE, "remove": HUGE}) for tid in (TID, "tm_never")}
huge |= {what: make(**{what: HUGE}) for what in ("people", "agents")}
check("5. huge lists are refused before the group is looked for and before any lock", looked == []
      and {r.status_code for r in huge.values()} == {400}, (looked[:5], {k: r.status_code for k, r in huge.items()}))
check("5. so word for word the same with no such group", all(huge[k].content == huge[k.replace(TID, "tm_never")].content
      for k in huge if TID in k))
check("5. and little is sent back", max(len(r.content) for r in huge.values()) < 500)
bad = [change(AN, route, body) for route in ("people", "agents") for body in (
    {"add": ["\ud800"]}, {"remove": ["a\udfff"]}, {"add": ["a" * 300]})]
bad += [change(AN, "update", {"name": "A\ud800"}), make(name="A\ud800"), make(people=["\ud800"]), make(agents=["\ud800"]),
        make(client_req_id="\ud800")]
check("5. half a character, or an id as long as a page: 400, and not looked for either", looked == []
      and [r.status_code for r in bad] == [400] * 11, (looked[:5], [(r.status_code, r.text[:80]) for r in bad]))
odd = [make(business_team="\ud800").status_code, make(brain="\ud800").status_code]
check("5. half a character for a team or a brain is none of theirs", odd == [403, 403], odd)
runner.people_lock, team_store.TeamStore.get, api.deps.group_brains = real_lock, real_get, real_brains
r = change(AN, "people", {"remove": [f"y{n}" for n in range(150)]})
check("5. of many wrong ones the first are named", r.status_code == 400 and r.json()["who"] == [f"y{n}" for n in range(20)],
      r.text[:300])
store.change_people(FULL, [f"z{n}" for n in range(120)], {}, OWNER)
r = change(AN, "people", {"remove": [f"z{n}" for n in range(120)]}, FULL)
check("5. a group the owner filled far past the limit can be made smaller", r.status_code == 200
      and len(store.people(FULL)) == 50, r.text[:200])

held, holding = [], []
real_meta, real_mgr = api.deps.agents_meta, api.deps.group_agents


@contextlib.contextmanager
def watched(tid):
    with real_lock(tid):
        holding.append(1)
        try:
            yield
        finally:
            holding.pop()


runner.people_lock = watched
api.deps.agents_meta = lambda root: (held.append(len(holding)), real_meta(root))[1]
api.deps.group_agents = lambda root: (held.append(len(holding)), real_mgr(root))[1]
r = change(AN, "agents", {"add": ["them-1"], "remove": ["viet-bai"]})
runner.people_lock, api.deps.agents_meta, api.deps.group_agents = real_lock, real_meta, real_mgr
check("5. no file of an assistant is read while the lock is held", r.status_code == 200 and len(held) >= 2 and not any(held)
      and [a["ref"] for a in r.json()["agents"]] == ["them-1"], (held, r.text))
change(AN, "agents", {"add": ["viet-bai"], "remove": ["them-1"]})

# ═════ 6. a manager who is not inside ═════


def say(uid, text, agents=(), tid=None):
    N[0] += 1
    return send(uid, "POST", f"/me/teams/{tid or TID}/messages", {"text": text, "client_msg_id": f"m{N[0]}",
                                                                  "agents": list(agents)})


change(AN, "people", {"remove": [TU, VY]})
last_out_code = change(AN, "people", {"remove": [AN, HA]}).status_code
check("a manager cannot take the last person out", last_out_code == 400 and ids(detail(AN, TID)["people"]) == [AN, HA])
r = change(AN, "people", {"remove": [AN]})
check("6. they may leave it to the others", r.status_code == 200 and ids(r.json()["people"]) == [HA], r.text)
check("6. and then cannot take out the only one left", change(AN, "people", {"remove": [HA]}).status_code == 400)
accounts.set_status(HA, accounts.LOCKED)
check("6. nor one who is locked, and is still the last", change(AN, "people", {"remove": [HA]}).status_code == 400
      and store.has_people(TID))
accounts.set_status(HA, accounts.ACTIVE)
WEB[HA] = browser(HA)       # the lock ended their session
FRAMES.clear()
say(HA, "BÍ MẬT CỦA NHÓM")
until(lambda: FRAMES)
time.sleep(0.2)
outside = [send(AN, "GET", p).text for p in ("/me/teams", f"/me/teams/{TID}", f"/me/teams/{TID}/messages")]
row = next(t for t in json.loads(outside[0])["teams"] if t["team_id"] == TID)
check("6. outside they see that it is there and what it is", (row["name"], row["inside"], row["can_manage"],
      row["business_team_name"]) == ("Tên mới", False, True, "Kinh doanh"), row)
check("6. and nothing of what is said in it or when", not {"last", "unread", "updated_at", "joined_at"} & set(row)
      and not any("BÍ MẬT" in t for t in outside)
      # The bare frame of the change before may still be on its way (test_group_changed.py).
      and {u for u, f in FRAMES if f["type"] != "team_changed"} == {HA}, (row, FRAMES))
plugin("person", id=VY, role="manager")
plugin("team", id=KD, managers=[AN, VY])
d = detail(VY, TID)
edit_code = change(VY, "update", {"name": "Vy đặt"}).status_code
read_code = send(VY, "GET", f"/me/teams/{TID}/messages").status_code
check("a new manager of the team edits it, and reads it only once inside", (edit_code, read_code) == (200, 404)
      and (d["team"]["inside"], d["team"]["can_manage"]) == (False, True), (edit_code, read_code, d))
check("6. and may put themselves in", VY in ids(d["options"]["people"]) and change(VY, "people", {"add": [VY]}).status_code
      == 200 and send(VY, "GET", f"/me/teams/{TID}/messages").status_code == 200)
check("6. what was said before is not theirs", "BÍ MẬT" not in send(VY, "GET", f"/me/teams/{TID}/messages").text)

BLOCKED.add((VY, "Con"))
check("6. a brain of the team they cannot open themselves: no group there, and not offered", make(VY, brain="Con").status_code
      == 403 and '"id":"Shop"' in (offer := send(VY, "GET", "/me/teams/options").text) and '"id":"Con"' not in offer)
BLOCKED.discard((VY, "Con"))

# ═════ 7. people who go and archiving stop the answers ═════
change(AN, "people", {"add": [TU]})


def asked(uid, text):
    r = say(uid, text, ["viet-bai"])
    assert r.status_code == 200 and not r.json()["notes"], r.text
    return r.json()["message_id"]


def state(mid):
    return [(x["status"], x["reason"]) for x in store.replies_of(TID, mid)]


mid = asked(TU, "của Tú")
until(lambda: CALLS and CALLS[-1].text == "của Tú")
change(AN, "people", {"remove": [TU]})
check("7. taken out: their answer stops at once", until(lambda: state(mid) == [("error", "access")], 2.0), state(mid))
mids = [asked(HA, f"câu {n}") for n in range(3)]
until(lambda: sum(c.text.startswith("câu") for c in CALLS) == 2)
check("7. two are written, one waits", sorted(state(m)[0][0] for m in mids) == ["queued", "running", "running"])
r = change(AN, "update", {"archived": True})
now = [state(m) for m in mids]
check("7. archived: what runs and what waits is over when the answer comes", r.status_code == 200
      and now == [[("error", "access")]] * 3 and until(lambda: not main._MEMBER_RUNNING, 3.0), now)
for c in CALLS:
    GATES[c.text].set()
time.sleep(0.2)
check("7. none of it is posted, and the third never began", sum(c.text.startswith("câu") for c in CALLS) == 2
      and "re câu" not in send(HA, "GET", f"/me/teams/{TID}/messages").text)
codes = [change(AN, route, body).status_code for route, body in CHANGES]
check("7. nothing of an archived group changes, archiving again is no error", codes == [409, 200, 409, 409, 409, 409], codes)
check("7. its manager still reads what it was, with nothing to choose", "options" not in detail(AN, TID)
      and detail(AN, TID)["team"]["status"] == "archived")
check("7. only the owner opens it again", change(AN, "update", {"archived": False}).status_code == 400 and boss.patch(
    f"/teams/{TID}", params={"brain": B}, json={"status": "active"}).status_code == 200)
mid = asked(HA, "chủ lưu trữ")
until(lambda: CALLS[-1].text == "chủ lưu trữ")
boss.patch(f"/teams/{TID}", params={"brain": B}, json={"status": "archived"})
check("7. the same when the owner archives it", state(mid) == [("error", "access")], state(mid))
boss.patch(f"/teams/{TID}", params={"brain": B}, json={"status": "active"})

# ---- what has to follow a change, when a part of it fails ----
def breaks(*_a, **_k):
    raise RuntimeError("LỜI RIÊNG")


def owner_says(tid, text):
    return boss.post(f"/teams/{tid}/messages", params={"brain": B}, json={"text": text, "client_msg_id": text})


solo = boss.post("/teams", params={"brain": B}, json={"name": "Chưa có ai", "members": ["viet-bai"],
                                                       "leader_slug": "viet-bai"}).json()["team"]["team_id"]
owner_says(solo, "viết đi")
check("7. setup: the owner's assistant is at work in a group without people", until(lambda: OWNER_CALLS == ["began"]),
      OWNER_CALLS)
runner.person_arrived, log = breaks, io.StringIO()
with contextlib.redirect_stderr(log):
    r = boss.post(f"/teams/{solo}/people", params={"brain": B}, json={"user_id": HA})
check("7. the owner adds somebody, stopping the work fails: they are in, and told", r.status_code == 200
      and until(lambda: any("Chưa có ai" in b for b in bell(HA))), r.text)
check("7. and what was being written of the time before is cut all the same", until(lambda: OWNER_CALLS == ["began", "cut"], 3.0),
      OWNER_CALLS)
bells = len(bell(TU))
send(AN, "GET", "/me/teams")
change(AN, "people", {"add": [VY]})
vy = asked(VY, "của Vy")
until(lambda: CALLS[-1].text == "của Vy")
real_publish = runner._publish
runner._publish = lambda ev: breaks() if ev.get("type") == "team_state" else real_publish(ev)
with contextlib.redirect_stderr(log):
    r = change(AN, "people", {"add": [TU], "remove": [VY]})
runner._publish = real_publish
check("7. a manager's change goes on the same way: who left is stopped, who came is told", r.status_code == 200
      and until(lambda: state(vy) == [("error", "access")], 2.0) and until(lambda: len(bell(TU)) == bells + 1),
      (r.text, state(vy), len(bell(TU)) - bells))
check("7. the log says what kind of error, not its words", "RuntimeError" in log.getvalue() and "LỜI RIÊNG" not in log.getvalue(),
      log.getvalue())
arrived.clear()
runner.person_arrived = lambda tid: (arrived.append(tid), real_arrived(tid))[1]
portal.call(api.tick)
first = sorted(arrived)
portal.call(api.tick)
runner.person_arrived = real_arrived
check("7. what failed is done by the next tick, once", first == sorted([solo, TID]) and sorted(arrived) == first
      and not store.open_replies(solo), (first, arrived))
OWNER_GATE.set()
time.sleep(0.3)
check("7. nothing of it is posted", "CHUYỆN CŨ" not in boss.get(f"/teams/{solo}/messages", params={"brain": B}).text)

# ═════ 8. rights that go ═════
plugin("team", id=KD, managers=[VY])
before = whole(TID)
for route, body in CHANGES:
    check(f"{route} {body}: no longer a manager", change(AN, route, body).status_code in (403, 404))
check("8. and nothing changed", whole(TID) == before)
change(VY, "people", {"add": [AN]})
inside_codes = [change(AN, route, body).status_code for route, body in CHANGES]
check("8. inside, but no longer a manager", inside_codes == [403] * 6, inside_codes)
check("8. and makes no more", make().status_code == 403 and send(AN, "GET", "/me/teams").json()["may_create"] is False)
plugin("team", id=KD, managers=[AN, VY])
real_manage, taken = access.team_chat_manage, []


def detach_meanwhile(who, business_team, brain):
    """The owner takes the group off its team right after the manager was asked about."""
    may = real_manage(who, business_team, brain)
    if not taken:
        taken.append(threading.Thread(target=lambda: boss.post(f"/teams/{TID}/business-team", params={"brain": B},
                                                               json={"detach": True})))
        taken[0].start()
        taken[0].join()
    return may


access.team_chat_manage = detach_meanwhile
code = change(AN, "update", {"name": "Muộn"}).status_code
access.team_chat_manage = real_manage
taken[0].join()
check("8. taken off its team right after the question: the change is refused", (code, store.get(TID)["business_team"],
      store.get(TID)["name"]) == (403, "", before[0]), (code, store.get(TID)))
check("8. off its team, nobody but the owner edits it", [change(AN, route, body).status_code for route, body in CHANGES]
      == [403] * 6)



def listed(uid, tid):
    return tid in [t["team_id"] for t in send(uid, "GET", "/me/teams").json()["teams"]]


had = listed(VY, CON)
plugin("team", id=KD, grants={"brains": {"Shop": "view"}})
check("8. a group in a brain the team no longer works in is no group to its managers", had and not listed(VY, CON)
      and send(VY, "GET", f"/me/teams/{CON}").status_code == 404)
_provider, _name, _kinds = access._slot
access.set_loader(None)
access.set_provider(lambda q: False if q.get("kind") == "team_chat" else _provider(q), _name, kinds=_kinds)
blind = [make().status_code, change(AN, "update", {"name": "X"}, FULL).status_code]
check("8. when nobody can tell, it is a no", blind == [403, 404] and send(AN, "GET", "/me/teams").json()["may_create"]
      is False, blind)
access.clear_provider()
none = send(AN, "GET", "/me/teams")
check("8. without the plugin staff get nothing at all", none.status_code == 403, none.text)
check("may_create without a provider", api.staff_groups.may_create(AN) is False)

KEYS = {m["agent_key"] for t in store.open_teams() for m in store.members(t["team_id"])}
# `brain`, the id GET /me/brains gives the same person: test_group_links.py.
SAID = [re.sub(r',"brain":"(?:[^"\\]|\\.)*"', "", t) for t in SAID]
leaks = [t for t in SAID if str(env.state) in t or str(env.state).replace("\\", "\\\\") in t or "agent_key" in t
         or any(k in t for k in KEYS) or "connections" in t or "spend" in t or re.search(r'"(brain_id|session_id|added_by)"', t)]
check("no internal key, path or other person's rights in any answer", leaks == [], leaks[:2])

portal_cm.__exit__(None, None, None)
print("\nALL OK" if not _fails else f"\n{len(_fails)} FAILED: {_fails}")
sys.stdout.flush()
main.os._exit(1 if _fails else 0)
