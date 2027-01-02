"""When somebody came in and into which team, and whether they were told what is seen about them. Pure.

In a person's record, each of them may be missing:
- `joined_at`: when they set their password. The core keeps only the last time a password was set, so for somebody who
  set another one before this was noticed it is that later time.
- `team_since` {team id: when they came into it}. kept() looks at every write of the register (Store's `finish`), so no
  action has to think of it.
- `told`: when they were told (told.py).

A record from before has none: then it counts since the account was made, and is not rewritten for that. A record that
has `team_since` but not for one of its teams was changed by an older version of this plugin: nobody knows since when,
so that team counts from now on, and the next write puts that down."""
import time
from collections.abc import Mapping
from typing import Optional

JOINED_AT, TEAM_SINCE, TOLD = "joined_at", "team_since", "told"


def now() -> float:
    return time.time()


def _moment(value) -> Optional[float]:
    return float(value) if type(value) in (int, float) and value > 0 else None


def _teams(record: Mapping) -> list:
    teams = record.get("teams")
    return [t for t in teams if isinstance(t, str)] if isinstance(teams, (list, tuple)) else []


def joined_at(record: Mapping) -> Optional[float]:
    """When this person came in, None while the register does not know that they did."""
    if record.get("joined") is False:
        return None
    return _moment(record.get(JOINED_AT)) or _moment(record.get("since"))


def team_since(record: Mapping, team_id: str) -> float:
    """When this person, who is in that team, came into it."""
    known = record.get(TEAM_SINCE)
    found = known.get(team_id) if isinstance(known, Mapping) else record.get("since")
    return _moment(found) or now()


def came_in(record: Optional[Mapping], account: Mapping, slug: str) -> dict:
    """What to write down about somebody who set their password since the register was last asked, {} for nobody such.
    Whoever did it on an invite page with this plugin's sentence (`slug`) has been told by it."""
    if record is None or record.get("joined") is not False or not account["has_password"]:
        return {}
    told = {TOLD: now()} if account["invite_note"] == slug else {}
    return {"joined": True, JOINED_AT: _moment(account["password_changed"]) or now(), **told}


def kept(before: Mapping, after: dict) -> dict:
    """The register about to be written, with the day of each team somebody came into and without those they left."""
    people = {uid: _dated(before["people"].get(uid), record) for uid, record in after["people"].items()}
    return {**after, "people": people}


def _dated(old: Optional[Mapping], record: Mapping) -> Mapping:
    if old is not None and old.get("since") != record.get("since"):
        old = None                              # an earlier account of the same id
    teams, were_in = _teams(record), _teams(old or {})
    known = record.get(TEAM_SINCE)
    if not isinstance(known, Mapping):
        if old is not None and set(teams) == set(were_in):
            return record
        known = {team: record.get("since") for team in were_in}
    was = (old or {}).get(TEAM_SINCE)
    was = was if isinstance(was, Mapping) else {}

    def since(team: str) -> float:
        # A date left over from an earlier stay, as an older version leaves it, is not the date of this one.
        stale = team not in were_in and known.get(team) == was.get(team)
        return (None if stale else _moment(known.get(team))) or now()
    return {**record, TEAM_SINCE: {team: since(team) for team in teams}}
