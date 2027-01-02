"""ThinkOS Business: a person leaves and their work goes to the owner, over HTTP with a real session of each role.

    python tests/run.py business_offboard      (no network, no vendor sign-in)

1. Only the owner, only somebody who is there, with the rev of now.
2. What a person has, before the press.
3. The order, and what it leaves: everything the owner's, nothing running, the private brain the owner's only.
4. Something left: it stops, the account stays locked; pressed again it goes on from what is true then.
5. A step that fails later: the same answer, still locked out, pressed again it finishes.
6. Nothing gives rights back to somebody who is just leaving. An id used again gets nothing old.
7. The core removes a person's own AI sign-ins on every removal, also with no plugin asked.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import asyncio
import json
import sys
import threading
from types import SimpleNamespace

import _business            # noqa: E402

env = _business.boot()
accounts, store, config, access, main = env.accounts, env.store, env.config, env.access, env.main

import account_agents       # noqa: E402
import ai_accounts          # noqa: E402
import handover             # noqa: E402
import invites              # noqa: E402
import own_sub_brain        # noqa: E402
import plan_accounts        # noqa: E402
import security_log         # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(detail)[:600]}]" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


PAGE = "/ext/thinkos-business/"
SHOP = env.brains / "Shop"
for brain in ("Cong-ty", "Shop"):
    (env.brains / brain / "Javis").mkdir(parents=True)


def call(uid, route, body=None):
    browser = env.client(uid)
    return (browser.get(PAGE + route) if body is None
            else browser.post(PAGE + route, json={"rev": store.read()["rev"], **body}))


def code(r):
    return r.status_code, r.json().get("code")


def lines():
    return [(e.get("user"), e.get("detail")) for e in reversed(security_log.recent(500, {"people_changed"}))]


# The reminder store is written on the server's loop: one runs beside the test, as the server's does.
loop = asyncio.new_event_loop()
threading.Thread(target=loop.run_forever, daemon=True).start()
main._MAIN_LOOP[0] = loop
rf, lf, tasks = main.reminders_feature, main.loop_feature, main.tasks_feature.store

call("", "api/setup", {"company_brain": "Cong-ty"})
KD = call("", "api/team", {"name": "Kinh doanh"}).json()["id"]


def invite(uid, by="", joined=True, **more):
    r = call(by, "api/invite", {"id": uid, "name": "Tên " + uid, "teams": [KD], **more})
    assert r.status_code == 200, r.text
    if joined:
        accounts.set_password(uid, "matkhau-chung-1")
    return r.json()


def sign_in(uid, account):
    """A Claude plan `uid` signed in to, as the end of a sign-in on the Models page writes it."""
    folder = plan_accounts.home("anthropic-cli", account)
    plan_accounts.save_claude_token(folder, "sk-ant-oat01-" + "Own1_-" * 15 + "AAAA")
    with config._SETTINGS_LOCK:
        cfg = config.read_settings()
        ai_accounts.put(cfg["model"], "anthropic-cli", account, uid)
        plan_accounts.add(cfg["model"], "anthropic-cli", account, "Gói của " + uid)
        config.write_settings(cfg)
    got = ai_accounts.signed_in("anthropic-cli", account, uid, {}, new=True)
    return got["ok"], folder


def held_by(uid):
    table = config.read_settings()["model"].get(ai_accounts.HOLDERS) or {}
    return sorted(k for k, v in table.items() if v["holder"] == uid)


def work(uid, running=True):
    """An agent, a loop, a reminder and a job of this person; the job is running now."""
    since = accounts.since(uid)
    account_agents.record_author("Shop", "agent", "ban-hang", uid)
    lf.save_loop(str(SHOP), {"name": "Đọc tin", "slug": "doc-tin", "enabled": True, "goal": "g", "interval_min": 120,
                             "mode": "auto", "owner_chat": "web:s", "body": "b", "account": uid, "account_since": since})
    asyncio.run_coroutine_threadsafe(asyncio.to_thread(lambda: None), loop).result()
    rf._create(str(SHOP), "Gọi khách", delay_min=60, mode="task", label="Gọi khách", allow_no_channel=True,
               user_id=uid, user_since=since)
    job = tasks.enqueue(str(SHOP), "Báo cáo tuần", "x", status="ready", user_id=uid, dedupe_title=False)
    if running:
        tasks._db.execute("UPDATE tasks SET status='running', claimed_by='w1', claim_expires_at=1 WHERE id=?", (job,))
        tasks._db.commit()
    return job


def stops(job):
    """The running job ends: the store then moves it, as it does in the server."""
    tasks._db.execute("UPDATE tasks SET status='ready', claimed_by='' WHERE id=?", (job,))
    tasks._db.commit()


invite("ql", role="manager")
call("", "api/team", {"id": KD, "managers": ["ql"]})
invite("tv")
BRAIN = own_sub_brain.find("tv")[0]["folder"]
ok, FOLDER = sign_in("tv", "acc_tv1")
check("a member's own sign-in", ok and held_by("tv") == ["anthropic-cli|acc_tv1"], held_by("tv"))
JOB = work("tv")

# ---- 1. who ----
real_allowed = access.allowed
access.allowed = lambda *_a, **_k: True
for uid in ("ql", "tv"):
    check(f"{uid} may not", call(uid, "api/offboard", {"id": "tv"}).status_code == 403
          and call(uid, "api/owned?id=tv").status_code == 403)
access.allowed = real_allowed
for uid in ("owner", "admin", "khong-co", "", None, 5, "TV"):
    check(f"{uid!r}: nobody to let go", code(call("", "api/offboard", {"id": uid})) == (404, "unknown_person"))
check("owned: the same", [code(call("", "api/owned?id=" + u)) for u in ("owner", "khong-co", "")]
      == [(404, "unknown_person")] * 3 and code(call("", "api/owned")) == (404, "unknown_person"))
check("a stale rev", code(call("", "api/offboard", {"id": "tv", "rev": 1})) == (409, "stale"))
check("nobody was touched", accounts.get("tv")["status"] == "active")

# ---- 2. before the press ----
o = call("", "api/owned?id=tv").json()
check("what a person has, by kind", o.get("ok") and {k: v["titles"] for k, v in o["items"].items()} == {
    "agents": ["ban-hang"], "workflows": [], "loops": ["Đọc tin"], "reminders": ["Gọi khách"], "tasks": ["Báo cáo tuần"]}
      and o["items"]["tasks"]["count"] == 1 and o["running"] == ["Báo cáo tuần"], o)
check("... AI accounts by label, the private brain, what stays", o["ai_accounts"] == [
    {"provider": "anthropic-cli", "account": "acc_tv1", "label": "Gói của tv"}]
      and [b["folder"] for b in o["private_brains"]] == [BRAIN] and o["unsupported"] == ["inbox_chats"]
      and o["unreadable"] == [] and "sk-ant" not in json.dumps(o), o)

real_status = accounts.set_status


def no_room(*_a, **_k):
    raise OSError("no room")


accounts.set_status = no_room
r = call("", "api/offboard", {"id": "tv"})
accounts.set_status = real_status
check("no lock: nothing is done, and it does not say they are out", code(r) == (500, "failed") and r.json()["done"] == []
      and r.json()["stopped_at"] == "lock" and accounts.get("tv")["status"] == "active" and len(tasks.owned_tasks("tv")) == 1,
      r.text)

# the mark cannot be written: the lock stands, also over a lock of a manager
call("ql", "api/lock", {"id": "tv"})
real_change = store.change
store.change = no_room
r = call("", "api/offboard", {"id": "tv"})
store.change = real_change
check("no mark: locked, and stopped", code(r) == (409, "not_finished") and r.json()["stopped_at"] == "lock"
      and r.json()["left"] == {} and accounts.get("tv")["status"] == "locked" and len(tasks.owned_tasks("tv")) == 1, r.text)
check("... a manager cannot open it, though they had locked it", call("ql", "api/unlock", {"id": "tv"}).status_code == 403
      and accounts.get("tv")["status"] == "locked")
call("", "api/unlock", {"id": "tv"})

# ---- 4. something left ----
at = len(lines())
r = call("", "api/offboard", {"id": "tv"})
d = r.json()
check("a running job: it stops there", code(r) == (409, "still_running") and d["ok"] is False and d["done"] == ["lock"]
      and d["left"] == {"tasks": ["Báo cáo tuần"]} and d["rev"] == store.read()["rev"], r.text)
check("... still locked, account, record and sign-in kept", accounts.get("tv")["status"] == "locked"
      and "tv" in store.read()["people"] and held_by("tv") == ["anthropic-cli|acc_tv1"])
check("... and logged", lines()[at:] == [("owner", "offboard person:tv stopped at hand_over")], lines()[at:])


def manager_tries(where):
    got = [call("ql", "api/" + what, {"id": "tv"}).status_code for what in ("unlock", "lock", "invite-again")]
    row = next(p for p in call("ql", "api/state").json()["people"] if p["id"] == "tv")
    check(f"{where}: a manager can do nothing with them", got == [403] * 3 and accounts.get("tv")["status"] == "locked"
          and not any(row["can"].values()) and row.get("leaving") is True and row.get("locked_by") == "owner", (got, row))


manager_tries("still running")
lp = lf.get_loop(str(SHOP), "doc-tin")
rem = [x for x in rf._load(str(SHOP))["reminders"] if x.get("label") == "Gọi khách"]
check("what could move is the owner's and does not run", lp["account"] == "" and lp["enabled"] is False
      and rem[0]["status"] == "paused" and not rem[0].get("user_id")
      and account_agents.authors_of("tv", "agent") == [], (lp, rem))

call("", "api/unlock", {"id": "tv"})
mine = next(p for p in call("", "api/state").json()["people"] if p["id"] == "tv")
check("the owner's unlock takes the mark away", accounts.get("tv")["status"] == "active" and mine.get("leaving") is False
      and mine.get("locked_by", 0) is None and call("ql", "api/lock", {"id": "tv"}).status_code == 200, mine)
# locked by a manager first, let go after
call("", "api/offboard", {"id": "tv"})
manager_tries("locked by a manager before")
real_owned, real_over = handover.owned, handover.hand_over
handover.hand_over = lambda *a, **k: {**real_over(*a, **k), "errors": {"loops": "cannot be read"}}
stops(JOB)
r = call("", "api/offboard", {"id": "tv"})
handover.hand_over = real_over
check("a store that cannot be read: it stops too, without guessing", code(r) == (409, "work_left")
      and r.json()["left"] == {"loops": []} and r.json()["done"] == ["lock"] and accounts.get("tv") is not None, r.text)

# ---- 5. a later step fails ----
real_remove_ai = ai_accounts.remove
ai_accounts.remove = lambda *_a: False
r = call("", "api/offboard", {"id": "tv"})
ai_accounts.remove = real_remove_ai
check("an AI account that stays: stopped, named, still locked", code(r) == (409, "not_finished")
      and r.json()["left"] == {"ai_accounts": ["Gói của tv"]} and r.json()["done"] == ["lock", "hand_over"]
      and accounts.get("tv")["status"] == "locked", r.text)
steps, real_remove, real_change = [], accounts.remove, store.change


def fails(*_a, **_k):
    raise OSError("no room")


accounts.remove = fails
r = call("", "api/offboard", {"id": "tv"})
accounts.remove = real_remove
manager_tries("not finished")
check("an account that cannot be removed", code(r) == (409, "not_finished") and r.json()["left"] == {"account": ["Tên tv"]}
      and r.json()["done"] == ["lock", "hand_over", "ai_accounts"] and not FOLDER.exists(), r.text)
store.change = fails
r = call("", "api/offboard", {"id": "tv"})
store.change = real_change
check("a record that cannot be written", code(r) == (409, "not_finished") and r.json()["left"] == {"record": ["tv"]}
      and accounts.get("tv") is None and "tv" in store.read()["people"], r.text)
s = call("", "api/state").json()
check("somebody whose account is gone and whose record is not is still on the owner's page", s["leftovers"] == [{"id": "tv"}]
      and "tv" not in [p["id"] for p in s["people"]], s.get("leftovers"))
check("... and a manager is not told", "leftovers" not in call("ql", "api/state").json())
r = call("", "api/offboard", {"id": "tv"})
check("pressed again it goes on, with no account left", r.status_code == 200 and r.json()["ok"]
      and "tv" not in store.read()["people"], r.text)
check("... and then nothing is left over", call("", "api/state").json()["leftovers"] == [])
check("... and then there is nobody", code(call("", "api/offboard", {"id": "tv"})) == (404, "unknown_person"))
whose = tasks._db.execute("SELECT user_id, status FROM tasks WHERE id=?", (JOB,)).fetchone()
check("the job that had run is the owner's and waits for them", not whose["user_id"] and whose["status"] == "blocked",
      tuple(whose))

# ---- 3. all at once, in order ----
invite("hai")
B2 = own_sub_brain.find("hai")[0]["folder"]
sign_in("hai", "acc_hai")
work("hai", running=False)
spied = {"lock": (accounts, "set_status"), "hand_over": (handover, "hand_over"), "ai_accounts": (ai_accounts, "remove"),
         "remove": (accounts, "remove")}
kept = {name: getattr(*where) for name, where in spied.items()}
for name, (module, attr) in spied.items():
    setattr(module, attr, lambda *a, _n=name, **k: steps.append(_n) or kept[_n](*a, **k))
at = len(lines())
r = call("", "api/offboard", {"id": "hai"})
for name, (module, attr) in spied.items():
    setattr(module, attr, kept[name])
check("order", list(dict.fromkeys(steps)) == ["lock", "hand_over", "ai_accounts", "remove"], steps)
d = r.json()
check("the answer", r.status_code == 200 and d["ok"] and d["done"] == ["lock", "hand_over", "ai_accounts", "remove"]
      and d["left"] == {} and d["unsupported"] == ["inbox_chats"] and [b["folder"] for b in d["private_brains"]] == [B2]
      and d["rev"] == store.read()["rev"], r.text)
check("one line for all of it", lines()[at:] == [("owner", "offboard person:hai")], lines()[at:])
check("no account, no record, no sign-in", accounts.get("hai") is None and "hai" not in store.read()["people"]
      and held_by("hai") == [])
for folder in (BRAIN, B2):
    check(f"the private brain {folder} stays, the owner's only", (env.brains / folder).is_dir()
          and not access.brain_allowed("ql", folder) and access.brain_allowed("owner", folder))

# ---- a manager's lock, and the accounts cannot be written when the owner lets them go ----
invite("kho")
check("locked by a manager", call("ql", "api/lock", {"id": "kho"}).json().get("locked_by") == "manager")
real_status = accounts.set_status
accounts.set_status = fails
r = call("", "api/offboard", {"id": "kho"})
check("the lock cannot be made anew: it stops there", code(r) == (409, "not_finished") and r.json()["stopped_at"] == "lock"
      and r.json()["done"] == [], r.text)
accounts.set_status = real_status
row = next(p for p in call("", "api/state").json()["people"] if p["id"] == "kho")
check("... with the leaving written down, so the manager cannot open it", row["leaving"] is True
      and call("ql", "api/unlock", {"id": "kho"}).status_code == 403 and accounts.get("kho")["status"] == "locked", row)
call("", "api/unlock", {"id": "kho"})
accounts.set_status = fails
r = call("", "api/offboard", {"id": "kho"})
accounts.set_status = real_status
row = next(p for p in call("", "api/state").json()["people"] if p["id"] == "kho")
check("an open account that cannot be locked is not called leaving", code(r) == (500, "failed") and row["leaving"] is False
      and row["status"] == "active", (r.text, row))
check("... pressed again it goes through", call("", "api/offboard", {"id": "kho"}).status_code == 200)

# ---- a manager leaves ----
held = invite("cho", by="ql", joined=False)
check("a manager holds a link", invites.pending("cho") is not None)
real_revoke = invites.revoke
invites.revoke = no_room
r = call("", "api/offboard", {"id": "ql"})
invites.revoke = real_revoke
check("locked, but a link they hold cannot be ended: not finished, never 'not done'", code(r) == (409, "not_finished")
      and r.json()["stopped_at"] == "lock" and accounts.get("ql")["status"] == "locked", r.text)
r = call("", "api/offboard", {"id": "ql"})
check("a manager leaves: out of the team's managers, their links end", r.status_code == 200 and r.json()["links_ended"] == ["cho"]
      and "ql" not in json.dumps(call("", "api/state").json()["teams"]) and invites.pending("cho") is None
      and "ql" not in json.dumps(_business.part("store").plain(store.read())), r.text)

invite("ql3", role="manager")
call("", "api/team", {"id": KD, "managers": ["ql3"]})
invite("cho3", by="ql3", joined=False)
accounts.remove("ql3")
check("an account gone some other way leaves the link it held", invites.pending("cho3") is not None)
r = call("", "api/offboard", {"id": "ql3"})
check("... letting it go ends that link", r.status_code == 200 and r.json()["links_ended"] == ["cho3"]
      and invites.pending("cho3") is None, r.text)

# ---- 6. rights at the same moment, and an id used again ----
invite("di")
at_it, go_on = threading.Event(), threading.Event()


def slow(*a, **k):
    at_it.set()
    go_on.wait(20)
    return real_over(*a, **k)


handover.hand_over = slow
answer = SimpleNamespace(r=None)
press = threading.Thread(target=lambda: setattr(answer, "r", call("", "api/offboard", {"id": "di"})))
press.start()
at_it.wait(20)
got = {route: code(call("", route, body)) for route, body in (
    ("api/unlock", {"id": "di"}), ("api/person", {"id": "di", "role": "manager"}), ("api/invite", {"id": "di", "name": "x"}),
    ("api/invite-again", {"id": "di"}), ("api/reset-password", {"id": "di"}), ("api/offboard", {"id": "di"}),
    ("api/team", {"id": KD, "managers": ["di"]}))}
refused = call("cho", "api/unlock", {"id": "di"}).status_code
looked = []
look = threading.Thread(target=lambda: looked.append(call("", "api/state")))
look.start()
look.join(8)
check("the page does not wait for it", bool(looked) and looked[0].status_code == 200
      and next(p for p in looked[0].json()["people"] if p["id"] == "di").get("leaving") is True, looked and looked[0].text[:300])
ok_in_flight = sign_in("di", "acc_late")[0]
go_on.set()
press.join(30)
handover.hand_over = real_over
check("nothing gives rights to somebody who is leaving", set(got.values()) == {(409, "leaving")}, got)
check("... and nobody else learns of it", refused in (401, 403))
check("... a sign-in that ends just then is not kept", ok_in_flight is False and held_by("di") == [], held_by("di"))
check("... and the leaving goes through", answer.r.status_code == 200 and accounts.get("di") is None, answer.r.text)
invite("tv", teams=[])
row = store.read()["people"]["tv"]
check("the same id again gets nothing old", list(row["teams"]) == [] and dict(row["grants"]) == {} and row["joined"] is False
      and not access.brain_allowed("tv", BRAIN) and [b["folder"] for b in own_sub_brain.find("tv")] != [BRAIN]
      and not ai_accounts.keep(config.read_settings()["model"], "anthropic-cli", [{"id": "acc_tv1"}], "tv"))

# ---- 7. the core alone ----
invite("mot")
ok, folder = sign_in("mot", "acc_mot")
told = []
hooks = dict(ai_accounts._hooks)
ai_accounts._hooks["removed"] = lambda *a: told.append(a[:2])
accounts.remove("mot")
check("a removal by any way takes the person's own sign-ins", ok and held_by("mot") == [] and not folder.exists()
      and told == [("anthropic-cli", "acc_mot")], (held_by("mot"), told))
_business.turn(False)
invite_id = accounts.create("khong-app", "x")["id"]
with config._SETTINGS_LOCK:
    cfg = config.read_settings()
    plan_accounts.add(cfg["model"], "anthropic-cli", "acc_k", "")
    plan_accounts.add(cfg["model"], "anthropic-cli", "acc_chu", "")
    ai_accounts.put(cfg["model"], "anthropic-cli", "acc_k", invite_id)
    ai_accounts.put(cfg["model"], "anthropic-cli", "acc_chu", "owner")
    config.write_settings(cfg)
accounts.remove(invite_id)
left = [a["id"] for a in plan_accounts.accounts(config.read_settings()["model"], "anthropic-cli")]
check("... with the plugin off too, and the owner's stay", held_by(invite_id) == [] and "acc_k" not in left and "acc_chu" in left, left)

sign_in("sot-lai", "acc_sot")           # left by an account removed before the core did this
accounts.create("sot-lai", "x")
check("... nor does a new account get what an earlier one of its id left", held_by("sot-lai") == [])

loop.call_soon_threadsafe(loop.stop)
print()
if _fails:
    print(f"FAIL {len(_fails)}: " + ", ".join(_fails))
    sys.exit(1)
print("ALL OK")
