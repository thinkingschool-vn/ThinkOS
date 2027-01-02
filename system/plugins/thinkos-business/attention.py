"""Who needs help, by fixed rules (no AI). Pure: what is known about each person goes in, lines without words come out,
the page makes the sentences.

Everything is counted in days: a line that came up at a certain minute would tell a manager the time of something."""
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Iterator, Optional

import access

LIMIT_DAYS = 3              # days at the limit within the period
FAILED_CALLS = 5            # calls of one connection that did not go through, when they are more than half of its calls
NOT_JOINED_DAYS = 3         # more than
NEVER_USED_DAYS = 7
QUIET_DAYS = 14
MAX_LINES = 10
# The heaviest first.
KINDS = ("limit_today", "limit_days", "jobs", "connection", "not_joined", "never_used", "quiet")


@dataclass(frozen=True)
class Facts:
    """One person whose account is open, as far as the one who asks may see. None: not known, its rules say nothing."""
    id: str
    name: str
    team: str                           # where the page can show this person, "" for nobody's team
    today: str
    seen_from: str                      # the first day the one who asks knows about
    limit: Optional[float] = None       # USD a day by the rights of now, None for no limit
    costs: Optional[Mapping] = None     # {day of the period: USD}
    jobs: Optional[int] = None          # background work that waits for somebody
    connections: tuple = ()             # (label, calls, those that did not go through) in the period
    invited: str = ""                   # the day, of somebody who never came in
    may_link: bool = False              # the one who asks may make them a new link
    came_in: str = ""                   # the day, of somebody who did
    use_known: bool = False
    last_day: Optional[str] = None      # of any use


def lines(people: list, owner: bool) -> tuple:
    """(at most MAX_LINES lines, how many more there are)."""
    found = [{**line, "person": {"id": one.id, "name": one.name}, "team": one.team,
              "action": _action(line["kind"], one, owner)} for one in people for line in _of(one)]
    found.sort(key=lambda line: (KINDS.index(line["kind"]), -line.get("count", 0), line["person"]["name"].casefold(),
                                 line["person"]["id"]))
    return found[:MAX_LINES], max(0, len(found) - MAX_LINES)


def _action(kind: str, one: Facts, owner: bool) -> str:
    if kind in ("limit_today", "limit_days"):
        return "limit" if owner else "person"
    return "new_link" if kind == "not_joined" and one.may_link else "person"


def _of(one: Facts) -> Iterator[dict]:
    yield from _limit(one)
    if one.jobs:
        yield {"kind": "jobs", "count": one.jobs}
    for label, calls, failed in one.connections:
        if failed >= FAILED_CALLS and failed * 2 > calls:
            yield {"kind": "connection", "count": failed, "connection": label}
    if one.invited:
        if _days(one.invited, one.today) > NOT_JOINED_DAYS:
            yield {"kind": "not_joined", "since": one.invited}
    elif one.came_in and one.use_known:
        yield from _unused(one)


def _limit(one: Facts) -> Iterator[dict]:
    if not one.limit or one.costs is None:      # no limit, or 0: they are not meant to use any
        return
    at_limit = [day for day, usd in one.costs.items() if access.spend_verdict(one.limit, usd) == access.SPEND_STOP]
    if one.today in at_limit:
        yield {"kind": "limit_today"}
    elif len(at_limit) >= LIMIT_DAYS:
        yield {"kind": "limit_days", "count": len(at_limit)}


def _unused(one: Facts) -> Iterator[dict]:
    if one.last_day:
        unused = _days(one.last_day, one.today)
        if unused >= QUIET_DAYS:
            yield {"kind": "quiet", "count": unused, "since": one.last_day}
    elif one.seen_from <= one.came_in:
        if _days(one.came_in, one.today) >= NEVER_USED_DAYS:
            yield {"kind": "never_used", "since": one.came_in}
    elif _days(one.seen_from, one.today) >= QUIET_DAYS:
        yield {"kind": "quiet"}                 # not since when, and not "never": there are days they may not see


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days
