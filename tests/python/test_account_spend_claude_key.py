"""Claude Code on the owner's Anthropic API key is paid per token, so it counts toward an account's daily limit.

    python tests/run.py account_spend_claude_key      (no network, no vendor sign-in)

1. In the API key mode (claude_auth.API_KEY with a key saved) a Claude Code turn costs its own figure when the caller has
   one, else the price table, and its usage line says so ("paid": "api_key").
2. On a plan (login, long-lived token, the key mode with no key) nothing changes: the line has no mark and counts 0.
3. The mode belongs to the whole card: every turn then runs as account 1 on the key. A turn that ran on another account,
   on its own plan, still counts 0.
4. What a line counts never depends on the mode of today: the same after a restart and after a switch.
5. A model with no price is refused to a limited account in the key mode only.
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

import config as cfgmod          # noqa: E402

_s = cfgmod.read_settings()
_s["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), cfgmod.hash_password("matkhau-chu-1")))}
cfgmod.write_settings(_s)

import access                    # noqa: E402
import account_activity          # noqa: E402
import account_spend             # noqa: E402
import accounts                  # noqa: E402
import ai_accounts               # noqa: E402
import claude_auth               # noqa: E402
import main                      # noqa: E402
import plan_accounts             # noqa: E402
import turn_context              # noqa: E402
import usage_store               # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


for uid in ("an", "binh"):
    accounts.create(uid, uid)
access.set_provider(lambda q: 100 if q.get("kind") == "spend" else True, "test", kinds=["spend", "ai_account"])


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
check("no price: refused on the key", "claude-unheard-1" in account_spend.refusal("an", "anthropic-cli", "claude-unheard-1"))
check("priced ones are not", [m for m in (MODEL, "opus", "sonnet", "haiku", "fable", "opus[1m]")
                              if account_spend.refusal("an", "anthropic-cli", m)] == [])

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
src = (SERVER / "main.py").read_text(encoding="utf-8")
check("every reader of such an event passes the figure on",
      src.count('ev.get("output", 0), ev.get("cost"))') == 6, src.count('ev.get("output", 0), ev.get("cost"))'))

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
