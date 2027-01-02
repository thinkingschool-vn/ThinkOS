"""ThinkOS Business: when somebody came in and into which team, and that staff are told what is seen about them.

    python tests/run.py business_told      (no network, no vendor sign-in)

1. Each way of changing somebody's teams keeps the day of the teams they stay in, dates a new one, and drops one they
   left. A record without dates means "since the account was made", and is not rewritten for that.
2. `joined_at` is when they set their password, not when somebody looked at the page.
3. Everybody who came in is told once: not again after a restart, in a second thread or while the register cannot be
   written; after a notice that did not arrive they are told next time. Locked people later, people being let go never,
   and nobody while the plugin does not answer the permission questions.
4. The invite page has the sentence while this plugin answers those questions, and is the page it was before otherwise.
   Whoever set their password on a page that showed it needs no notice.
5. An older version keeps what it does not know.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import html
import json
import re
import sys
import threading
import time

import _business            # noqa: E402

env = _business.boot()
accounts, store = env.accounts, env.store

import access               # noqa: E402
import inbox                # noqa: E402
import invite_delivery      # noqa: E402
import invites              # noqa: E402
import plugins_host         # noqa: E402
import user_prefs           # noqa: E402

dates, live, told = (_business.part(name) for name in ("dates", "live", "told"))
Store = _business.part("store").Store
_fails = []
PAGE = "/ext/thinkos-business/"
DAY = 86400.0


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(detail)[:500]}]" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


def call(uid, route, body=None):
    browser = env.client(uid)
    if body is None:
        return browser.get(PAGE + route)
    return browser.post(PAGE + route, json={"rev": store.read()["rev"], **body})


def context():
    return plugins_host.PluginContext(_business.SLUG, "bundled", _business.PLUGIN_DIR, None)


def business():
    return live.of(context())


def restart():
    """What a new process has: nothing in memory."""
    live._live.clear()
    return business()


def row(uid):
    return dict(store.read()["people"].get(uid) or {})


def since(uid):
    return dict(row(uid).get("team_since") or {})


def old_record(uid, teams=(), **more):
    """A record as the version before this one wrote it."""
    entry = {"since": accounts.since(uid), "joined": True, "role": "member", "teams": list(teams), "grants": {},
             "spend_usd": None, **more}
    Store(store.path).change(lambda doc: {**doc, "people": {**doc["people"], uid: entry}})


def at(moment):
    dates.now = lambda: moment


def bells(*uids):
    found = {uid: sum(1 for item in inbox.danh_sach(300, user=uid) if item["title"] in told.TITLE.values())
             for uid in uids}
    return {uid: n for uid, n in found.items() if n}


def tell():
    told.tell_all(business(), context())


real_now = dates.now
(env.brains / "Cong-ty" / "Javis").mkdir(parents=True)
check("the plugin answers the permission questions", access.provider_active() and access.provider_name() == _business.SLUG)
call("", "api/setup", {"company_brain": "Cong-ty"})
kd = call("", "api/team", {"name": "Kinh doanh"}).json()["id"]
nd = call("", "api/team", {"name": "Nội dung"}).json()["id"]

# ---- 1. the day of each team ----
NOW, LATER = time.time() + 10 * DAY, time.time() + 20 * DAY
accounts.create("an", "An", "mat-khau-an-1")
user_prefs.update("an", {"ui_lang": "vi"})
old_record("an", [kd])
MADE = accounts.since("an")
check("a record from before has no dates, and means since the account was made",
      dates.team_since(row("an"), kd) == MADE == dates.joined_at(row("an")))
raw = store.path.read_bytes()
call("", "api/state"), call("", "api/options")
check("... and looking at it writes nothing", store.path.read_bytes() == raw)
accounts.create("cu", "Cũ", "mat-khau-cu-1")
old_record("cu", [kd])
at(NOW)
call("", "api/settings", {"default_spend_usd": 2})
check("the next write of anything puts that down for the teams of that moment",
      (since("an"), since("cu")) == ({kd: MADE}, {kd: accounts.since("cu")}), (row("an"), row("cu")))
check("a role alone changes no date", call("", "api/person", {"id": "an", "role": "member"}).status_code == 200
      and since("an") == {kd: MADE})
Store(store.path).change(lambda doc: {**doc, "people": {**doc["people"], "cu": {**doc["people"]["cu"], "teams": [kd, nd]}}})
check("an older version then adds a team: its manager does not see everything before",
      (dates.team_since(row("cu"), kd), dates.team_since(row("cu"), nd)) == (accounts.since("cu"), NOW), row("cu"))
for wrong in ({kd: 10 ** 400}, {kd: "x"}, [1], "x", 5, None):
    Store(store.path).change(lambda doc: {**doc, "people": {**doc["people"], "cu": {
        **doc["people"]["cu"], "teams": [kd], "team_since": wrong}}})
    read = dates.team_since(row("cu"), kd)
    r = call("", "api/settings", {"default_spend_usd": 2})
    check(f"a date edited by hand into {str(wrong)[:20]}: from now on, and the register is still written",
          read == NOW and r.status_code == 200 and since("cu") == {kd: NOW}, (read, r.text, str(row("cu"))[:200]))
call("", "api/offboard", {"id": "cu"})
call("", "api/person", {"id": "an", "teams": [kd, nd]})
check("a new team gets today's date, the other keeps its own", since("an") == {kd: MADE, nd: NOW}, since("an"))
at(LATER)
call("", "api/person", {"id": "an", "teams": [nd]})
check("a team left is gone", since("an") == {nd: NOW}, since("an"))
call("", "api/person", {"id": "an", "teams": [nd, kd]})
check("out and in again: a new date", since("an") == {nd: NOW, kd: LATER}, since("an"))
call("", "api/person", {"id": "an", "role": "manager"})
third = call("", "api/team", {"name": "Kho", "managers": ["an"]}).json()["id"]
check("running a new team puts them in it, from now", since("an") == {nd: NOW, kd: LATER, third: LATER}, since("an"))
at(LATER + DAY)
call("", "api/team", {"id": nd, "managers": ["an"]})
check("running a team they were in already keeps its date", since("an")[nd] == NOW, since("an"))
call("", "api/team-delete", {"id": third})
check("a deleted team is gone from the dates", since("an") == {nd: NOW, kd: LATER}, since("an"))

at(NOW)
link = call("", "api/invite", {"id": "ha", "name": "Hà", "teams": [kd]}).json()
check("an invite dates the team, and says nothing about coming in", since("ha") == {kd: NOW}
      and not {"joined_at", "told"} & set(row("ha")) and dates.joined_at(row("ha")) is None, row("ha"))
accounts.create("moi", "Mới", "mat-khau-moi-1")
call("", "api/person", {"id": "moi", "teams": [kd]})
check("a first record of an account made elsewhere: its teams from now", since("moi") == {kd: NOW}, row("moi"))

older = Store(store.path)       # an older version: it knows nothing of dates
older.change(lambda doc: {**doc, "people": {**doc["people"], "moi": {**doc["people"]["moi"], "teams": [nd]}}})
at(LATER)
check("a team an older version gave has no date: from now on, never from the start",
      dates.team_since(row("moi"), nd) == LATER, row("moi"))
call("", "api/settings", {"default_spend_usd": 3})
at(LATER + DAY)
check("... and the next change writes that down", since("moi") == {nd: LATER}
      and dates.team_since(row("moi"), nd) == LATER, since("moi"))

older.change(lambda doc: {**doc, "people": {**doc["people"], "moi": {**doc["people"]["moi"], "teams": []}}})
at(LATER + 2 * DAY)
call("", "api/person", {"id": "moi", "teams": [nd]})
check("out with an older version, which leaves the date, and in again: a new date", since("moi") == {nd: LATER + 2 * DAY},
      since("moi"))
call("", "api/offboard", {"id": "moi"})
check("somebody leaves: nobody else's dates change", "moi" not in store.read()["people"]
      and since("an") == {nd: NOW, kd: LATER} and since("ha") == {kd: NOW})
at(LATER + 2 * DAY)
accounts.create("moi", "Mới", "mat-khau-moi-2")
call("", "api/person", {"id": "moi", "teams": [nd]})
check("made again under the same id: another person's dates", since("moi") == {nd: LATER + 2 * DAY}, since("moi"))
call("", "api/offboard", {"id": "moi"})
at(NOW)
before = (store.read()["rev"], {u: dict(p) for u, p in store.read()["people"].items()})
try:
    store.change(lambda doc: {**doc, "people": []})
    check("a broken edit is still refused", False)
except ValueError:
    check("a broken edit is still refused, and nothing changed",
          before == (store.read()["rev"], {u: dict(p) for u, p in store.read()["people"].items()}))
dates.now = real_now

# ---- 4. the sentence on the invite page ----
SENTENCE = ("Chủ và quản lý team của bạn thấy bạn dùng AI và kết nối nào, bao nhiêu, và lần dùng gần nhất, kể cả việc cho "
            "team khác. Quản lý không thấy nội dung chat riêng.",
            "The owner and the managers of your team see which AI and connections you use, how much, and when you last did, "
            "work for other teams included. Managers do not see what you write in private chats.")
check("the sentence is the one agreed on", (told.VI, told.EN) == SENTENCE)


def page_note():
    """(what the page carries, the page without it)."""
    text = env.client().get("/invite").text
    found = re.search(r' data-note-vi="([^"]*)" data-note-en="([^"]*)"', text)
    return (tuple(map(html.unescape, found.groups())) if found else None), text.replace(found[0] if found else "\0", "")


with_it, page = page_note()
mine, kinds = access._slot, access.provider_kinds()
access.clear_provider()
access.set_loader(None)
without, plain_page = page_note()
access.set_provider(lambda q: True, "another.pack")
other, other_page = page_note()
check("the invite page has the sentence with this provider, not with another or none",
      [with_it, without, other] == [SENTENCE, None, None], (with_it, without, other))
check("... and is otherwise the very same page", page == plain_page == other_page and "data-note" not in plain_page)
ctx = plugins_host.PluginContext("another.pack", "pack", _business.PLUGIN_DIR, None)
ctx.set_invite_note('Một "câu" <b>&</b>', "x" * 400)
check("another pack's own note shows while it is the provider, as plain text",
      page_note()[0] == ('Một "câu" <b>&</b>', "x" * 400) and "<b>&" not in env.client().get("/invite").text)
for bad in (("", "x"), ("x", "  "), ("x" * 401, "x"), ("x", "x" * 401), (None, "x"), ("x", 5), ("a\x00b", "x")):
    try:
        ctx.set_invite_note(*bad)
        check(f"a note that is not two short plain texts is refused: {str(bad)[:30]}", False)
    except ValueError:
        check(f"a note that is not two short plain texts is refused: {str(bad)[:30]}", True)
check("... and the one before stays", page_note()[0][1] == "x" * 400)
try:
    plugins_host.PluginContext("tu-viet", "user", _business.PLUGIN_DIR, None).set_invite_note("a", "b")
    check("a plugin written in a brain may not", False)
except PermissionError:
    check("a plugin written in a brain may not", True)
for fn in reversed(ctx._on_unload):
    fn()
check("turned off: its note goes", page_note()[0] is None)
access.clear_provider()
access._slot = mine
plugins_host._install_loader()
check("back to this provider", access.provider_active() and page_note()[0] == SENTENCE and access.provider_kinds() == kinds)
check("the sign-in page of a temporary password has no note", "data-note" not in env.main.set_password_page().body.decode())

# ---- 2. coming in ----
def redeem(link, **more):
    return env.client().post("/invite/redeem", json={"token": link["url_path"].split("#")[1],
                                                     "password": "mat-khau-rieng-1", **more})


bad = [env.client().post("/invite/redeem", json={"token": t, "password": "mat-khau-rieng-1", **more})
       for t in ("x" * 43, "no") for more in ({}, {"noted": True})]
check("a link that does not work answers the same as ever", {(r.status_code, r.text) for r in bad}
      == {(400, bad[0].text)} and set(bad[0].json()) == {"ok", "error"}, [r.text for r in bad])
env.main._LOGIN_FAILS.clear()
invites.reset_limits()
r = redeem(link, noted=True)
check("the answer of a link that works is as before", r.status_code == 200 and r.json() == {"ok": True, "user": "ha"}, r.text)
set_at = accounts.get("ha")["password_changed"]
check("the core knows when the password was set", 0 < set_at <= time.time())
at(NOW)
call("", "api/state")
check("came in when the password was set, not when the page was looked at", row("ha").get("joined") is True
      and row("ha")["joined_at"] == set_at == dates.joined_at(row("ha")), row("ha"))
check("the page showed the sentence: told, without a notice", told.is_told(row("ha")) and bells("ha") == {}, row("ha"))
dates.now = real_now
call("", "api/reset-password", {"id": "ha"})
accounts.set_password("ha", "mat-khau-khac-1")
call("", "api/state")
check("a password set again is not coming in again", row("ha")["joined_at"] == set_at)
link = call("", "api/invite", {"id": "binh", "name": "Bình", "teams": [kd]}).json()
check("somebody who never came in is not told", tell() is None and "binh" not in bells("binh") and not told.is_told(row("binh"))
      and told.why_not(row("binh"), accounts.get("binh")) == "")

# ---- 3. telling ----
tell()
items = [i for i in inbox.danh_sach(300, user="an") if i["title"] in told.TITLE.values()]
check("somebody from before is told once, in their language", len(items) == 1 and items[0]["body"] == SENTENCE[0]
      and items[0]["title"] == told.TITLE["vi"] and not items[0]["read"] and row("an")["told"] > 0, items)
check("... and nobody else, the owner neither", bells("ha", "binh", "owner") == {})
restart(), tell(), tell()
check("a restart tells nobody again", bells("an", "ha", "binh") == {"an": 1})

r = redeem(link)          # a page without the sentence: an old tab, or the plugin was off
check("came in on a page that did not show it: told by notice, in one go with coming in", r.status_code == 200
      and tell() is None and bells("binh") == {"binh": 1} and row("binh")["joined"] is True
      and row("binh")["joined_at"] == accounts.get("binh")["password_changed"], row("binh"))


def staff(*uids, **more):
    for uid in uids:
        accounts.create(uid, uid, "mat-khau-chung-1")       # no language chosen: English
        old_record(uid, [kd], **more)


real_notify, real_save = invite_delivery.notify_account, inbox._save
staff("mot", "hai", "ba")
invite_delivery.notify_account = lambda uid, *a, **k: (_ for _ in ()).throw(OSError("no")) if uid == "hai" \
    else real_notify(uid, *a, **k)
tell()
check("one failed: the others are told, that one is not marked", bells("mot", "hai", "ba") == {"mot": 1, "ba": 1}
      and not told.is_told(row("hai")), bells("mot", "hai", "ba"))
check("... in English when they chose no language", [i["body"] for i in inbox.danh_sach(300, user="mot")] == [SENTENCE[1]])
invite_delivery.notify_account = real_notify
inbox._save = lambda d: False
tell()
check("a notice the bell could not keep does not count", not told.is_told(row("hai")))
inbox._save = real_save
tell()
check("... only that one is told next time", bells("mot", "hai", "ba") == {"mot": 1, "hai": 1, "ba": 1}
      and told.is_told(row("hai")))

staff("bon", "nam")
real_write = Store._write
Store._write = lambda self, *a: (_ for _ in ()).throw(OSError("disk full"))
for _ in range(5):
    tell()
check("the register cannot be written: nobody is told twice in this run, and nobody more is told",
      bells("bon", "nam") == {"bon": 1}, bells("bon", "nam"))
Store._write = real_write
tell()
check("... and the marks are written once it can be", bells("bon", "nam") == {"bon": 1, "nam": 1}
      and all(told.is_told(json.loads(store.path.read_text(encoding="utf-8"))["people"][u]) for u in ("bon", "nam")))

staff("doi")
Store._write = lambda self, *a: (_ for _ in ()).throw(OSError("disk full"))
tell()
Store._write = real_write
check("(told, not written yet)", bells("doi") == {"doi": 1} and business().told_unwritten)
accounts.remove("doi")
time.sleep(0.01)
staff("doi")
tell()
check("a mark not written yet does not land on an account made again under the id: they are told", bells("doi") == {"doi": 1}
      and told.is_told(row("doi")), row("doi"))

staff("da-doc")
accounts.set_password("da-doc", "mat-khau-da-doc", invite_note=_business.SLUG)
tell()
check("somebody who read the sentence, but came in without the mark: marked, no notice", bells("da-doc") == {}
      and told.is_told(row("da-doc")))


def why(uid):
    return told.why_not(row(uid) or None, accounts.get(uid))


staff("sau")
body = store.path.read_bytes()
store.path.write_bytes(b"{")
check("a register that cannot be read: nothing is raised, sent or written", tell() is None and bells("sau") == {}
      and store.path.read_bytes() == b"{")
store.path.write_bytes(body)

accounts.set_status("sau", accounts.LOCKED)
staff("bay", leaving=True)
staff("tam")
business().leaving.add("tam")
accounts.create("khong-ho-so", "Không", "mat-khau-chung-1")
check("why somebody was not told: locked or leaving, not yet, nothing to tell, told",
      [why(u) for u in ("sau", "bay", "tam", "khong-ho-so", "bon")] == ["locked", "locked", "failed", "", ""],
      [why(u) for u in ("sau", "bay", "tam", "khong-ho-so", "bon")])
tell()
check("locked people and people being let go are left alone", bells("sau", "bay", "tam") == {})
business().leaving.discard("tam")
accounts.set_status("sau", accounts.ACTIVE)
tell()
check("open again: told then", bells("sau", "bay", "tam") == {"sau": 1, "tam": 1}, bells("sau", "bay", "tam"))

accounts.remove("mot")
accounts.create("mot", "Một", "mat-khau-moi-9")
tell()
check("an account made again is nobody while it has no record of its own", bells("mot") == {})
at(LATER)
call("", "api/person", {"id": "mot", "teams": [kd]})
dates.now = real_now
tell()
check("... and its team counts from now, not from the earlier account's record",
      since("mot") == {kd: LATER}, row("mot"))
check("an account made again under the id is told too", bells("mot") == {"mot": 1} and told.is_told(row("mot")), row("mot"))

many = [f"nv{n}" for n in range(8)]
staff(*many)
was = store.read()["rev"]
copies = {p.name: p.read_bytes() for p in store.path.parent.glob(store.path.name + ".*")}
threads = [threading.Thread(target=tell) for _ in range(4)]
[t.start() for t in threads], [t.join() for t in threads]
tell()
check("four threads at once tell nobody twice and skip nobody", bells(*many) == {u: 1 for u in many}, bells(*many))
check("... an open page does not go stale for it, and the saved copies of the register stay", store.read()["rev"] == was
      and copies == {p.name: p.read_bytes() for p in store.path.parent.glob(store.path.name + ".*")})
staff("chin")
business().store.hold(lambda doc: {**doc, "company_brain": ""})
tell()
check("... but a change of rights written with it counts as one", store.read()["rev"] > was + 1
      and json.loads(store.path.read_text(encoding="utf-8"))["company_brain"] == "" and told.is_told(row("chin")))
call("", "api/setup", {"company_brain": "Cong-ty"})

staff("muoi")
business().acting.acquire()
start = time.monotonic()
told.tell_all(business(), context(), limit_s=0.2)
waited = time.monotonic() - start
business().acting.release()
check("an action that takes long: a request does not wait for it", waited < 1 and bells("muoi") == {}, waited)
real_on = told._answers
told._answers = lambda ctx: False
tell()
told._answers = real_on
check("the plugin does not answer the permission questions: nothing is sent", bells("muoi") == {})
_business.turn(False)
tell()
check("turned off: nothing is sent, and the invite page is as before", bells("muoi") == {} and page_note() == (None, plain_page))


def soon(done):
    for _ in range(200):
        if done():
            return True
        time.sleep(0.05)
    return False


_business.turn(True)
access.provider_active()
check("turned on: told by itself, off the thread that loads it", soon(lambda: told.is_told(row("muoi")))
      and bells("muoi") == {"muoi": 1})
_business.turn(False)
staff("muoi-mot")
_business.turn(True)
access.provider_active()
check("... and each time it is turned on", soon(lambda: told.is_told(row("muoi-mot"))) and bells("muoi-mot") == {"muoi-mot": 1})

# ---- 5. an older version keeps what it does not know ----
kept = row("an")
older.change(lambda doc: {**doc, "people": {**doc["people"], "an": {**doc["people"]["an"], "spend_usd": 4}}})
check("an older store keeps the new keys", row("an") == {**kept, "spend_usd": 4})
store.change(lambda doc: {**doc, "people": {**doc["people"], "an": {**doc["people"]["an"], "of_a_later_version": 1}}})
call("", "api/person", {"id": "an", "teams": [nd]})
check("... and this one keeps those of a later one", row("an")["of_a_later_version"] == 1)
owner_page, manager_page = call("", "api/state").text, call("an", "api/state")
check("the page is not given the dates", not any(word in owner_page + manager_page.text
                                                for word in ("joined_at", "team_since", '"told"', "password_changed")))

print()
if _fails:
    print(f"{len(_fails)} FAILED: " + "; ".join(_fails))
    sys.exit(1)
print("ALL OK")
