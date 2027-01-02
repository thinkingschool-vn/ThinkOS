"""What a person may use, worked out from the register (store.py). Pure: no disk, no core, and it never raises.

- A person has the sum of their own grants and those of their teams; of a thing with levels, the highest. There is no
  "deny": a right goes away where it was given.
- The person's own `teams` list says which teams they are in. A team that does not exist, or that names them as its
  manager while they do not name it, gives nothing.
- Anything malformed is read as not granted, and a daily limit that is not understood as 0.
"""
import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Iterator, Optional

from .store import UNLIMITED

BRAIN_LEVELS = ("view", "edit")                     # every list of levels: lightest first
CONNECTION_LEVELS = ("readonly", "safe", "full")
BACKGROUND_LEVELS = ("reminder", "loop")
CHANNELS = ("telegram", "zalo")
MANAGER, MEMBER = "manager", "member"
# One Google sign-in per machine: the core never shares it, so a grant of it means nothing.
NEVER_SHARED = ("antigravity-cli",)
# Where a right comes from besides a team, in sources(). No team may have one of these as its id.
PERSON, COMPANY, DEFAULT = "person", "company", "default"
RESERVED_TEAM_IDS = (PERSON, COMPANY, DEFAULT)
_NOTHING: Mapping = MappingProxyType({})


@dataclass(frozen=True)
class Effective:
    """What one person has in all. Without a record here, `role` is "" and there is nothing."""
    role: str = ""
    teams: tuple = ()
    brains: Mapping = _NOTHING                      # {brain: one of BRAIN_LEVELS}, the company brain included
    connections: Mapping = _NOTHING                 # {connection id: one of CONNECTION_LEVELS}
    ai_accounts: frozenset = frozenset()            # {(provider, account, added_at)}
    models: Mapping = _NOTHING                      # {provider: names, or None for every model of it}
    background: str = ""
    channels: frozenset = frozenset()
    spend_usd: Optional[float] = 0.0                # USD a day, None for no limit


NOBODY = Effective()


@dataclass(frozen=True)
class _Source:
    """What one place (the person, or one team) gives, cleaned."""
    name: str
    brains: dict
    connections: dict
    ai_accounts: frozenset
    models: dict
    background: str
    channels: frozenset
    limit: Optional[float]                          # None: this place sets none. math.inf: no limit


def effective(data: Mapping, user_id: str, since: Optional[float] = None) -> Effective:
    """What `user_id` has. `since` is when the core says that account was made: a record with another one belongs to an
    earlier account of the same id and gives nothing. Leave it out only to show a record, never to allow something."""
    record = _record(data, user_id)
    if record is None or (since is not None and since != _positive(record.get("since"))):
        return NOBODY
    found = list(_sources(data, record))
    brains = [s.brains for s in found]
    if company := _text(data.get("company_brain")):
        brains.append({company: BRAIN_LEVELS[0]})
    levels = [s.background for s in found if s.background]
    return Effective(
        role=MANAGER if record.get("role") == MANAGER else MEMBER,
        teams=tuple(s.name for s in found[1:]),
        brains=_highest(brains, BRAIN_LEVELS),
        connections=_highest([s.connections for s in found], CONNECTION_LEVELS),
        ai_accounts=frozenset().union(*(s.ai_accounts for s in found)),
        models=_all_models(found),
        background=max(levels, key=BACKGROUND_LEVELS.index, default=""),
        channels=frozenset().union(*(s.channels for s in found)),
        spend_usd=_limit(data, found)[1],
    )


def sources(data: Mapping, user_id: str) -> dict:
    """Where each right comes from: PERSON, COMPANY (the company brain) or a team id. {} without a record.

    brains, connections: {name: {source: level}}; ai_accounts: {(provider, account, added_at): (source, ...)};
    models: {provider: {source: names, or None for every model}}; background: {source: level};
    channels: {channel: (source, ...)}; spend_usd: the source that sets the limit, or DEFAULT."""
    record = _record(data, user_id)
    if record is None:
        return {}
    found = list(_sources(data, record))
    brains = _by_source(found, "brains")
    if company := _text(data.get("company_brain")):
        brains = {**brains, company: {**brains.get(company, {}), COMPANY: BRAIN_LEVELS[0]}}
    return {
        "brains": brains,
        "connections": _by_source(found, "connections"),
        "ai_accounts": _who_gives(found, "ai_accounts"),
        "models": _by_source(found, "models"),
        "background": {s.name: s.background for s in found if s.background},
        "channels": _who_gives(found, "channels"),
        "spend_usd": _limit(data, found)[0],
    }


def manages(data: Mapping, user_id: str) -> tuple:
    """The teams this person runs: those they are in that list them as a manager, while their role is manager."""
    record = _record(data, user_id)
    if record is None or record.get("role") != MANAGER:
        return ()
    return tuple(team for team, row in _teams(data, record) if user_id in _items(row.get("managers")))


def team_brains(data: Mapping, team: str) -> tuple:
    """The brains a team works in: those it gives its people, at any level, and the company brain."""
    given = _source(team, _map(_map(data.get("teams")).get(team))).brains
    company = _text(data.get("company_brain"))
    return tuple(dict.fromkeys([*given, *([company] if company else [])]))


def team_connections(data: Mapping, team: str) -> tuple:
    """The connections a team gives its people, at any level."""
    return tuple(_source(team, _map(_map(data.get("teams")).get(team))).connections)


# ---- the sum ----

def _sources(data: Mapping, record: Mapping) -> Iterator[_Source]:
    """The person first, then each of their teams."""
    yield _source(PERSON, record)
    for team, row in _teams(data, record):
        yield _source(team, row)


def _highest(tables: list, levels: tuple) -> Mapping:
    best: dict = {}
    for table in tables:
        for name, level in table.items():
            if name not in best or levels.index(level) > levels.index(best[name]):
                best[name] = level
    return MappingProxyType(best)


def _all_models(found: list) -> Mapping:
    names: dict = {}
    for source in found:
        for provider, some in source.models.items():
            before = names.get(provider, frozenset())
            names[provider] = None if some is None or before is None else before | some
    return MappingProxyType(names)


def _limit(data: Mapping, found: list) -> tuple:
    """(where the daily limit comes from, USD or None for no limit): the person's own, else the highest of the teams
    that set one, else the common one."""
    person, *teams = found
    team = max((s for s in teams if s.limit is not None), key=lambda s: s.limit, default=None)
    if person.limit is not None:
        name, limit = PERSON, person.limit
    elif team is not None:
        name, limit = team.name, team.limit
    else:
        name, limit = DEFAULT, _usd(data.get("default_spend_usd")) or 0.0
    return name, None if limit == math.inf else limit


def _by_source(found: list, field: str) -> dict:
    out: dict = {}
    for source in found:
        for name, value in getattr(source, field).items():
            out.setdefault(name, {})[source.name] = value
    return out


def _who_gives(found: list, field: str) -> dict:
    out: dict = {}
    for source in found:
        for item in getattr(source, field):
            out[item] = (*out.get(item, ()), source.name)
    return out


# ---- reading the register, which a hand may have edited ----

def _map(value) -> Mapping:
    return value if isinstance(value, Mapping) else _NOTHING


def _items(value) -> tuple:
    return tuple(value) if isinstance(value, (list, tuple)) else ()


def _text(value) -> str:
    return value if isinstance(value, str) else ""


def _number(value) -> Optional[float]:
    """A finite number at or above zero as a float, else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) and number >= 0 else None


def _positive(value) -> Optional[float]:
    return _number(value) or None


def _usd(value) -> Optional[float]:
    """None when no limit is set here, math.inf for UNLIMITED, 0 for anything that is not understood."""
    if value is None:
        return None
    if isinstance(value, str) and value == UNLIMITED:
        return math.inf
    return _number(value) or 0.0


def _record(data: Mapping, user_id: str) -> Optional[Mapping]:
    people = _map(data.get("people"))
    record = people.get(user_id) if isinstance(user_id, str) and user_id else None
    return record if isinstance(record, Mapping) and _positive(record.get("since")) else None


def _teams(data: Mapping, record: Mapping) -> Iterator[tuple]:
    """(team id, its row) of each team the person names and that exists, once."""
    teams = _map(data.get("teams"))
    for team in dict.fromkeys(t for t in _items(record.get("teams")) if _text(t)):
        if isinstance(teams.get(team), Mapping):
            yield team, teams[team]


def _source(name: str, row: Mapping) -> _Source:
    given = _map(row.get("grants"))
    accounts = frozenset(filter(None, map(account_key, _items(given.get("ai_accounts")))))
    background = _text(given.get("background"))
    return _Source(
        name=name,
        brains=_levels(given.get("brains"), BRAIN_LEVELS),
        connections=_levels(given.get("connections"), CONNECTION_LEVELS),
        ai_accounts=accounts,
        models=_models(given, {provider for provider, _, _ in accounts}),
        background=background if background in BACKGROUND_LEVELS else "",
        channels=frozenset(c for c in _items(given.get("channels")) if _text(c) in CHANNELS),
        limit=_usd(row.get("spend_usd")),
    )


def _levels(value, levels: tuple) -> dict:
    return {name: level for name, level in _map(value).items() if _text(name) and _text(level) in levels}


def account_key(row) -> Optional[tuple]:
    """(provider, account, added_at) of one granted AI account, None when it does not name one exact sign-in."""
    row = _map(row)
    provider, account, added = _text(row.get("provider")), _text(row.get("account")), _positive(row.get("added_at"))
    if not provider or not account or added is None or provider in NEVER_SHARED:
        return None
    return provider, account, added


def _models(given: Mapping, providers: set) -> dict:
    """The models this place opens on the cards it grants an account of: None (every model) only when it says nothing
    at all about the card. A list that cannot be read opens none: it was there to limit something."""
    table = given.get("models", _NOTHING)
    if not isinstance(table, Mapping):
        return {provider: frozenset() for provider in providers}
    return {provider: frozenset(filter(None, map(_text, _items(table[provider])))) if provider in table else None
            for provider in providers}
