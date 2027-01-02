"""What the page of a group's people needs to lead somewhere: the brain its files are in, the group a notice is about, and
whose answer a list is.

    python tests/run.py group_links -v      (no network, no model)

The real app with the real plugin. 1. `brain` in GET /me/teams: for who is in the group and may open that brain now, the
id GET /me/brains gives them, and it opens a picture there. 2. A notice in the bell names its group only while they may enter
it, and only when the group is what the notice is filed under. 3. `you`: whose list it is.
4. One list asks once for each brain, one bell once for each group, and nothing of it is kept for the next. 5. The groups
cannot be read: the bell still shows its other notices.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import contextlib
import io
import sys
import traceback

import _business            # noqa: E402

env = _business.boot()
accounts, main = env.accounts, env.main

import inbox                # noqa: E402
from anyio.from_thread import start_blocking_portal  # noqa: E402

AN, HA, TU = "an", "ha", "tu"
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
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 40
for name in ("Shop", "Chung"):
    (env.brains / name / "agents").mkdir(parents=True)
    (env.brains / name / "Javis").mkdir()
(env.brains / "Shop" / "exports").mkdir()
(env.brains / "Shop" / "exports" / "a.png").write_bytes(PNG)
portal_cm = start_blocking_portal()
portal = portal_cm.__enter__()


def browser(uid=""):
    web = env.client(uid)
    web.portal = portal
    return web


boss = browser()
for uid, name in ((AN, "An"), (HA, "Hà"), (TU, "Tú")):
    accounts.create(uid, name)
WEB = {u: browser(u) for u in (AN, HA, TU)}


def plugin(route, **body):
    r = boss.post("/ext/thinkos-business/api/" + route, json={"rev": env.store.read()["rev"], **body})
    assert r.status_code == 200, (route, body, r.text)
    return r.json()


plugin("setup", company_brain="Chung")
plugin("person", id=AN, role="manager")
KD = plugin("team", name="Kinh doanh", managers=[AN], grants={"brains": {"Shop": "view"}})["id"]
for uid in (AN, HA, TU):
    plugin("person", id=uid, teams=[KD])
UID = env.store.read()["teams"][KD]["uid"]
api = main._TEAM_API


def post(uid, path, body):
    r = WEB[uid].post("/me/teams" + path, json=body)
    assert r.status_code == 200, (path, body, r.text)
    return r.json()


def groups(uid):
    return {g["team_id"]: g for g in WEB[uid].get("/me/teams").json()["teams"]}


TID = post(AN, "", {"client_req_id": "r1", "name": "Nội dung", "business_team": UID, "brain": "Shop", "people": [HA]})["team_id"]

# ═════ 1. the brain ═════
brains = {b["name"]: b["path"] for b in WEB[HA].get("/me/brains").json()["brains"]}
got = groups(HA)[TID].get("brain")
check("1. the group's brain, by the id they know it by", got and got == brains["Shop"], (got, brains))
r = WEB[HA].get("/files/raw", params={"brain": got or "", "path": "exports/a.png"})
check("1. a picture of it opens with that id", r.status_code == 200 and r.content == PNG, r.status_code)
post(HA, f"/{TID}/messages", {"text": "x", "client_msg_id": "m1"})
post(AN, f"/{TID}/people", {"add": [], "remove": [AN]})
row = groups(AN)[TID]
check("1. a manager outside gets none", row["inside"] is False and "brain" not in row, row)
real = api.deps.member_brain_id
api.deps.member_brain_id = lambda *_a: (_ for _ in ()).throw(OSError("LỜI RIÊNG"))
r = WEB[HA].get("/me/teams")
check("1. when it cannot be told, the list is there without it", r.status_code == 200
      and "brain" not in {g["team_id"]: g for g in r.json()["teams"]}[TID], r.text[:200])
api.deps.member_brain_id = real
check("1. asked in the person's own name", real("nobody", api.teams().get(TID)["brain_id"]) == "")

# ═════ 2. the bell ═════
def bell(uid):
    return {i["body"]: i.get("channel") for i in WEB[uid].get("/me/inbox").json()["items"]}


def notice(text, dedup, **more):
    inbox.add(text, **{"kind": "report", "source": "team", "group": "team", "user_id": HA, "dedup": dedup, **more})


notice("nhắc", f"team-mention:{TID}:41:{HA}")
notice("thêm", f"group-added:{TID}:{HA}:1.5")
notice("khác", f"group-made:{TID}")
notice("giả", f"x:team-mention:{TID}:41:{HA}")
notice("mất", "team-mention:tm_0000000000000000:1:ha")
notice("lạ", "team-mention:<b>:1:ha")
notice("nguồn", f"team-mention:{TID}:42:{HA}", source="loop")
notice("của Tú", f"team-mention:{TID}:43:{TU}", user_id=TU)
seen = bell(HA)
check("2. a notice about a group leads to it, a mention and being put in", seen["nhắc"] == seen["thêm"] == f"me-group:{TID}", seen)
check("2. any other notice does not", [seen[k] for k in ("khác", "giả", "mất", "lạ", "nguồn")] == [None] * 5, seen)
check("2. nor for somebody who is not in it", bell(TU)["của Tú"] is None, bell(TU))
plugin("person", id=HA, teams=[])
check("2. nor once they may not enter it any more", bell(HA)["nhắc"] is None, bell(HA))
plugin("person", id=HA, teams=[KD])
check("2. and again when they may", bell(HA)["nhắc"] == f"me-group:{TID}")

# ═════ 3. whose list ═════
check("3. the list says whose it is", [WEB[u].get("/me/teams").json().get("you") for u in (AN, HA)] == [AN, HA])

# ═════ 4. asked once in a request ═════
for n in range(4):
    post(AN, "", {"client_req_id": f"more{n}", "name": f"Nhóm {n}", "business_team": UID, "people": [HA],
                  "brain": "Shop" if n < 2 else "Chung"})
ASKED = {"brain": [], "enter": []}
real_enter = api.may_enter


def brain_id(uid, root):
    ASKED["brain"].append(root)
    return real(uid, root)


def may_enter(uid, team, row=None):
    ASKED["enter"].append((team or {}).get("team_id"))
    return real_enter(uid, team, row)


api.deps.member_brain_id, api.may_enter = brain_id, may_enter
rows = groups(HA)
check("4. five groups in two brains: each brain is asked about once", len(rows) == 5 and all(g.get("brain") for g in rows.values())
      and len(ASKED["brain"]) == len(set(ASKED["brain"])) == 2, ASKED["brain"])
groups(HA)
check("4. and again for the next list", len(ASKED["brain"]) == 4, ASKED["brain"])
for n in range(20):
    notice(f"lần {n}", f"team-mention:{TID}:{100 + n}:{HA}")
ASKED["enter"].clear()
seen = bell(HA)
check("4. many notices of one group: it is asked about once", sum(v == f"me-group:{TID}" for v in seen.values()) >= 22
      and ASKED["enter"].count(TID) == 1, ASKED["enter"])
bell(HA)
check("4. and again for the next bell", ASKED["enter"].count(TID) == 2, ASKED["enter"])
api.deps.member_brain_id = real
del api.may_enter

# ═════ 5. the groups cannot be read ═════
def broken():
    raise OSError("LỜI RIÊNG")


log = io.StringIO()
api.teams = broken
with contextlib.redirect_stderr(log):
    r = WEB[HA].get("/me/inbox")
del api.teams
check("5. the bell is there, without the way to the group", r.status_code == 200 and len(r.json()["items"]) > 20
      and not any("me-group" in str(i.get("channel")) for i in r.json()["items"]), (r.status_code, r.text[:200]))
check("5. the log has the class of the error, a line for a group and not for a notice, and not its words", 0 < log.getvalue().count("OSError") < 10 and "RIÊNG" not in log.getvalue(), log.getvalue()[:300])
check("5. and the way is back with the groups", bell(HA)["nhắc"] == f"me-group:{TID}")

portal_cm.__exit__(None, None, None)
print("\nALL OK" if not _fails else f"\n{len(_fails)} FAILED: {_fails}")
sys.stdout.flush()
main.os._exit(1 if _fails else 0)
