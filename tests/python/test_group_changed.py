"""`team_changed`: who is told that the people, the assistants, the name or the state of a group changed.

    python tests/run.py group_changed -v      (no network, no model)

The real app with the real plugin; frames to people are caught on their way out. The frame says which group and nothing
more. It goes to who is in the group and may enter it, to who was just taken out, and to a manager who runs it from
outside. Never to the owner's pages, to other accounts, or to somebody in the group who may not enter it now.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import sys
import time
import traceback

import _business            # noqa: E402

env = _business.boot()
accounts, main = env.accounts, env.main

from anyio.from_thread import start_blocking_portal  # noqa: E402

AN, VY, HA, TU, BINH, LAM, KHOA = "an", "vy", "ha", "tu", "binh", "lam", "khoa"
NAMES = {AN: "An", VY: "Vy", HA: "Hà", TU: "Tú", BINH: "Bình", LAM: "Lâm", KHOA: "Khoa"}
_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:600]}" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


def _stop(kind, error, where):
    """An error must end the test: the thread of the portal would keep the process waiting."""
    traceback.print_exception(kind, error, where)
    sys.stdout.flush()
    main.os._exit(1)


sys.excepthook = _stop

(env.brains / "Shop" / "agents").mkdir(parents=True)
(env.brains / "Shop" / "Javis").mkdir()
for slug, name in (("viet-bai", "Viết bài"), ("kiem-tra", "Kiểm tra")):
    (env.brains / "Shop" / "agents" / f"{slug}.md").write_text(f"---\nname: {name}\n---\nYou write.\n", encoding="utf-8",
                                                               newline="\n")
B = str(env.brains / "Shop")
api = main._TEAM_API
portal_cm = start_blocking_portal()
portal = portal_cm.__enter__()
FRAMES, TO_OWNER = [], []


async def to_person(uid, frame):
    FRAMES.append((uid, json.loads(json.dumps(frame))))


async def to_owner(frame):
    TO_OWNER.append(frame)


api.deps.member_publish, api.deps.broadcast = to_person, to_owner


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


plugin("setup", company_brain="Shop")
for uid in (AN, VY, BINH):
    plugin("person", id=uid, role="manager")
KD = plugin("team", name="Kinh doanh", managers=[AN, VY], grants={"brains": {"Shop": "view"}})["id"]
MK = plugin("team", name="Tiếp thị", managers=[BINH], grants={"brains": {"Shop": "view"}})["id"]
for uid, team in ((AN, KD), (VY, KD), (HA, KD), (TU, KD), (KHOA, KD), (BINH, MK), (LAM, MK)):
    plugin("person", id=uid, teams=[team])
UID = env.store.read()["teams"][KD]["uid"]


def told(do, *expected_status):
    """(the sorted accounts told by `do()`, its answer). Every frame must be the bare one."""
    FRAMES.clear()
    r = do()
    assert r.status_code in (expected_status or (200,)), r.text
    end, seen = time.monotonic() + 5.0, -1
    while time.monotonic() < end and (seen != len(FRAMES) or not FRAMES and time.monotonic() < end - 4.4):
        seen = len(FRAMES)          # until it has been quiet for a moment
        time.sleep(0.25)
    got = [(u, f) for u, f in FRAMES if f["type"] == "team_changed"]
    BARE.extend(f for _u, f in got)
    return sorted(u for u, _f in got), r


BARE = []
me = lambda uid, path, body: WEB[uid].post("/me/teams" + path, json=body)                               # noqa: E731
mine = lambda verb, path, **body: boss.request(verb, f"/teams/{TID}{path}", params={"brain": B}, json=body)  # noqa: E731

who, r = told(lambda: me(AN, "", {"client_req_id": "r1", "name": "Nội dung", "business_team": UID, "brain": "Shop",
                                  "people": [HA, KHOA], "agents": ["viet-bai"]}))
TID = r.json()["team_id"]
check("made: its people, and the other manager of the team", who == [AN, HA, KHOA, VY], who)
check("made: the owner's open page hears of it too", {"type": "team_state", "team_id": TID} in TO_OWNER, TO_OWNER)
accounts.set_status(KHOA, accounts.LOCKED)
TO_OWNER.clear()
who, _ = told(lambda: me(AN, f"/{TID}/update", {"name": "Nội dung mới"}))
check("a new name: the owner's page as well", {"type": "team_state", "team_id": TID} in TO_OWNER, TO_OWNER)
check("a new name: nobody whose account is locked", who == [AN, HA, VY], who)
who, _ = told(lambda: me(AN, f"/{TID}/people", {"add": [TU], "remove": [HA]}))
check("who came, and who was taken out", who == [AN, HA, TU, VY], who)
who, _ = told(lambda: me(AN, f"/{TID}/people", {"add": [TU]}))
check("nothing changed: nobody is told", who == [], who)
who, _ = told(lambda: me(AN, f"/{TID}/agents", {"add": ["kiem-tra"], "remove": []}))
check("assistants, and who is out hears no more", who == [AN, TU, VY], who)
who, _ = told(lambda: me(AN, f"/{TID}/update", {"archived": True}))
check("archived", who == [AN, TU, VY], who)
who, _ = told(lambda: mine("PATCH", "", status="active"))
check("the owner opens it again", who == [AN, TU, VY], who)
who, _ = told(lambda: mine("PATCH", "", tags=["a"]))
check("the owner's tags are the owner's", who == [], who)
who, _ = told(lambda: mine("POST", "/people", user_id=HA))
check("the owner adds somebody", who == [AN, HA, TU, VY], who)
who, _ = told(lambda: mine("DELETE", f"/people/{HA}"))
check("the owner takes somebody out", who == [AN, HA, TU, VY], who)
key = next(m["agent_key"] for m in api.teams().members(TID) if m["slug_at_join"] == "kiem-tra")
who, _ = told(lambda: mine("DELETE", f"/members/{key}"))
check("the owner takes an assistant out", who == [AN, TU, VY], who)
who, _ = told(lambda: mine("POST", "/members", slug="kiem-tra"))
check("the owner puts one in", who == [AN, TU, VY], who)
who, _ = told(lambda: boss.post("/agents/delete", data={"brain": B, "slug": "kiem-tra"}))
check("an assistant is deleted from the brain", who == [AN, TU, VY], who)
plugin("person", id=TU, teams=[])
who, _ = told(lambda: me(AN, f"/{TID}/update", {"name": "Nội dung"}))
check("somebody who left the team and may not enter: no", who == [AN, VY], who)
plugin("person", id=TU, teams=[KD])
who, _ = told(lambda: mine("POST", "/business-team", detach=True))
check("taken off its team: the manager outside loses it, and is told", who == [AN, TU, VY], who)
who, _ = told(lambda: mine("PATCH", "", name="Của chủ"))
check("a group of the owner's: only who is in it", who == [AN, TU], who)
told(lambda: mine("PATCH", "", status="archived"))          # its frames must not fall into the next check
who, _ = told(lambda: mine("DELETE", ""))
check("deleted for good: who was in it", who == [AN, TU], who)
TID = me(AN, "", {"client_req_id": "r2", "name": "Hai", "business_team": UID, "brain": "Shop"}).json()["team_id"]


def unreadable():
    raise OSError("locked")


real, accounts.listed = accounts.listed, unreadable
r = mine("POST", "/business-team", detach=True)
accounts.listed = real
check("the change is made when it cannot be told whom to tell", r.status_code == 200
      and not api.teams().get(TID)["business_team"], r.text)
TID = None
check("the frame says which group and nothing more", BARE and all(set(f) == {"type", "team_id"}
                                                                  for f in BARE), BARE[:3])
check("the owner's pages get no new kind of frame", TO_OWNER and not any(f.get("type") == "team_changed" for f in TO_OWNER))

print("\nALL OK" if not _fails else f"\n{len(_fails)} FAILED: {_fails}")
sys.stdout.flush()
main.os._exit(1 if _fails else 0)
