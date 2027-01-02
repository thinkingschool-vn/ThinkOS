"""Who the caller is and whom they may act on, from the register as it is now. Pure."""
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Optional

from . import grants
from .errors import Refused
from .known import OWNER

# Marks in a person's record. LEAVING: the owner has begun to let them go. LOCKED_BY: MANAGER when a manager locked them,
# and LOCKED_AT which lock that was (`status_changed` of the account): a note about an earlier lock says nothing.
LEAVING, LOCKED_BY, LOCKED_AT = "leaving", "locked_by", "locked_at"


@dataclass(frozen=True)
class Caller:
    id: str
    owner: bool = False
    teams: frozenset = frozenset()      # the teams a manager runs; the owner needs none


def caller(data: Mapping, principal, accounts) -> Caller:
    """The owner, or a manager with an open account. Anybody else: Refused."""
    if principal.is_owner:
        return Caller(principal.user_id, owner=True)
    found = manager(data, principal.user_id, accounts) if principal.known else None
    if found is None:
        raise Refused("forbidden")
    return found


def manager(data: Mapping, user_id: str, accounts) -> Optional[Caller]:
    """None unless this is an active account whose own record, not one left by an earlier account, says manager."""
    account = accounts.get(user_id)
    if not account or account["status"] != accounts.ACTIVE:
        return None
    if grants.effective(data, user_id, account["created"]).role != grants.MANAGER:
        return None
    return Caller(user_id, teams=frozenset(grants.manages(data, user_id)))


def record_of(data: Mapping, account: Mapping) -> Optional[Mapping]:
    """The record of this very account, None without one."""
    return data["people"][account["id"]] if grants.effective(data, account["id"], account["created"]).role else None


def joined(record: Optional[Mapping], account: Mapping) -> bool:
    """Did this person ever come in. Only a record that says no, on an account with no password, is a no."""
    return record is None or record.get("joined") is not False or account["has_password"]


def in_hand(who: Caller, record: Optional[Mapping], account: Mapping) -> bool:
    """May this caller lock this person: a manager, a member all of whose teams they run, and nobody the owner has
    begun to let go."""
    if who.owner:
        return True
    if record is None or account["id"] == who.id or record.get("role") != grants.MEMBER or LEAVING in record:
        return False
    teams = record.get("teams")
    return isinstance(teams, (list, tuple)) and bool(teams) and all(team in who.teams for team in teams)


def locked_by(record: Optional[Mapping], account: Mapping, accounts) -> str:
    """OWNER or MANAGER for a locked account, "" for an open one. Without a note of this very lock, the owner."""
    if account["status"] == accounts.ACTIVE:
        return ""
    note, at = record or {}, account["status_changed"]
    return grants.MANAGER if note.get(LOCKED_BY) == grants.MANAGER and note.get(LOCKED_AT) == at > 0 else OWNER


def may_unlock(who: Caller, record: Optional[Mapping], account: Mapping, accounts) -> bool:
    """What the owner locked only the owner opens."""
    return in_hand(who, record, account) and (who.owner or locked_by(record, account, accounts) != OWNER)


def has_own_rights(record: Mapping) -> bool:
    """Something the owner gave this person, not one of their teams: rights, or a limit of their own."""
    return bool(record.get("grants")) or record.get("spend_usd") is not None


def may_hold_link(who: Caller, record: Optional[Mapping], account: Mapping) -> bool:
    """May this caller have the link of somebody who never came in. Whoever opens the link has the rights of that
    person, so a manager may have it only while those are no more than the teams they run give."""
    return in_hand(who, record, account) and (who.owner or not has_own_rights(record))
