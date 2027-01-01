"""How much each staff account spent today, and whether it may run another turn.

The permission provider says how many USD a day an account may spend (access.spend_limit, the "spend" kind); this
module counts and answers. Only the days' totals are kept, in memory:

- The first question of a day about an account reads its usage lines of today (account_activity.usage_for); after
  that every call `usage_store.record` logs is added, so `refusal` can be asked before a turn and after every model
  round without reading the file again.
- `writing()` holds the lock across "append the line, add it to the total", and the first read holds the same lock,
  so no call is counted twice.
- record() reads the log only for an account with a limit; anyone else's total is read when it is first asked for.
- A line the log did not take (a full disk) is kept in memory and counted, so it does not open the limit.
- An empty model name is the card's default (engine.running_model), which is what runs and what is billed.
- Money is read from the line as account_activity reads it (plan cards, local models and unpriced calls are 0), so a
  total is the same before and after a restart.

The owner has no limit and is not counted. Days follow the configured time zone.
"""
from __future__ import annotations

import math
import sys
import threading
from contextlib import contextmanager
from typing import Callable, Optional

import access
import account_activity
import identity
import localefmt
import usage_parsers

_lock = threading.RLock()
_day = ""
_totals: dict = {}     # user_id -> USD spent on _day, once read
_unwritten: dict = {}  # user_id -> USD of _day that is in no line of the log
_told: set = set()     # accounts told on _day that they are close to the limit
_events: dict = {}     # (user_id, event_id) -> USD: a replayed observation of a run replaces its first amount
_notifier: Optional[Callable[[str, str, str], None]] = None


def set_notifier(fn: Callable[[str, str, str], None]) -> None:
    """Install what tells an account it is close to its limit: fn(user_id, title, text)."""
    global _notifier
    _notifier = fn


def _account(user_id) -> str:
    """The id of an account that is counted, "" for the owner and for nobody."""
    uid = identity.clean_user_id(user_id)
    return "" if uid == identity.OWNER_ID else uid


def _roll() -> str:
    """Today, after dropping what was kept for another day. Call with the lock held."""
    global _day
    today = localefmt.today_str()
    if today != _day:
        _day = today
        _totals.clear()
        _unwritten.clear()
        _told.clear()
        _events.clear()
    return today


def _read(uid: str) -> Optional[float]:
    """Today's total of one account from the usage log, None when it cannot be told."""
    data = account_activity.usage_for([uid], days=1, last_used=False)
    if data.get("from") != _day:      # usage_for failed (""), or the day turned while it read
        return None
    entry = data["accounts"].get(uid)
    return float(entry["total"]["cost_usd"]) if entry else 0.0


def _load(uid: str) -> Optional[float]:
    """Today's total, read from the log the first time. Call with the lock held, after `_roll`."""
    if uid not in _totals:
        spent = _read(uid)
        if spent is None:
            return None               # not kept: the next question reads again
        _totals[uid] = round(spent + _unwritten.get(uid, 0.0), 8)
    return _totals[uid]


def _total(uid: str) -> Optional[float]:
    with _lock:
        _roll()
        return _load(uid)


def _note(day: str, uid: str, usd: float, logged: bool):
    """Take in one amount of `day`: (day, uid, usd, total), the total None while it was never read. `logged`: the
    amount is a line of the log, which a later read finds there. Call with the lock held."""
    if not logged:
        _unwritten[uid] = _unwritten.get(uid, 0.0) + usd
    if uid in _totals:
        _totals[uid] = round(_totals[uid] + usd, 8)
    return day, uid, usd, _totals.get(uid)


def _count(line):
    """Count one usage line just appended, given as (record, written). Never raises."""
    try:
        rec, written = line
        if rec is None or rec.get("event_kind") in ("cli_detail", "execution"):
            return None
        uid = _account((rec.get("who") or {}).get("user"))
        day = _roll()
        if not uid or rec.get("day") != day:
            return None
        usd = max(0.0, account_activity._cost_of(rec)[0])
        event_id = rec.get("event_id")
        if event_id:
            usd, _events[(uid, event_id)] = usd - _events.get((uid, event_id), 0.0), usd
        return _note(day, uid, usd, logged=written) if usd else None
    except Exception as e:  # noqa: BLE001 - counting must not break the turn
        print(f"[account spend] count: {type(e).__name__}: {e}", file=sys.stderr)
        return None


@contextmanager
def writing():
    """Hold the totals while a usage line is appended, and count it: `with writing() as count: count(line)`, `line`
    being (record, written)."""
    lines: list = []
    with _lock:
        yield lines.append
        noted = [_count(line) for line in lines]
    for item in noted:
        _settle(item)


def add(user_id: str, usd: float) -> None:
    """Add an amount that has no usage line to today's total. Logged calls are counted by `writing()`, never by this.
    Nothing for the owner, nobody, or an amount that is not above zero."""
    uid = _account(user_id)
    if not uid or not (math.isfinite(usd) and usd > 0):
        return
    with _lock:
        noted = _note(_roll(), uid, float(usd), logged=False)
    _settle(noted)


def spent_today(user_id: str) -> float:
    """USD the account spent today; 0.0 for the owner, and when it cannot be told (`refusal` then refuses)."""
    uid = _account(user_id)
    return (_total(uid) or 0.0) if uid else 0.0


def _limit(uid: str) -> Optional[float]:
    """The account's daily limit, None when it has none or no provider declared "spend"."""
    access.provider_active()          # loads the plugins that may fill the slot
    if "spend" not in access.provider_kinds():
        return None
    return access.spend_limit(uid)


def capped(user_id: str) -> bool:
    uid = _account(user_id)
    return bool(uid) and _limit(uid) is not None


def unpriced(provider: str, model: str) -> bool:
    """A per-token API model missing from the price table: what it spends cannot be counted."""
    if str(provider or "").lower() not in usage_parsers.PER_TOKEN_PROVIDERS:
        return False
    import usage_store               # it imports this module when it logs a call
    return usage_parsers.cost_or_none(model, 1, 1, usage_store._prices()) is None


class UsedUp(str):
    """A refusal because the day's money is spent."""


class Unpriced(str):
    """A refusal that does not pass at midnight: what the model spends cannot be counted (`unpriced`) or not in time
    (`unmeasured`)."""


def unmeasured(user_id: str, provider: str) -> bool:
    """Claude Code paid by an API key, for an account with a limit. It says what a turn cost only when the turn ends, so
    a turn that is stopped would cost the key and count nothing."""
    import usage_store               # it imports this module when it logs a call
    return usage_store._on_api_key(provider) and capped(user_id) and _may_run_on_account_1(user_id)


def _may_run_on_account_1(user_id: str) -> bool:
    """Only account 1 of Claude Code runs on a key. Somebody with a limit and another account there never runs on it
    (ai_accounts.keep)."""
    import ai_accounts
    import config as cfgmod
    import plan_accounts
    if not plan_accounts.in_use("anthropic-cli"):
        return True                  # the key mode: every turn of the card runs as account 1
    m = cfgmod.read_settings().get("model") or {}
    return bool(ai_accounts.keep(m, "anthropic-cli", [{"id": plan_accounts.MAIN}], user_id))


def used_up(user_id: str) -> str:
    """`refusal` about the day's total for a page that is drawn on the event loop: only from memory. "" when the total was
    not read yet, or another thread is reading it now."""
    uid = _account(user_id)
    if not uid or not _lock.acquire(blocking=False):
        return ""
    try:
        known = _day == localefmt.today_str() and uid in _totals
    finally:
        _lock.release()
    return refusal(user_id) if known else ""


def refusal(user_id: str, provider: str = "", model: str = "") -> str:
    """Why this account may not run another turn, "" when it may."""
    uid = _account(user_id)
    limit = _limit(uid) if uid else None
    if limit is None:
        return ""
    spent = _total(uid)
    if spent is None:
        return localefmt.chu("Chưa kiểm được hạn mức.", "The limit could not be checked.")
    if access.spend_verdict(limit, spent) == access.SPEND_STOP:
        return UsedUp(localefmt.chu(
            "Bạn đã dùng hết hạn mức hôm nay. Hạn mức mở lại lúc 0 giờ, hoặc nhờ chủ máy nâng.",
            "You have used up today's limit. It opens again at midnight, or ask the owner to raise it."))
    if provider and unmeasured(uid, provider):
        return Unpriced(localefmt.chu(
            "Claude Code đang chạy bằng API key nên chưa đo được chi phí giữa chừng, không dùng được khi có hạn mức. Nhờ "
            "chủ máy cấp thẻ Claude API hoặc chọn model khác.",
            "Claude Code runs on an API key here, so its cost cannot be measured during a turn and it cannot be used with "
            "a limit. Ask the owner for the Claude API card, or pick another model."))
    if provider:
        import engine                # heavy, and only a limited account gets here
        model = engine.running_model(provider, model)
    if provider and unpriced(provider, model):
        return Unpriced(localefmt.chu(
            "Model {model} chưa có trong bảng giá nên không tính được hạn mức. Chọn model khác hoặc nhờ chủ máy.",
            "Model {model} is not in the price table, so the limit cannot be counted. Pick another model or ask the "
            "owner.", model=model or provider))
    return ""


def _settle(noted) -> None:
    """After an amount was taken in: read the total of a limited account that had none yet, and tell the account, once
    a day, when the amount took it past the warning share of its limit but not to the limit itself. Call without the
    lock: the limit is asked of the provider and the notifier is not ours. Never raises."""
    if noted is None:
        return
    day, uid, usd, after = noted
    try:
        limit = _limit(uid)
        if limit is None:
            return                    # nothing to warn about; a later question reads the log
        if after is None:
            with _lock:
                if _roll() != day:
                    return
                after = _load(uid)    # has this amount: from the log, or from _unwritten
        if after is None or _notifier is None:
            return
        before = round(after - usd, 8)
        if (access.spend_verdict(limit, before) != access.SPEND_OK
                or access.spend_verdict(limit, after) != access.SPEND_WARN):
            return
        with _lock:
            if uid in _told:
                return
            _told.add(uid)
        numbers = {"spent": f"{after:.2f}", "limit": f"{limit:.2f}"}
        with_comma = {k: v.replace(".", ",") for k, v in numbers.items()}       # as the Vietnamese pages write them
        _notifier(uid, localefmt.chu("Sắp hết hạn mức hôm nay", "Almost at today's limit"),
                  localefmt.chu("Bạn đã dùng {spent} trong {limit} USD của hôm nay.".format(**with_comma),
                                "You have used {spent} of today's {limit} USD.".format(**numbers)))
    except Exception as e:  # noqa: BLE001 - a notice is never worth a failed turn
        print(f"[account spend] notice: {type(e).__name__}: {e}", file=sys.stderr)
