"""What the core's logs say about everybody, read once for all who ask and kept for a minute.

Only raw numbers are kept, per person, day, connection and group. Who may see which of them is decided at every request
(activity.py), and so is which team a group belongs to (groups_now).

One reading serves 7 and 30 days and the time before them, and whoever asks while it runs waits for that one: on Windows
a log somebody reads cannot be turned over."""
import sys
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import NamedTuple, Optional

import account_agents
import config
import localefmt
import team_store

from .errors import Refused

PERIODS = (7, 30)
# One day more than is shown: midnight may pass between two of the logs.
READ_DAYS = 2 * max(PERIODS)
USE_DAYS, CALL_DAYS = READ_DAYS + 1, max(PERIODS) + 1
KEEP_S, RETRY_S = 60.0, 5.0         # how long a reading is kept, and one with a log that could not be read
NEVER = "9999-12-31"
_NO_JOBS = {"running": 0, "waiting": 0, "failed": 0, "asks": 0, "stopped_loops": 0}


def day_of(moment: float) -> str:
    """The day of a time in the configured zone; NEVER for a time no calendar has."""
    try:
        return datetime.fromtimestamp(moment, localefmt.tz()).strftime("%Y-%m-%d")
    except (ValueError, OverflowError, OSError):
        return NEVER


def days_after(day: str, days: int) -> str:
    try:
        return (date.fromisoformat(day) + timedelta(days=days)).isoformat()
    except OverflowError:
        return NEVER


class Gone(NamedTuple):
    """What people who left did, also the earlier person of an id given out again. All of them together."""
    use: Mapping                # {day: bucket}
    messages: Mapping           # {group: {day: messages}}


@dataclass(frozen=True)
class Reading:
    today: str
    marks: Mapping              # {user id: when that account was made} of the accounts it was read for
    usage: Mapping              # the answers of ctx.usage_for, connection_counts and background_counts
    connections: Mapping
    background: Mapping
    messages: Mapping           # {user id: {group: {day: messages}}}
    readable: Mapping           # {"usage", "connections", "groups", "background": bool}

    @property
    def first(self) -> str:
        """The first day of which everything about a person's use was read."""
        return days_after(self.today, 1 - READ_DAYS)

    def _knows(self, account: Mapping) -> bool:
        return self.marks.get(account["id"]) == account["created"]      # else it read an earlier account of this id

    def use_of(self, account: Mapping) -> tuple:
        """({day: bucket}, when they last used it or None)."""
        entry = self.usage["accounts"].get(account["id"]) if self._knows(account) else None
        return (entry["days"], entry["last_used"]) if entry else ({}, None)

    def calls_of(self, account: Mapping) -> Mapping:
        return self.connections["people"].get(account["id"], {}) if self._knows(account) else {}

    def jobs_of(self, account: Mapping) -> Mapping:
        return (self.background["people"].get(account["id"]) if self._knows(account) else None) or _NO_JOBS

    def messages_of(self, account: Mapping) -> Mapping:
        """{group: {day: messages}} this person wrote."""
        return self.messages.get(account["id"], {}) if self._knows(account) else {}

    @property
    def gone(self) -> Gone:
        """For the owner only."""
        return Gone((self.usage.get("gone") or {}).get("days", {}), self.messages.get("", {}))


class Readings:
    """The one reading of this process."""

    def __init__(self):
        self._lock = threading.Lock()
        # (what it was read for, until when it is good, the reading or None when that raised)
        self._kept: tuple = (None, 0.0, None)

    def get(self, ctx, accounts: list, team_uids) -> Reading:
        """`accounts`: all of them, as the core lists them. `team_uids`: of every team, whoever asks. Refused("failed")
        when the reading raised, also to those who ask in the seconds after."""
        marks = {account["id"]: account["created"] for account in accounts}
        uids = sorted(team_uids)
        with self._lock:
            today = localefmt.today_str()
            key = (marks, uids, today, localefmt.tz())
            kept_key, until, reading = self._kept
            if kept_key != key or time.monotonic() >= until:
                try:
                    reading = _read(ctx, marks, uids, today)
                except Exception as e:  # noqa: BLE001 - remembered like a log that cannot be read
                    print(f"[thinkos-business] the numbers cannot be read: {type(e).__name__}", file=sys.stderr)
                    reading = None
                good = KEEP_S if reading and all(reading.readable.values()) else RETRY_S
                self._kept = (key, time.monotonic() + good, reading)
            if reading is None:
                raise Refused("failed")
            return reading


def _read(ctx, marks: dict, uids: list, today: str) -> Reading:
    usage = ctx.usage_for(list(marks), USE_DAYS, since=marks)
    connections = ctx.connection_counts(marks, CALL_DAYS)
    groups = ctx.group_activity(uids, USE_DAYS, owner_groups=True)
    background = ctx.background_counts(list(marks))
    return Reading(today, marks, usage, connections, background, _by_writer(groups["groups"]),
                   {"usage": usage["readable"], "connections": connections["readable"], "groups": groups["readable"],
                    "background": background["readable"]})


def _by_writer(groups: list) -> dict:
    """{user id: {group: {day: messages}}}. Messages of accounts that are gone are under ""."""
    found: dict = {}
    for group in groups:
        for day, by in group["days"].items():
            for uid, n in by.items():
                found.setdefault(uid, {}).setdefault(group["team_id"], {})[day] = n
    return found


def groups_now(team_uids, owner_groups: bool) -> Optional[list]:
    """The group chats of these teams as they are at this moment: [{"team_id", "name", "business_team", "brain",
    "status"}], `brain` as the permission provider names it. None when they cannot be read."""
    path = Path(config.STATE_DIR) / "team.sqlite3"
    try:
        if not path.is_file():
            return []
        groups = team_store.TeamStore(path).staff_groups(team_uids, owner_groups)
        brains = {root: account_agents.brain_name(root) for root in {group["brain_id"] for group in groups}}
        return [{**{key: group[key] for key in ("team_id", "name", "business_team", "status")},
                 "brain": brains[group["brain_id"]]} for group in groups]
    except Exception as e:  # noqa: BLE001 - which group is whose is not known: nobody is shown one
        print(f"[thinkos-business] group chats cannot be read: {type(e).__name__}", file=sys.stderr)
        return None
