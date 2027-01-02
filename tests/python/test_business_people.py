"""ThinkOS Business: inviting, locking and letting back in, over HTTP with a real session of each role.

    python tests/run.py business_people      (no network, no vendor sign-in)

1. Who may call what: the owner everything, a manager the rows open to them, everybody else nothing. The handlers check
   it themselves, also when the core would let the request through.
2. An invite makes the account, its record, its private brain and one link. A step that fails takes the others back.
3. A manager invites members into their own teams only, and cannot reach more rights through a link.
4. Locking and unlocking, and who may have a new link.
5. Answers and errors: rev, a broken file, a body that is not what it should be, another site's page.
6. One line of the security log per change, never with a link.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import json
import sys
import threading

import _business            # noqa: E402

env = _business.boot()
accounts, store, config = env.accounts, env.store, env.config

import access               # noqa: E402
import ai_accounts          # noqa: E402
import inbox                # noqa: E402
import invites              # noqa: E402
import own_sub_brain        # noqa: E402
import security_log         # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(detail)[:500]}]" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


PAGE = "/ext/thinkos-business/"
for brain in ("Cong-ty", "Shop"):
    (env.brains / brain / "Javis").mkdir(parents=True)
OUT = ""            # everything any route ever answered


def call(uid, route, body=None, **kw):
    """One request as `uid` ("" the owner). A body without a rev gets the rev of now."""
    global OUT
    browser = env.client(uid)
    if body is None:
        r = browser.get(PAGE + route, **kw)
    else:
        if isinstance(body, dict) and "rev" not in body:
            try:
                body = {**body, "rev": store.read()["rev"]}
            except Exception:  # noqa: BLE001 - a broken file has none
                body = {**body, "rev": 0}
        r = browser.post(PAGE + route, json=body, **kw)
    OUT += r.text
    return r


def code(r):
    return r.status_code, r.json().get("code")


def redeem(link, password="matkhau-moi-1"):
    return invites.redeem(link["url_path"].split("#")[1], password)


def folders():
    return sorted(p.name for p in env.brains.iterdir())


def lines():
    return [(e.get("user"), e.get("detail")) for e in reversed(security_log.recent(500, {"people_changed"}))]


# ---- 2. setup first ----
import user_prefs           # noqa: E402


def starts_in(uid):
    return user_prefs.get(uid).get("ui_lang")


check("nobody is invited before there is a company brain",
      code(call("", "api/invite", {"id": "moi", "name": "Mới"})) == (409, "no_company_brain")
      and accounts.get("moi") is None)
r = call("", "api/setup", {"company_brain": "Cong-ty"})
check("setup", r.status_code == 200 and r.json()["ok"] and store.read()["company_brain"] == "Cong-ty", r.text)
for tid, name in (("kd", "Kinh doanh"), ("nd", "Nội dung")):
    store.change(lambda doc, tid=tid, name=name: {**doc, "teams": {**doc["teams"], tid: {
        "name": name, "managers": [], "grants": {}, "spend_usd": None}}})

for lang in ("vi", "en"):
    call("", "api/invite", {"id": f"tieng-{lang}", "name": "Tiếng"}, cookies={"javis_lang": lang})
    check(f"somebody invited from a page in {lang} starts in it, not in the core's English",
          starts_in(f"tieng-{lang}") == lang, user_prefs.get(f"tieng-{lang}"))
    store.change(lambda doc: {**doc, "people": {k: v for k, v in doc["people"].items() if k != f"tieng-{lang}"}})
    accounts.remove(f"tieng-{lang}")
    check("... and leaves no choice behind", not starts_in(f"tieng-{lang}"))

before = folders()
r = call("", "api/invite", {"id": "moi", "name": "Người Mới", "role": "member", "teams": ["kd"]})
made = r.json()
new = [f for f in folders() if f not in before]
row = store.read()["people"].get("moi") or {}
check("invite answers the link once", r.status_code == 200 and made.get("ok") and made["url_path"].startswith("/invite#")
      and made["expires"] > 0 and made["rev"] == store.read()["rev"], r.text)
check("... the account, without a password", (accounts.get("moi") or {}).get("has_password") is False
      and accounts.get("moi")["name"] == "Người Mới")
check("... its record", row.get("joined") is False and row["role"] == "member" and list(row["teams"]) == ["kd"]
      and row["since"] == accounts.since("moi"), dict(row))
check("... its private brain under the company brain", len(new) == 1
      and [b["parent"] for b in own_sub_brain.find("moi")] == ["Cong-ty"], new)
check("... the link is nowhere on disk", made["url_path"].split("#")[1] not in "".join(
    p.read_text(encoding="utf-8", errors="replace") for p in env.state.rglob("*") if p.is_file()))
check("... the answer is not kept by a browser", r.headers.get("cache-control") == "no-store")
check("the same id again", code(call("", "api/invite", {"id": "moi", "name": "x"})) == (409, "taken"))
for bad in ("", "A B", "Hoa", "owner", "removed-1", " moi2", "é", "x" * 41, 5, None):
    check(f"id {bad!r} is refused", code(call("", "api/invite", {"id": bad, "name": "x"})) == (400, "bad_id"))
check("the owner's own sign-in name is taken", code(call("", "api/invite", {"id": "admin", "name": "x"})) == (409, "taken"))
for bad in ({"role": "boss"}, {"role": "owner"}, {"teams": ["gone"]}, {"teams": "kd"}, {"name": ""}, {"name": "x" * 61},
            {"name": "a\nb"}, {"name": "An\u202egnuh"}, {"name": "An\u200b"}, {"name": "\u2066An"}, {"name": "A\u00adn"},
            {"name": "A\u200dn"}, {"name": "\u3164"}, {"name": "\u0645\u200c"}, {"name": "\ufeffAn"}, {"grants": {}}, {"name": None}, {"teams": [["kd"]]}):
    r = call("", "api/invite", {"id": "khac", "name": "x", **bad})
    check(f"invite with {bad}: 400, nothing made", r.status_code == 400 and accounts.get("khac") is None, r.text)

names = ("Nguyễn Văn An", "O'Brien-Smith", "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645", "\u0915\u094d\u200d\u0937", "山田太郎")
for n, real in enumerate(names):
    check(f"a real name is kept: {n}", call("", "api/person", {"id": "moi", "name": real}).status_code == 200
          and accounts.get("moi")["name"] == real)

# ---- 2b. a step that fails ----
OSB = own_sub_brain
real_create, real_invite, real_scaffold = OSB.create, invites.create, OSB._hooks["scaffold"]


def fails(*_a, **_k):
    raise OSError("no room")


def scaffold_fails(root):
    (root / "half").mkdir()
    raise OSError("no room")


def whole_state():
    return folders(), sorted(a["id"] for a in accounts.listed()), sorted(store.read()["people"])


was = whole_state()
OSB._hooks["scaffold"] = scaffold_fails
r = call("", "api/invite", {"id": "hong", "name": "Hỏng"})
OSB._hooks["scaffold"] = real_scaffold
check("a failed private brain leaves nothing behind", r.json()["ok"] is False and r.status_code >= 500
      and whole_state() == was, (r.text, whole_state()))
invites.create = fails
r = call("", "api/invite", {"id": "hong", "name": "Hỏng"})
check("a failed link leaves nothing behind", r.json()["ok"] is False and whole_state() == was, (r.text, whole_state()))


def touched(uid, **_k):
    root = env.brains / OSB.find(uid)[0]["folder"]
    (root / "note.md").write_text("x", encoding="utf-8")
    raise OSError("no room")


invites.create = touched
r = call("", "api/invite", {"id": "hong", "name": "Hỏng"})
left = [f for f in folders() if f not in was[0]]
check("a folder somebody wrote in stays, the owner's only", len(left) == 1 and accounts.get("hong") is None
      and "hong" not in store.read()["people"] and OSB.claimed_by_name(left[0]) == "hong", (left, r.text))
invites.create = real_invite
made_folder = env.brains / left[0]
check("a folder made earlier is never taken back", OSB.take_back("Shop") is False and OSB.take_back(left[0]) is False
      and made_folder.is_dir() and (env.brains / "Shop").is_dir())
store_change = store.change


def refuses(edit, rev=None):
    raise OSError("no room")


store.change = refuses
r = call("", "api/invite", {"id": "hong2", "name": "Hỏng"})
store.change = store_change
check("a record that cannot be written leaves no account", code(r) == (503, "not_saved") and accounts.get("hong2") is None,
      r.text)

real_account = accounts.create


def create_and_edit(*a, **kw):
    made_now = real_account(*a, **kw)
    store.change(lambda doc: doc)
    return made_now


accounts.create = create_and_edit
r = call("", "api/invite", {"id": "hong3", "name": "Hỏng"})
accounts.create = real_account
check("a change in the middle leaves no account", code(r) == (409, "stale") and accounts.get("hong3") is None, r.text)

# ---- people of every role ----
LINK = {}


def invite(uid, by="", **more):
    r = call(by, "api/invite", {"id": uid, "name": uid, **more})
    LINK[uid] = r.json()
    return r


def join(uid):
    redeem(LINK[uid])


invite("ql", role="manager", teams=["kd"])
invite("ql2", role="manager", teams=["kd", "nd"])
for uid in ("tv", "chung", "nd1"):
    invite(uid, teams={"tv": ["kd"], "chung": ["kd", "nd"], "nd1": ["nd"]}[uid])
for uid in ("ql", "ql2", "tv", "chung", "nd1"):
    join(uid)
check("a manager runs no team until it says so", call("ql", "api/state").json()["teams"] == {})
for tid, who in (("kd", ["ql", "ql2"]), ("nd", ["ql2"])):
    r = call("", "api/team", {"id": tid, "managers": who})
    check(f"managers of {tid}", r.status_code == 200, r.text)
accounts.create("la", "la")             # an account without a record
accounts.set_password("la", "matkhau-la-1")

# ---- 1. who may call what ----
T = {"id": "tv"}
OWNER_ONLY = [("api/setup", {"company_brain": "Cong-ty"}), ("api/reset-password", T), ("api/person", {**T, "name": "x"}),
              ("api/team", {"name": "x"}), ("api/team-delete", {"id": "kd"}), ("api/settings", {"default_spend_usd": 5}),
              ("api/options", None)]
MANAGERS = [("api/state", None), ("api/invite", {"id": "z9", "name": "z", "teams": ["kd"]}), ("api/invite-again", T),
            ("api/lock", T), ("api/unlock", T)]
rev = store.read()["rev"]
real_allowed = access.allowed
for wall in ("the core's wall", "the handlers alone"):
    if wall == "the handlers alone":
        access.allowed = lambda *_a, **_k: True
    for route, body in OWNER_ONLY:
        check(f"{wall}, {route}: manager refused", call("ql", route, body).status_code == 403)
    for route, body in OWNER_ONLY + MANAGERS:
        for uid in ("tv", "la"):
            check(f"{wall}, {route}: {uid} refused", call(uid, route, body).status_code == 403)
        check(f"{wall}, {route}: nobody refused", call(None, route, body).status_code == 401)
check("... with a code", code(call("ql", "api/team", {"name": "x"})) == (403, "forbidden"))
check("... before anything is said about the body", call("tv", "api/lock", {"rev": -5, "what": 1}).status_code == 403
      and env.client("tv").post(PAGE + "api/lock", content=b"x").status_code == 403)
access.allowed = real_allowed
check("nothing changed", store.read()["rev"] == rev)

# ---- 3. a manager invites ----
codes = [call("ql", "api/invite", {"id": uid, "name": uid, **more}).status_code for uid, more in (
    ("m1", {"teams": ["kd"]}), ("m2", {"teams": ["nd"]}), ("m3", {"teams": ["kd"], "role": "manager"}),
    ("m4", {"teams": []}), ("m5", {"teams": ["kd", "nd"]}), ("m6", {"teams": ["gone"]}), ("m7", {}))]
check("into their own teams only, as a member only", codes == [200, 403, 403, 403, 403, 403, 403], codes)
check("... nothing made for the refused", [a for a in accounts.listed() if a["id"] in ("m2", "m3", "m4", "m5", "m6", "m7")] == [])


# ---- 3b. the owner hears of it, and there is a bound ----
def notices():
    return [n for n in inbox.danh_sach(200, True, user="owner") if n.get("source") == "thinkos-business"]


told = notices()
words = json.dumps(told, ensure_ascii=False)
check("one notice in the owner's bell: who invited whom into what", len(told) == 1 and "m1" in words and "ql" in words
      and "Kinh doanh" in words, words)
check("... without the link", "invite#" not in words and "/invite" not in words, words)
real_notice = ai_accounts.notify_owner
ai_accounts.notify_owner = fails
r = call("ql", "api/invite", {"id": "m8", "name": "m8", "teams": ["kd"]})
ai_accounts.notify_owner = real_notice
check("a notice that fails does not undo the invite", r.status_code == 200 and accounts.get("m8") is not None, r.text)


def fill(team, upto):
    """Members with a record in `team` until it has `upto` people, and one record whose account is gone."""
    have = [a["id"] for a in accounts.listed() if team in store.read()["people"].get(a["id"], {}).get("teams", ())]
    extra = [f"day{n}" for n in range(upto - len(have))]
    made_now = {uid: {"since": accounts.create(uid, uid)["created"], "joined": True, "role": "member", "teams": [team],
                      "grants": {}, "spend_usd": None} for uid in extra}
    gone = {"da-nghi": {"since": 5.0, "joined": True, "role": "member", "teams": [team], "grants": {}, "spend_usd": None}}
    store.change(lambda doc: {**doc, "people": {**doc["people"], **made_now, **gone}})
    return extra


extra = fill("kd", 29)
check("29 people: a manager may add one, somebody who left does not count",
      call("ql", "api/invite", {"id": "m30", "name": "x", "teams": ["kd"]}).status_code == 200)
r = call("ql", "api/invite", {"id": "m31", "name": "x", "teams": ["kd"]})
check("30 people: no more", code(r) == (409, "team_full") and "30" in r.json()["error"] and accounts.get("m31") is None, r.text)
r = call("ql2", "api/invite", {"id": "m31", "name": "x", "teams": ["nd", "kd"]})
check("... nor with another team", code(r) == (409, "team_full"), r.text)
n_told = len(notices())
check("the owner has no bound, and no notice of their own doing",
      call("", "api/invite", {"id": "m31", "name": "x", "teams": ["kd"]}).status_code == 200 and len(notices()) == n_told)
for uid in (*extra, "m30", "m31"):
    accounts.remove(uid)
store.change(lambda doc: {**doc, "people": {k: v for k, v in doc["people"].items() if k not in (*extra, "m30", "m31", "da-nghi")}})

# ---- 4. lock, unlock, links ----
steps = [call("ql", "api/" + what, {"id": "tv"}) for what in ("lock", "unlock")]
check("a manager locks and unlocks their member", [s.status_code for s in steps] == [200, 200]
      and steps[0].json()["status"] == "locked" and steps[1].json()["status"] == "active", [s.text for s in steps])
check("... not somebody who is also in another team", call("ql", "api/lock", {"id": "chung"}).status_code == 403)
check("... who runs both teams may", call("ql2", "api/lock", {"id": "chung"}).status_code == 200
      and call("ql2", "api/unlock", {"id": "chung"}).status_code == 200)
up = [call("ql", "api/lock", {"id": uid}).status_code for uid in ("ql2", "ql", "owner", "admin", "nd1", "la", "khong-co")]
check("... nor a manager, themselves, the owner, a stranger", up == [403] * 7, up)
check("... nor somebody in no team", call("", "api/person", {"id": "tv", "teams": []}).status_code == 200
      and call("ql", "api/lock", {"id": "tv"}).status_code == 403)
call("", "api/person", {"id": "tv", "teams": ["kd"]})
check("the owner locks a manager", call("", "api/lock", {"id": "ql"}).status_code == 200
      and call("ql", "api/state").status_code in (401, 403))
call("", "api/unlock", {"id": "ql"})
check("nobody locks the owner", code(call("", "api/lock", {"id": "owner"})) == (404, "unknown_person")
      and code(call("", "api/lock", {"id": "admin"})) == (404, "unknown_person"))

r = call("ql", "api/invite", {"id": "cho", "name": "Chờ", "teams": ["kd"]})
first = r.json()
r = call("ql", "api/invite-again", {"id": "cho"})
check("a new link for someone who never came in", r.status_code == 200 and r.json()["url_path"] != first["url_path"], r.text)
try:
    redeem(first)
    check("... ends the old one", False)
except invites.InviteError:
    check("... ends the old one", True)
call("ql", "api/lock", {"id": "cho"})
check("no link while locked", code(call("ql", "api/invite-again", {"id": "cho"})) == (409, "locked")
      and code(call("", "api/invite-again", {"id": "cho"})) == (409, "locked"))
call("ql", "api/unlock", {"id": "cho"})
check("... after lock and unlock there is one", call("ql", "api/invite-again", {"id": "cho"}).status_code == 200)
check("no link for someone who came in", [call(u, "api/invite-again", {"id": "tv"}).json().get("code") for u in ("ql", "")]
      == ["joined", "joined"] and call("ql", "api/invite-again", {"id": "tv"}).status_code == 403)

r = call("", "api/reset-password", {"id": "tv"})
check("the owner resets a password", r.status_code == 200 and r.json()["url_path"].startswith("/invite#")
      and accounts.get("tv")["has_password"] is False, r.text)
check("... and that person still counts as joined", call("ql", "api/invite-again", {"id": "tv"}).status_code == 403
      and store.read()["people"]["tv"]["joined"] is True)
call("ql", "api/lock", {"id": "tv"})
call("ql", "api/unlock", {"id": "tv"})
check("... after a lock and an unlock too", call("ql", "api/invite-again", {"id": "tv"}).status_code == 403)
call("", "api/lock", {"id": "tv"})
check("no reset while locked", code(call("", "api/reset-password", {"id": "tv"})) == (409, "locked"))
call("", "api/unlock", {"id": "tv"})

# somebody who came in and was locked before any page looked
invite("nhanh", by="ql", teams=["kd"])
join("nhanh")
call("", "api/reset-password", {"id": "nhanh"})
check("joined is marked before the password is taken away", call("ql", "api/invite-again", {"id": "nhanh"}).status_code == 403)
store.change(lambda doc: {**doc, "people": {**doc["people"], "cho": {
    k: v for k, v in doc["people"]["cho"].items() if k != "joined"}}})
check("not known counts as joined", call("ql", "api/invite-again", {"id": "cho"}).status_code == 403)

# a link is a way in with the rights of that person
call("ql", "api/invite", {"id": "bay", "name": "Bẫy", "teams": ["kd"]})
held = call("ql", "api/invite-again", {"id": "bay"}).json()
r = call("", "api/person", {"id": "bay", "grants": {"brains": {"Shop": "edit"}}})
check("more rights than the manager gives end the link the manager has", r.json().get("links_ended") == ["bay"]
      and invites.pending("bay") is None, r.text)
check("... and the manager gets no new one", call("ql", "api/invite-again", {"id": "bay"}).status_code == 403)
own = call("", "api/invite-again", {"id": "bay"})
r = call("", "api/person", {"id": "bay", "role": "manager"})
check("a link the owner made stays", own.status_code == 200 and r.json().get("links_ended") == []
      and invites.pending("bay") is not None, r.text)
call("ql", "api/invite", {"id": "bay2", "name": "Bẫy", "teams": ["kd"]})
r = call("", "api/person", {"id": "ql", "role": "member"})
check("a manager who is one no more keeps no link", "bay2" in r.json().get("links_ended", [])
      and invites.pending("bay2") is None, r.text)
check("... and runs nothing", call("ql", "api/state").status_code == 403
      and "ql" not in store.read()["teams"]["kd"]["managers"])

# ---- 4b. any right that is the person's own ends a link a manager holds ----
call("ql2", "api/invite", {"id": "gioi", "name": "Giới", "teams": ["kd"]})
for usd in (0.5, "unlimited"):
    r = call("", "api/person", {"id": "gioi", "spend_usd": usd})
    check(f"a limit of their own ({usd}) ends the manager's link", r.json().get("links_ended") == ["gioi"]
          and invites.pending("gioi") is None, r.text)
    check("... and there is no new one", call("ql2", "api/invite-again", {"id": "gioi"}).status_code == 403)
    seen = next(p for p in call("ql2", "api/state").json()["people"] if p["id"] == "gioi")
    check("... the manager reads that something is from elsewhere", seen["elsewhere"] is True and seen["can"]["invite_again"] is False, seen)
    call("", "api/person", {"id": "gioi", "spend_usd": None})
    check("... without it they may again", call("ql2", "api/invite-again", {"id": "gioi"}).status_code == 200)
for label, route, body in (("the team's rights", "api/team", {"id": "kd", "grants": {"brains": {"Shop": "view"}}}),
                           ("the team's limit", "api/team", {"id": "kd", "spend_usd": 9}),
                           ("the common limit", "api/settings", {"default_spend_usd": 9}),
                           ("the company brain", "api/setup", {"company_brain": "Shop"})):
    r = call("", route, body)
    check(f"{label} changes: what everybody of that manager gets, the link stays", r.status_code == 200
          and invites.pending("gioi") is not None, r.text)
call("", "api/setup", {"company_brain": "Cong-ty"})
call("", "api/team", {"id": "kd", "grants": {}, "spend_usd": None})
for label, body in (("another team", {"teams": ["kd", "nd"]}), ("a role", {"role": "manager"}),
                    ("rights", {"grants": {"brains": {"Shop": "view"}}})):
    call("", "api/person", {"id": "ql2", "teams": ["kd"]})              # ql2 runs kd alone here
    call("", "api/invite-again", {"id": "gioi"})
    call("ql2", "api/invite-again", {"id": "gioi"})
    r = call("", "api/person", {"id": "gioi", **body})
    check(f"{label} of their own: the link ends", r.json().get("links_ended") == ["gioi"], r.text)
    call("", "api/person", {"id": "gioi", "role": "member", "teams": ["kd"], "grants": {}})
call("", "api/team", {"id": "nd", "managers": ["ql2"]})

# ---- 4c. the links end before the rights are written ----
call("ql2", "api/invite-again", {"id": "gioi"})
was_doc, was_name = store.path.read_bytes(), accounts.get("gioi")["name"]
real_revoke = invites.revoke
invites.revoke = fails
for label, route, body in (("a person", "api/person", {"id": "gioi", "name": "Khác", "spend_usd": 5}),
                           ("a team", "api/team", {"id": "kd", "managers": []}),
                           ("a team deleted", "api/team-delete", {"id": "kd"})):
    r = call("", route, body)
    check(f"{label}: a link that cannot be ended leaves everything as it was", r.status_code == 503
          and store.path.read_bytes() == was_doc and accounts.get("gioi")["name"] == was_name, r.text)
invites.revoke = real_revoke

# ---- 4d. who locked ----
def seen_by(who, uid):
    return next((p for p in call(who, "api/state").json()["people"] if p["id"] == uid), {})


check("nobody locked", seen_by("ql2", "nhanh").get("locked_by", 0) is None and seen_by("ql2", "nhanh")["can"]
      == {"lock": True, "unlock": False, "invite_again": False}, seen_by("ql2", "nhanh"))
call("", "api/lock", {"id": "nhanh"})
check("locked by the owner: a manager cannot unlock", call("ql2", "api/unlock", {"id": "nhanh"}).status_code == 403
      and accounts.get("nhanh")["status"] == "locked")
check("... and reads why", seen_by("ql2", "nhanh").get("locked_by") == "owner" and seen_by("ql2", "nhanh")["can"]["unlock"] is False
      and seen_by("", "nhanh")["can"]["unlock"] is True)
call("ql2", "api/lock", {"id": "nhanh"})
check("... nor by locking once more", call("ql2", "api/unlock", {"id": "nhanh"}).status_code == 403)
check("the owner unlocks", call("", "api/unlock", {"id": "nhanh"}).status_code == 200)
call("ql2", "api/lock", {"id": "nhanh"})
check("locked by a manager: a manager unlocks", seen_by("ql2", "nhanh").get("locked_by") == "manager"
      and seen_by("ql2", "nhanh")["can"] == {"lock": False, "unlock": True, "invite_again": False}
      and call("ql2", "api/unlock", {"id": "nhanh"}).status_code == 200)
call("ql2", "api/lock", {"id": "nhanh"})
check("the owner locks what a manager locked: it is the owner's now", call("", "api/lock", {"id": "nhanh"}).status_code == 200
      and call("ql2", "api/unlock", {"id": "nhanh"}).status_code == 403)
call("", "api/unlock", {"id": "nhanh"})
accounts.set_status("nhanh", "locked")
check("locked outside the app counts as the owner's", call("ql2", "api/unlock", {"id": "nhanh"}).status_code == 403
      and seen_by("ql2", "nhanh").get("locked_by") == "owner")
accounts.set_status("nhanh", "active")
call("ql2", "api/lock", {"id": "nhanh"})
accounts.set_status("nhanh", "active")
call("", "api/state")
accounts.set_status("nhanh", "locked")
check("... also after a manager's lock that was opened outside", call("ql2", "api/unlock", {"id": "nhanh"}).status_code == 403)
call("", "api/unlock", {"id": "nhanh"})
call("ql2", "api/lock", {"id": "nhanh"})
accounts.set_status("nhanh", "active")
accounts.set_status("nhanh", "locked")
check("... and when nobody looked in between", call("ql2", "api/unlock", {"id": "nhanh"}).status_code == 403
      and seen_by("ql2", "nhanh").get("locked_by") == "owner", seen_by("ql2", "nhanh"))
call("", "api/unlock", {"id": "nhanh"})

# ---- 4e. a lock does not wait for the register ----
store.change = refuses
r = call("", "api/lock", {"id": "nhanh"})
store.change = store_change
check("the owner's lock stands when nothing can be written", r.status_code == 200 and accounts.get("nhanh")["status"] == "locked"
      and r.json().get("locked_by") == "owner" and "hint" not in r.json(), r.text)
call("", "api/unlock", {"id": "nhanh"})
for before in (False, True):
    if before:      # an older note of a manager's lock is still there
        call("ql2", "api/lock", {"id": "nhanh"})
        accounts.set_status("nhanh", "active")
    store.change = refuses
    r = call("ql2", "api/lock", {"id": "nhanh"})
    store.change = store_change
    check(f"a manager's lock stands too, and says who can open it (older note: {before})", r.status_code == 200
          and r.json()["ok"] and r.json()["status"] == "locked" and r.json().get("locked_by") == "owner"
          and len(r.json().get("hint", "")) > 20, r.text)
    check("... the manager cannot", call("ql2", "api/unlock", {"id": "nhanh"}).status_code == 403
          and accounts.get("nhanh")["status"] == "locked")
    check("... the owner can", call("", "api/unlock", {"id": "nhanh"}).status_code == 200)
r = call("ql2", "api/lock", {"id": "nhanh"})
check("with the note: no hint", r.json().get("locked_by") == "manager" and "hint" not in r.json(), r.text)
store.change = refuses
r = call("", "api/lock", {"id": "nhanh"})
store.change = store_change
check("the owner takes over a manager's lock without writing", r.status_code == 200
      and call("ql2", "api/unlock", {"id": "nhanh"}).status_code == 403, r.text)
check("an unlock says nobody holds it", call("", "api/unlock", {"id": "nhanh"}).json().get("locked_by", 0) is None)

call("ql2", "api/lock", {"id": "nhanh"})
accounts.set_status("nhanh", "active")
check("(a note of a manager's lock is left on an open account)", store.read()["people"]["nhanh"].get("locked_by") == "manager")
store.change = refuses
r = call("", "api/lock", {"id": "nhanh"})
store.change = store_change
check("the owner's lock is not read as that older one", r.status_code == 200 and seen_by("", "nhanh").get("locked_by") == "owner"
      and call("ql2", "api/unlock", {"id": "nhanh"}).status_code == 403, r.text)
call("", "api/unlock", {"id": "nhanh"})
invite("vua-vao", teams=["kd"])
join("vua-vao")
store.change = refuses
r = call("", "api/lock", {"id": "vua-vao"})
store.change = store_change
check("... nor does writing down who came in stand in the way", r.status_code == 200
      and accounts.get("vua-vao")["status"] == "locked", r.text)
call("", "api/unlock", {"id": "vua-vao"})

# ---- 4g. a name and rights in one save ----
both = {"id": "nhanh", "name": "Tên mới", "spend_usd": 3}
name_was, real_rename = accounts.get("nhanh")["name"], accounts.rename
accounts.rename = fails
r = call("", "api/person", both)
accounts.rename = real_rename
check("the name fails: the rights are not saved either", code(r) == (503, "not_saved")
      and store.read()["people"]["nhanh"]["spend_usd"] is None, r.text)
store.change = refuses
r = call("", "api/person", both)
store.change = store_change
check("the rights fail: the name is not saved either", code(r) == (503, "not_saved")
      and accounts.get("nhanh")["name"] == name_was, (r.text, accounts.get("nhanh")))
check("both", call("", "api/person", both).status_code == 200 and accounts.get("nhanh")["name"] == "Tên mới"
      and store.read()["people"]["nhanh"]["spend_usd"] == 3)
call("", "api/person", {"id": "nhanh", "name": name_was, "spend_usd": None})

# ---- 4f. busy ----
live = next(iter(_business.part("live")._live.values()))
people = _business.part("people")
waits, people.WAIT_S = people.WAIT_S, 0.05
with live.acting:
    r = call("", "api/lock", {"id": "nhanh"})
    check("an action does not wait for ever", code(r) == (409, "busy") and len(r.json()["error"]) > 20
          and accounts.get("nhanh")["status"] == "active", r.text)
    check("... one who may not is told only that", code(call("nd1", "api/lock", {"id": "nhanh"}))[0] == 403)
people.WAIT_S = waits
check("... and it works afterwards", call("", "api/lock", {"id": "nhanh"}).status_code == 200
      and call("", "api/unlock", {"id": "nhanh"}).status_code == 200)

# an id used before
invite("cu", role="manager", teams=["nd"])
call("", "api/team", {"id": "nd", "managers": ["ql2", "cu"]})
accounts.remove("cu")
invite("cu", role="manager", teams=["nd"])
check("a new person under an old id runs none of its teams", list(store.read()["teams"]["nd"]["managers"]) == ["ql2"]
      and store.read()["people"]["cu"]["joined"] is False)

# ---- 5. answers and errors ----
body = {"id": "nd1", "name": "x"}
r = call("", "api/person", {**body, "rev": 1})
check("a stale rev is refused, with the one of now", code(r) == (409, "stale") and r.json()["rev"] == store.read()["rev"], r.text)
for bad in (None, "1", 1.5, True, -1):
    check(f"rev {bad!r}: 400", code(call("", "api/person", {**body, "rev": bad})) == (400, "no_rev"))
n = len(accounts.listed())
check("a stale invite makes no account", code(call("", "api/invite", {"id": "tre", "name": "x", "rev": 1})) == (409, "stale")
      and len(accounts.listed()) == n)
owner = env.client("")
for label, kw in (("not JSON", {"content": b"{", "headers": {"content-type": "application/json"}}),
                  ("a list", {"json": [1]}), ("a form", {"data": {"id": "tv"}}),
                  ("no type", {"content": b"{}"}), ("NaN", {"content": b'{"rev":NaN}', "headers": {"content-type": "application/json"}}),
                  ("nested", {"content": b"[" * 30000, "headers": {"content-type": "application/json"}}),
                  ("half a character", {"content": b'{"id":"\\ud800"}', "headers": {"content-type": "application/json"}}),
                  ("too big", {"json": {"id": "x" * 70000}}), ("not text", {"content": b"\xff\xfe", "headers": {
                      "content-type": "application/json"}})):
    r = owner.post(PAGE + "api/lock", **kw)
    check(f"{label}: 400", r.status_code == 400 and r.json()["ok"] is False and r.json()["code"] == "bad_body", r.text)
r = owner.post(PAGE + "api/lock", json={"id": "nd1", "rev": store.read()["rev"]}, headers={"Origin": "https://evil.example"})
check("another site's page is refused by the core", r.status_code == 403 and accounts.get("nd1")["status"] == "active")
check("unknown key: 400", code(call("", "api/lock", {"id": "nd1", "why": 1})) == (400, "unknown_field"))

main_thread, seen = threading.get_ident(), []
real_listed = accounts.listed
accounts.listed = lambda: seen.append(threading.current_thread().name) or real_listed()
call("", "api/state")
accounts.listed = real_listed
check("the work runs in a worker thread, not on the event loop", seen and all("asyncio_" in n or "ThreadPool" in n for n in seen), seen)

whole = store.path.read_bytes()
store.path.write_bytes(b"{")
for route, body in (("api/state", None), ("api/options", None), ("api/invite", {"id": "z", "name": "z"}), ("api/lock", T)):
    r = call("", route, body)
    check(f"a broken file, {route}: 503 with a sentence", code(r) == (503, "store_broken") and len(r.json()["error"]) > 20, r.text)
    check(f"... closed for a manager, {route}", call("ql2", route, body).status_code == 403)
check("... and not written over", store.path.read_bytes() == b"{")
store.path.write_bytes(whole)
with config._SETTINGS_LOCK:
    kept = config.read_settings()["auth"]
real_enabled = config.auth_enabled
config.auth_enabled = lambda *_a: False
r = call("", "api/invite", {"id": "khoa", "name": "x"})
check("the owner has no password", code(r) == (409, "owner_needs_password") and call("", "api/state").json()["needs_password"]
      and accounts.get("khoa") is None, r.text)
config.auth_enabled = real_enabled

# ---- 6. the security log ----
at = len(lines())
invite("nk", teams=["kd"])
call("ql2", "api/lock", {"id": "nk"})
call("ql2", "api/lock", {"id": "nk"})             # already locked: nothing changed
call("", "api/unlock", {"id": "nk"})
call("ql2", "api/lock", {"id": "ql"})             # somebody they may not lock? a member of their team now
call("", "api/invite-again", {"id": "nk"})
call("", "api/reset-password", {"id": "nk"})
call("", "api/person", {"id": "nk", "name": "Nhật Ký", "spend_usd": 2})
call("", "api/settings", {"default_spend_usd": 3})
call("", "api/settings", {"default_spend_usd": "x"})
EXPECTED = [("owner", "invite person:nk role=member teams=kd"), ("ql2", "lock person:nk"), ("owner", "unlock person:nk"),
            ("ql2", "lock person:ql"), ("owner", "new link person:nk"), ("owner", "reset password person:nk"),
            ("owner", "edit person:nk name, spend_usd"), ("owner", "settings default_spend_usd")]
check("each change leaves one line: who, whom, what", lines()[at:] == EXPECTED, lines()[at:])
everything = (env.state / security_log.LOG_NAME).read_text(encoding="utf-8")
check("... never a link", "invite#" not in everything and LINK["nk"]["url_path"].split("#")[1] not in everything)
check("no password or hash was ever answered", "password_hash" not in OUT and "matkhau" not in OUT and "salt" not in OUT)

print()
if _fails:
    print(f"FAIL {len(_fails)}: " + ", ".join(_fails))
    sys.exit(1)
print("ALL OK")
