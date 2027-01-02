"""The declared question kind "team_chat": who runs the group chats of a team (server/access.py).

    python tests/run.py access_team_chat      (no network)

Contract, with a fake provider:
1. Four questions, each with exactly its own fields. Only an exact True allows; a list and a dict are rebuilt from
   what has the right shape, so nothing else a provider puts in them gets through.
2. Anything strange, a provider that raises, one that does not declare the kind (never asked), no provider, a locked
   account and nobody at all: False, [] or None, and nothing raises.
3. The owner is never asked: yes to both rights, and no teams of their own.
4. A brain that is somebody's private one is refused without asking, its own person's included.
5. What a provider's error says is not logged, and a failed question counts as a doubt, not as a real no.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import contextlib
import io
import os
import tempfile
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="javis-access-team-chat-"))
(_STATE / "brains").mkdir()
os.environ.update(JAVIS_STATE_DIR=str(_STATE), BRAINS_DIR=str(_STATE / "brains"))

import access           # noqa: E402
import accounts         # noqa: E402
import config as c      # noqa: E402
import identity         # noqa: E402
import own_sub_brain    # noqa: E402
import plugin_api       # noqa: E402
import plugins_host     # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
for uid in ("ql", "khoa"):
    accounts.create(uid, uid)
accounts.set_status("khoa", accounts.LOCKED)
# No bundled plugin here: the provider is a fake one.
plugins_host.BUNDLED_DIR = _STATE / "bundled"
plugins_host.BUNDLED_DIR.mkdir(parents=True, exist_ok=True)
plugins_host._load_all(None, scope_vault=False)

KD, SHOP = "a" * 32, "Shop"
(_STATE / "brains" / SHOP).mkdir()
SECRET = "words-of-a-provider-error"
RAISES = object()
asked = []


def use(answer, kinds=("team_chat",)):
    def provider(q):
        asked.append(dict(q))
        if answer is RAISES:
            raise RuntimeError(SECRET)
        return answer
    asked.clear()
    access.clear_provider()
    access.set_provider(provider, "fake", kinds=kinds)


def ask_all(who="ql"):
    return (access.team_chat_manage(who, KD, SHOP), access.team_chat_member(who, KD), access.team_chat_teams(who),
            access.team_chat_team(KD))


NOTHING = (False, False, [], None)
OWNER_GETS = (True, True, [])

# 1. the questions and the right answers
use(True)
ask_all()
BASE = {"version": 1, "user_id": "ql", "via": "", "need": "member", "kind": "team_chat"}
WANTED = [{**BASE, "what": "manage", "business_team": KD, "brain": SHOP}, {**BASE, "what": "member", "business_team": KD},
          {**BASE, "what": "teams"}, {**BASE, "what": "team", "business_team": KD, "user_id": "owner"}]
check("each question has exactly its fields", asked == WANTED, asked)
check("an exact True is a yes", ask_all()[:2] == (True, True))
ROW = {"business_team": KD, "name": "Kinh doanh", "brains": [SHOP], "people": ["ql"]}
use([ROW])
check("a list of teams", access.team_chat_teams("ql") == [ROW])
check("... also for a principal", access.team_chat_teams(identity.user("ql", "session")) == [ROW]
      and asked[-1]["via"] == "session")
use({"name": "Kinh doanh", "spend_usd": 5})
check("a team: its name and nothing else", access.team_chat_team(KD) == {"name": "Kinh doanh"})
OTHER = {**ROW, "business_team": "b" * 32}
use([5, None, "x", {"name": 1}, {**ROW, "name": ""}, {**ROW, "business_team": ""}, {**ROW, "business_team": 5},
     {**ROW, "brains": "Shop"}, {**ROW, "people": {"ql": 1}}, {k: v for k, v in ROW.items() if k != "brains"},
     {**ROW, "brains": [SHOP, 5, "", SHOP, None], "people": ["ql", "ql", "owner", "A B", 7, ["ql"]], "grants": {"x": 1}},
     {**ROW, "name": "the same team twice"}, OTHER])
check("what has the wrong shape is left out of the list", access.team_chat_teams("ql") == [ROW, OTHER],
      access.team_chat_teams("ql"))

# 2. everything else is a no
for bad in (1, "yes", None, {"teams": 1}, [{"name": 1}], RAISES, False, {}, [], ("x",), b"x", object()):
    use(bad)
    with contextlib.redirect_stderr(io.StringIO()):
        got = ask_all()
    check(f"a strange answer is a no: {'raises' if bad is RAISES else repr(bad)[:30]}", got == NOTHING, got)
use([ROW], kinds=("background", "spend"))
check("a provider that does not declare it is not asked", (ask_all(), asked) == (NOTHING, []), asked)
check("... and the owner goes on", ask_all("owner")[:3] == OWNER_GETS and not asked)
use(True)
for who in ("khoa", "nobody-here", "", None, 5, identity.NOBODY, "A B"):
    check(f"no open account: {who!r}", ask_all(who)[:3] == NOTHING[:3])
check("... never asked about", [q for q in asked if q["user_id"] != "owner"] == [], asked)
asked.clear()
for odd in ("", None, 5, ["x"], {}):
    check(f"no such team or brain: {odd!r}", (access.team_chat_manage("ql", odd, SHOP), access.team_chat_member("ql", odd),
          access.team_chat_team(odd), access.team_chat_manage("ql", KD, odd)) == (False, False, None, False))
check("... never asked about", asked == [], asked)
access.clear_provider()
check("no provider: nothing for staff, the owner goes on", ask_all() == NOTHING and ask_all("owner")[:3] == OWNER_GETS)

# 3. the owner
use(False)
check("the owner is not asked about their own rights", ask_all("owner")[:3] == OWNER_GETS
      and [q["what"] for q in asked] == ["team"], asked)

# 4. somebody's private brain
use(True)
own = own_sub_brain.create("ql", SHOP, brains_dir=str(_STATE / "brains"))["folder"]
asked.clear()
check("a private brain holds no group of a team, and nobody is asked", not access.team_chat_manage("ql", KD, own)
      and asked == [], asked)
check("... its parent does", access.team_chat_manage("ql", KD, SHOP))
use([{**ROW, "brains": [own, SHOP]}, {**OTHER, "brains": [own]}])
check("the picker does not offer it", [t["brains"] for t in access.team_chat_teams("ql")] == [[SHOP], []],
      access.team_chat_teams("ql"))

# 5. errors
use(RAISES)
err, before = io.StringIO(), access.doubts()
with contextlib.redirect_stderr(err):
    ask_all()
check("what the error says is not logged", "RuntimeError" in err.getvalue() and SECRET not in err.getvalue(), err.getvalue())
check("a question that failed is a doubt", access.doubts() == before + 4, access.doubts() - before)
use(False)
before = access.doubts()
ask_all()
check("a real no is none", access.doubts() == before)

# the contract with plugins
now = plugin_api.contract()["access"]
check("the contract lists the kind, its fields and its questions", "team_chat" in now["declared_kinds"]
      and now.get("team_chat_question_keys") == ["brain", "business_team", "kind", "what"]
      and now.get("team_chat_whats") == ["manage", "member", "teams", "team"])
for key in ("team_chat_question_keys", "team_chat_whats"):
    full = plugin_api.contract()
    less = {**full, "access": {**full["access"], key: full["access"].get(key, [])[1:]}}
    check(f"taking one of {key} away is a broken promise", len(plugin_api.broken_promises(full, less)) == 1)
check("the fallback is a no", access.FALLBACKS["team_chat"] is False and access.DECLARED_KINDS[-1] == "team_chat")

access.clear_provider()
print("\n" + ("ALL OK" if not _fails else f"{len(_fails)} FAIL: {_fails}"))
raise SystemExit(1 if _fails else 0)
