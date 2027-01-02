"""Signed-in people in a team chat (G1, 2026-12-17): who may enter a team, and what of a message they see.

A team chat used to hold only the owner and agents. A person (a signed-in account that is not the owner) can now be put
in a team by the owner and write in it. Three rules live here, kept apart from the routes so they are asked the same way
everywhere:

- `may_enter(user_id, team, store, brain_check)`: the owner always. A person only while their account is open
  (access.account_open), they have an active row in `team_people`, and they may open the team's brain
  (`brain_check(user_id, brain_id) == ""`, main.py wires member_chat.brain_refusal through `_member_brain`), and, when
  the chat belongs to a team of ThinkOS Business (`business_team`), they are in that team now
  (access.team_chat_member). Somebody who left the team stays in `team_people` and is in again when they come back.
  Asked on every call of a person's route and for every live frame sent to them, so taking any of these back works at
  once.
  No brain check given: no.
- `clean_message(msg, ...)`: what a person sees of one message. Content, author name and time, nothing the owner's own
  page adds (reactions, reply outcomes, job titles, judge hints, notes) and no file paths. An agent's internal key stays
  out (`author_ref` is kept only for a person, their account id). A system line keeps its stored text only for a kind
  in SAFE_SYSTEM_KINDS; any other kind, an unknown one included, becomes a short generic line: system lines can carry
  engine errors, plan names, paths and checker output, which belong to the owner and the server log only.
- `display_name(user_id)`: the account's display name for the owner's page and for people's pages. `names_of` gives the
  name of who wrote something: an id can be taken again, and the words of a removed account keep the name it had.

What people do NOT get: an agent never answers a person's message, and people's messages never reach an agent or judge
prompt (TeamRunner reads with `people=False`): agent turns run with the owner's rights, so a person's words must not
steer them. An answer to a person is a message of its own kind (sessions.GROUP_ANSWER), kept out of those prompts the
same way; `clean_message` shows it as the assistant's, with the name of who asked, and only to the people it is for.
"""
from __future__ import annotations

import sys
from typing import Any, Callable, Optional

import access
import identity
import localefmt
import team_store
from sessions import GROUP_ANSWER

# A person's message: the longest text taken, and the most people one message may name.
TEXT_MAX = 8000
PEOPLE_MAX = 20
CLIENT_ID_MAX = 100
# Meta keys a person's page may see, all harmless: what kind of system line it is, who a person's message names,
# whether the leader asked the owner, whether the owner pinned it.
_SAFE_META = ("kind", "people", "asks_owner", "decision")
# System line kinds whose stored text is safe for a person, each checked against what writes it: job titles, member and
# assistant names, the owner's switches and their numbers. Nothing here carries an error, a path, a plan or a key.
SAFE_SYSTEM_KINDS = frozenset({"job_opened", "member_added", "member_removed", "agent_created", "work_mode",
                               "authority_granted", "authority_revoked", "job_resumed", "caps_changed", "caps_extended"})
# Kinds that say a job stopped: a person reads that it is paused, not why.
PAUSED_SYSTEM_KINDS = frozenset({"job_blocked", "job_retry_wait", "job_interrupted"})


def system_text(msg: dict) -> str:
    """The text a person reads for a system line: the stored one for a safe kind, else a generic line (default deny)."""
    kind = str((msg.get("meta") or {}).get("kind") or "") if isinstance(msg.get("meta"), dict) else ""
    if kind in SAFE_SYSTEM_KINDS:
        return str(msg.get("content") or "")
    if kind in PAUSED_SYSTEM_KINDS:
        return localefmt.chu("Một việc của nhóm đang tạm dừng.", "A team job is paused.")
    return localefmt.chu("ThinkOS đang xử lý một việc của nhóm.", "ThinkOS is working on a team job.")


def stored_client_id(user_id: str, client_msg_id: str) -> str:
    """The `client_msg_id` a person's message is stored under: their id in front, so two people (or a person and the
    owner) never share one and a resend can only ever find the sender's own message."""
    cmid = str(client_msg_id or "").strip()[:CLIENT_ID_MAX]
    return f"u:{user_id}:{cmid}" if cmid else ""


def own_client_id(user_id: str, stored: Any) -> str:
    """The id the person's page sent, read back from a stored one; "" for anyone else's message."""
    head = f"u:{user_id}:"
    s = str(stored or "")
    return s[len(head):] if s.startswith(head) else ""


def display_name(user_id: str) -> str:
    """The account's display name, its id when it has none or is gone. Never raises."""
    uid = identity.clean_user_id(user_id)
    if not uid:
        return ""
    try:
        import accounts
        rec = accounts.get(uid) or {}
        return str(rec.get("name") or uid)
    except Exception:  # noqa: BLE001 - a name is decoration
        return uid


def _account_then(user_id: str, at: Any) -> Optional[dict]:
    """The account that had this id at the time `at` (no time: has it now), None when it is gone or not to be read. One
    made later under the same id is somebody else."""
    try:
        import accounts
        rec = accounts.get(identity.clean_user_id(user_id))
        return rec if rec and (not at or float(rec.get("created") or 0) <= float(at)) else None
    except Exception:  # noqa: BLE001 - a name is decoration
        return None


def account_now(user_id: str) -> tuple:
    """(the name of the account that has this id now, when it was made), ("", 0.0) when there is none."""
    rec = _account_then(user_id, None) or {}
    return str(rec.get("name") or ""), float(rec.get("created") or 0)


# (account id, when they wrote or asked; None for now) -> their name.
PersonName = Callable[[str, Any], str]


def names_of(store: Any, team_id: str) -> PersonName:
    """Who wrote something in this group: the account's name, or the one the group kept (`name_then`) once that account is
    gone, or the id. Never raises."""
    def name(user_id: str, at: Any = None) -> str:
        rec = _account_then(user_id, at)
        if rec:
            return str(rec.get("name") or user_id)
        try:
            return team_store.kept_name((store.person(team_id, user_id) or {}).get("name_then"), at) or str(user_id or "")
        except Exception as e:  # noqa: BLE001
            print(f"[team people] a name that was kept: {type(e).__name__}", file=sys.stderr)
            return str(user_id or "")
    return name


def avatar_url(user_id: str, at: Any = None) -> str:
    """Where the owner's Teams page loads this person's own profile picture from (profile_picture.url), "" when they
    have none, or the account that wrote at the time `at` is gone. Never raises."""
    try:
        if at and _account_then(user_id, at) is None:
            return ""
        import profile_picture
        return profile_picture.url(user_id)
    except Exception:  # noqa: BLE001 - a picture is decoration
        return ""


def is_person(user_id: str) -> bool:
    """A real account that is not the owner (it exists in accounts.py, locked or not)."""
    uid = identity.clean_user_id(user_id)
    if not uid or uid == identity.OWNER_ID or uid != str(user_id or ""):
        return False
    try:
        import accounts
        return accounts.get(uid) is not None
    except Exception:  # noqa: BLE001
        return False


def may_enter(user_id: str, team: Optional[dict], store: Any,
              brain_check: Optional[Callable[[str, str], str]] = None, row: Optional[dict] = None) -> bool:
    """May `user_id` read and write in `team` right now. Never raises: in doubt, no. `row`: theirs in `team_people`, when
    the caller has just read the rows of everybody."""
    try:
        if not team:
            return False
        uid = identity.clean_user_id(user_id)
        if uid == identity.OWNER_ID:
            return True
        if not uid or uid != str(user_id or ""):
            return False
        if not access.account_open(uid):
            return False
        if row is None:
            row = store.person(team["team_id"], uid) if store is not None else None
        if not row or (row.get("team_id"), row.get("user_id")) != (team["team_id"], uid) or row.get("status") != "active":
            return False
        return _may_join(uid, team, brain_check)
    except Exception:  # noqa: BLE001
        return False


def _may_join(uid: str, team: dict, brain_check: Optional[Callable[[str, str], str]]) -> bool:
    """May this account open the group's brain, and is it in the group's team. A group without a team asks nobody."""
    if brain_check is None or brain_check(uid, str(team.get("brain_id") or "")) != "":
        return False
    return not team.get("business_team") or access.team_chat_member(uid, team["business_team"])


def may_be_added(user_id: str, team: dict, brain_check: Optional[Callable[[str, str], str]]) -> bool:
    """May `user_id` be put in `team`, whoever does it: a person whose account is open, who may already open its brain
    and who is in the team the group belongs to, if any."""
    try:
        uid = str(user_id or "")
        return is_person(uid) and access.account_open(uid) and _may_join(uid, team, brain_check)
    except Exception:  # noqa: BLE001
        return False


def clean_meta(meta: Any) -> dict:
    meta = meta if isinstance(meta, dict) else {}
    out = {k: meta[k] for k in _SAFE_META if k in meta}
    if isinstance(meta.get("files"), list):
        # The names of attached files, never where they are on the machine.
        out["files"] = [{"name": str((f or {}).get("name") or ""), "image": bool((f or {}).get("image"))}
                        for f in meta["files"] if isinstance(f, dict)][:10]
    return out


def asker_name(msg: dict, owner_name: str = "", person_name: Optional[PersonName] = None) -> str:
    """The name of who a group answer replies to, "" when it does not say. `person_name`: `names_of` the group."""
    uid = str((msg.get("meta") or {}).get("asker") or "")
    if uid == identity.OWNER_ID:
        return owner_name or localefmt.chu("Chủ team", "Owner")
    return person_name(uid, msg.get("ts")) if person_name and uid else display_name(uid)


def answer_for_everybody(msg: dict) -> bool:
    """May everybody in the team read this group answer: it says who asked and names no `audience`. An answer always
    stores who asked, so one without it has a meta that could not be read, and is nobody's."""
    meta = msg.get("meta") if isinstance(msg.get("meta"), dict) else {}
    return bool(meta.get("asker")) and "audience" not in meta


def may_read_answer(msg: dict, viewer: str) -> bool:
    """May `viewer` read this group answer. An `audience` that is not a list of ids naming them: no."""
    if answer_for_everybody(msg):
        return True
    meta = msg.get("meta") if isinstance(msg.get("meta"), dict) else {}
    return isinstance(meta.get("audience"), list) and bool(viewer) and viewer in meta["audience"]


def clean_message(msg: Optional[dict], viewer: str, name_of_agent: Optional[Callable[[str], str]] = None,
                  owner_name: str = "", person_name: Optional[PersonName] = None) -> Optional[dict]:
    """What a person (`viewer`) sees of one team message, or None for no message. `person_name`: `names_of` the group."""
    if not msg:
        return None
    kind = str(msg.get("author_kind") or "")
    ref = str(msg.get("author_ref") or "")
    if kind == "member":
        name = person_name(ref, msg.get("ts")) if person_name else display_name(ref)
    elif kind in ("agent", GROUP_ANSWER):
        try:
            name = name_of_agent(ref) if name_of_agent and ref else ""
        except Exception:  # noqa: BLE001
            name = ""
    elif kind == "owner":
        name = owner_name
    else:
        name = ""
    written = ("member", "agent", "owner", GROUP_ANSWER)
    content = system_text(msg) if kind not in written else str(msg.get("content") or "")
    out = {"id": int(msg.get("id") or 0), "ts": msg.get("ts") or 0, "content": content,
           "author_kind": "agent" if kind == GROUP_ANSWER else kind if kind in written else "system",
           "author_ref": ref if kind == "member" else "", "author_name": name,
           "reply_to": msg.get("reply_to"), "meta": clean_meta(msg.get("meta"))}
    if kind == GROUP_ANSWER:
        out["answer_to"] = asker_name(msg, owner_name, person_name)
        if not may_read_answer(msg, viewer):
            out.update(hidden=True, meta={}, content=localefmt.chu("Câu trả lời này không dành cho bạn.",
                                                                   "This answer is not for you."))
    if kind == "member" and ref == viewer:
        out["mine"] = True
        cmid = own_client_id(viewer, msg.get("client_msg_id"))
        if cmid:
            out["client_msg_id"] = cmid
    return out
