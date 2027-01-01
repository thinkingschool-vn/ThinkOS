"""ThinkOS Business: AI accounts on the Models page, over HTTP with a real session of each role.

    python tests/run.py business_ai      (no network, no vendor sign-in)

1. ai.js and api/ai are for everybody with a record; nobody else.
2. The owner is told who uses each account; a person gets the accounts they may use and nothing about other people.
3. What a person may sign in to: three plans, never Antigravity.
4. A new sign-in of the owner's is shared with nobody.
5. A person removes their own sign-ins only, whatever they send.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import json
import sys

import _business            # noqa: E402

env = _business.boot()
accounts, store, config = env.accounts, env.store, env.config

import ai_accounts          # noqa: E402
import model_routing        # noqa: E402
import plan_accounts        # noqa: E402
import security_log         # noqa: E402

env.main._routing_connected_ids = lambda cfg: ["openrouter", "anthropic-cli", "antigravity-cli"]
_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(detail)[:600]}]" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


PAGE, CLAUDE, OUT = "/ext/thinkos-business/", "anthropic-cli", ""
SECRET, MAIL = "sk-or-v1-secretsecret01", "rieng@example.com"


def call(uid, route, body=None):
    global OUT
    browser = env.client(uid)
    r = browser.get(PAGE + route) if body is None else browser.post(PAGE + route, json=body)
    OUT += r.text
    return r


def sign_in(holder, account, label):
    """An extra Claude plan of this person, as after a sign-in on the Models page."""
    plan_accounts.home(CLAUDE, account).mkdir(parents=True, exist_ok=True)
    with config._SETTINGS_LOCK:
        cfg = config.read_settings()
        plan_accounts.add(cfg["model"], CLAUDE, account, label)
        ai_accounts.put(cfg["model"], CLAUDE, account, holder)
        config.write_settings(cfg)


def held_by(uid):
    return sorted(r["account"] for r in ai_accounts.listing() if r["holder"] == uid)


def key(provider, account):
    row = next(r for r in ai_accounts.listing() if (r["provider"], r["account"]) == (provider, account))
    return {k: row[k] for k in ("provider", "account", "added_at")}


with ai_accounts.saving() as box:
    with config._SETTINGS_LOCK:
        cfg = config.read_settings()
        model_routing.save_accounts(cfg["model"], "openrouter", [
            {"id": "acc_team", "label": "Key đội", "enabled": True, "key": SECRET},
            {"id": "acc_own", "label": "Key kín của chủ", "enabled": True, "key": SECRET + "2"}], ai_accounts.API_CARDS["openrouter"])
        config.write_settings(cfg)
ai_accounts.commit(box)
people = {}
for uid, name, role, teams in (("an", "An", "member", ["kd"]), ("binh", "Bình", "manager", ["kd"]), ("chi", "Chi", "member", []),
                               ("khoa", "Khoa", "member", ["kd"])):
    made = accounts.create(uid, name)
    people[uid] = {"since": made["created"], "joined": True, "role": role, "teams": teams, "grants": {}, "spend_usd": None}
accounts.create("la", "Người lạ")
accounts.set_status("khoa", accounts.LOCKED)
sign_in("owner", "acc_chu2", "Gói hai")
people["chi"]["grants"] = {"ai_accounts": [key(CLAUDE, "main")]}
store.change(lambda doc: {**doc, "people": people, "teams": {
    "kd": {"name": "Kinh doanh", "managers": ["binh"], "grants": {"ai_accounts": [key("openrouter", "acc_team")]}, "spend_usd": None}}})
sign_in("an", "acc_an", "Gói của An")
sign_in("chi", "acc_chi", "Gói của Chi")

# ---- 1. who ----
for route in ("ai.js", "api/ai"):
    got = {uid: call(uid, route).status_code for uid in ("", "an", "binh", "chi", "la", "khoa")}
    check(f"{route}: everybody with a record", [got[u] for u in ("", "an", "binh", "chi")] == [200] * 4
          and got["la"] == 403 and got["khoa"] in (401, 403), got)
r = call("an", "ai.js")
check("ai.js is a script, asked for again each time", r.headers["content-type"].startswith("text/javascript")
      and r.headers["cache-control"] == "no-cache" and "JBAI" in r.text, r.headers)
slot = env.client("an").get("/me/ai-accounts").json()
check("the core finds it", slot.get("on") is True and slot.get("script") == PAGE + "ai.js", slot)

# ---- 2. what each is told ----
mine = call("", "api/ai").json()
by = {a["key"]: a for a in mine["accounts"]}
check("the owner: who uses what, through which team", by["openrouter|acc_team"] == {
    "provider": "openrouter", "key": "openrouter|acc_team", "users": ["An", "Bình"], "teams": ["Kinh doanh"], "at": "#teams/kd"},
    by["openrouter|acc_team"])
check("... one person by name, without a locked one", by[f"{CLAUDE}|main"]["users"] == ["Chi"] and by[f"{CLAUDE}|main"]["teams"] == []
      and by[f"{CLAUDE}|main"]["at"] == "#people/chi", by[f"{CLAUDE}|main"])
check("... and whose a person's own is", by[f"{CLAUDE}|acc_an"]["of"] == "An" and by[f"{CLAUDE}|acc_an"]["users"] == [], by[f"{CLAUDE}|acc_an"])
check("a sign-in of the owner's nobody shared is used by nobody", by[f"{CLAUDE}|acc_chu2"]["users"] == []
      and by["openrouter|acc_own"]["users"] == [], by)
an = call("an", "api/ai")
check("a person: what they may use, theirs or not", sorted((a["key"], a["mine"], a.get("own_name") or a["name"]) for a in an.json()["accounts"])
      == [(f"{CLAUDE}|acc_an", True, "Gói của An"), ("openrouter|acc_team", False, "Key đội")], an.text)
check("... nobody else and no other account", not any(word in an.text for word in ("Bình", "Chi", "binh", "acc_chi", "kín", "acc_own",
                                                                                    "Kinh doanh", "users", "teams", "added_at")), an.text)
check("a manager gets no more than that", [a["key"] for a in call("binh", "api/ai").json()["accounts"]] == ["openrouter|acc_team"])

# ---- 3. what can be added ----
for uid in ("an", "binh", "chi"):
    d = call(uid, "api/ai").json()
    check(f"{uid} may sign in to three plans", d["supported"] is True and d["own_accounts"] is True
          and sorted(d["may_add"]) == ["anthropic-cli", "grok-cli", "openai-oauth"], d)
r = env.client("an").post("/plan-accounts/login-start", json={"provider": "antigravity-cli"})
check("the core refuses Antigravity to a person", r.status_code in (400, 403) and not r.json()["ok"], r.text)
store.change(lambda doc: {**doc, "people": {**doc["people"], "chi": {**people["chi"], "grants": {}}}})
check("a right taken away is gone", [a["key"] for a in call("chi", "api/ai").json()["accounts"]] == [f"{CLAUDE}|acc_chi"])

# ---- 4. a new sign-in of the owner's ----
sign_in("owner", "acc_moi", "Gói mới")
check("a new sign-in of the owner's is shared with nobody", next(a for a in call("", "api/ai").json()["accounts"]
      if a["key"] == f"{CLAUDE}|acc_moi")["users"] == [] and not any("acc_moi" in call(u, "api/ai").text for u in ("an", "binh", "chi")))

# ---- 5. removing ----
TRIES = {"somebody else's": {"provider": CLAUDE, "account": "acc_chi"}, "the owner's": {"provider": CLAUDE, "account": "acc_chu2"},
         "account 1": {"provider": CLAUDE, "account": "main"}, "a shared key": {"provider": "openrouter", "account": "acc_team"},
         "one that is not there": {"provider": CLAUDE, "account": "acc_zzz"}, "none": {}, "a list": {"provider": [CLAUDE], "account": ["acc_chi"]},
         "with a person named": {"provider": CLAUDE, "account": "acc_an", "id": "chi"}}
before = sorted((r["provider"], r["account"]) for r in ai_accounts.listing())
answers = {name: call("an", "api/ai-remove", body) for name, body in TRIES.items()}
check("only their own can be removed", all(r.status_code in (400, 404) for r in answers.values())
      and sorted((r["provider"], r["account"]) for r in ai_accounts.listing()) == before, {n: r.text for n, r in answers.items()})
check("... and the answer does not say whether somebody else's is there",
      answers["somebody else's"].text == answers["one that is not there"].text)
check("no record, or locked: refused", call("la", "api/ai-remove", {"provider": CLAUDE, "account": "acc_an"}).status_code == 403
      and call("khoa", "api/ai-remove", {"provider": CLAUDE, "account": "acc_an"}).status_code in (401, 403))
check("the owner removes on the card, not here", call("", "api/ai-remove", {"provider": CLAUDE, "account": "acc_an"}).status_code in (400, 404)
      and held_by("an") == ["acc_an"])
real = ai_accounts.remove
ai_accounts.remove = lambda *_a: False
r = call("an", "api/ai-remove", {"provider": CLAUDE, "account": "acc_an"})
ai_accounts.remove = real
check("one that cannot be removed: said, and still there", r.status_code == 500 and r.json()["code"] == "failed" and held_by("an") == ["acc_an"], r.text)
folder = plan_accounts.home(CLAUDE, "acc_an", create=False)
r = call("an", "api/ai-remove", {"provider": CLAUDE, "account": "acc_an"})
check("their own: gone from the machine", r.status_code == 200 and r.json()["ok"] and held_by("an") == [] and not folder.exists(), r.text)
lines = [(e.get("user"), e.get("detail")) for e in security_log.recent(50, {"people_changed"})]
check("one line in the security log", ("an", f"remove own sign-in {CLAUDE}|acc_an") in lines, lines)
check("no key and no e-mail was ever answered", SECRET not in OUT and "@" not in json.dumps(mine) and "@" not in an.text)

print("ALL OK" if not _fails else f"{len(_fails)} FAILED")
sys.exit(1 if _fails else 0)
