"""Claude Code on the owner's Anthropic API key is paid per token, so it counts toward an account's daily limit.

    python tests/run.py account_spend_claude_key      (no network, no vendor sign-in)

1. In the API key mode (claude_auth.API_KEY with a key saved) a Claude Code turn costs its own figure when the caller has
   one, else the price table, and its usage line says so ("paid": "api_key").
2. On a plan (login, long-lived token, the key mode with no key) nothing changes: the line has no mark and counts 0.
3. The mode belongs to the whole card: every turn then runs as account 1 on the key. A turn that ran on another account,
   on its own plan, still counts 0.
4. What a line counts never depends on the mode of today: the same after a restart and after a switch.
5. While a key pays, Claude Code is refused to a person with a limit before the turn: what a turn costs is known only when
   it ends, so Stop would get past the limit. Their other granted cards are tried first. Without a limit it runs.
6. A key or token for the Anthropic API in the server's own environment pays for account 1, whatever the mode. It never
   reaches a `claude` started on another account: that turn is on that account's own plan.
7. An account noted for another card says nothing about who pays for Claude Code.
8. A person with a limit and a plan of their own runs on that plan, never on account 1 while a key pays for it.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import importlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="javis-claude-key-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
    os.environ.pop(name, None)

import config as cfgmod          # noqa: E402

_s = cfgmod.read_settings()
_s["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), cfgmod.hash_password("matkhau-chu-1")))}
cfgmod.write_settings(_s)

import access                    # noqa: E402
import account_activity          # noqa: E402
import account_background        # noqa: E402
import account_spend             # noqa: E402
import accounts                  # noqa: E402
import ai_accounts               # noqa: E402
import claude_auth               # noqa: E402
import claude_cli                # noqa: E402
import main                      # noqa: E402
import model_routing             # noqa: E402
import plan_accounts             # noqa: E402
import turn_context              # noqa: E402
import usage_store               # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


for uid in ("an", "binh", "tudo"):
    accounts.create(uid, uid)
LIMITED_MODELS, GRANTED = {"on": False}, {"cards": ("anthropic-cli", "deepseek")}


def provider(q):
    if q.get("kind") == "spend":
        return True if q["user_id"] == "tudo" else 100
    if q.get("kind") == "model_limit":
        return LIMITED_MODELS["on"]
    if q.get("kind") in ("model", "ai_account"):
        return q.get("provider") in GRANTED["cards"]
    return True


access.set_provider(provider, "test", kinds=["spend", "ai_account", "model_limit", "background"])


def mode(kind, key="sk-ant-api03-x"):
    cfgmod.update_settings({"model": {"claude_auth": kind, "anthropic_api_key": key}})


def lines():
    text = usage_store._EVENTS_PATH.read_text(encoding="utf-8") if usage_store._EVENTS_PATH.is_file() else ""
    return [json.loads(x) for x in text.splitlines()]


def record(*args, uid="an", account="", **kw):
    """One model call of an account's turn; `account`: the AI account of the card the turn was pointed at."""
    token = turn_context.bind({"user_id": uid})
    box = ai_accounts.track()
    try:
        if account:
            ai_accounts.note("anthropic-cli", account)
        usage_store.record(*args, **kw)
    finally:
        ai_accounts.untrack(box)
        turn_context.reset(token)
    return lines()[-1]


def spent(uid="an"):
    return account_spend.spent_today(uid)


def close(a, b):
    return a is not None and abs(a - b) < 1e-6


MODEL = "claude-sonnet-5-5"                     # 2 USD in, 10 USD out per million
# 2. On a plan
for label, kind, key in (("login", claude_auth.SUBSCRIPTION, "k"), ("token", claude_auth.TOKEN, "k"),
                         ("the key mode with no key", claude_auth.API_KEY, "")):
    mode(kind, key)
    line = record("anthropic-cli", MODEL, 1_000_000, 100_000)
    check(f"{label}: as before, no mark and no cost", "paid" not in line and line["cost"] == 0 and spent() == 0, line)
    check(f"{label}: a model with no price is not refused",
          account_spend.refusal("an", "anthropic-cli", "claude-unheard-1") == "")
line = record("anthropic-cli", MODEL, 1000, 100, 0.5)
check("a figure of its own on a plan still counts 0", line["cost"] == 0.5 and "paid" not in line and spent() == 0, line)

# 1. On the key
mode(claude_auth.API_KEY)
line = record("anthropic-cli", MODEL, 1_000_000, 100_000)
check("on the key: priced from the table", line.get("paid") == "api_key" and close(line["cost"], 3.0), line)
check("... and counted", close(spent(), 3.0), spent())
line = record("anthropic-cli", MODEL, 1_000_000, 100_000, 0.4)
check("its own figure wins over the table", close(line["cost"], 0.4) and close(spent(), 3.4), (line, spent()))
line = record("cli", "opus", 1_000_000, 0)
check("a family name has the price of the family", line["cost"] and line["cost"] > 0, line)
line = record("anthropic-cli", "claude-unheard-1", 1000, 10)
check("no price: unknown, never free", line["cost"] is None and line.get("paid") == "api_key", line)
check("other cards are not touched", "paid" not in record("openai-oauth", "gpt-5", 1000, 10)
      and "paid" not in record("grok-cli", "grok-9", 1000, 10) and "paid" not in record("openrouter", "gpt-5", 1, 1))
run = {"team_id": "t", "turn_id": "u", "execution_id": "e1", "attempt": 1}
line = record("anthropic-cli", MODEL, 1_000_000, 0, uid="binh", execution=run, event_id="x1")
check("a line of an execution says it in its money", (line.get("money") or {}).get("billing_mode") == "api"
      and close(spent("binh"), 2.0), line)

# 3. Which account
total = spent()
check("the key drives the whole card", not plan_accounts.in_use("anthropic-cli")
      and plan_accounts.current({"accounts": {"anthropic-cli": [{"id": "acc_1", "enabled": True}]}}, "anthropic-cli") == "main")
line = record("anthropic-cli", MODEL, 1_000_000, 0, account="acc_1")
check("a turn on another account's own plan counts 0", "paid" not in line and close(spent(), total), line)
check("account 1 counts", record("anthropic-cli", MODEL, 1_000_000, 0, account="main").get("paid") == "api_key")

# 5. Refusal
REFUSED = account_spend.refusal("an", "anthropic-cli", MODEL)
check("on the key: refused to a limited person", "API key" in REFUSED and "Claude Code" in REFUSED, REFUSED)
check("... which does not pass at midnight", isinstance(REFUSED, account_spend.Unpriced)
      and not isinstance(REFUSED, account_spend.UsedUp))
check("... the owner reads a neutral reason", account_background.for_owner(REFUSED)
      == account_background.unpriced_for_owner() and "API key" in account_background.unpriced_for_owner())
check("without a limit it runs", account_spend.refusal("tudo", "anthropic-cli", MODEL) == ""
      and account_spend.refusal("owner", "anthropic-cli", MODEL) == "")
check("other cards are not touched", account_spend.refusal("an", "deepseek", "deepseek-chat") == "")

# 5b. Another granted card runs instead
main._routing_connected_ids = lambda _cfg: ["anthropic-cli", "deepseek"]
main._claude_not_signed_in = lambda *_a: False
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    model_routing.save_accounts(cfg["model"], "deepseek", [
        {"id": "acc_ds", "label": "", "enabled": True, "key": "sk-deep0000000001"}], "deepseek_api_key")
    cfg["model"].update(main={"provider": "anthropic-cli", "model": MODEL}, order=["anthropic-cli", "deepseek"],
                        profiles={"anthropic-cli": {"model": MODEL, "reasoning": "off"},
                                  "deepseek": {"model": "deepseek-chat", "reasoning": "off"}},
                        catalog={"deepseek": ["deepseek-chat"]}, auxiliary={"provider": "anthropic-cli", "model": MODEL})
    cfgmod.write_settings(cfg)


def picks(uid, **kw):
    """(card, why) of a turn: the same pick for dashboard, channels and background."""
    _cfg, prov, _kind, _key, model, why = main._member_engine(uid, cfgmod.read_settings(), **kw)
    return prov, str(why or account_spend.refusal(uid, prov, model))


for held in (False, True):
    LIMITED_MODELS["on"] = held
    for kw in ({}, {"background": True}):
        label = f"(model list {held}, {kw or 'chat'})"
        check(f"a limited person runs on the other card {label}", picks("an", **kw) == ("deepseek", ""), picks("an", **kw))
        check(f"a person without a limit stays {label}", picks("tudo", **kw) == ("anthropic-cli", ""), picks("tudo", **kw))
    GRANTED["cards"] = ("anthropic-cli",)
    with cfgmod._SETTINGS_LOCK:
        cfg = cfgmod.read_settings()
        cfg["model"]["accounts"].pop("deepseek", None)
        cfg["model"].update(deepseek_api_key="", order=["anthropic-cli"])
        backup = cfgmod.read_settings()
        cfgmod.write_settings(cfg)
    check(f"nothing else to run on: the reason is said (model list {held})", picks("an") == ("anthropic-cli", REFUSED),
          picks("an"))
    cfgmod.write_settings(backup)
    GRANTED["cards"] = ("anthropic-cli", "deepseek")
mode(claude_auth.SUBSCRIPTION)
check("on a plan the limited person is back on Claude Code", picks("an") == ("anthropic-cli", ""), picks("an"))
mode(claude_auth.API_KEY)
run_before, ran = main._member_stream, []
main._member_stream = lambda *a, **k: ran.append(a) or run_before(*a, **k)


class Engine:
    spend_stopped = spend_lasts = False


async def in_background():
    eng = Engine()
    with_reason = [e async for e in main._account_background_stream("an", str(_STATE), "việc", engine=eng)]
    return eng, with_reason




def looks(uid):
    """Whether Claude Code may describe a picture in this person's turn."""
    with ai_accounts.acting_as(uid):
        try:
            main._claude_sub_stream(MODEL, [{"role": "user", "content": "x"}])
            return True
        except ai_accounts.NoAccount:
            return False


check("a picture is not described by it either", looks("tudo") and not looks("an"))
LIMITED_MODELS["on"], GRANTED["cards"] = True, ("anthropic-cli",)
eng, events = asyncio.run(in_background())
check("background work rests with the reason, and no model ran", eng.spend_stopped and eng.spend_lasts and not ran
      and [e.get("content") for e in events if e["type"] == "error"] == [REFUSED], events)
GRANTED["cards"], LIMITED_MODELS["on"] = ("anthropic-cli", "deepseek"), False

# 6. A key in the server's own environment
def env_of(account):
    """What a `claude` of this account starts with: the SDK lays its options over the server's environment."""
    eng = plan_accounts.use(claude_cli.claude_engine(tag="t"), "anthropic-cli", account)
    return {**os.environ, **(getattr(eng._options(), "env", None) or {})}


started_with = []


class Cli:
    """Stands for the `claude` binary: keeps the environment it was started with."""
    returncode, stdout, stderr = 0, "{}", ""

    def __init__(self, *_a, env=None, **_k):
        started_with.append(dict(os.environ) if env is None else env)


folder = plan_accounts.home("anthropic-cli", "acc_1")
ACCOUNTS_HELD = {"first": True}


def first_account(q):
    if q.get("kind") == "ai_account" and q.get("account") == "main":
        return ACCOUNTS_HELD["first"]
    return provider(q)


access.set_provider(first_account, "test", kinds=["spend", "ai_account", "model_limit", "background"])
mode(claude_auth.SUBSCRIPTION)
find_before, run_was = claude_cli.find_claude_cli, claude_cli.subprocess.run
for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
    os.environ[name] = "from-the-env"
    line = record("anthropic-cli", MODEL, 1_000_000, 0, uid="binh", account="main")
    check(f"{name}: pays for account 1 in plan mode", line.get("paid") == "api_key" and close(line["cost"], 2.0), line)
    check(f"{name}: refused to a limited person", account_spend.refusal("an", "anthropic-cli", MODEL) == REFUSED
          and not claude_auth.on_plan() and claude_auth.runs_on() == "api_key")
    check(f"{name}: it does reach claude on account 1", env_of("main").get(name) == "from-the-env")
    check(f"{name}: it does not on another account", not env_of("acc_1").get(name), env_of("acc_1").get(name))
    line = record("anthropic-cli", MODEL, 1_000_000, 0, uid="binh", account="acc_1")
    check(f"{name}: that turn is on the account's plan", "paid" not in line and line["cost"] == 0, line)
    usage_store.record("cli", MODEL, 1_000_000, 0, 0.3, account="acc_1")
    check(f"{name}: the owner's turn on another account is on its plan too", "paid" not in lines()[-1], lines()[-1])
    usage_store.record("cli", MODEL, 1_000_000, 0, 0.3, account="main")
    check(f"{name}: ... on account 1 the key paid", lines()[-1].get("paid") == "api_key", lines()[-1])
    ACCOUNTS_HELD["first"] = False
    check(f"{name}: a limited person who cannot get account 1 is not refused",
          account_spend.refusal("an", "anthropic-cli", MODEL) == "")
    ACCOUNTS_HELD["first"] = True
    picks_now, plan_accounts.current = plan_accounts.current, lambda *_a: "acc_1"
    direct = plan_accounts.claude_env({}, dict(os.environ))
    plan_accounts.current = picks_now
    check(f"{name}: nor a voice call on another account",
          direct.get("CLAUDE_CONFIG_DIR") and not direct.get(name), direct.get("CLAUDE_CONFIG_DIR"))
    claude_cli.find_claude_cli, claude_cli.subprocess.run = lambda *_a, **_k: "claude", Cli
    claude_cli.auth_status_folder(folder)
    claude_cli.find_claude_cli, claude_cli.subprocess.run = find_before, run_was
    check(f"{name}: nor the check of its sign-in", started_with and not started_with[-1].get(name))
    os.environ[name] = "  "
    check(f"{name}: an empty one is none", claude_auth.on_plan()
          and "paid" not in record("anthropic-cli", MODEL, 1000, 0, uid="binh"))
    del os.environ[name]
# 8. An own plan goes before account 1 while a key pays for that one
def first_pick(uid, background=False):
    m = cfgmod.read_settings()["model"]
    with ai_accounts.acting_as(uid, background=background):
        return plan_accounts.current(m, "anthropic-cli")


kept_model = json.dumps(cfgmod.read_settings()["model"])
plan_accounts.save_claude_token(folder, "sk-ant-oat01-" + "Own1_-" * 15 + "AAAA")
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    plan_accounts.add(cfg["model"], "anthropic-cli", "acc_1", "")
    ai_accounts.put(cfg["model"], "anthropic-cli", "acc_1", "an")
    cfgmod.write_settings(cfg)
check("no key: as before, account 1 in the card's order", first_pick("an") == "main")
os.environ["ANTHROPIC_API_KEY"] = "from-the-env"
check("a limited person runs on their own plan, in the background too",
      [first_pick("an"), first_pick("an", True)] == ["acc_1", "acc_1"])
check("... and is not refused", account_spend.refusal("an", "anthropic-cli", MODEL) == "")
check("without a limit nothing changes", first_pick("tudo") == "main")
model_routing.mark_rest("anthropic-cli", "acc_1", 900)
check("... nor does it move on to account 1 when that plan rests", first_pick("an") == "acc_1")
model_routing.clear_rest("anthropic-cli", "acc_1")
plan_accounts.save_claude_token(folder, "")
(Path(folder) / plan_accounts._CLAUDE_TOKEN).unlink(missing_ok=True)
check("an own plan that is signed out is none: refused as before",
      account_spend.refusal("an", "anthropic-cli", MODEL) == REFUSED)
del os.environ["ANTHROPIC_API_KEY"]
cfgmod.update_settings({"model": json.loads(kept_model)})
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    cfg["model"] = json.loads(kept_model)
    cfgmod.write_settings(cfg)

mode(claude_auth.API_KEY)
ACCOUNTS_HELD["first"] = False
check("the key mode pays for every turn of the card", account_spend.refusal("an", "anthropic-cli", MODEL) == REFUSED)
access.set_provider(provider, "test", kinds=["spend", "ai_account", "model_limit", "background"])

# 7. The noted account is another card's
token = turn_context.bind({"user_id": "binh"})
box = ai_accounts.track()
ai_accounts.note("openai-oauth", "acc_1")
check("another card's account is not Claude's", claude_auth.paid_by_key())
ai_accounts.untrack(box)
turn_context.reset(token)

mode(claude_auth.API_KEY)
# 4. Lines speak for themselves
before, binh = spent(), spent("binh")
for kind in (claude_auth.SUBSCRIPTION, claude_auth.API_KEY):
    mode(kind)
    importlib.reload(account_spend)
    check(f"the same total after a restart, mode {kind}", close(spent(), before) and close(spent("binh"), binh),
          (spent(), before))
old = {"provider": "anthropic-cli", "model": MODEL, "in": 1, "out": 1, "cost": 0.7}
check("an old line reads as it did", account_activity._cost_of(old) == (0.0, "plan"))
check("a marked one without a price is unknown", account_activity._cost_of({**old, "cost": None, "paid": "api_key"})
      == (0.0, "unknown"))
check("the mark means nothing on another plan card",
      account_activity._cost_of({**old, "provider": "openai-oauth", "paid": "api_key"}) == (0.0, "plan"))


# 1b. The figure of Claude Code itself reaches the usage line of an account's turn
class FakeClaude:
    async def query(self, _prompt):
        yield {"type": "final", "content": "xong", "tokens_in": 900_000, "tokens_out": 10, "cost_usd": 0.12}


async def usage_of():
    return [e async for e in main._claude_sub_doc(FakeClaude(), "hi", MODEL) if e["type"] == "usage"][0]


mode(claude_auth.API_KEY)
check("on the key the turn reports its own figure", asyncio.run(usage_of()).get("cost") == 0.12)
mode(claude_auth.SUBSCRIPTION)
check("on a plan the event is as before", asyncio.run(usage_of()) == {"type": "usage", "input": 900_000, "output": 10})
os.environ["ANTHROPIC_API_KEY"] = "from-the-env"
FakeClaude.account_id = "acc_1"
check("a turn on another account names it and no cost of a key", asyncio.run(usage_of())
      == {"type": "usage", "input": 900_000, "output": 10, "account": "acc_1"})
FakeClaude.account_id = "main"
check("... account 1 on the server's key has its figure", asyncio.run(usage_of()).get("cost") == 0.12)
del os.environ["ANTHROPIC_API_KEY"], FakeClaude.account_id
src = (SERVER / "main.py").read_text(encoding="utf-8")
passed = "".join(src.split()).count('ev.get("output",0),ev.get("cost"),account=ev.get("account"))')
check("every reader of such an event passes the figure and the account on", passed == 7, passed)
check("so does everyone who records a Claude Code engine's turn",
      src.count('account=getattr(cli, "account_id", None))') == 2 and src.count('account=getattr(eng, "account_id", None))') == 1)

mode(claude_auth.API_KEY)
started = time.perf_counter()
for _ in range(200):
    usage_store._on_api_key("anthropic-cli")
each = (time.perf_counter() - started) / 200 * 1000
print(f"     the mode check: {each:.3f} ms")
check("the mode check is cheap", each < 20, each)

print()
if _fails:
    print(f"FAIL {len(_fails)}: " + ", ".join(_fails))
    sys.exit(1)
print("ALL OK")
