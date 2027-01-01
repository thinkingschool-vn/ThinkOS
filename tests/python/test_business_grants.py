"""ThinkOS Business: what a person effectively has, from their own grants and those of their teams.

    python tests/run.py business_grants
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import os
import sys
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-business-grants-")

import _business   # noqa: E402

grants = _business.part("grants")
freeze = _business.part("store")._freeze
effective, sources = grants.effective, grants.sources
_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


SINCE = 1798765432.125
T = 1798765000.5


def key(provider="openrouter", account="main", added_at=T):
    return {"provider": provider, "account": account, "added_at": added_at}


def doc(person=None, teams=None, **top):
    """A register with one person, "lan", and these teams."""
    return {"version": 1, "rev": 1, "default_spend_usd": 1.0, "company_brain": "", "teams": teams or {},
            "people": {"lan": {"since": SINCE, "role": "member", "teams": [], "grants": {}, "spend_usd": None,
                               **(person or {})}}, **top}


def team(spend=None, managers=(), **given):
    return {"name": "x", "managers": list(managers), "grants": given, "spend_usd": spend}


def lan(*args, **kw):
    return effective(doc(*args, **kw), "lan", SINCE)


def nothing(e):
    return not (e.role or e.teams or e.brains or e.connections or e.ai_accounts or e.models or e.background
                or e.channels) and e.spend_usd == 0


# 1. Levels: the highest of every source
A = team(brains={"Shop": "view", "Kho": "edit"}, connections={"pos": "readonly", "ads": "full"}, background="reminder",
         channels=["telegram"])
B = team(brains={"Shop": "edit"}, connections={"pos": "safe", "ads": "readonly"}, background="loop", channels=["zalo"])
both = lan({"teams": ["a", "b"]}, {"a": A, "b": B})
check("two teams: the highest brain level", both.brains == {"Shop": "edit", "Kho": "edit"}, both.brains)
check("... connection level", both.connections == {"pos": "safe", "ads": "full"}, both.connections)
check("... background level", both.background == "loop")
check("... and every channel", both.channels == {"telegram", "zalo"})
check("the same whichever team comes first", lan({"teams": ["b", "a"]}, {"a": A, "b": B}).brains == both.brains)
one = lan({"teams": ["a"]}, {"a": A, "b": B})
check("out of one team: what only it gave is gone", one.brains == {"Shop": "view", "Kho": "edit"}
      and one.connections == {"pos": "readonly", "ads": "full"} and one.background == "reminder"
      and one.channels == {"telegram"}, one)
own = lan({"grants": {"brains": {"Rieng": "view"}}}, {"a": A})
check("in no team: their own grants", own.brains == {"Rieng": "view"} and own.teams == () and own.role == "member")
check("own and team add up", lan({"teams": ["a"], "grants": {"brains": {"Shop": "edit"}}}, {"a": A}).brains["Shop"]
      == "edit")

# 2. Which teams count
check("a team that does not exist gives nothing", lan({"teams": ["ghost", "a"]}, {"a": A}).teams == ("a",))
listed = lan({"role": "manager"}, {"a": team(managers=["lan"], brains={"Shop": "edit"})})
check("a team that lists them while they do not name it gives nothing", listed.teams == () and not listed.brains)
MANAGED = {"a": team(managers=["lan"]), "b": team(managers=["tam"]), "c": team(managers=["lan"])}
check("a manager manages the teams that list them, among their own",
      grants.manages(doc({"role": "manager", "teams": ["a", "b"]}, MANAGED), "lan") == ("a",))
check("a member listed as manager manages nothing",
      grants.manages(doc({"teams": ["a", "b"]}, MANAGED), "lan") == ())
check("a stranger manages nothing", grants.manages(doc(), "ai-do") == ())

# 3. Who counts at all
check("another account under the same id has nothing", nothing(effective(doc({"role": "manager", "grants": {
    "brains": {"Shop": "edit"}}}), "lan", SINCE + 1)))
check("a stranger has nothing", nothing(effective(doc(), "ai-do", SINCE)))
check("a record with no usable since is nobody's", all(nothing(effective(doc({"since": bad}), "lan", bad))
                                                       for bad in (0, 0.0, None, True, "1", -1)))
check("an id that is no text", all(nothing(effective(doc(), bad, SINCE)) for bad in (None, 3, [], "")))

# 4. AI accounts and models
OR = {"ai_accounts": [key()]}
e = lan({"teams": ["a"]}, {"a": team(**OR)})
check("a granted AI account, by its exact sign-in", e.ai_accounts == {("openrouter", "main", T)})
check("no list for the card: every model", e.models == {"openrouter": None}, e.models)
e = lan({"teams": ["a", "b"]}, {"a": team(**OR, models={"openrouter": ["m1"]}),
                                "b": team(ai_accounts=[key(account="acc_2")], models={"openrouter": ["m2"]})})
check("two lists: the union", e.models == {"openrouter": {"m1", "m2"}}, e.models)
e = lan({"teams": ["a", "b"]}, {"a": team(**OR, models={"openrouter": ["m1"]}), "b": team(**OR)})
check("every model wins over a list", e.models == {"openrouter": None})
e = lan({"teams": ["a", "b"]}, {"a": team(**OR, models={"openrouter": ["m1"]}), "b": team(models={"openrouter": ["m2"]})})
check("a list from a source that grants no account of the card gives nothing", e.models == {"openrouter": {"m1"}})
check("... nor on its own", lan({"grants": {"models": {"openrouter": ["m2"]}}}).models == {})
check("an empty list is no model", lan({"grants": {**OR, "models": {"openrouter": []}}}).models == {"openrouter": set()})
check("a list of one card does not limit another", lan({"grants": {
    "ai_accounts": [key(), key("groq")], "models": {"openrouter": ["m1"]}}}).models == {"openrouter": {"m1"}, "groq": None})
e = lan({"grants": {"ai_accounts": [key("antigravity-cli")]}})
check("Antigravity is never granted", not e.ai_accounts and not e.models)

# 5. The daily limit
check("nothing set: the common one", lan().spend_usd == 1.0)
check("the common one may be unlimited", lan(default_spend_usd="unlimited").spend_usd is None)
check("a team's wins over the common one, also when lower", lan({"teams": ["a"]}, {"a": team(0.5)}).spend_usd == 0.5)
check("the highest team that set one", lan({"teams": ["a", "b", "c"]}, {"a": team(2), "b": team(5), "c": team()})
      .spend_usd == 5)
check("unlimited in one team wins", lan({"teams": ["a", "b"]}, {"a": team(2), "b": team("unlimited")}).spend_usd is None)
check("their own wins over a higher team", lan({"teams": ["a"], "spend_usd": 0.25}, {"a": team(9)}).spend_usd == 0.25)
check("... and over an unlimited one", lan({"teams": ["a"], "spend_usd": 0}, {"a": team("unlimited")}).spend_usd == 0)
check("their own may be unlimited", lan({"spend_usd": "unlimited"}).spend_usd is None)
for bad in ("lots", "Unlimited", True, False, -1, float("nan"), float("inf"), [], {}, 10 ** 400):
    check(f"a limit that is not understood is 0: {str(bad)[:12]}", lan({"spend_usd": bad}).spend_usd == 0
          and lan({"teams": ["a"]}, {"a": team(bad)}).spend_usd == 0 and lan(default_spend_usd=bad).spend_usd == 0)
check("a limit left out is the next level's", effective({"people": {"lan": {"since": SINCE}},
                                                         "default_spend_usd": 3}, "lan", SINCE).spend_usd == 3)
check("no common limit at all is 0", effective({"people": {"lan": {"since": SINCE}}}, "lan", SINCE).spend_usd == 0)

# 6. The company brain
check("everyone with a record sees it", lan(company_brain="Cong-ty").brains == {"Cong-ty": "view"})
check("a grant to edit it stays", lan({"grants": {"brains": {"Cong-ty": "edit"}}}, company_brain="Cong-ty").brains
      == {"Cong-ty": "edit"})
check("a stranger does not", nothing(effective(doc(company_brain="Cong-ty"), "ai-do", SINCE)))

# 7. Anything malformed is not granted, and nothing raises
JUNK = (None, True, 7, "text", [], [[]], [{}], {"x": []}, {"x": None}, {7: "edit"}, {"": "edit"}, {"x": "admin"},
        {"x": {"y": 1}}, [None, 3, {"provider": "openrouter"}], ["slack", 4, ["telegram"]])
GOOD = {"brains", "connections", "ai_accounts", "models", "background", "channels"}
bad_reads = [(field, junk) for field in GOOD for junk in JUNK
             if not (lambda e: not (e.brains or e.connections or e.ai_accounts or e.models or e.background or e.channels))
             (lan({"grants": {field: junk}}))]
check("malformed grants give nothing", not bad_reads, bad_reads)
check("malformed grants as a whole give nothing", all(not lan({"grants": j}).brains for j in JUNK))
for field in ("teams", "role", "grants"):
    check(f"a malformed {field} never raises", all(lan({field: j}).role == "member" for j in JUNK))
check("malformed teams never raise", all(lan({"teams": ["a"]}, {"a": j}).brains == {} for j in JUNK)
      and all(effective({**doc({"teams": ["a"]}), "teams": j}, "lan", SINCE).teams == () for j in JUNK
              if not isinstance(j, dict)))
check("malformed people never raise", all(nothing(effective({"people": j}, "lan", SINCE)) for j in JUNK)
      and all(nothing(effective({"people": {"lan": j}}, "lan", SINCE)) for j in JUNK))
check("a role that is not understood is a member", lan({"role": "admin"}).role == "member")
keyed = [key(added_at=bad) for bad in (None, 0, -1, True, "5", float("nan"), 10 ** 400)] + [
    key(provider=""), key(provider=3), key(account=""), key(account=None)]
check("an AI account with no exact sign-in is not granted", not lan({"grants": {"ai_accounts": keyed}}).ai_accounts)
for bad in (None, "m1", 5, {"m1": 1}, [None, 3, ""]):
    got = lan({"grants": {**OR, "models": {"openrouter": bad}}}).models
    check(f"a model list that is not understood is no model, never all: {bad!r}", got == {"openrouter": set()}, got)
check("... and so is the whole table", all(lan({"grants": {**OR, "models": bad}}).models == {"openrouter": set()}
                                           for bad in (None, [], "x", 3)))

# 8. Views from the store read the same as plain data, and the answer cannot be changed
rich = doc({"teams": ["a", "b"], "grants": {**OR, "models": {"openrouter": ["m1"]}}}, {"a": A, "b": B})
check("a read-only view reads the same", effective(freeze(rich), "lan", SINCE) == effective(rich, "lan", SINCE))


def raises(fn):
    try:
        fn()
    except (TypeError, AttributeError):
        return True
    return False


check("the result is read-only", raises(lambda: both.brains.update(x="edit")) and raises(
    lambda: setattr(both, "role", "manager")))

# 9. Where each right comes from
src = sources(doc({"teams": ["a", "b"], "grants": {"brains": {"Shop": "view"}, **OR, "models": {"openrouter": ["m1"]}}},
                  {"a": A, "b": team(2, brains={"Shop": "edit"}, **OR)}, company_brain="Cong-ty"), "lan")
check("sources of a brain", src["brains"] == {"Shop": {"person": "view", "a": "view", "b": "edit"}, "Kho": {"a": "edit"},
                                              "Cong-ty": {"company": "view"}}, src["brains"])
check("sources of a connection", src["connections"] == {"pos": {"a": "readonly"}, "ads": {"a": "full"}})
check("sources of an AI account and its models", src["ai_accounts"] == {("openrouter", "main", T): ("person", "b")}
      and src["models"] == {"openrouter": {"person": {"m1"}, "b": None}}, src)
check("sources of background work and channels", src["background"] == {"a": "reminder"}
      and src["channels"] == {"telegram": ("a",)})
check("source of the limit", src["spend_usd"] == "b" and sources(doc(), "lan")["spend_usd"] == "default"
      and sources(doc({"spend_usd": 1}), "lan")["spend_usd"] == "person")
check("no team may be called like another source", set(grants.RESERVED_TEAM_IDS) == {"person", "company", "default"})
check("a stranger has no sources", sources(doc(), "ai-do") == {})

print()
if _fails:
    print(f"FAIL {len(_fails)}: " + ", ".join(_fails))
    sys.exit(1)
print("ALL OK")
