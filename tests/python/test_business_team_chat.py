"""ThinkOS Business: who runs the group chats of a team, asked through the core's own functions.

    python tests/run.py business_team_chat      (no network, no vendor sign-in)

1. A manager of the team, on a brain of that team or the company brain; whoever is in the team is a member of it. A
   lock, a demotion, a removal counts at the next question.
2. The picker of a manager: their own teams, who is in them with an open account, the brains of a group.
3. A team is known by a random uid: made with the team, kept through every edit, never sent in or shown. A team deleted
   and made again under the same name is another one.
4. Teams from before get a uid once, when the plugin starts. When that cannot be written they have none, in memory
   neither, and get one at the next edit of the team.
5. Every doubt is a no: no uid, one that two teams have, a broken register, the plugin turned off.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import contextlib
import io
import json
import re
import tempfile
from pathlib import Path

import _business            # noqa: E402

env = _business.boot()
access, accounts, store = env.access, env.accounts, env.store
live = _business.part("live")

import security_log         # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


PAGE = "/ext/thinkos-business/"
SHOP, CONG_TY, OTHER, RIENG = "Shop", "Cong-ty", "Kho", "Rieng"
for brain in (SHOP, CONG_TY, OTHER, RIENG):
    (env.brains / brain / "Javis").mkdir(parents=True)
OUT = []


def call(uid, route, body=None):
    browser = env.client(uid)
    r = browser.get(PAGE + route) if body is None else browser.post(PAGE + route, json={"rev": store.read()["rev"], **body})
    OUT.append(r.text)
    return r


def post_team(**body):
    return call("", "api/team", body)


def person(uid, **more):
    return call("", "api/person", {"id": uid, **more})


def uid_of(team_id):
    return store.read()["teams"][team_id].get("uid", "")


def m(uid, team, brain):
    return access.team_chat_manage(uid, team, brain)


# ---- the setup, through the routes ----
call("", "api/setup", {"company_brain": CONG_TY})
for uid in ("ql", "ql2", "tv", "khoa", "ngoai"):
    accounts.create(uid, uid)
for uid in ("ql", "ql2", "khoa"):
    person(uid, role="manager")
made = post_team(name="Kinh doanh", managers=["ql", "khoa"], grants={"brains": {SHOP: "view"}})
kd = made.json().get("id")
mkt = post_team(name="Marketing", managers=["ql2"], grants={"brains": {OTHER: "edit"}}).json().get("id")
person("tv", teams=[kd])
person("ngoai", teams=[])
person("ql", grants={"brains": {RIENG: "edit"}})
accounts.set_status("khoa", accounts.LOCKED)
KD, MKT = uid_of(kd), uid_of(mkt)
check("a new team has a random uid", all(re.fullmatch("[0-9a-f]{32}", u) for u in (KD, MKT)) and KD != MKT, (KD, MKT))

# ---- 1. who runs them, who is in ----
check("a manager: own team's brain and the company brain, nothing else",
      [m("ql", KD, b) for b in (SHOP, CONG_TY, OTHER)] == [True, True, False])
check("not for another team, not for a member, not when locked",
      [m("ql", MKT, CONG_TY), m("tv", KD, SHOP), m("khoa", KD, SHOP)] == [False] * 3)
check("a brain granted to the manager alone is not the team's", access.brain_writable("ql", RIENG) and not m("ql", KD, RIENG))
check("who is in the team", [access.team_chat_member(u, KD) for u in ("ql", "tv", "khoa", "ql2", "ngoai", "la")]
      == [True, True, False, False, False, False])
check("the owner: everything, and no teams of their own", m("owner", KD, OTHER) and access.team_chat_member("owner", KD)
      and access.team_chat_teams("owner") == [])
check("the name of a team", access.team_chat_team(KD) == {"name": "Kinh doanh"} and access.team_chat_team("f" * 32) is None)
accounts.set_status("khoa", accounts.ACTIVE)
check("unlocked: at once", m("khoa", KD, SHOP) and access.team_chat_member("khoa", KD))
accounts.set_status("khoa", accounts.LOCKED)

# ---- 2. the picker ----
check("the picker lists only own teams", [t["name"] for t in access.team_chat_teams("ql")] == ["Kinh doanh"])
mine = access.team_chat_teams("ql")[0]
check("... with the brains of a group and who can be added", mine["business_team"] == KD
      and sorted(mine["brains"]) == [CONG_TY, SHOP] and sorted(mine["people"]) == ["ql", "tv"], mine)
check("... and manage says yes to each of them", all(m("ql", KD, b) for b in mine["brains"]))
check("nothing for a member or a locked manager", access.team_chat_teams("tv") == access.team_chat_teams("khoa") == [])
store.change(lambda doc: {**doc, "company_brain": ""})
check("no company brain: no nameless one either", access.team_chat_teams("ql")[0]["brains"] == [SHOP]
      and not m("ql", KD, CONG_TY))
ask = access._current_provider()
Q = {"version": 1, "user_id": "ql", "via": "session", "need": "member", "kind": "team_chat"}
check("... also asked straight", ask({**Q, "what": "manage", "business_team": KD, "brain": ""}) is False
      and ask({**Q, "what": "manage", "business_team": KD, "brain": SHOP}) is True)
store.change(lambda doc: {**doc, "company_brain": CONG_TY})
check("odd questions are no", not any(ask({**Q, **x}) for x in (
    {}, {"what": "new"}, {"what": ["teams"]}, {"what": "member"}, {"what": "member", "business_team": [KD]},
    {"what": "member", "business_team": kd}, {"what": "manage", "business_team": KD},
    {"what": "manage", "business_team": KD, "brain": [SHOP]}, {"what": "team", "business_team": KD},
    {"what": "teams", "need": "admin"}, {"what": "teams", "need": "plugin"})))

# ---- a change counts at the next question ----
person("tv", teams=[])
check("out of the team", not access.team_chat_member("tv", KD) and "tv" not in access.team_chat_teams("ql")[0]["people"])
person("tv", teams=[kd])
person("ql", role="member")
m_after = m("ql", KD, SHOP)
check("no longer a manager: no at the next question", not m_after and access.team_chat_teams("ql") == []
      and access.team_chat_member("ql", KD))
person("ql", role="manager")
check("a manager again, but not of this team", not m("ql", KD, SHOP))
post_team(id=kd, managers=["ql"])
check("... until the owner says so", m("ql", KD, SHOP))
accounts.remove("tv")
accounts.create("tv", "Người khác")
check("a new account under an old id is in nothing", not access.team_chat_member("tv", KD)
      and "tv" not in access.team_chat_teams("ql")[0]["people"])
person("tv", teams=[kd])
check("... until somebody puts it there", access.team_chat_member("tv", KD))
person("ngoai", role="manager")
post_team(id=mkt, managers=["ql2", "ngoai"])
check("a second manager of Marketing", m("ngoai", MKT, OTHER) and len(access.team_chat_teams("ngoai")) == 1)
accounts.remove("ngoai")
accounts.create("ngoai", "Người khác")
check("the register still names the manager who was removed", "ngoai" in store.read()["teams"][mkt]["managers"]
      and store.read()["people"]["ngoai"]["role"] == "manager")
check("a new account under a removed manager's id does not manage", m("ngoai", MKT, OTHER) is False)
check("... and is offered no team", access.team_chat_teams("ngoai") == [])
check("... asked straight too", access._current_provider()({**Q, "user_id": "ngoai", "what": "teams"}) is False)
call("", "api/offboard", {"id": "khoa"})
check("somebody let go is nobody", not m("khoa", KD, SHOP) and accounts.get("khoa") is None
      and access.team_chat_teams("ql")[0]["people"] == ["ql", "tv"])

# ---- 3. the uid ----
before = store.read()["rev"]
check("the uid cannot be sent in", [post_team(uid="x").status_code, post_team(name="Mới", uid="a" * 32).status_code,
                                    post_team(id=kd, uid="a" * 32).status_code] == [400] * 3
      and store.read()["rev"] == before and uid_of(kd) == KD)
post_team(id=kd, name="Bán hàng", grants={"brains": {SHOP: "edit"}}, spend_usd=3)
check("every edit keeps it, and the name is the new one", uid_of(kd) == KD
      and access.team_chat_team(KD) == {"name": "Bán hàng"})
post_team(id=kd, name="Kinh doanh")
call("", "api/team-delete", {"id": kd})
check("deleted: nobody's, and no name", not m("ql", KD, CONG_TY) and not access.team_chat_member("tv", KD)
      and access.team_chat_team(KD) is None)
old_id, old_uid = kd, KD
new_id = post_team(name="Kinh doanh", managers=["ql"]).json()["id"]
person("tv", teams=[new_id])
new_uid = uid_of(new_id)
check("deleted and made again under the same name: another team",
      new_id == old_id and new_uid != old_uid and not access.team_chat_member("tv", old_uid))
check("... with its own people", access.team_chat_member("tv", new_uid) and not m("ql", old_uid, CONG_TY)
      and m("ql", new_uid, CONG_TY))
for uid in ("", "ql"):
    call(uid, "api/state")
call("", "api/options")
log = json.dumps(security_log.recent(500), ensure_ascii=False)
check("no answer and no log line names a uid", not [u for u in (KD, MKT, new_uid) if u in "".join(OUT) + log])

# ---- 4. teams from before ----
OLD = {"version": 1, "rev": 7, "people": {}, "company_brain": "", "default_spend_usd": 1.0, "teams": {
    "a": {"name": "A", "managers": [], "grants": {}, "spend_usd": None}, "b": {"name": "B"}, "c": {"name": "C", "uid": ""},
    "d": {"name": "D", "uid": "c" * 32}}}


def older_install(doc):
    """A data folder with this register, as an older version left it."""
    folder = Path(tempfile.mkdtemp(prefix="javis-business-old-"))
    (folder / ".business_people.json").write_text(json.dumps(doc), encoding="utf-8")
    return folder


def start(folder):
    """The plugin starting there; what it says on stderr."""
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        begun = live.Live(folder, accounts, lambda: [])
    return begun, err.getvalue()


def uids(business):
    return [team.get("uid", "") for team in business.store.read()["teams"].values()]


folder = older_install(OLD)
first = start(folder)[0]
uids_first = uids(first)
rev = first.store.read()["rev"]
second = start(folder)[0]
uids_second = uids(second)
check("teams made before get a uid once, and keep it", uids_first == uids_second and all(uids_first)
      and len(set(uids_first)) == 4 and uids_first[3] == "c" * 32, (uids_first, uids_second))
check("... in one write, and none at the next start", rev == 8 and second.store.read()["rev"] == 8)
plain = json.loads((folder / ".business_people.json").read_text(encoding="utf-8"))
check("... and nothing else changed", {**plain, "rev": 7, "teams": {
    tid: {k: v for k, v in t.items() if k != "uid"} for tid, t in plain["teams"].items()}}
    == {**OLD, "teams": {tid: {k: v for k, v in t.items() if k != "uid"} for tid, t in OLD["teams"].items()}})
empty = Path(tempfile.mkdtemp(prefix="javis-business-empty-"))
start(empty)
check("an install with no teams: no file is made", list(empty.iterdir()) == [])

Store = _business.part("store").Store
real_write = Store._write


def write_fails(*_a):
    raise OSError("no room for somebody")


folder = older_install(OLD)
was = (folder / ".business_people.json").read_bytes()
Store._write = write_fails
stuck, said = start(folder)
Store._write = real_write
check("not written: the plugin starts, and those teams have no uid, in memory neither", uids(stuck) == ["", "", "", "c" * 32]
      and (folder / ".business_people.json").read_bytes() == was, uids(stuck))
check("... said once, with what to do and without the words of the error", said.count("\n") == 1
      and "restart ThinkOS" in said and "save each team once" in said and "somebody" not in said, said)
twins = older_install({**OLD, "teams": {t: {"name": f"Ten-{t}", "uid": "c" * 32} for t in ("x", "y")}})
twin, said = start(twins)
check("two teams with one uid: said once at start, without names, and both refused", said.count("\n") == 1
      and "same uid" in said and "Ten-" not in said and "c" * 32 not in said
      and twin.provider({**Q, "user_id": "owner", "what": "team", "business_team": "c" * 32}) is False, said)
check("nothing is said about a sound register", start(older_install(OLD))[1] == "")
check("... no question matches them", stuck.provider({**Q, "user_id": "owner", "what": "team", "business_team": ""}) is False)
check("... the next start gives them one", all(uids(start(folder)[0])))

(folder / ".business_people.json").write_text("{broken", encoding="utf-8")
broken = start(folder)[0]
check("a broken register: the plugin starts and writes nothing over it",
      (folder / ".business_people.json").read_text(encoding="utf-8") == "{broken"
      and broken.provider({**Q, "user_id": "owner", "what": "team", "business_team": "c" * 32}) is False)


def put_uid(team_id, value):
    def edit(doc):
        row = {k: v for k, v in doc["teams"][team_id].items() if k != "uid"}
        return {**doc, "teams": {**doc["teams"], team_id: row if value is None else {**row, "uid": value}}}
    store.change(edit)


# ---- 5. doubts ----
for bad in (None, "", 5, "short", "G" * 32, ["a" * 32]):
    put_uid(new_id, bad)
    check(f"a team with the uid {bad!r} cannot be used", access.team_chat_teams("ql") == []
          and not access.team_chat_member("tv", "") and not access.team_chat_member("tv", str(bad))
          and access.team_chat_team(str(bad)) is None)
check("without a uid nothing matches", not access.team_chat_member("tv", ""))
post_team(id=new_id, spend_usd=1)
healed = uid_of(new_id)
check("... until the owner edits the team", access.team_chat_member("tv", healed) and healed not in (old_uid, new_uid))
put_uid(new_id, MKT)
check("a uid that two teams have is neither's", not m("ql", MKT, CONG_TY) and not m("ql2", MKT, CONG_TY)
      and access.team_chat_teams("ql2") == [] and access.team_chat_team(MKT) is None)
put_uid(new_id, healed)
check("... and back", m("ql", healed, CONG_TY) and m("ql2", MKT, CONG_TY))

good = store.path.read_bytes()
store.path.write_bytes(b"{broken")
with contextlib.redirect_stderr(io.StringIO()):
    got = (m("ql", healed, CONG_TY), access.team_chat_member("tv", healed), access.team_chat_teams("ql"),
           access.team_chat_team(healed))
check("a broken register: no to all of it", got == (False, False, [], None), got)
check("... but the owner", m("owner", healed, CONG_TY))
store.path.write_bytes(good)
check("repaired: back", m("ql", healed, CONG_TY))
_business.turn(False)
check("the plugin off: no to all of it", (m("ql", healed, CONG_TY), access.team_chat_member("tv", healed),
      access.team_chat_teams("ql"), access.team_chat_team(healed)) == (False, False, [], None))
_business.turn(True)
check("on again: the same uid, the same answers", m("ql", healed, CONG_TY) and uid_of(new_id) == healed)

print("\n" + ("ALL OK" if not _fails else f"{len(_fails)} FAIL: {_fails}"))
raise SystemExit(1 if _fails else 0)
