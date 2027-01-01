"""How much each staff account spent today, and whether it may run another turn.

The permission provider says how many USD a day an account may spend (access.spend_limit, the "spend" kind); this
module counts and answers. Only the days' totals are kept, in memory:

- The first question of a day about an account reads its usage lines of today (account_activity.usage_for); after
  that every call `usage_store.record` logs is added, so `refusal` can be asked before a turn and after every model
  round without reading the file again.
- `writing()` holds the lock across "append the line, add it to the total", and the first read holds the same lock,
  so no call is counted twice.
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
_totals: dict = {}     # user_id -> USD spent on _day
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
        _told.clear()
        _events.clear()
    return today


def _read(uid: str) -> Optional[float]:
    """Today's total of one account from the usage log, None when it cannot be told."""
    data = account_activity.usage_for([uid], days=1)
    if data.get("from") != _day:      # usage_for failed (""), or the day turned while it read
        return None
    entry = data["accounts"].get(uid)
    return float(entry["total"]["cost_usd"]) if entry else 0.0


def _total(uid: str) -> Optional[float]:
    with _lock:
        _roll()
        if uid not in _totals:
            spent = _read(uid)
            if spent is None:
                return None           # not kept: the next question reads again
            _totals[uid] = spent
        return _totals[uid]


def _increase(uid: str, usd: float, logged: bool):
    """Add to a total and give (uid, before, after), None when the total cannot be told. `logged`: the amount is
    already a line of the usage log, so a total read from the log now has it. Call with the lock held."""
    _roll()
    if uid in _totals:
        before = _totals[uid]
    else:
        spent = _read(uid)
        if spent is None:
            return None
        before = max(0.0, spent - usd) if logged else spent
    _totals[uid] = round(before + usd, 8)
    return uid, before, _totals[uid]


def _count(rec):
    """Count one usage line just written. Never raises."""
    try:
        if not isinstance(rec, dict) or rec.get("event_kind") in ("cli_detail", "execution"):
            return None
        uid = _account((rec.get("who") or {}).get("user"))
        if not uid or rec.get("day") != _roll():
            return None
        usd = max(0.0, account_activity._cost_of(rec)[0])
        event_id = rec.get("event_id")
        if event_id:
            usd, _events[(uid, event_id)] = usd - _events.get((uid, event_id), 0.0), usd
        return _increase(uid, usd, logged=True) if usd else None
    except Exception as e:  # noqa: BLE001 - the line is written; counting it must not break the turn
        print(f"[account spend] count: {type(e).__name__}: {e}", file=sys.stderr)
        return None


@contextmanager
def writing():
    """Hold the totals while a usage line is appended, and count it: `with writing() as count: count(line)`."""
    lines: list = []
    with _lock:
        yield lines.append
        changes = [_count(rec) for rec in lines]
    for change in changes:
        _tell(change)


def add(user_id: str, usd: float) -> None:
    """Add an amount that has no usage line to today's total (read from the log first when needed). Logged calls are
    counted by `writing()`, never by this. Nothing for the owner, nobody, or an amount that is not above zero."""
    uid = _account(user_id)
    if not uid or not (math.isfinite(usd) and usd > 0):
        return
    with _lock:
        change = _increase(uid, float(usd), logged=False)
    _tell(change)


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
        return localefmt.chu(
            "Bạn đã dùng hết hạn mức hôm nay. Hạn mức mở lại lúc 0 giờ, hoặc nhờ chủ máy nâng.",
            "You have used up today's limit. It opens again at midnight, or ask the owner to raise it.")
    if provider and unpriced(provider, model):
        return localefmt.chu(
            "Model {model} chưa có trong bảng giá nên không tính được hạn mức. Chọn model khác hoặc nhờ chủ máy.",
            "Model {model} is not in the price table, so the limit cannot be counted. Pick another model or ask the "
            "owner.", model=model or provider)
    return ""


def _tell(change) -> None:
    """Tell an account, once a day, that a spend took it past the warning share of its limit. Call without the lock:
    the limit is asked of the provider and the notifier is not ours."""
    if change is None or _notifier is None:
        return
    uid, before, after = change
    try:
        limit = _limit(uid)
        if (access.spend_verdict(limit, before) != access.SPEND_OK
                or access.spend_verdict(limit, after) == access.SPEND_OK):
            return
        with _lock:
            if uid in _told:
                return
            _told.add(uid)
        _notifier(uid, localefmt.chu("Sắp hết hạn mức hôm nay", "Almost at today's limit"),
                  localefmt.chu("Bạn đã dùng {spent} trong {limit} USD của hôm nay.",
                                "You have used {spent} of today's {limit} USD.",
                                spent=f"{after:.2f}", limit=f"{limit:.2f}"))
    except Exception as e:  # noqa: BLE001 - a notice is never worth a failed turn
        print(f"[account spend] notice: {type(e).__name__}: {e}", file=sys.stderr)
