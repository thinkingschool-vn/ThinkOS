"""ThinkOS Business: teams, rights, limits and what the page is told, over HTTP with a real session of each role.

    python tests/run.py business_rights      (no network, no vendor sign-in)

1. The company brain: an existing main brain, nobody's private one.
2. Teams: an id made from the name that never changes, managers, deleting one.
3. Rights are checked as a whole: only what exists now is newly given, what is gone may stay or go.
4. Sharing a plan takes an explicit yes, and who said it is kept.
5. Limits.
6. What the owner sees, and how much less a manager sees.
7. What was given counts at the core's next question.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import json
import shutil
import sys

import _business            # noqa: E402

env = _business.boot()
accounts, store, config, access = env.accounts, env.store, env.config, env.access

import ai_accounts          # noqa: E402
import mcp_store            # noqa: E402
import model_routing        # noqa: E402
import own_sub_brain        # noqa: E402
import security_log         # noqa: E402
import sub_brain            # noqa: E402
import usage_store          # noqa: E402
import turn_context         # noqa: E402

env.main._routing_connected_ids = lambda cfg: ["openrouter", "anthropic-cli", "antigravity-cli"]
_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(detail)[:600]}]" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


PAGE = "/ext/thinkos-business/"
SECRET = "sk-or-v1-secretsecret01"
OUT = ""


def call(uid, route, body=None):
    global OUT
    browser = env.client(uid)
    r = (browser.get(PAGE + route) if body is None
         else browser.post(PAGE + route, json={"rev": store.read()["rev"], **body}))
    OUT += r.text
    return r


def code(r):
    return r.status_code, r.json().get("code")


def state(uid=""):
    return call(uid, "api/state").json()


def person(uid, who=""):
    return next((p for p in state(who)["people"] if p["id"] == uid), None)


for brain in ("Cong-ty", "Shop", "Kho", "Moi-hon"):
    (env.brains / brain / "Javis").mkdir(parents=True)
(env.brains / "Con-shop" / "Javis").mkdir(parents=True)
sub_brain.write_parent(env.brains / "Con-shop", "Shop")
(env.brains / ".an").mkdir()
accounts.create("rieng", "rieng")
PRIVATE = own_sub_brain.create("rieng", "Shop")["folder"]

KEY_FIELD = ai_accounts.API_CARDS["openrouter"]


def save_keys(items):
    with ai_accounts.saving() as box:
        with config._SETTINGS_LOCK:
            cfg = config.read_settings()
            model_routing.save_accounts(cfg["model"], "openrouter", items, KEY_FIELD)
            config.write_settings(cfg)
    ai_accounts.commit(box)


FIRST = {"id": "acc_aaaa", "label": "Chung", "enabled": True, "key": SECRET}
SECOND = {"id": "acc_bbbb", "label": "Khac", "enabled": True, "key": "sk-or-v1-secretsecret02"}
save_keys([FIRST, SECOND])


def account(name, provider="openrouter"):
    row = next(r for r in ai_accounts.listing() if (r["provider"], r["account"]) == (provider, name))
    return {k: row[k] for k in ("provider", "account", "added_at")}


A, B, PLAN = account("acc_aaaa"), account("acc_bbbb"), account("main", "anthropic-cli")
GOOGLE = {"provider": "antigravity-cli", "account": "main", "added_at": 5.0}
POS, err = mcp_store.add_connection("custom", {"label": "POS", "url": "http://x.example/mcp", "headers": {"k": SECRET}})
ADS, err = mcp_store.add_connection("custom", {"label": "Ads", "url": "http://x.example/mcp"})
HIDDEN, err = mcp_store.add_connection("custom", {"label": "Chu", "url": "http://x.example/mcp"})
mcp_store.set_owner_only(HIDDEN)
OF_SHOP, err = mcp_store.add_connection("custom", {"label": "Shop", "url": "http://x.example/mcp", "brains": ["Shop"]})

# ---- 1. the company brain ----
for bad in ("", "Gone", "Con-shop", PRIVATE, ".an", "../brains", "shop/", " Shop", None, ["Shop"]):
    r = call("", "api/setup", {"company_brain": bad})
    check(f"company brain {bad!r}: 400", code(r) == (400, "unknown_brain") and store.read()["company_brain"] == "", r.text)
s = state()
check("before the setup", s["company_brain"] is None and s["role"] == "owner" and s["teams"] == {})
r = call("", "api/setup", {"company_brain": "Shop"})
check("set", r.json().get("company_brain") == "Shop" and r.json().get("private_brains_elsewhere") == 0, r.text)
r = call("", "api/setup", {"company_brain": "Cong-ty"})
check("changed: private brains stay under the old one, and it says how many", r.json()["private_brains_elsewhere"] == 1, r.text)

# ---- 2. teams ----
ids = [call("", "api/team", {"name": n}).json().get("id") for n in
       ("Kinh doanh", "Đội Kỹ thuật 2", "Kinh doanh!", "person", "Default", "日本", "x" * 60)]
check("ids come from the names", ids[:6] == ["kinh-doanh", "doi-ky-thuat-2", "kinh-doanh-2", "person-2", "default-2", "team"]
      and len(ids[6]) <= 40, ids)
r = call("", "api/team", {"id": "kinh-doanh", "name": "Bán hàng"})
check("a new name keeps the id", r.json()["id"] == "kinh-doanh" and state()["teams"]["kinh-doanh"]["name"] == "Bán hàng")
for bad in ({}, {"name": ""}, {"name": 5}, {"name": "a\x00"}, {"name": "x", "managers": "ql"}, {"name": "x", "managers": ["tv"]},
            {"name": "x", "managers": ["khong"]}, {"name": "x", "extra": 1}, {"name": "x", "grants": []},
            {"id": None, "name": "x"}):
    r = call("", "api/team", bad)
    check(f"team {bad}: 400", r.status_code == 400, r.text)
check("a team that is not there: 404", code(call("", "api/team", {"id": "gone", "name": "x"})) == (404, "unknown_team")
      and code(call("", "api/team-delete", {"id": "gone"})) == (404, "unknown_team"))
for tid in ids[1:]:
    call("", "api/team-delete", {"id": tid})
call("", "api/team", {"id": "kinh-doanh", "name": "Kinh doanh"})
KD = "kinh-doanh"
ND = call("", "api/team", {"name": "Nội dung bí mật"}).json()["id"]
for uid, more in (("ql", {"role": "manager"}), ("tv", {"teams": [KD]}), ("hai", {"teams": [KD, ND]}), ("nd1", {"teams": [ND]})):
    r = call("", "api/invite", {"id": uid, "name": "Tên " + uid, **more})
    assert r.status_code == 200, r.text
    accounts.set_password(uid, "matkhau-chung-1")
r = call("", "api/team", {"id": KD, "managers": ["ql"]})
check("a manager is in the team they run", r.status_code == 200 and person("ql")["teams"] == [KD]
      and person("ql")["manages"] == [KD], r.text)
call("", "api/person", {"id": "ql", "teams": []})
check("out of the team, no manager of it", state()["teams"][KD]["managers"] == [])
call("", "api/team", {"id": KD, "managers": ["ql"]})
call("", "api/person", {"id": "ql", "role": "member"})
call("", "api/person", {"id": "ql", "role": "manager"})
check("a member and a manager again: no team comes back", state()["teams"][KD]["managers"] == [] and person("ql")["teams"] == [KD])
call("", "api/team", {"id": KD, "managers": ["ql"]})

# ---- 3. rights ----
GOOD = {"brains": {"Shop": "view", "Cong-ty": "edit"}, "connections": {POS: "safe"}, "ai_accounts": [A],
        "models": {"openrouter": ["m1", "m2"]}, "background": "reminder", "channels": ["telegram"]}
r = call("", "api/team", {"id": KD, "grants": GOOD})
given = state()["teams"][KD]["grants"]
check("given", r.status_code == 200 and {b: v["level"] for b, v in given["brains"].items()} == GOOD["brains"]
      and given["connections"][POS] == {"level": "safe", "label": "POS"} and given["models"] == GOOD["models"]
      and given["background"] == "reminder" and given["channels"] == ["telegram"], given)
check("an account by its name, with its exact sign-in", [{k: a[k] for k in A} for a in given["ai_accounts"]] == [A]
      and given["ai_accounts"][0]["label"] == "Chung" and given["ai_accounts"][0]["kind"] == "api", given)
bad = {}
for label, g in {
    "unknown brain": {"brains": {"Gone": "view"}}, "sub brain": {"brains": {"Con-shop": "view"}},
    "private brain": {"brains": {PRIVATE: "view"}}, "brain level": {"brains": {"Shop": "full"}},
    "brain level type": {"brains": {"Shop": True}}, "brains a list": {"brains": ["Shop"]},
    "unknown connection": {"connections": {"gone-id": "safe"}}, "connection level": {"connections": {POS: "view"}},
    "the owner's own connection": {"connections": {HIDDEN: "readonly"}},
    "one brain's connection": {"connections": {OF_SHOP: "readonly"}},
    "account of another sign-in": {"ai_accounts": [{**A, "added_at": A["added_at"] + 1}]},
    "account without a stamp": {"ai_accounts": [{"provider": "openrouter", "account": "acc_aaaa"}]},
    "account not there": {"ai_accounts": [{**A, "account": "acc_zzzz"}]},
    "account with more": {"ai_accounts": [{**A, "by": "me"}]}, "accounts a dict": {"ai_accounts": A},
    "antigravity": {"ai_accounts": [GOOGLE]},
    "models without an account": {"models": {"groq": ["m1"]}}, "models empty": {"ai_accounts": [A], "models": {"openrouter": []}},
    "model name empty": {"ai_accounts": [A], "models": {"openrouter": [" "]}},
    "model name type": {"ai_accounts": [A], "models": {"openrouter": [5]}},
    "models text": {"ai_accounts": [A], "models": {"openrouter": "m1"}},
    "background": {"background": "always"}, "background type": {"background": True}, "channel": {"channels": ["email"]},
    "channels text": {"channels": "zalo"}, "unknown key": {"admin": True}, "null": None,
}.items():
    bad[label] = [call("", "api/team", {"id": KD, "grants": g}).status_code, call("", "api/person", {"id": "tv", "grants": g}).status_code]
check("what is not understood or not there: 400, for a team and a person", {k: v for k, v in bad.items() if v != [400, 400]} == {},
      {k: v for k, v in bad.items() if v != [400, 400]})
check("... and nothing changed", state()["teams"][KD]["grants"] == given and not person("tv")["grants"]["brains"])
check("another role: 400", code(call("", "api/person", {"id": "tv", "role": "owner"})) == (400, "bad_role")
      and code(call("", "api/person", {"id": "tv", "teams": ["gone"]})) == (400, "unknown_team"))

mcp_store.delete_connection(POS)
s = state()
check("a right on a deleted connection is not there", POS not in s["teams"][KD]["grants"]["connections"])
r = call("", "api/team", {"id": KD, "grants": GOOD})
check("... and goes at the next edit", r.status_code == 200 and "connections" not in store.read()["teams"][KD]["grants"], r.text)
GOOD = {k: v for k, v in GOOD.items() if k != "connections"}
aside = env.state / "aside"
shutil.move(env.brains / "Shop", aside)
g = state()["teams"][KD]["grants"]["brains"]
check("a brain that is missing is shown so", g["Shop"] == {"level": "view", "label": "Shop", "missing": True}
      and "missing" not in g["Cong-ty"], g)
check("... may stay", call("", "api/team", {"id": KD, "grants": GOOD}).status_code == 200
      and store.read()["teams"][KD]["grants"]["brains"]["Shop"] == "view")
check("... not for more, nor somewhere else", call("", "api/team", {"id": KD, "grants": {"brains": {"Shop": "edit"}}}).status_code == 400
      and call("", "api/person", {"id": "tv", "grants": {"brains": {"Shop": "view"}}}).status_code == 400)
shutil.move(aside, env.brains / "Shop")

# an account that went away while nobody was told
store.change(lambda doc: {**doc, "teams": {**doc["teams"], ND: {**doc["teams"][ND], "grants": {
    "ai_accounts": [{**B, "added_at": 5.0}], "models": {"openrouter": ["m9"], "groq": ["m1"]}}}}})
g = state()["teams"][ND]["grants"]
check("an account that is gone is shown so", g["ai_accounts"][0].get("missing") is True, g)
r = call("", "api/team", {"id": ND, "grants": {"ai_accounts": [{**B, "added_at": 5.0}], "models": {"openrouter": ["m9"], "groq": ["m1"]}}})
check("... may stay, its models too; a list for no account goes", r.status_code == 200
      and dict(store.read()["teams"][ND]["grants"]["models"]).keys() == {"openrouter"}, r.text)
call("", "api/team", {"id": ND, "grants": {}})
check("everything taken away", store.read()["teams"][ND]["grants"] == {})

# ---- 4. a plan ----
SHARE = {"id": "tv", "grants": {"ai_accounts": [PLAN]}}
r = call("", "api/person", SHARE)
check("a plan needs a yes", code(r) == (400, "plan_needs_confirm") and not person("tv")["grants"]["ai_accounts"], r.text)
for no in (False, "true", 1, None):
    check(f"confirm_plan {no!r} is no yes", call("", "api/person", {**SHARE, "confirm_plan": no}).status_code == 400)
r = call("", "api/person", {**SHARE, "confirm_plan": True})
kept = store.read()["people"]["tv"]["grants"]["ai_accounts"][0]
check("with it, who and when are kept", r.status_code == 200 and kept["by"] == "owner" and kept["at"] > 1e9, dict(kept))
last = security_log.recent(1, {"people_changed"})[0]
check("... and logged", last["user"] == "owner" and "shares plan anthropic-cli|main" in last["detail"], last)
r = call("", "api/person", {**SHARE, "grants": {"ai_accounts": [PLAN, A]}})
check("a later edit does not ask again and keeps them", r.status_code == 200
      and store.read()["people"]["tv"]["grants"]["ai_accounts"][0]["at"] == kept["at"], r.text)
check("another place asks again", code(call("", "api/team", {"id": KD, "grants": SHARE["grants"]})) == (400, "plan_needs_confirm"))

# ---- 5. limits ----
for value in (0, 2, 0.5, 10000, "unlimited", None):
    r = [call("", "api/person", {"id": "tv", "spend_usd": value}), call("", "api/team", {"id": KD, "spend_usd": value})]
    check(f"limit {value!r}", [x.status_code for x in r] == [200, 200] and person("tv")["spend_usd"] == value, r[0].text)
for value in (-1, 10000.01, True, "1", "none", [], 10 ** 400):
    got = [call("", "api/person", {"id": "tv", "spend_usd": value}).status_code, call("", "api/team", {"id": KD, "spend_usd": value}).status_code,
           call("", "api/settings", {"default_spend_usd": value}).status_code]
    check(f"limit {str(value)[:12]!r}: 400", got == [400] * 3, got)
check("the common limit is never empty", call("", "api/settings", {"default_spend_usd": None}).status_code == 400
      and call("", "api/settings", {}).status_code == 400)
check("the common limit", call("", "api/settings", {"default_spend_usd": 4}).json()["default_spend_usd"] == 4
      and person("tv")["limit"] == 4 and access.spend_limit("tv") == 4.0)
call("", "api/team", {"id": KD, "spend_usd": 7})

# ---- 6. who sees what ----
call("", "api/person", {"id": "hai", "grants": {"brains": {"Kho": "edit"}}})
call("", "api/team", {"id": ND, "grants": {"brains": {"Kho": "view"}, "ai_accounts": [B]}})
token = turn_context.bind({"user_id": "hai"})
usage_store.record("deepseek", "deepseek-chat", 1_000_000, 0)
turn_context.reset(token)
s = state()
p = person("hai")
check("the owner sees what somebody spent and where a limit comes from", p["spent_today"] > 0 and p["limit"] == 7
      and p["sources"]["spend_usd"] == KD, p)
check("... and where each right comes from", p["sources"]["brains"]["Kho"] == {"person": "edit", ND: "view"}
      and p["sources"]["brains"]["Cong-ty"] == {"company": "view", KD: "edit"}, p["sources"])
check("... accounts without a record too", person("rieng")["record"] is False and p["record"] is True)
check("... the setup", s["company_brain"] == {"name": "Cong-ty", "label": "Cong-ty"} and s["default_spend_usd"] == 4
      and s["needs_password"] is False and s["ok"] and s["rev"] == store.read()["rev"], s)
m = state("ql")
text = json.dumps(m, ensure_ascii=False)
check("a manager sees their team and its people", m["role"] == "manager" and list(m["teams"]) == [KD]
      and sorted(x["id"] for x in m["people"]) == ["hai", "ql", "tv"], text)
check("... and its rights", "Shop" in m["teams"][KD]["grants"]["brains"]
      and [a["label"] for a in m["teams"][KD]["grants"]["ai_accounts"]] == ["Chung"])
check("... not another team, its people or rights", ND not in text and "bí mật" not in text and "nd1" not in text
      and "Khac" not in text and "Kho" not in text, text)
h = next(x for x in m["people"] if x["id"] == "hai")
check("... only that somebody has more from elsewhere", h["elsewhere"] is True and "grants" not in h and "sources" not in h
      and h["teams"] == [KD] and h["spent_today"] == p["spent_today"] and h["limit"] == 7, h)
t = next(x for x in m["people"] if x["id"] == "tv")
check("... and what they may do about them", t["can"] == {"lock": True, "unlock": False, "invite_again": False}
      and h["can"]["lock"] is False and next(x for x in m["people"] if x["id"] == "ql")["can"]["lock"] is False, t)
check("... nothing of the setup", set(m) == {"ok", "rev", "role", "ready", "people", "teams"}, sorted(m))

o = call("", "api/options").json()
check("options: main brains nobody owns", sorted(b["name"] for b in o["brains"]) == ["Cong-ty", "Kho", "Moi-hon", "Shop"], o["brains"])
check("options: connections that can be given", [c["id"] for c in o["connections"]] == [ADS], o["connections"])
check("options: AI accounts, never Antigravity", sorted((a["provider"], a["account"], a["kind"]) for a in o["ai_accounts"])
      == [("anthropic-cli", "main", "plan"), ("openrouter", "acc_aaaa", "api"), ("openrouter", "acc_bbbb", "api")], o["ai_accounts"])
check("options: the models of their cards", set(o["models"]) == {"anthropic-cli", "openrouter"}
      and o["models"]["anthropic-cli"], o["models"])
import account_spend         # noqa: E402

real_models = ai_accounts.MODELS
ai_accounts.MODELS = lambda p: {"openrouter": ["openai/gpt-4o-mini", "acme/no-price-1"], "anthropic-cli": ["opus", "acme-x"]}.get(p, [])
o2 = call("", "api/options").json()
ai_accounts.MODELS = real_models
check("options: which models have no price, by the check a turn goes through", o2.get("unpriced") == {"openrouter": ["acme/no-price-1"]}
      and account_spend.unpriced("openrouter", "acme/no-price-1"), o2.get("unpriced"))
check("options: an account goes back as it came", call("", "api/person", {"id": "nd1", "grants": {"ai_accounts": [
    {k: a[k] for k in ("provider", "account", "added_at")} for a in o["ai_accounts"] if a["kind"] == "api"]}}).status_code == 200)

# ---- brains by their names ----
import brain_label          # noqa: E402

brain_label.write(env.brains / "Shop", "Cửa hàng")
s, o = state(), call("", "api/options").json()
names = {b["name"]: b["label"] for b in o["brains"]}
check("a brain is shown by its name, its folder stays the id", names["Shop"] == "Cửa hàng" and "Cửa hàng" not in names
      and s["teams"][KD]["grants"]["brains"]["Shop"]["label"] == "Cửa hàng", names)
brain_label.write(env.brains / "Kho", "cửa HÀNG")
names = {b["name"]: b["label"] for b in call("", "api/options").json()["brains"]}
check("two with the same name: the folder says which", names["Shop"] == "Cửa hàng (Shop)" and names["Kho"] == "cửa HÀNG (Kho)", names)
brain_label.write(env.brains / "Cong-ty", "Công ty Mây")
check("the company brain too", state()["company_brain"]["label"] == "Công ty Mây", state()["company_brain"])
check("a name is never taken for a brain", code(call("", "api/setup", {"company_brain": "Công ty Mây"})) == (400, "unknown_brain"))

# ---- 7. at the core ----
check("the core sees it at once", access.brain_allowed("tv", "Shop") and not access.brain_writable("tv", "Shop")
      and access.brain_writable("tv", "Cong-ty") and not access.brain_allowed("tv", "Kho")
      and access.model_allowed("tv", "openrouter", "m1"))
call("", "api/person", {"id": "rieng", "teams": [KD]})
check("an account without a record gets one when the owner edits it", person("rieng")["record"] and person("rieng")["joined"]
      and access.brain_allowed("rieng", "Shop"))
r = call("", "api/team-delete", {"id": KD})
check("a team deleted: its people stay and lose what came from it", r.status_code == 200 and accounts.get("tv")
      and person("tv")["teams"] == [] and not access.brain_allowed("tv", "Shop") and access.brain_allowed("tv", "Cong-ty"), r.text)
check("... its manager is a manager without a team", person("ql")["role"] == "manager" and state("ql")["teams"] == {}
      and state("ql")["people"] == [])
check("no key was ever answered", SECRET not in OUT and "secretsecret" not in OUT)

print()
if _fails:
    print(f"FAIL {len(_fails)}: " + ", ".join(_fails))
    sys.exit(1)
print("ALL OK")
