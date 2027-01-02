"""What each account did, without what it said (C10, Javis Business v4, approved 2026-12-20).

The plugin that manages people shows managers and Admins usage and an action log, never content. Read-only views
over logs the core already keeps, offered to plugins as methods of `ctx` with the same names:

- `connection_audit(user_ids, since, limit)`: the connection calls of the hub audit (`mcp_audit.jsonl`, written by
  `mcp_hub._guard`), newest first: when, whose turn, which connection and tool, at which level, allowed or not. Never
  the arguments (their key names at most), never the error text or the result, which can carry content.
- `usage_for(user_ids, days, since)`: per account per day, runs of the AI ("asks"), model calls, tokens and cost from
  `usage-events.jsonl` (each line carries `who.user`, E4a), plus when each account was last active.
- `connection_counts(since, days)` (2027-01-02): the calls of that audit as numbers, per account, day and connection.
- `group_activity(business_teams, days, owner_groups)` (2027-01-02): how many messages staff wrote in which group chat.

The first three read their file from the end and stop at the start of the window, so a long history costs nothing: the audit is
two files of at most 5 MB, the usage log grows without end and is never read whole here.

An audit line with no `user_id` is the owner's (the hub only stamps accounts that are not the owner), and so are the
owner's own bots and background work. A line stamped "-" (a turn stamped with nobody) is nobody's and stays "-". A usage line names `owner`, an account id, or nothing (the server's own work,
or a line written before E4a); lines naming nobody are not counted for anyone.
"""
from __future__ import annotations

import json
import math
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable, Iterator, Optional

import identity

MAX_AUDIT_LIMIT = 1000
MAX_USAGE_DAYS = 90
# Lines are appended in time order, but two writers can land a few seconds apart out of order. A scan stops only after
# a line older than the window by more than this, so a late line just inside the window is still seen.
_ORDER_SLACK_S = 120
_CHUNK = 64 * 1024
# The hub's own non-connection lines (the owner's terminal) are not connection calls and carry the command text.
_NOT_CONNECTIONS = frozenset({"javis-terminal"})
# The keys a plugin may rely on (plugin_api.contract): one action-log entry, one day or total of usage, one account.
AUDIT_KEYS = ("ts", "user_id", "connection", "connector", "label", "tool", "level", "kind", "ok", "args_keys")
USAGE_KEYS = ("turns", "tokens_in", "tokens_out", "cost_usd", "estimated", "plan_turns", "unpriced_turns", "asks",
              "plan_asks", "unpriced_asks")
USAGE_ACCOUNT_KEYS = ("days", "total", "last_used")
# 2027-01-02: what a day holds only when there is some, and the answer around the accounts ("gone" only with `since`).
USAGE_DAY_KEYS = ("ai_accounts", "groups")
USAGE_ANSWER_KEYS = ("from", "to", "accounts", "log_from", "readable", "gone")
# 2027-01-02: one connection of a day (`connection_counts`) and one group (`group_activity`).
CONNECTION_COUNT_KEYS = ("label", "reads", "writes", "failed")
GROUP_KEYS = ("team_id", "name", "business_team", "brain", "status", "people", "days", "last")
# How far before a window (or before the mark of an account) a run can have begun and still be told apart from one that
# began inside it.
_ASK_LOOKBACK_S = 6 * 3600
# A clock that was wrong for a while leaves a few lines with an old time: a scan that must not miss what is before them
# stops only after more old lines than this in a row.
_OLD_LINES = 50
_CLOCK_GAP_S = 366 * 86400


def _state_dir() -> Path:
    from config import STATE_DIR
    return Path(STATE_DIR)


def _lines_backwards(path: Path) -> Iterator[bytes]:
    """The lines of a file, last first, read in blocks from the end. A missing file gives nothing; a file that is
    there but cannot be read raises OSError, so a reader never takes it for an empty log."""
    try:
        fh = open(path, "rb")
    except FileNotFoundError:
        return
    with fh:
        yield from _lines_of(fh)


def _lines_of(fh) -> Iterator[bytes]:
    """The lines of an open file, last first."""
    fh.seek(0, os.SEEK_END)
    pos = fh.tell()
    rest = b""
    while pos > 0:
        step = min(_CHUNK, pos)
        pos -= step
        fh.seek(pos)
        block = fh.read(step) + rest
        parts = block.split(b"\n")
        rest = parts[0]
        for line in reversed(parts[1:]):
            if line.strip():
                yield line
    if rest.strip():
        yield rest


def _parsed(lines: Iterable[bytes]) -> Iterator[dict]:
    """The records among these lines; a damaged line costs itself only."""
    for raw in lines:
        try:
            rec = json.loads(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            continue
        if isinstance(rec, dict):
            yield rec


def _records_backwards(paths: Iterable[Path]) -> Iterator[dict]:
    for path in paths:
        yield from _parsed(_lines_backwards(path))


def _audit_records() -> Iterator[dict]:
    """The audit lines, newest first. A file that cannot be read does not hide what the other one holds."""
    for path in _audit_paths():
        try:
            yield from _records_backwards([path])
        except OSError as e:
            print(f"[account activity] audit: {type(e).__name__}: {e}", file=__import__("sys").stderr)


def _wanted(user_ids) -> Optional[set]:
    """The set of account ids asked for; None asks for every account. Ids that are not ids are dropped, so a list of
    nothing but bad ids asks for nobody."""
    if user_ids is None:
        return None
    if isinstance(user_ids, str):
        user_ids = [user_ids]
    out = set()
    for uid in user_ids or []:
        clean = identity.clean_user_id(uid)
        if clean:
            out.add(clean)
    return out


def _epoch(value) -> Optional[float]:
    """Seconds since the epoch from a number, a datetime or an ISO string; None when it is none of those."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    try:
        if isinstance(value, (int, float)):
            return float(value) if math.isfinite(value) else None
        if isinstance(value, datetime):
            return value.timestamp()
        return datetime.fromisoformat(str(value).strip()).timestamp()
    except (ValueError, OverflowError, OSError):        # no time, or one this machine cannot count (the year 1)
        return None


def _audit_user(raw) -> str:
    """Whose call an audit line records: no `user_id` is the owner's (the hub stamps only other accounts); a valid id
    is that account; anything else, such as identity.NO_ACCOUNT ("-", a turn stamped with nobody), stays NO_ACCOUNT,
    never the owner. Such lines show only when every account is asked for."""
    if raw is None or raw == "":
        return identity.OWNER_ID
    return identity.clean_user_id(raw) or identity.NO_ACCOUNT


def _audit_paths() -> list:
    base = _state_dir() / "mcp_audit.jsonl"
    return [base, base.with_suffix(".jsonl.1")]


def connection_audit(user_ids=None, since=None, limit: int = 200) -> list:
    """The connection calls of the given accounts, newest first: [{ts, user_id, connection, connector, label, tool,
    level, kind, ok, args_keys}].

    `user_ids`: a list of account ids ("owner" for the owner); None for every account, lines of a turn stamped with
    no account included as user_id "-" (identity.NO_ACCOUNT). `since`: epoch seconds, a datetime or an ISO string;
    only calls at or after it. `limit`: at most this many, clamped to 1..1000 (0 gives 1). `ts` is epoch
    seconds. `level` is the access level the call ran at (readonly, safe, full, or a team gate), `kind` what the call
    was classed as (read, write...), `ok` whether it was allowed and did not fail. No arguments, error text or result.
    Never raises: a log file that cannot be read gives nothing, the other one's entries stay."""
    try:
        want = _wanted(user_ids)
        if want is not None and not want:
            return []
        limit = max(1, min(int(200 if limit is None else limit), MAX_AUDIT_LIMIT))
        start = _epoch(since)
        out = []
        for rec in _audit_records():
            ts = _epoch(rec.get("ts"))
            if ts is None:
                continue
            if start is not None and ts < start:
                if ts < start - _ORDER_SLACK_S:
                    break
                continue
            conn = str(rec.get("conn_id") or "")
            if not conn or conn in _NOT_CONNECTIONS:
                continue
            uid = _audit_user(rec.get("user_id"))
            if want is not None and uid not in want:
                continue
            keys = rec.get("args_keys")
            out.append({"ts": int(ts), "user_id": uid, "connection": conn,
                        "connector": str(rec.get("connector") or ""), "label": str(rec.get("label") or "")[:120],
                        "tool": str(rec.get("tool") or "")[:120], "level": str(rec.get("mode") or ""),
                        "kind": str(rec.get("cls") or ""), "ok": bool(rec.get("ok")),
                        "args_keys": [str(k)[:60] for k in keys][:40] if isinstance(keys, list) else []})
            if len(out) >= limit:
                break
        return out
    except Exception as e:  # noqa: BLE001 - an activity view never breaks the page that asked
        print(f"[account activity] audit: {type(e).__name__}: {e}", file=__import__("sys").stderr)
        return []


# How a usage line's cost is read (usage_store.record): a per-token API provider is priced by Javis from the price
# table (an estimate, null when the model is not in it), a subscription plan costs the owner nothing per call, a local
# model nothing at all. Claude Code is a plan unless its line says the owner's API key paid. A line that carries `money`
# (an execution's own line) says it itself.
def _cost_of(rec: dict):
    """(usd, basis) of one usage line. basis: "estimated", "reported", "plan", "local" or "unknown" (no price)."""
    money = rec.get("money")
    if isinstance(money, dict):
        provenance = str(money.get("provenance") or "")
        amount = money.get("amount")
        if provenance in ("subscription", "subscription_equivalent"):
            return 0.0, "plan"
        if provenance == "local":
            return 0.0, "local"
        usd = _usd(amount)
        if usd is None:
            return 0.0, "unknown"
        return usd, "reported" if provenance == "provider_reported" else "estimated"
    import usage_parsers
    provider = str(rec.get("provider") or "").lower()
    if provider == "ollama-local":
        return 0.0, "local"
    if provider not in usage_parsers.PER_TOKEN_PROVIDERS and not usage_parsers.paid_by_key(rec):
        return 0.0, "plan"
    usd = _usd(rec.get("cost"))
    return (0.0, "unknown") if usd is None else (usd, "estimated")


def _usd(value) -> Optional[float]:
    """An amount of a line, None when it has none or a damaged one: unknown, never free."""
    try:
        usd = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return usd if math.isfinite(usd) else None


def _tokens(value) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def _empty_day() -> dict:
    return {"turns": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0, "estimated": False, "plan_turns": 0,
            "unpriced_turns": 0, "asks": 0, "plan_asks": 0, "unpriced_asks": 0}


def _add(bucket: dict, rec: dict, cost: tuple) -> None:
    usd, basis = cost
    bucket["turns"] += 1
    bucket["tokens_in"] += _tokens(rec.get("in"))
    bucket["tokens_out"] += _tokens(rec.get("out"))
    bucket["cost_usd"] += max(0.0, usd)
    if basis == "estimated" and usd > 0:
        bucket["estimated"] = True
    elif basis == "plan":
        bucket["plan_turns"] += 1
    elif basis == "unknown":
        bucket["unpriced_turns"] += 1


def _last_chat(user_id: str) -> Optional[float]:
    """When the account's newest chat last changed, from the session store. None for the owner (its chats have no
    account row) or when nothing is known."""
    if user_id == identity.OWNER_ID:
        return None
    try:
        import sessions
        page = sessions.get_store().user_sessions_page(user_id, limit=1)
        rows = page.get("sessions") or []
        return float(rows[0]["updated_at"]) if rows and rows[0].get("updated_at") else None
    except Exception:  # noqa: BLE001
        return None


def _marks(since) -> Optional[dict]:
    """{account id: epoch} of the `since` of usage_for, None without one. An account whose mark is no time is left out:
    which lines are its own cannot be told."""
    if since is None:
        return None
    times = ((identity.clean_user_id(uid), _epoch(at)) for uid, at in since.items())
    return {uid: at for uid, at in times if uid and at is not None}


def _day_names(tz):
    """fn(ts) -> "YYYY-MM-DD" in `tz`, "" for a time no calendar has. Kept per quarter of an hour, the smallest step
    between two time zones."""
    names: dict = {}

    def name(ts: float) -> str:
        quarter = ts // 900
        if quarter not in names:
            try:
                names[quarter] = datetime.fromtimestamp(ts, tz).strftime("%Y-%m-%d")
            except (ValueError, OverflowError, OSError):
                names[quarter] = ""
        return names[quarter]
    return name


class _Window:
    """The last `days` days (today included, clamped to 1..90) in the configured time zone: `first` and `last` as
    "YYYY-MM-DD", `start` and `end` as epoch seconds, `day_of(ts)`."""

    def __init__(self, days):
        import localefmt
        days = max(1, min(int(7 if days is None else days), MAX_USAGE_DAYS))
        tz, today = localefmt.tz(), localefmt.now().date()

        def midnight(date) -> float:
            return datetime.combine(date, datetime.min.time(), tzinfo=tz).timestamp()
        begins = today - timedelta(days=days - 1)
        self.first, self.last = begins.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")
        self.start, self.end = midnight(begins), midnight(today + timedelta(days=1))
        self.day_of = _day_names(tz)


def _first_day(path: Path, day_of) -> str:
    """The day of the first line of a log that can be read, "" for a log without one. A machine that starts with a clock
    not set yet writes lines years too old: of the first lines, one more than a year before the next is passed over.
    Raises OSError like `_lines_backwards`."""
    first = None
    try:
        fh = open(path, "rb")
    except FileNotFoundError:
        return ""
    with fh:
        seen = 0
        for rec in _parsed(iter(lambda: fh.readline(_CHUNK), b"")):
            ts = _epoch(rec.get("ts"))
            if ts is None or not day_of(ts):
                continue
            if first is None or ts < first or ts - first > _CLOCK_GAP_S:
                first = ts
            seen += 1
            if seen > _OLD_LINES:
                break
    return "" if first is None else day_of(first)


class _Usage:
    """The sums of usage_for, fed with the lines of the log from the newest to the oldest.

    An ask (one run of the AI, `who.ai_turn`) is counted on the day of its oldest line, and belongs to whom that line
    belongs to, so it is settled at the end (`finish`)."""

    def __init__(self, want: Optional[set], marks: Optional[dict]):
        self.want, self.marks = want, marks
        self.accounts = {uid: self._account() for uid in sorted(want or ())}
        self.gone = {"days": {}, "total": _empty_day()}
        self.asks: dict = {}          # (user_id, turn id) -> [entry, day, bases of its calls, group]
        self._held: dict = {}         # the same key -> [(rec, who, ts, day)]: see `take`
        self._events: set = set()
        self._ai_turns: set = set()

    @staticmethod
    def _account() -> dict:
        return {"days": {}, "total": _empty_day(), "last_used": None}

    def _is_gone(self, uid: str, ts: float) -> bool:
        if self.marks is None or uid == identity.OWNER_ID:
            return False
        return uid not in self.marks or ts < self.marks[uid]

    def _entry(self, uid: str, ts: float) -> Optional[dict]:
        """Where a line of this person and time is counted, None when nobody asked for it."""
        if self._is_gone(uid, ts):
            return self.gone
        if self.want is not None and uid not in self.want:
            return None
        return self.accounts.setdefault(uid, self._account())

    @staticmethod
    def _key(uid: str, who: dict) -> Optional[tuple]:
        turn = str(who.get("ai_turn") or "")[:40]
        return (uid, turn) if turn else None

    def take(self, rec: dict, ts: float, day: str) -> None:
        """A line of the window."""
        who = rec.get("who") if isinstance(rec.get("who"), dict) else {}
        uid = identity.clean_user_id(who.get("user"))
        if not uid or rec.get("event_kind") in ("cli_detail", "execution"):
            return
        gone = self._is_gone(uid, ts)
        if not gone and self.want is not None and uid not in self.want:
            return
        # A replayed observation (the same request written again) is counted once: the newest copy, read first.
        event_id = str(rec.get("event_id") or "")
        if event_id:
            if event_id in self._events:
                return
            self._events.add(event_id)
        entry, key = self._entry(uid, ts), self._key(uid, who)
        if key and self.marks and not gone and ts < self.marks.get(uid, 0) + _ASK_LOOKBACK_S:
            # Soon after the account was made: an older line may show that the run is the earlier person's.
            self._held.setdefault(key, []).append((rec, who, ts, day))
            return
        if gone and key:
            self._release(key, entry)
        self._count(entry, key, rec, who, ts, day)

    def before(self, rec: dict, ts: float) -> None:
        """A line from before the window: a run of the window that began there is not one of its asks."""
        who = rec.get("who") if isinstance(rec.get("who"), dict) else {}
        uid = identity.clean_user_id(who.get("user"))
        key = self._key(uid, who) if uid else None
        if key is None or (key not in self.asks and key not in self._held):
            return
        entry = self._entry(uid, ts)
        self._release(key, entry)
        self.asks[key][:2] = [entry, ""]

    def open(self) -> bool:
        """Whether a line from before the window can still change an ask."""
        return bool(self.asks or self._held)

    def _release(self, key: tuple, entry: dict) -> None:
        for rec, who, ts, day in self._held.pop(key, ()):
            self._count(entry, key, rec, who, ts, day)

    def _count(self, entry: dict, key: Optional[tuple], rec: dict, who: dict, ts: float, day: str) -> None:
        cost = _cost_of(rec)
        bucket = entry["days"].setdefault(day, _empty_day())
        _add(bucket, rec, cost)
        _add(entry["total"], rec, cost)
        group = who.get("group")
        group = group[:200] if isinstance(group, str) else ""
        if key is None:
            self._ask(entry, day, {cost[1]}, group)
        else:
            ask = self.asks.setdefault(key, [entry, day, set(), group])
            ask[0], ask[1] = entry, day
            ask[2].add(cost[1])
        if entry is self.gone:
            return
        ai_key, ai_turn = str(who.get("ai_account") or "")[:200], key[1] if key else ""
        if ai_key and (not ai_turn or (day, ai_key, ai_turn) not in self._ai_turns):
            # 2026-12-22: turns per AI account of the Models page, "<card>|<account id>" (ai_accounts.py): the calls
            # (tool rounds) of one turn count once. A day with none has no such key.
            if ai_turn:
                self._ai_turns.add((day, ai_key, ai_turn))
            per = bucket.setdefault("ai_accounts", {})
            per[ai_key] = per.get(ai_key, 0) + 1
        if entry["last_used"] is None or ts > entry["last_used"]:
            entry["last_used"] = ts

    @staticmethod
    def _ask(entry: dict, day: str, bases: set, group: str) -> None:
        bucket = entry["days"][day]
        for b in (bucket, entry["total"]):
            b["asks"] += 1
            b["plan_asks"] += "plan" in bases and bases <= {"plan", "local"}
            b["unpriced_asks"] += "unknown" in bases
        if group:
            per = bucket.setdefault("groups", {})
            per[group] = per.get(group, 0) + 1

    def finish(self) -> None:
        for key in list(self._held):
            self._release(key, self.accounts[key[0]])
        for entry, day, bases, group in self.asks.values():
            if day:
                self._ask(entry, day, bases, group)
        for entry in [self.gone, *self.accounts.values()]:
            for bucket in [entry["total"], *entry["days"].values()]:
                bucket["cost_usd"] = round(bucket["cost_usd"], 6)
            entry["days"] = dict(sorted(entry["days"].items()))


def usage_for(user_ids=None, days: int = 7, *, last_used: bool = True, since=None) -> dict:
    """Usage of the given accounts over the last `days` days (today included, clamped to 1..90), from usage-events.jsonl.

    {"from": "YYYY-MM-DD", "to": "YYYY-MM-DD", "accounts": {user_id: {"days": {day: {...}}, "total": {...},
    "last_used": epoch seconds or None}}, "log_from": "YYYY-MM-DD" or "", "readable": bool}. Each day and the total hold
    `turns` (model calls recorded; an API engine
    records one per tool round), `tokens_in`, `tokens_out`, `cost_usd`, `estimated` (true when any of that cost is
    Javis's own estimate from its price table, not a bill), `plan_turns` (calls on a subscription plan: no cost per
    call to the owner, so 0 here) and `unpriced_turns` (API calls of a model missing from the price table, cost
    unknown). A day also holds `ai_accounts`, {"<card>|<account id>": turns}, when turns ran on an AI account of the
    Models page that was noted for the turn (ai_accounts.py): a turn counts once per account, however many calls it
    made. `last_used` is the newest of the account's last usage
    line in the window and its newest chat. Every
    account asked for has an entry, even with no use. `user_ids` None gives every account seen in the window. Days
    follow the configured time zone. `last_used=False` leaves the chats unasked, for a caller that only wants the
    numbers.

    2027-01-02: `asks` counts runs of the AI for the person, each once, on the day it began, however many calls it made
    (`who.ai_turn`; a line without that id is one ask, as is every line of the owner's own chats). `plan_asks` of them
    ran on a subscription plan only, `unpriced_asks` hold a call whose cost is unknown. A day also holds `groups`,
    {team id: asks}, for answers in group chats. A run that began before the window leaves its calls in it and no ask.
    `log_from` is the day of the first line of the whole log, "" when it has none.

    `since` {user_id: time} says from when on an account's lines are its own (ids are given out again): older ones are
    not counted for it. The answer then also has "gone": {"days", "total"}, the sum of those lines and of every account
    `since` does not name (or names without a time), whoever was asked for, never the owner's. With `since` a line's day
    is read from its time in the zone configured now; without it, the day written when it was made.

    Never raises: a log that cannot be read gives {"from": "", "to": "", "accounts": {}, "log_from": "",
    "readable": False}. No log at all is an empty one, readable."""
    try:
        window, want, marks = _Window(days), _wanted(user_ids), _marks(since)
        path, usage = _state_dir() / "usage-events.jsonl", _Usage(want, marks)
        if want is None or want or marks is not None:
            _scan_usage(path, usage, window)
        usage.finish()
        for uid, entry in usage.accounts.items():
            chat = _last_chat(uid) if last_used else None
            if chat is not None and marks is not None and usage._is_gone(uid, chat):
                chat = None
            if chat is not None and (entry["last_used"] is None or chat > entry["last_used"]):
                entry["last_used"] = chat
            if entry["last_used"] is not None:
                entry["last_used"] = int(entry["last_used"])
        out = {"from": window.first, "to": window.last, "accounts": usage.accounts, "log_from": "", "readable": True}
        if marks is not None:
            out["gone"] = usage.gone
        try:
            out["log_from"] = _first_day(path, window.day_of)
        except OSError:
            out["readable"] = False
        return out
    except Exception as e:  # noqa: BLE001
        _say_unreadable("usage", e)
        return {"from": "", "to": "", "accounts": {}, "log_from": "", "readable": False}


def _scan_usage(path: Path, usage: _Usage, window: _Window) -> None:
    """Feed `usage` the lines of the window, and as many before it as can hold the start of a run."""
    start, day_of = window.start, window.day_of
    by_time = usage.marks is not None
    old = 0                             # lines before the window in a row
    for rec in _records_backwards([path]):
        ts = _epoch(rec.get("ts"))
        if ts is None:
            continue
        if ts < start:
            old += 1
            if (ts < start - _ORDER_SLACK_S and old > (_OLD_LINES if by_time else 0)
                    and (ts < start - _ASK_LOOKBACK_S or not usage.open())):
                break
            usage.before(rec, ts)
            continue
        old = 0
        day = (day_of(ts) if by_time else str(rec.get("day") or "")[:10]) or day_of(ts)
        if not day or (by_time and day > window.last):
            continue                    # no time a calendar has, or a clock that was ahead
        if day < window.first:
            usage.before(rec, ts)
            continue
        usage.take(rec, ts, day)


# ---- connections and group chats as numbers (2027-01-02) ----

def _say_unreadable(what: str, e: Exception) -> None:
    """The kind of the error only: its text may quote what the store holds."""
    print(f"[account activity] {what}: {type(e).__name__}", file=__import__("sys").stderr)


def connection_counts(since, days: int = 7) -> dict:
    """How often each account used which connection over the last `days` days (today included, clamped to 1..90).

    {"readable": bool, "covers_from": "YYYY-MM-DD" or "", "log_from": the same, "people": {user_id: {day: {connection id: {"label", "reads",
    "writes", "failed"}}}}}. `since` {user_id: time}: whose calls, and from when on they are theirs (ids are given out
    again); nobody else is in the answer, and the owner never is. A call that did not go through is in `failed` only,
    whatever it was. `label` is the connection's newest name in the log, whoever's call says it, "" when it has none (the
    name of a deleted connection is taken out). The log keeps about the last 5 to 10 MB: `covers_from` is the first day
    it still holds (maybe not all of it) once older calls were dropped, today when nothing in it can be read, "" before. `log_from` is the first
    day of what there is, also when nothing was dropped, "" without a log: nobody called anything yet, or it was deleted.
    No tool, argument or error text. Blocking: call it from a thread. Never raises: a log that cannot be
    read, in whole or in part, gives {"readable": False, "covers_from": "", "log_from": "", "people": {}}."""
    try:
        marks = {uid: at for uid, at in (_marks(since) or {}).items() if uid != identity.OWNER_ID}
        calls = _Calls(_Window(days), marks)
        base, older = _audit_paths()
        read = calls.scan(base)
        covers_from = _first_day(older, calls.window.day_of)
        if not covers_from and older.exists():          # it turned over, and the older file holds nothing to read
            covers_from = _first_day(base, calls.window.day_of) or calls.window.last
        if not calls.done:
            calls.scan(older, skip=read)
        log_from = covers_from or _first_day(base, calls.window.day_of)
        if not log_from and base.exists() and any(line.strip() for line in _lines_backwards(base)):
            raise ValueError("no line of the log can be read")      # not the same as no log
        return {"readable": True, "covers_from": covers_from, "log_from": log_from, "people": calls.finish()}
    except Exception as e:  # noqa: BLE001
        _say_unreadable("connection counts", e)
        return {"readable": False, "covers_from": "", "log_from": "", "people": {}}


class _Calls:
    """The sums of connection_counts, fed with the audit from its end."""

    def __init__(self, window: _Window, marks: dict):
        self.window, self.marks = window, marks
        self.people: dict = {}
        self.labels: dict = {}          # connection -> its newest name
        self.done = False               # a scan reached the start of the window
        self._old = 0                   # lines before the window in a row

    def scan(self, path: Path, skip=None):
        """Count one file, unless it is the file `skip` (what an earlier scan returned): the log turns over by renaming,
        so the file just read may have become the older one."""
        try:
            fh = open(path, "rb")
        except FileNotFoundError:
            return None
        with fh:
            this = os.fstat(fh.fileno())
            if skip is not None and this.st_ino and os.path.samestat(this, skip):
                return this
            for rec in _parsed(_lines_of(fh)):
                if not self._take(rec):
                    self.done = True
                    break
        return this

    def _take(self, rec: dict) -> bool:
        """Count one line. False when the rest is older than the window."""
        conn, ts = str(rec.get("conn_id") or ""), _epoch(rec.get("ts"))
        # The newest line has the name of now, also when it is another person's call, and when it is "": the name of a
        # deleted connection was taken out (mcp_hub.audit_scrub). Only connections that are counted show theirs.
        self.labels.setdefault(conn, str(rec.get("label") or "")[:120])
        if ts is None:
            return True
        if ts < self.window.start:
            self._old += 1
            return ts >= self.window.start - _ORDER_SLACK_S or self._old <= _OLD_LINES
        self._old = 0
        uid = _audit_user(rec.get("user_id"))
        if not conn or conn in _NOT_CONNECTIONS or ts >= self.window.end or ts < self.marks.get(uid, math.inf):
            return True
        entry = self.people.setdefault(uid, {}).setdefault(self.window.day_of(ts), {}).setdefault(
            conn, {"label": "", "reads": 0, "writes": 0, "failed": 0})
        entry["failed" if not rec.get("ok") else "reads" if rec.get("cls") == "read" else "writes"] += 1
        return True

    def finish(self) -> dict:
        for days in self.people.values():
            for connections in days.values():
                for conn, entry in connections.items():
                    entry["label"] = self.labels.get(conn, "")
        return self.people


def group_activity(business_teams, days: int = 7, owner_groups: bool = False) -> dict:
    """How many messages staff wrote in which group chat over the last `days` days (today included, clamped to 1..90).

    {"readable": bool, "groups": [{"team_id", "name", "business_team", "brain", "status", "people", "days": {day:
    {user_id: messages}}, "last": epoch seconds or None}]}: the groups of these teams of people (by the teams' ids; an
    empty or unknown id matches none) and, with `owner_groups`, the groups of no team that somebody is in now. An
    archived group is there only with messages in the window. Messages of the owner, of assistants and of the system are
    not counted. Those of an account that is gone are under "", also when its id was given out again. `people`: how many
    are in the group now. `brain`: the name the permission provider knows its brain by, "" when it has none. `last`: when
    staff last wrote there, also before the window. No text. Blocking: call it from a thread. Never raises: a store that
    cannot be read gives {"readable": False, "groups": []}."""
    try:
        window = _Window(days)
        path = _state_dir() / "team.sqlite3"
        if not path.is_file():
            return {"readable": True, "groups": []}
        import account_agents
        import sessions
        import team_store
        groups = team_store.TeamStore(path).staff_groups(business_teams, bool(owner_groups))
        written, last = sessions.get_store().staff_messages([g["session_id"] for g in groups], window.start, window.end)
        counted = _by_author(written, window.day_of)
        brains = {root: account_agents.brain_name(root) for root in {g["brain_id"] for g in groups}}
        return {"readable": True, "groups": [
            {"team_id": g["team_id"], "name": g["name"], "business_team": g["business_team"],
             "brain": brains[g["brain_id"]], "status": g["status"], "people": g["people"],
             "days": counted.get(g["session_id"], {}), "last": last.get(g["session_id"])}
            for g in groups if g["status"] != "archived" or g["session_id"] in counted]}
    except Exception as e:  # noqa: BLE001
        _say_unreadable("group messages", e)
        return {"readable": False, "groups": []}


def _by_author(written: Iterable, day_of) -> dict:
    """{session: {day: {user_id: messages}}} of (session, author, time), the author "" when the account of that time is
    gone."""
    import accounts
    made: dict = {}
    out: dict = {}
    for sid, author, ts in written:
        if author not in made:
            made[author] = accounts.since(author) or math.inf
        day = out.setdefault(sid, {}).setdefault(day_of(ts), {})
        uid = author if ts >= made[author] else ""
        day[uid] = day.get(uid, 0) + 1
    return {sid: dict(sorted(d.items())) for sid, d in out.items()}
