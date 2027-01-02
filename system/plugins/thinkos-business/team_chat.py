"""Who runs the group chats of a team: the answers to the core's "team_chat" questions, and the uid a team is known by
there.

A team's id comes from its name and is free again once the team is deleted. A group chat outlives its team, so it
belongs to the team's `uid`, which is random and never used again. No route takes a uid or shows one. Pure: nothing here
reads or writes the disk."""
import re
import secrets
from collections.abc import Mapping
from typing import Optional

from . import grants
from .known import OWNER

UID = "uid"
_UID = re.compile(r"[0-9a-f]{32}")


def _uid(row: Mapping) -> str:
    """The uid of a team, "" when it has none that can be used."""
    value = row.get(UID)
    return value if isinstance(value, str) and _UID.fullmatch(value) else ""


def with_uid(row: Mapping) -> dict:
    """The team with a uid: its own, or a new one when it has none."""
    return {**row, UID: _uid(row) or secrets.token_hex(16)}


def lacks_uids(doc: Mapping) -> bool:
    return not all(map(_uid, doc["teams"].values()))


def with_uids(doc: Mapping) -> dict:
    return {**doc, "teams": {team_id: with_uid(row) for team_id, row in doc["teams"].items()}}


def shares_uids(doc: Mapping) -> bool:
    """Do two teams have the same uid. Neither can be used then (_team)."""
    uids = [uid for uid in map(_uid, doc["teams"].values()) if uid]
    return len(set(uids)) < len(uids)


def _team(view: Mapping, uid) -> Optional[str]:
    """The id of the one team with this uid. Two with the same (a file edited by hand) are none: which one a group
    belongs to cannot be told."""
    found = [team_id for team_id, row in view["teams"].items() if _uid(row) and _uid(row) == uid]
    return found[0] if len(found) == 1 else None


def teams_by_uid(view: Mapping) -> dict:
    """{uid: team id} of the teams whose groups can be told apart from those of another."""
    return {uid: team_id for team_id, row in view["teams"].items() if (uid := _uid(row)) and _team(view, uid) == team_id}


def _name(view: Mapping, team_id: str) -> str:
    return str(view["teams"][team_id].get("name") or team_id)


def answer(view: Mapping, person: grants.Effective, question: Mapping, accounts) -> object:
    """`person`: what the one asked about has, by this same view; NOBODY for the owner, who is asked about only for the
    name of a team. Anything not listed here is False."""
    what, user_id = question.get("what"), question.get("user_id")
    # Both checks of the role below are needed next to grants.manages(): that one does not know whether the record
    # belongs to this account or to an earlier one of the same id. `person` does.
    if what == "teams":
        return _teams(view, user_id, accounts) if person.role == grants.MANAGER else False
    team_id = _team(view, question.get("business_team"))
    if team_id is None:
        return False
    if what == "team":
        return {"name": _name(view, team_id)} if user_id == OWNER else False
    if what == "member":
        return team_id in person.teams
    if what == "manage":
        return (person.role == grants.MANAGER and team_id in grants.manages(view, user_id)
                and question.get("brain") in grants.team_brains(view, team_id))
    return False


def _teams(view: Mapping, user_id: str, accounts) -> list:
    """The teams this manager runs, with who can be in their groups: people of the team whose account is open."""
    of_person = {account["id"]: grants.effective(view, account["id"], account["created"]).teams
                 for account in accounts.listed() if account["status"] == accounts.ACTIVE}
    rows = ((team_id, _uid(view["teams"][team_id])) for team_id in grants.manages(view, user_id))
    return [{"business_team": uid, "name": _name(view, team_id), "brains": list(grants.team_brains(view, team_id)),
             "people": [person for person, teams in of_person.items() if team_id in teams]}
            for team_id, uid in rows if _team(view, uid) == team_id]
