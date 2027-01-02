"""ThinkOS Business: its answers to the permission questions, asked through the core's own functions.

    python tests/run.py business_provider      (no network, no vendor sign-in)

1. Right after a start, with the plugin not loaded yet, a staff session works at once. Turned off, every account but
   the owner's is closed at the next request; turned on again, open again.
2. Every question of the design's table, for a manager, a member, a locked account, an account without a record and one
   whose id was used before.
3. AI accounts: only the exact sign-in that was granted, only the owner's, never Antigravity; a person's own.
4. Changes count at the next question; deleted brains and removed AI accounts take their grants with them.
5. A broken store closes everything and says so once.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import asyncio
import contextlib
import io
import json
import sys
import threading
import time

import _business            # noqa: E402

env = _business.boot()
access, accounts, store, main = env.access, env.accounts, env.store, env.main

import ai_accounts          # noqa: E402
import identity             # noqa: E402
import made_by              # noqa: E402
import model_routing        # noqa: E402
import own_sub_brain        # noqa: E402
import plan_accounts        # noqa: E402
import plugins_host         # noqa: E402

main._routing_connected_ids = lambda cfg: ["openrouter", "groq", "anthropic-cli"]    # no vendor CLI in a test
_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


for brain in ("Cong-ty", "Shop", "Kho", "Rieng-chu"):
    (env.brains / brain / "Javis").mkdir(parents=True)
STAFF = ("quan-ly", "tv", "bi-khoa", "nguoi-la", "ma-cu")
for uid in STAFF:
    accounts.create(uid, uid)
accounts.set_password("tv", "matkhau-tv-1")

# ---- the owner's AI accounts, as the Models page saves them ----
KEY_FIELD = ai_accounts.API_CARDS["openrouter"]


def save_keys(items):
    with ai_accounts.saving() as box:
        with env.config._SETTINGS_LOCK:
            cfg = env.config.read_settings()
            model_routing.save_accounts(cfg["model"], "openrouter", items, KEY_FIELD)
            env.config.write_settings(cfg)
    ai_accounts.commit(box)


FIRST = {"id": "acc_aaaa", "label": "Chung", "enabled": True, "key": "sk-or-v1-aaaaaaaaaaaa"}
SECOND = {"id": "acc_bbbb", "label": "Khac", "enabled": True, "key": "sk-or-v1-bbbbbbbbbbbb"}
save_keys([FIRST, SECOND])


def added_at(account, provider="openrouter"):
    return next((r["added_at"] for r in ai_accounts.listing() if (r["provider"], r["account"]) == (provider, account)), None)


T = added_at("acc_aaaa")


def person(uid, **more):
    return {"since": accounts.since(uid), "joined": True, "role": "member", "teams": ["kd"], "grants": {},
            "spend_usd": None, **more}


def register(doc):
    """The register every check starts from. Its numbers went through JSON and back, as in real use."""
    return {**doc, "company_brain": "Cong-ty", "default_spend_usd": 1.0, "people": {
        "quan-ly": person("quan-ly", role="manager", spend_usd="unlimited"),
        "tv": person("tv"), "bi-khoa": person("bi-khoa", role="manager"),
        "ma-cu": person("ma-cu", role="manager", since=accounts.since("ma-cu") - 5)},
        "teams": {"kd": {"name": "Kinh doanh", "managers": ["quan-ly"], "spend_usd": 2, "grants": {
            "brains": {"Shop": "view", "Kho": "edit"}, "connections": {"pos": "safe"}, "background": "reminder",
            "channels": ["telegram"], "models": {"openrouter": ["m1"]},
            "ai_accounts": [{"provider": "openrouter", "account": "acc_aaaa", "added_at": T},
                            {"provider": "antigravity-cli", "account": "main", "added_at": T}]}}}}


store.change(register)
accounts.set_status("bi-khoa", accounts.LOCKED)

# ---- 1. a cold start, off and on ----
store.change(lambda doc: {**doc, "teams": {**doc["teams"], "old": {"grants": {"brains": {"Da-xoa": "view"}}}}})
check("no start-up hook ran and nothing was asked", access.provider_name() == "")
made_by.brain_deleted("Da-xoa")
check("a brain deleted before the plugin is loaded is heard of", store.read()["teams"]["old"]["grants"]["brains"] == {})
store.change(register)
plugins_host.unload(_business.SLUG)
access.clear_provider()
plugins_host.invalidate()
ME = "/me/brains"
check("nothing has asked yet: the plugin is not loaded", access.provider_name() == "")
browser = env.client()
r = browser.post("/auth/login", data={"username": "tv", "password": "matkhau-tv-1"})
check("a member signs in right after a start", r.status_code == 200 and r.json().get("ok"), (r.status_code, r.text))
r = browser.get(ME)
check("... and works at once", r.status_code == 200, (r.status_code, r.text))
check("the plugin answers, and declared exactly its kinds", access.provider_name() == _business.SLUG
      and access.provider_kinds() == {"background", "spend", "agent", "ai_account", "model_limit", "team_chat"})
check("it runs AI accounts for staff", ai_accounts.ready())
check("the page gives the brains the member may open",
      {b["name"] for b in r.json().get("brains", [])} == {"Cong-ty", "Shop", "Kho"}, r.text)


def socket_open(user_id):
    """Whether the chat socket stays open for this account."""
    from starlette.websockets import WebSocketDisconnect
    try:
        with env.client(user_id).websocket_connect("/ws", headers=_business.LOCAL):
            return True
    except WebSocketDisconnect:
        return False


check("the chat socket opens for a member, not for a stranger", socket_open("tv") and not socket_open("nguoi-la"))
_business.turn(False)
check("turned off: every account is closed at the next request", browser.get(ME).status_code == 403
      and not any(access.account_open(u) for u in STAFF) and not access.brain_allowed("tv", "Cong-ty"))
check("... and its hooks are gone", not ai_accounts.ready() and _business.SLUG not in made_by._LISTENERS)
check("the owner goes on", env.client("").get("/brains").status_code == 200)
_business.turn(True)
check("turned on again: open again", browser.get(ME).status_code == 200 and access.brain_allowed("tv", "Cong-ty"))


# ---- 2. the table ----
def who(uid):
    return identity.user(uid, "session")


def route(uid, path, method="GET", need=None):
    need = need or access.request_class(main.app, method, path)
    return access.allowed(who(uid), need, kind="route", method=method, path=path)


EXT = "/ext/thinkos-business"
MANAGERS, BOTH, NOBODY = {"quan-ly"}, {"quan-ly", "tv"}, set()
MANAGER_PAGES = ("", "page.css", *sorted(p.name for p in _business.PLUGIN_DIR.glob("page*.js")), "api/state",
                 "api/invite", "api/invite-again", "api/lock", "api/unlock")
CASES = [(f"plugin page {p or '(root)'}", lambda u, p=p: route(u, f"{EXT}/{p}"), MANAGERS) for p in MANAGER_PAGES]
CASES += [
    ("plugin page without the last slash", lambda u: route(u, EXT), MANAGERS),
    ("plugin page by POST", lambda u: route(u, f"{EXT}/api/lock", "POST"), MANAGERS),
    ("plugin ai.js", lambda u: route(u, f"{EXT}/ai.js"), BOTH),
    ("plugin api/ai", lambda u: route(u, f"{EXT}/api/ai", "POST"), BOTH),
    ("plugin route not listed", lambda u: route(u, f"{EXT}/api/remove", "POST"), NOBODY),
    ("another plugin", lambda u: route(u, "/ext/other/ai.js"), NOBODY),
    ("a plugin with a longer name", lambda u: route(u, "/ext/thinkos-business-x/ai.js"), NOBODY),
    ("admin", lambda u: access.allowed(who(u), access.ADMIN, kind="route", method="GET", path="/x"), NOBODY),
    ("owner route", lambda u: route(u, "/brains"), NOBODY),
    ("member route", lambda u: route(u, ME), BOTH),
    ("member socket", lambda u: access.allowed(who(u), access.MEMBER, kind="socket", method="WS", path="/ws"), BOTH),
    ("member, a kind never seen", lambda u: access.allowed(who(u), access.MEMBER, kind="new-kind"), NOBODY),
    ("member, no kind", lambda u: access.allowed(who(u), access.MEMBER), NOBODY),
    ("plugin path asked as a socket", lambda u: access.allowed(who(u), access.PLUGIN, kind="socket", path=f"{EXT}/ai.js"),
     NOBODY),
    ("brain: company", lambda u: access.brain_allowed(u, "Cong-ty"), BOTH),
    ("brain: granted to view", lambda u: access.brain_allowed(u, "Shop"), BOTH),
    ("brain: not granted", lambda u: access.brain_allowed(u, "Rieng-chu"), NOBODY),
    ("brain_write: company", lambda u: access.brain_writable(u, "Cong-ty"), NOBODY),
    ("brain_write: view only", lambda u: access.brain_writable(u, "Shop"), NOBODY),
    ("brain_write: granted to edit", lambda u: access.brain_writable(u, "Kho"), BOTH),
    ("brain_admin", lambda u: access.brain_admin(u, "Kho"), NOBODY),
    ("connection: safe", lambda u: access.connection_level(u, "pos") == "safe", BOTH),
    ("connection: not granted", lambda u: access.connection_level(u, "ads"), NOBODY),
    ("model: on the list", lambda u: access.model_allowed(u, "openrouter", "m1"), BOTH),
    ("model: not on the list", lambda u: access.model_allowed(u, "openrouter", "m2"), NOBODY),
    ("model: the whole card", lambda u: access.model_allowed(u, "openrouter", ""), NOBODY),
    ("model: a card with no account", lambda u: access.model_allowed(u, "groq", "m1"), NOBODY),
    ("model: Antigravity", lambda u: access.model_allowed(u, "antigravity-cli", ""), NOBODY),
    ("ai_account use: granted", lambda u: use(u, "openrouter", "acc_aaaa", T), BOTH),
    ("ai_account use: another account", lambda u: use(u, "openrouter", "acc_bbbb", added_at("acc_bbbb")), NOBODY),
    ("ai_account add: Claude", lambda u: access.ai_account_allowed(u, "add", provider="anthropic-cli"), BOTH),
    ("ai_account add: ChatGPT", lambda u: access.ai_account_allowed(u, "add", provider="openai-oauth"), BOTH),
    ("ai_account add: Grok", lambda u: access.ai_account_allowed(u, "add", provider="grok-cli"), BOTH),
    ("ai_account add: an API key card", lambda u: access.ai_account_allowed(u, "add", provider="openrouter"), NOBODY),
    ("agent use", lambda u: access.agent_allowed(u, "agent", "use", "Shop", "viet-email"), BOTH),
    ("agent use in a closed brain", lambda u: access.agent_allowed(u, "agent", "use", "Rieng-chu", "x"), NOBODY),
    ("workflow use", lambda u: access.agent_allowed(u, "workflow", "use", "Shop", "x"), NOBODY),
    ("background: reminder", lambda u: access.background_level(u) == "reminder", BOTH),
    ("channel: telegram", lambda u: access.channel_allowed(u, "telegram"), BOTH),
    ("channel: zalo", lambda u: access.channel_allowed(u, "zalo"), NOBODY),
    ("engine: Grok's own tools", lambda u: access.engine_allowed(u, "grok-cli"), NOBODY),
    ("inbox", lambda u: access.inbox_level(u, "telegram:1"), NOBODY),
    ("share a link", lambda u: access.share_allowed(u, "link"), NOBODY),
    ("channel_account", lambda u: access.channel_account_allowed(u, "telegram:1"), NOBODY),
]
CASES += [(f"agent {what} {action}", lambda u, w=what, a=action: access.agent_allowed(u, w, a, "Kho", "x"), NOBODY)
          for what in access.AGENT_WHATS for action in ("edit", "delete", "share")]


def use(uid, provider, account, added, holder="owner"):
    return access.ai_account_allowed(uid, "use", provider=provider, account=account, holder=holder, added_at=added)


def wrong_answers(table):
    return [(label, uid) for label, ask, yes in table for uid in STAFF if bool(ask(uid)) != (uid in yes)]


wrong = wrong_answers(CASES)
check(f"the table: {len(CASES)} questions, {len(STAFF)} accounts", not wrong, wrong)
check("the model grants are a hard limit", access.model_limited("tv") and access.model_limited("quan-ly"))
check("spend: the team's limit, and no limit", access.spend_limit("tv") == 2 and access.spend_limit("quan-ly") is None)
check("spend: nothing for anyone else", [access.spend_limit(u) for u in ("bi-khoa", "nguoi-la", "ma-cu")] == [0, 0, 0])
check("the owner is never asked", access.brain_writable("owner", "Rieng-chu") and access.spend_limit("owner") is None)

# Straight to the provider: what the core cannot be made to ask, a route would
ask = access._current_provider()


def q(uid="quan-ly", **more):
    return {"version": 1, "user_id": uid, "via": "session", "need": "member", **more}


TRICKS = ["/ext/thinkos-business/../other/ai.js", "/ext/thinkos-business/%2e%2e/ai.js", "/ext/thinkos-business//ai.js",
          "/ext/thinkos-business/ai.js/", "/ext/thinkos-business/ai.js%00", "/ext/thinkos-business/AI.JS",
          "/ext/thinkos-business/./ai.js", "/ext/thinkos-business\\ai.js", "/ext/thinkos-business/ai.js?x=1",
          "/ext/thinkos-business/ai.js\n", "ext/thinkos-business/ai.js", "//ext/thinkos-business/ai.js",
          "/ext/thinkos-business/api%2Fai", "", None, 5, ["/ext/thinkos-business/ai.js"]]
opened = [p for p in TRICKS if ask(q(need="plugin", kind="route", path=p)) is not False]
check("only the exact paths", not opened, opened)
check("the real app refuses them too", all(env.client("tv").get(p).status_code in (403, 404) for p in
                                           (f"{EXT}/page.js", f"{EXT}/%2e%2e/thinkos-business/page.js", f"{EXT}//page.js")))
check("a question never seen before is no", ask(q("tv", kind="new-kind")) is False and ask(q("tv")) is False
      and ask({"need": "new-need", "user_id": "tv", "kind": "route"}) is False and ask({}) is False)
check("odd values are no", not any(ask(q("tv", **x)) for x in (
    {"kind": "brain", "brain": None}, {"kind": "brain", "brain": ["Shop"]}, {"kind": "connection", "connection": "pos"},
    {"kind": "connection", "connection": "pos", "level": "root"}, {"kind": "background", "level": ""},
    {"kind": "background"}, {"kind": "ai_account", "action": "use"}, {"kind": "ai_account", "action": "take"},
    {"kind": "model", "provider": "openrouter", "model": None}, {"kind": "agent", "brain": "Shop"},
    {"kind": ["route"]}, {"kind": "channel", "channel": {}})))
check("the owner's id has no record here", ask(q("owner", kind="route")) is False)
levels = [lv for lv in access.LEVELS if ask(q("tv", kind="connection", connection="pos", level=lv)) is True]
check("a level covers the ones below it, never above", levels == ["readonly", "safe"], levels)

# ---- 3. AI accounts ----
check("added_at survives the store without loss", store.read()["teams"]["kd"]["grants"]["ai_accounts"][0]["added_at"] == T)
check("another sign-in under the same id is not granted", not any(use("tv", "openrouter", "acc_aaaa", x)
                                                                  for x in (T + 0.001, T - 0.001, 0, None, str(T), True)))
check("Antigravity is never shared or added", not any(
    [use("tv", "antigravity-cli", "main", T), use("tv", "antigravity-cli", "acc_1", T, holder="tv"),
     access.ai_account_allowed("tv", "add", provider="antigravity-cli")]))
LATER = time.time() + 1
check("their own sign-in is theirs", use("tv", "anthropic-cli", "acc_1", LATER, holder="tv"))
check("someone else's own plan is refused", not use("tv", "anthropic-cli", "acc_1", LATER, holder="quan-ly"))
check("... also to the owner", not use("owner", "anthropic-cli", "acc_1", LATER, holder="tv"))
check("a sign-in older than the account is from an earlier person of that id",
      not use("tv", "anthropic-cli", "acc_1", accounts.since("tv") - 10, holder="tv"))


def grant_to_tv(edit):
    def change(doc):
        edit(doc["people"]["tv"]["grants"])
        return doc
    store.change(change)


grant_to_tv(lambda g: g.update(ai_accounts=[{"provider": "anthropic-cli", "account": "acc_1", "added_at": LATER}]))
check("a grant never opens a sign-in someone else holds", not use("tv", "anthropic-cli", "acc_1", LATER, "quan-ly")
      and use("tv", "anthropic-cli", "acc_1", LATER))
grant_to_tv(lambda g: g.clear())

real_rows = ai_accounts._rows
plan_signed_in = [True]
ai_accounts._rows = lambda s: real_rows(s) + [("anthropic-cli", "acc_cccc", "Của tv", "plan", plan_signed_in[0])]
check("no own sign-in yet: no model of that card", not access.model_allowed("tv", "anthropic-cli", "opus"))
done = ai_accounts.signed_in("anthropic-cli", "acc_cccc", who="tv")
check("the sign-in of a person is kept", done.get("ok") is True, done)
check("with their own sign-in: every model of that card", access.model_allowed("tv", "anthropic-cli", "opus")
      and access.model_allowed("tv", "anthropic-cli", ""))
check("... for them only, and for that card only", not access.model_allowed("quan-ly", "anthropic-cli", "opus")
      and not access.model_allowed("tv", "openrouter", "m2"))


def claude_models():
    return [m for m in ("opus", "haiku", "") if access.model_allowed("tv", "anthropic-cli", m)]


OWNERS_CLAUDE = {"ai_accounts": [{"provider": "anthropic-cli", "account": "main", "added_at": 7.0}]}
grant_to_tv(lambda g: g.update(OWNERS_CLAUDE, models={"anthropic-cli": ["haiku"]}))
check("... with an account of the owner's and a list: the list holds", claude_models() == ["haiku"], claude_models())
grant_to_tv(lambda g: g.update(models={"anthropic-cli": []}))
check("... an empty list too", claude_models() == [], claude_models())
grant_to_tv(lambda g: g.pop("models"))
check("... with an account of the owner's and no list: every model", claude_models() == ["opus", "haiku", ""])
grant_to_tv(lambda g: (g.clear(), g.update(models={"anthropic-cli": ["haiku"]})))
check("... a list without an account of the owner's limits nothing", claude_models() == ["opus", "haiku", ""])
grant_to_tv(lambda g: g.clear())
with env.config._SETTINGS_LOCK, ai_accounts.saving() as gone:
    cfg = env.config.read_settings()
    ai_accounts.drop(cfg["model"], "anthropic-cli", "acc_cccc")
    env.config.write_settings(cfg)
ai_accounts._rows = real_rows
ai_accounts.commit(gone)
check("signed out again: none", not access.model_allowed("tv", "anthropic-cli", "opus"))
before = store.read()["rev"]
check("a new sign-in of the owner shares nothing and writes nothing",
      ai_accounts.call_added("owner", "groq", "acc_new", {}, 5.0) is None and store.read()["rev"] == before)

# Signing in again to the same account, after its login lapsed and the list was read meanwhile
AGAIN_ID = "acc_dddd"
login_file = plan_accounts.home("anthropic-cli", AGAIN_ID) / ".credentials.json"


def sign_in(uid):
    login_file.write_text("{}", encoding="utf-8")
    entry = main._PLAN_LOGIN[AGAIN_ID] = {"provider": "anthropic-cli", "holder": uid, "label": "tv"}
    return main._plan_login_ok("anthropic-cli", AGAIN_ID, entry)


check("a person signs in to a plan", sign_in("tv").get("ok") and claude_models() == ["opus", "haiku", ""])
stamp = added_at(AGAIN_ID, "anthropic-cli")
login_file.unlink()
ai_accounts.call_removed("groq", "acc_other", 1.0)        # anything that makes the list be read again
claude_models()
check("... and in again after the login lapsed", sign_in("tv").get("ok") and claude_models() == ["opus", "haiku", ""]
      and added_at(AGAIN_ID, "anthropic-cli") == stamp, claude_models())
ai_accounts.remove("anthropic-cli", AGAIN_ID)
check("... gone once it is removed", claude_models() == [])

# The list of own sign-ins is read once, until the core says something changed
rows, reads = [], []
mine = _business.part("sign_ins").SignIns(lambda: reads.append(1) or list(rows))


def signed(provider, added, holder="tv"):
    return {"provider": provider, "account": "acc_1", "holder": holder, "signed_in": False, "added_at": added}


rows[:] = [signed("anthropic-cli", 100.0), signed("grok-cli", 100.0, holder="quan-ly"), signed("openrouter", 100.0),
           signed("antigravity-cli", 100.0), signed("openai-oauth", 100.0, holder="owner")]
check("only a sign-in of their own on a plan card counts, live or not: the core checks that before a turn",
      [c for c in ("anthropic-cli", "grok-cli", "openrouter", "antigravity-cli", "openai-oauth") if mine.holds("tv", c, 50.0)]
      == ["anthropic-cli"])
check("... made since their account was", not mine.holds("tv", "anthropic-cli", 100.5)
      and not mine.holds("tv", "anthropic-cli", 0.0))
check("the list was read once", len(reads) == 1, len(reads))
rows.clear()
mine.forget()
check("... and again after a change", not mine.holds("tv", "anthropic-cli", 50.0) and len(reads) == 2)
check("an empty list is not read at every question", not any(mine.holds("tv", "anthropic-cli", 50.0) for _ in range(50))
      and len(reads) == 2, len(reads))


# ---- 4. changes count at the next question ----
def allowed_brains(uid):
    return {b for b in ("Cong-ty", "Shop", "Kho", "Rieng-chu") if access.brain_allowed(uid, b)}


def put(uid, **fields):
    store.change(lambda doc: {**doc, "people": {**doc["people"], uid: {**doc["people"][uid], **fields}}})


put("tv", teams=[])
check("out of every team: only own grants at the next question", allowed_brains("tv") == {"Cong-ty"},
      allowed_brains("tv"))
check("... and no AI account, connection or channel", not use("tv", "openrouter", "acc_aaaa", T)
      and not access.connection_level("tv", "pos") and not access.channel_allowed("tv", "telegram"))
check("... and the common limit", access.spend_limit("tv") == 1)
put("tv", grants={"brains": {"Cong-ty": "edit"}})
check("the company brain is writable with a grant of its own", access.brain_writable("tv", "Cong-ty"))
put("tv", role="manager")
check("made a manager: the page opens", route("tv", f"{EXT}/api/state"))
put("tv", role="member", teams=["kd"], grants={})
check("no longer: closed", not route("tv", f"{EXT}/api/state"))

accounts.remove("ma-cu")
accounts.create("ma-cu", "Người mới")
check("a new account under an old id inherits nothing", not route("ma-cu", ME) and not allowed_brains("ma-cu"))
accounts.set_status("bi-khoa", accounts.ACTIVE)
check("unlocked: back at once", route("bi-khoa", ME) and allowed_brains("bi-khoa") == {"Cong-ty", "Shop", "Kho"})
accounts.set_status("bi-khoa", accounts.LOCKED)

own = own_sub_brain.create("tv", "Cong-ty", brains_dir=str(env.brains))
own_name = own["folder"]
check("a private Sub Brain stays between its person and the owner", access.brain_writable("tv", own_name)
      and not access.brain_allowed("quan-ly", own_name), own)

grant_to_tv(lambda g: g.update(brains={"Shop": "edit", "Kho": "view"}))
made_by.brain_deleted("Shop")
check("a grant on a deleted brain is gone for a new one of that name", not access.brain_allowed("tv", "Shop")
      and not access.brain_allowed("quan-ly", "Shop"))
check("... and only that one", allowed_brains("tv") == {"Cong-ty", "Kho"} and access.brain_writable("tv", "Kho"))
check("the company brain is still chosen", store.read()["company_brain"] == "Cong-ty")
made_by.brain_deleted("Cong-ty")
check("the company brain deleted: none is chosen", store.read()["company_brain"] == ""
      and not access.brain_allowed("tv", "Cong-ty"))
before = store.read()["rev"]
made_by.brain_deleted("Khong-ai-dung")
check("a brain nobody was granted: nothing is written", store.read()["rev"] == before)

store.change(register)
save_keys([SECOND])
check("an AI account removed: its grants go with it", [dict(a)["provider"] for a in store.read()["teams"]["kd"]["grants"]
                                                       ["ai_accounts"]] == ["antigravity-cli"])
save_keys([FIRST, SECOND])
NEW = added_at("acc_aaaa")
check("a key removed and added again is not granted", NEW > T and not use("tv", "openrouter", "acc_aaaa", NEW)
      and not use("tv", "openrouter", "acc_aaaa", T), (T, NEW))
store.change(lambda doc: {**doc, "teams": {"kd": {**doc["teams"]["kd"], "grants": {"ai_accounts": [
    {"provider": "openrouter", "account": "acc_aaaa", "added_at": NEW},
    {"provider": "openrouter", "account": "acc_bbbb", "added_at": 5.0}]}}}})
ai_accounts.call_removed("openrouter", "acc_bbbb", 4.0)
ai_accounts.call_removed("openrouter", "acc_aaaa", T)
check("the removal of an earlier sign-in leaves the grant of this one", use("tv", "openrouter", "acc_aaaa", NEW)
      and len(store.read()["teams"]["kd"]["grants"]["ai_accounts"]) == 2)
ai_accounts.call_removed("openrouter", "acc_bbbb", None)
check("a removal that names no sign-in drops them all", len(store.read()["teams"]["kd"]["grants"]["ai_accounts"]) == 1)

# A clean-up that cannot be written holds at once all the same, and goes out with the next change
store.change(register)
AGAIN = added_at("acc_bbbb")
put("tv", grants={"ai_accounts": [{"provider": "openrouter", "account": "acc_bbbb", "added_at": AGAIN}]})
check("before: both are granted", use("tv", "openrouter", "acc_bbbb", AGAIN) and access.brain_allowed("tv", "Shop"))
on_disk, rev = store.path.read_bytes(), store.read()["rev"]
real_write = store._write


def disk_full(*_):
    raise OSError("disk full")


store._write = disk_full
said = io.StringIO()
with contextlib.redirect_stderr(said):
    made_by.brain_deleted("Shop")
    ai_accounts.call_removed("openrouter", "acc_bbbb", AGAIN)
    closed = not any(access.brain_allowed(u, "Shop") for u in BOTH) and not use("tv", "openrouter", "acc_bbbb", AGAIN)
    made_by.brain_deleted("Shop")
check("a failed clean-up: refused at once", closed and store.path.read_bytes() == on_disk)
check("... said once each", said.getvalue().count("[thinkos-business]") == 2, said.getvalue())
check("... everything else goes on", allowed_brains("tv") == {"Cong-ty", "Kho"} and store.read()["rev"] == rev)
store._write = real_write
put("tv", spend_usd=3)
written = json.loads(store.path.read_text(encoding="utf-8"))
check("... and the next change writes it", "Shop" not in written["teams"]["kd"]["grants"]["brains"]
      and written["people"]["tv"]["grants"]["ai_accounts"] == [] and written["rev"] == rev + 1, written)
put("tv", grants={"brains": {"Shop": "view"}})
check("... after which a new brain of that name can be granted", access.brain_allowed("tv", "Shop"))
store._write = disk_full
with contextlib.redirect_stderr(io.StringIO()):
    made_by.brain_deleted("Kho")
store._write = real_write
put("tv", grants={"brains": {"Kho": "edit"}})
check("a grant made after a failed clean-up is not taken by it", access.brain_writable("tv", "Kho")
      and not access.brain_allowed("quan-ly", "Kho"))

# Malformed people and teams do not stop the clean-up
store.change(lambda doc: {**register(doc), "teams": {**register(doc)["teams"], "x": {"grants": 5}, "y": {"grants": {"brains": ["Kho"]}}},
                          "people": {**register(doc)["people"], "z": {}}})
made_by.brain_deleted("Kho")
check("clean-up among malformed rows", "Kho" not in store.read()["teams"]["kd"]["grants"]["brains"]
      and store.read()["teams"]["x"] == {"grants": 5})

# Many threads asking while the register changes: no error, and the last state holds
store.change(register)
problems = []


def hammer():
    try:
        for _ in range(15):
            access.brain_allowed("tv", "Shop")
            if access.brain_allowed("tv", "Rieng-chu") or access.brain_allowed("nguoi-la", "Shop"):
                problems.append("opened")
    except Exception as e:  # noqa: BLE001
        problems.append(repr(e))


threads = [threading.Thread(target=hammer) for _ in range(6)]
for t in threads:
    t.start()
for n in range(10):
    put("tv", teams=[] if n % 2 == 0 else ["kd"])
put("tv", teams=[])
for t in threads:
    t.join()
check("asked from many threads while it changes", not problems and allowed_brains("tv") == {"Cong-ty"}, problems[:3])

# ---- the cost of one question ----
store.change(register)
question = q("tv", kind="brain", brain="Shop")


def cost(fn, runs=2000):
    fn()
    started = time.perf_counter()
    for _ in range(runs):
        fn()
    return (time.perf_counter() - started) / runs * 1000


async def on_the_loop():
    return cost(lambda: ask(question))


looped, threaded, core = asyncio.run(on_the_loop()), cost(lambda: ask(question)), cost(lambda: accounts.get("tv"))
print(f"     one question: {looped:.3f} ms on the event loop; {threaded:.3f} ms on another thread, {core:.3f} ms of it the "
      "core reading the account from disk")
check("one question is cheap", looped < 1 and threaded - core < 1, (looped, threaded, core))    # roomy: CI is slow

# ---- 5. a broken store ----
good = store.path.read_bytes()


@contextlib.contextmanager
def stderr():
    out = io.StringIO()
    with contextlib.redirect_stderr(out):
        yield out


store.path.write_bytes(b"{ not json")
with stderr() as said:
    opened = [(label, uid) for label, question_, _ in CASES for uid in STAFF if question_(uid)]
    limits = [access.spend_limit(u) for u in STAFF]
    limited = access.model_limited("tv")
    status = env.client("tv").get(ME).status_code
check("a broken store refuses everybody", not opened and status == 403, opened)
check("... nobody may spend", limits == [0] * len(STAFF), limits)
check("... and nobody's models become unlimited", limited is True)
lines = [x for x in said.getvalue().splitlines() if "thinkos-business" in x]
check("said once, not at every question", len(lines) == 1, lines)
with stderr() as said:
    made_by.brain_deleted("Kho")
    ai_accounts.call_removed("openrouter", "acc_aaaa", T)
check("a clean-up that cannot be written says so and raises nothing",
      said.getvalue().count("[thinkos-business]") == 2 and "[made_by]" not in said.getvalue()
      and "removed hook" not in said.getvalue(), said.getvalue())
check("the broken file is left as it is", store.path.read_bytes() == b"{ not json")
store.path.write_bytes(good)
check("repaired: open again, but for what went meanwhile", access.brain_allowed("tv", "Shop")
      and not access.brain_allowed("tv", "Kho") and not use("tv", "openrouter", "acc_aaaa", T))
store.path.write_bytes(b"[]")
with stderr() as said:
    access.brain_allowed("tv", "Shop")
    plugins_host.invalidate()
    access.brain_allowed("tv", "Shop")
check("broken again: said once more, also across a reload of the plugin",
      said.getvalue().count("[thinkos-business]") == 1, said.getvalue())

print()
if _fails:
    print(f"FAIL {len(_fails)}: " + ", ".join(_fails))
    sys.exit(1)
print("ALL OK")
