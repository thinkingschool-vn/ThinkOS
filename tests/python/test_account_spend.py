"""What each staff account spent today, and whether it may run another turn (account_spend.py).

    python tests/run.py account_spend      (no network)

Contract:
1. Only when a provider declared "spend" does anything stop: without it refusal() is "" and reads no usage file.
2. The first question of a day rebuilds an account's total from usage-events.jsonl, after that it is only added to.
   The total is the same before and after a restart: plan cards and unpriced calls count 0.
3. record() appends the line and adds to the total as one step, so a rebuild never counts a call twice.
4. One notice per account and day, when a spend crosses 80% of the limit.
5. At the limit, with a total that cannot be told, or with a model that has no price, a capped account is refused.
6. record() reads the log only for an account with a limit. A line the log did not take is still counted.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import contextlib
import importlib
import io
import json
import os
import tempfile
import threading
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

_STATE = Path(tempfile.mkdtemp(prefix="javis-account-spend-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)

import access            # noqa: E402
import accounts          # noqa: E402
import account_activity  # noqa: E402
import account_spend as spend  # noqa: E402
import config as c       # noqa: E402
import identity          # noqa: E402
import localefmt         # noqa: E402
import turn_context      # noqa: E402
import usage_store       # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
PEOPLE = ("an", "anh", "binh", "chi", "dung", "giang", "hoa", "khanh", "linh", "mai", "nam", "oanh", "phuc", "quan",
          "son", "thu", "uyen")
for uid in PEOPLE:
    accounts.create(uid, uid.title())
LIMITS = {uid: 1.0 for uid in PEOPLE}
LIMITS["binh"] = True


def provider(q):
    return LIMITS.get(q.get("user_id")) if q.get("kind") == "spend" else False


def declare():
    access.clear_provider()
    access.set_provider(provider, "team", kinds=["spend"])


NOTICES = []


def restart():
    """Forget everything held in memory, as a new process would."""
    importlib.reload(spend)
    spend.set_notifier(lambda uid, title, text: NOTICES.append((uid, title, text)))


def told(uid):
    return [n for n in NOTICES if n[0] == uid]


def record_as(uid, usd, provider_id="openrouter", model="m/x"):
    turn = identity.stamp_turn(turn_context.make("dashboard", session_id="s", chat_id="s"),
                               identity.user(uid, "session"), "")
    token = turn_context.bind(turn)
    try:
        usage_store.record(provider_id, model, 100, 20, usd)
    finally:
        turn_context.reset(token)


def stderr():
    return contextlib.redirect_stderr(io.StringIO())


def lines():
    return [json.loads(x) for x in usage_store._EVENTS_PATH.read_text(encoding="utf-8").splitlines() if x.strip()]


def close(a, b):
    return abs(a - b) < 1e-6


declare()
restart()

# ---- the limit and the notice ----
check("under the limit runs", spend.refusal("an") == "")
spend.add("an", 0.5)
check("below 80% says nothing", told("an") == [], NOTICES)
spend.add("an", 0.3)
check("80% is told once", len(told("an")) == 1, NOTICES)
check("the notice text has both amounts",
      told("an")[0][1:] == ("Sắp hết hạn mức hôm nay", "Bạn đã dùng 0,80 trong 1,00 USD của hôm nay."), NOTICES)
spend.add("an", 0.1)
check("a second add below the limit adds no notice", len(told("an")) == 1 and spend.refusal("an") == "", NOTICES)
spend.add("an", 0.1)
check("at the limit stops",
      spend.refusal("an") == "Bạn đã dùng hết hạn mức hôm nay. Hạn mức mở lại lúc 0 giờ, hoặc nhờ chủ máy nâng.",
      spend.refusal("an"))
spend.add("uyen", 1.1)
check("one amount that reaches the limit is not told as almost", told("uyen") == [], NOTICES)
LIMITS["an"] = 5.0
check("the limit is read fresh: raising it lets the account run again at once", spend.refusal("an") == "")
spend.add("an", 3.5)
check("crossing 80% of the raised limit the same day is not told again", len(told("an")) == 1, NOTICES)
LIMITS["an"] = 1.0
check("no limit never stops", spend.refusal("binh") == "" and not spend.capped("binh"))
check("a capped account is capped", spend.capped("an"))
spend.add("owner", 100.0)
spend.add("", 100.0)
spend.add("-", 100.0)
check("the owner never stops", spend.refusal("owner") == "" and spend.spent_today("owner") == 0.0
      and not spend.capped("owner"))
check("nobody is not counted", spend.spent_today("") == 0.0 and spend.refusal("") == "")
spend.add("anh", float("nan"))
spend.add("anh", -3.0)
check("a bad amount adds nothing", spend.spent_today("anh") == 0.0)


def broken_notifier(uid, title, text):
    raise RuntimeError("no bell")


spend.set_notifier(broken_notifier)
try:
    with stderr() as err:
        spend.add("anh", 0.9)
    check("a notifier that raises is ignored", close(spend.spent_today("anh"), 0.9))
    check("and printed", err.getvalue() == "[account spend] notice: RuntimeError: no bell\n", err.getvalue())
except RuntimeError as e:
    check("a notifier that raises is ignored", False, e)
restart()

# ---- record() feeds the total, the file rebuilds it ----
check("asked before the first call", spend.spent_today("chi") == 0.0)
record_as("chi", 0.25)
record_as("chi", 0.25)
check("record() feeds the total", close(spend.spent_today("chi"), 0.5), spend.spent_today("chi"))
record_as("dung", 0.125)
check("a first call nobody asked about is counted once", close(spend.spent_today("dung"), 0.125),
      spend.spent_today("dung"))
record_as("chi", 0.7, "anthropic-cli", "opus")
check("a plan card with a reported cost adds 0 live", lines()[-1]["cost"] == 0.7
      and close(spend.spent_today("chi"), 0.5), spend.spent_today("chi"))
record_as("chi", 0, "openrouter", "no-such-model")
check("an unpriced call adds 0", lines()[-1]["cost"] is None and close(spend.spent_today("chi"), 0.5))
restart()
check("rebuilt from the file after a restart (plan card still 0)", close(spend.spent_today("chi"), 0.5),
      spend.spent_today("chi"))
restart()
NOTICES.clear()
record_as("chi", 0.35)
check("the first call after a restart that crosses 80% is told", len(told("chi")) == 1
      and close(spend.spent_today("chi"), 0.85), NOTICES)
restart()
NOTICES.clear()
record_as("chi", 0.01)
spend.add("chi", 0.01)
check("found at 80% or more by a rebuild counts as already told", told("chi") == [], NOTICES)

restart()
with patch.object(account_activity, "usage_for",
                  lambda *a, **k: {"from": "", "to": "", "accounts": {}}):
    check("a total that cannot be told refuses a capped account",
          spend.refusal("chi") == "Chưa kiểm được hạn mức.", spend.refusal("chi"))
    check("and lets an account without a limit run", spend.refusal("binh") == "")
check("the failure is not cached", spend.spent_today("chi") > 0.8)

# ---- a log that cannot be read ----
events = usage_store._EVENTS_PATH
aside = events.with_name("events.aside")
UNCHECKED = "Chưa kiểm được hạn mức."
restart()
events.rename(aside)
events.mkdir()                          # a directory at the log's path: it really cannot be opened
try:
    with stderr() as err:
        answer = spend.refusal("chi")
    check("a log that cannot be opened refuses a capped account", answer == UNCHECKED, answer)
    check("and nothing is kept", "chi" not in spend._totals, spend._totals)
    check("and it says why", err.getvalue().startswith("[account activity] usage: "), err.getvalue())
finally:
    events.rmdir()
    aside.rename(events)
check("it runs again once the log is readable",
      spend.refusal("chi") == "" and spend.spent_today("chi") > 0.8, spend.refusal("chi"))


class HalfRead:
    """A log that opens and then fails on the first read."""

    def __init__(self, fh):
        self.fh = fh

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.fh.close()

    def seek(self, *args):
        return self.fh.seek(*args)

    def tell(self):
        return self.fh.tell()

    def read(self, *args):
        raise OSError("disk error")


restart()
with patch.object(account_activity, "open", lambda *a, **k: HalfRead(open(*a, **k)), create=True), stderr() as err:
    answer = spend.refusal("chi")
check("a read that fails half way refuses too", answer == UNCHECKED and "chi" not in spend._totals, answer)
check("and it says what kind of error", err.getvalue() == "[account activity] usage: OSError\n", err.getvalue())

audit = _STATE / "mcp_audit.jsonl"
audit.mkdir()
with stderr() as err:
    got = account_activity.connection_audit(None)
audit.rmdir()
check("an audit log that cannot be opened still answers []",
      got == [] and err.getvalue().startswith("[account activity] audit: "), (got, err.getvalue()))
older = audit.with_suffix(".jsonl.1")
CALL = json.dumps({"ts": 1000, "user_id": "chi", "conn_id": "pos", "tool": "list"}) + "\n"
for name, readable, broken_log in (("newest", older, audit), ("older", audit, older)):
    broken_log.mkdir()
    readable.write_text(CALL, encoding="utf-8")
    with stderr() as err:
        got = account_activity.connection_audit(None)
    broken_log.rmdir()
    readable.unlink()
    check(f"only the {name} audit file unreadable: the other one's entries stay",
          [e["connection"] for e in got] == ["pos"] and "[account activity] audit: " in err.getvalue(),
          (got, err.getvalue()))

# ---- record() reads the log only for a limited account ----
asked_chat = []
with patch.object(account_activity, "_last_chat", asked_chat.append):
    restart()
    spend.spent_today("chi")
    check("reading a total asks nothing about chats", asked_chat == [], asked_chat)
    account_activity.usage_for(["chi"], days=1)
    check("usage_for still does by default", asked_chat == ["chi"], asked_chat)

access.clear_provider()
access.set_provider(provider, "team")
restart()
with patch.object(account_activity, "usage_for", wraps=account_activity.usage_for) as read:
    record_as("linh", 0.25)
    check("no provider declaring spend: record() reads nothing", not read.called)
declare()
LIMITS["mai"] = True
restart()
with patch.object(account_activity, "usage_for", wraps=account_activity.usage_for) as read:
    record_as("mai", 0.25)
    record_as("mai", 0.25)
    check("an account without a limit: record() reads nothing", not read.called)
LIMITS["mai"] = 0.5
check("a limit given later the same day sees what was spent",
      close(spend.spent_today("mai"), 0.5) and "hết hạn mức" in spend.refusal("mai"), spend.spent_today("mai"))


# ---- a line the log did not take ----
def full_disk(path, mode="r", *args, **kwargs):
    if "a" in mode:
        raise OSError(28, "No space left on device")
    return open(path, mode, *args, **kwargs)


def record_unwritten(uid, usd):
    before = len(lines())
    with patch.object(usage_store, "open", full_disk, create=True):
        record_as(uid, usd)
    assert len(lines()) == before


restart()
record_as("nam", 0.25)
record_unwritten("nam", 0.25)
check("an unwritten line is added to a loaded total", close(spend.spent_today("nam"), 0.5), spend.spent_today("nam"))
restart()
record_as("oanh", 0.25)
restart()
record_unwritten("oanh", 0.25)
check("and on top of a total rebuilt in the same step", close(spend.spent_today("oanh"), 0.5),
      spend.spent_today("oanh"))
LIMITS["phuc"] = True
record_unwritten("phuc", 0.25)
LIMITS["phuc"] = 1.0
check("and is not forgotten before the total is first read", close(spend.spent_today("phuc"), 0.25),
      spend.spent_today("phuc"))

# ---- days ----
_now = localefmt.now
with patch.object(localefmt, "now", lambda: _now() + timedelta(days=1)):
    check("a new day starts at zero without a restart", spend.spent_today("chi") == 0.0, spend.spent_today("chi"))
    check("past days are dropped", set(spend._totals) == {"chi"}, spend._totals)


def midnight_during_record(uid):
    """record() one call, with midnight passing right after the day is first looked up."""
    passed = []

    def clock():
        return _now() + timedelta(days=1 if passed else 0)

    def today():
        day = clock().strftime("%Y-%m-%d")
        passed.append(day)
        return day

    with patch.object(localefmt, "now", clock), patch.object(localefmt, "today_str", today):
        record_as(uid, 0.25)
        return spend.spent_today(uid)


restart()
spend.spent_today("quan")
got = midnight_during_record("quan")
check("yesterday's amount never lands on today (loaded total)", got == 0.0, got)
restart()
got = midnight_during_record("son")
check("yesterday's amount never lands on today (not loaded)", got == 0.0, got)

# ---- threads ----
restart()


def together(target, n):
    threads = [threading.Thread(target=target) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


together(lambda: spend.add("giang", 0.01), 50)
check("two turns at once share one total", close(spend.spent_today("giang"), 0.5), spend.spent_today("giang"))

# A rebuild asked for right between the append and the add must not count the call twice.
restart()
_append = usage_store._append_event
readers = []


def append_then_ask(*args, **kwargs):
    rec = _append(*args, **kwargs)
    reader = threading.Thread(target=lambda: spend.spent_today("hoa"))
    reader.start()
    reader.join(0.3)          # held back by the lock until the call is counted
    readers.append(reader)
    return rec


with patch.object(usage_store, "_append_event", append_then_ask):
    record_as("hoa", 0.125)
for r in readers:
    r.join()
check("a rebuild racing with record() does not count twice", close(spend.spent_today("hoa"), 0.125),
      spend.spent_today("hoa"))
restart()
together(lambda: (record_as("khanh", 0.01), spend.spent_today("khanh")), 30)
check("many records at once add up once", close(spend.spent_today("khanh"), 0.3), spend.spent_today("khanh"))


# Naming the brain of a line may walk the disk: nobody else's question waits for it.
free = []


def slow_label(raw):
    def ask():
        if spend._lock.acquire(timeout=1):
            spend._lock.release()
            free.append(True)
    asker = threading.Thread(target=ask)
    asker.start()
    asker.join()
    return "Kho"


turn = identity.stamp_turn(turn_context.make("dashboard"), identity.user("thu", "session"), "")
turn["brain"] = "kho-hang"
token = turn_context.bind(turn)
try:
    with patch.object(usage_store, "BRAIN_LABEL", slow_label):
        usage_store.record("openrouter", "m/x", 100, 20, 0.01)
finally:
    turn_context.reset(token)
check("the brain's name is looked up before the lock", free == [True] and lines()[-1]["who"]["brain"] == "Kho",
      (free, lines()[-1]))


def failing(rec):
    raise RuntimeError("count broke")


before = len(lines())
with patch.object(account_activity, "_cost_of", failing), stderr() as err:
    record_as("khanh", 0.01)
check("a failure in the counting never loses the usage line", len(lines()) == before + 1)
check("and is printed", err.getvalue() == "[account spend] count: RuntimeError: count broke\n", err.getvalue())

# A replayed observation (same event id written again) is counted once, as usage_for reads it.
restart()
base = spend.spent_today("binh")
turn = identity.stamp_turn(turn_context.make("dashboard"), identity.user("binh", "session"), "")
token = turn_context.bind(turn)
try:
    for _ in range(2):
        usage_store.record("openrouter", "m/x", 100, 20, 0.2, execution={"team_id": "t1", "execution_id": "e1"},
                           request_id="req-1")
finally:
    turn_context.reset(token)
check("a replayed observation is counted once", close(spend.spent_today("binh"), base + 0.2),
      spend.spent_today("binh"))

# ---- unpriced models ----
check("unpriced model refused with a limit",
      spend.refusal("an", "openrouter", "no-such-model") ==
      "Model no-such-model chưa có trong bảng giá nên không tính được hạn mức. Chọn model khác hoặc nhờ chủ máy.",
      spend.refusal("an", "openrouter", "no-such-model"))
check("an empty model name shows the provider of a card with no default",
      "Model openai-compat " in spend.refusal("an", "openai-compat", ""), spend.refusal("an", "openai-compat", ""))
for card in ("openai", "gemini", "anthropic-api", "deepseek"):
    check(f"{card} with no picked model runs on its priced default", spend.refusal("an", card, "") == "",
          spend.refusal("an", card, ""))
check("unpriced model allowed without one", spend.refusal("binh", "openrouter", "no-such-model") == "")
check("a plan card is not unpriced", not spend.unpriced("anthropic-cli", "opus"))
check("a free model is not unpriced", not spend.unpriced("openrouter", "x/y:free"))

# ---- providers ----
access.clear_provider()
access.set_provider(provider, "team")
restart()
with patch.object(account_activity, "usage_for", side_effect=AssertionError("read the file")) as read:
    check("a provider without 'spend' changes nothing",
          spend.refusal("an", "openrouter", "no-such-model") == "" and not spend.capped("an") and not read.called)
access.clear_provider()
check("no provider: nothing to say", spend.refusal("an") == "")


def raising(q):
    raise RuntimeError("provider down")


access.clear_provider()
access.set_provider(raising, "team", kinds=["spend"])
with stderr() as err:
    answer = spend.refusal("an")
check("a provider that raises stops", "hết hạn mức hôm nay" in answer, answer)
check("and is printed",
      err.getvalue() == "[access] cannot tell a spend limit, answering 0: RuntimeError: provider down\n",
      err.getvalue())

if _fails:
    raise SystemExit(f"{len(_fails)} FAILED: " + "; ".join(_fails[:6]))
print("ALL OK")
