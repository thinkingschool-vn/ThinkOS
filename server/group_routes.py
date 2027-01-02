"""The answers of assistants in a group chat with people, as each reader gets them, and the routes that stop one or ask
it again (group_queue.py runs them, team_api.py stores the messages). Also the route that makes a group of a team the
owner's.

What a person gets of an answer is `answers`: who was asked, by whom, and how far it is. Why one failed is for its asker
and the owner only. An assistant's internal key never reaches a person: they name an answer by its `slot`, its place
among the assistants the message called.

And the routes of a manager over the groups of their team (group_manage.py): what may be picked, making one, its page,
its name, people and assistants. Its page is for everybody in the group; the rest is a 403 for who is only inside.
"""
from __future__ import annotations

from typing import Callable, Optional

from fastapi import Request
from fastapi.responses import JSONResponse

import group_manage
import group_turn
import identity
import localefmt
import team_people
from group_queue import GroupFull, full_text
from team_runner import LEADER_SLOT
from team_store import TeamError

_STATUS = {"queued": "waiting", "running": "running", "done": "done", "error": "failed"}


def _asker_name(row: dict, owner_name: str, person_name: Optional[team_people.PersonName]) -> str:
    return team_people.asker_name({"meta": {"asker": row["asker"]}, "ts": row.get("created_at")}, owner_name, person_name)


def answers(rows: list, viewer: str, name_of_agent: Callable[[str], str], owner_name: str = "",
            person_name: Optional[team_people.PersonName] = None) -> list:
    """The answers one message asked for, as `viewer` (a person) may know them. Replies of the owner's own lane, from
    before there were people, are not among them."""
    out = []
    for row in rows or []:
        if not row.get("asker"):
            continue
        mine, status = row["asker"] == viewer, _STATUS.get(row["status"], "failed")
        line = {"slot": int(row["seq"]), "agent_name": name_of_agent(row["agent_key"]),
                "asker_name": _asker_name(row, owner_name, person_name), "status": status,
                "text_only": row.get("engine") in group_turn.TEXT_ONLY, "mine": mine,
                "can_stop": mine and status in ("waiting", "running"), "can_retry": mine and status == "failed"}
        if mine and status == "failed":
            line["reason"] = row.get("detail") or group_turn.reason_text(row.get("reason") or "")
        out.append(line)
    return out


def owner_rows(rows: list, owner_name: str = "", person_name: Optional[team_people.PersonName] = None) -> list:
    """The same for the owner: the rows as they are, with the name of who asked on those of a group."""
    return [dict(r, asker_name=_asker_name(r, owner_name, person_name)) if r.get("asker") else r for r in rows or []]


def owner_retry(api, team: dict, message_id: int, agent_key: str) -> Optional[bool]:
    """The owner's Try again on a reply that belongs to the group's lane: one of their own questions, or a reply of
    theirs that was dropped when people joined. None: the reply is the owner's own lane's. Raises PermissionError for
    somebody else's question (it would cost them), GroupFull with no room, TeamError in an archived group."""
    row, lane = api.teams().reply(team["team_id"], message_id, agent_key), api.group_queue()
    if not row:
        return None
    _must_be_open(team)
    if row["asker"] not in ("", identity.OWNER_ID):
        raise PermissionError("only who asked tries again")
    if not row["asker"]:
        msg = api.deps.session_store().team_message(team["session_id"], message_id) or {}
        if (lane is None or agent_key == LEADER_SLOT or row["status"] != "error" or msg.get("author_kind") != "owner"
                or not api.runner().people_in(team["team_id"])):
            return None
    return _retry(lane, row, identity.OWNER_ID)


def _must_be_open(team: dict) -> None:
    if team["status"] == "archived":
        raise TeamError(localefmt.chu("Nhóm đã lưu trữ nên không hỏi lại được.",
                                      "The group is archived, so this cannot be asked again."))


def _retry(lane, row: dict, by: str) -> bool:
    if lane is None:
        return False
    done = lane.retry(row["team_id"], row["message_id"], row["agent_key"], by)
    if not done and row["status"] == "error" and not lane.room(row["team_id"], 1):
        raise GroupFull(full_text())
    return done


def _refuse(code: int, vi: str, en: str) -> JSONResponse:
    return JSONResponse({"ok": False, "error": localefmt.chu(vi, en)}, status_code=code)


def is_message_id(value: int) -> bool:
    """Can this be the id of a message: a SQLite row id. A larger one makes the store raise."""
    return 0 < value < 2 ** 63


def no_answer() -> JSONResponse:
    return _refuse(404, "Không có câu trả lời này", "No such answer")


def _not_yours() -> JSONResponse:
    return _refuse(403, "Chỉ người hỏi mới làm được việc này.", "Only the person who asked can do this.")


async def _json(request: Request):
    """The body as it was sent, None for one that is no JSON."""
    try:
        return await request.json()
    except Exception:  # noqa: BLE001
        return None


def _register_staff(app, api) -> None:
    """GET /me/teams/options, POST /me/teams, GET /me/teams/{id} and POST /me/teams/{id}/update, /people, /agents, all of
    class "member". `options` stands before `{team_id}`, or it would be the id of a group."""
    staff = api.staff_groups

    async def _run(request: Request, do: Callable[[str], Optional[dict]]):
        """`do(the caller)` on a worker thread. None: the answer of no such group."""
        uid = api.caller(request)
        if not uid:
            return api.not_person()

        def _do():
            try:
                got = do(uid)
            except group_manage.Refused as ex:
                return JSONResponse(ex.body, status_code=ex.status)
            return _refuse(404, "Không có nhóm này", "Team not found") if got is None else {"ok": True, **got}
        return await api.io(_do)

    @app.get("/me/teams/options")
    async def me_team_options(request: Request):
        return await _run(request, staff.options)

    @app.post("/me/teams")
    async def me_team_create(request: Request):
        body = await _json(request)
        return await _run(request, lambda uid: staff.create(uid, body))

    @app.get("/me/teams/{team_id}")
    async def me_team_detail(team_id: str, request: Request):
        return await _run(request, lambda uid: staff.detail(uid, team_id))

    @app.post("/me/teams/{team_id}/update")
    async def me_team_update(team_id: str, request: Request):
        body = await _json(request)
        return await _run(request, lambda uid: staff.edit(uid, team_id, lambda team: staff.update(uid, team, body)))

    @app.post("/me/teams/{team_id}/people")
    async def me_team_people(team_id: str, request: Request):
        body = await _json(request)

        def _do(uid: str) -> Optional[dict]:
            got = staff.edit(uid, team_id, lambda team: staff.change_people(uid, team, body))
            if got is None:
                return None
            api.people_left(team_id, got["gone"])
            api.runner()._publish({"type": "team_state", "team_id": team_id})
            team = api.teams().get(team_id)
            for person in got["came"] if team else ():
                api.notify_added(team, person, uid)
            return {"people": got["people"]}
        return await _run(request, _do)

    @app.post("/me/teams/{team_id}/agents")
    async def me_team_agents(team_id: str, request: Request):
        body = await _json(request)
        return await _run(request, lambda uid: staff.edit(uid, team_id, lambda team: staff.change_agents(uid, team, body)))


def register(app, api) -> None:
    """POST /me/teams/{id}/messages/{message_id}/answers/{slot}/stop and /retry (class "member"), and the owner's
    POST /teams/{id}/messages/{message_id}/replies/{agent_key}/stop and POST /teams/{id}/business-team."""
    _register_staff(app, api)

    def _answer(uid: str, team_id: str, message_id: int, slot: int) -> tuple:
        """(the row, its team, None) of an answer this person asked for and may still read, else (None, None, the
        refusal)."""
        team, person, err = api.person_team(uid, team_id)
        if err:
            return None, None, err
        msg = (api.deps.session_store().team_message(team["session_id"], message_id)
               if is_message_id(message_id) else None)
        row = None
        if msg and float(msg.get("ts") or 0) >= float(person["joined_at"] or 0):
            row = next((r for r in api.teams().replies_of(team_id, message_id) if r["asker"] and r["seq"] == slot), None)
        if row is None:
            return None, None, no_answer()
        return (row, team, None) if row["asker"] == uid else (None, None, _not_yours())

    @app.post("/me/teams/{team_id}/messages/{message_id}/answers/{slot}/stop")
    async def me_answer_stop(team_id: str, message_id: int, slot: int, request: Request):
        uid = api.caller(request)
        if not uid:
            return api.not_person()

        def _do():
            row, _team, err = _answer(uid, team_id, message_id, slot)
            if err:
                return err
            lane = api.group_queue()
            try:
                return {"ok": True, "stopped": bool(lane and lane.stop(team_id, message_id, row["agent_key"], uid))}
            except PermissionError:
                return _not_yours()
        return await api.io(_do)

    @app.post("/me/teams/{team_id}/messages/{message_id}/answers/{slot}/retry")
    async def me_answer_retry(team_id: str, message_id: int, slot: int, request: Request):
        uid = api.caller(request)
        if not uid:
            return api.not_person()

        def _do():
            row, team, err = _answer(uid, team_id, message_id, slot)
            if err:
                return err
            try:
                _must_be_open(team)
                return {"ok": True, "retried": _retry(api.group_queue(), row, uid)}
            except TeamError as ex:
                return JSONResponse({"ok": False, "error": str(ex)}, status_code=429 if isinstance(ex, GroupFull) else 409)
        return await api.io(_do)

    @app.post("/teams/{team_id}/messages/{message_id}/replies/{agent_key}/stop")
    async def teams_reply_stop(team_id: str, message_id: int, agent_key: str, brain: str = "brain"):
        """Stop any answer of a group, whoever asked. A reply of the owner's own lane is not stopped here."""
        def _do():
            _team, err = api.owner_team(team_id, brain)
            if err:
                return err
            if not is_message_id(message_id):
                return no_answer()
            lane = api.group_queue()
            return {"ok": True, "stopped": bool(lane and lane.stop(team_id, message_id, agent_key, identity.OWNER_ID))}
        return await api.io(_do)

    @app.post("/teams/{team_id}/business-team")
    async def teams_business_team(team_id: str, request: Request, brain: str = "brain"):
        """{"detach": true}, the only thing to do here: the group is the owner's from now on. Its people stay in it, and
        each may enter whenever they may open its brain, those who had left the team too. Done whether or not the team
        still exists, and only ever here: a team nobody can name may just be one nobody can read (team_chat_team)."""
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = None

        def _do():
            _team, err = api.owner_team(team_id, brain)
            if err:
                return err
            if not isinstance(body, dict) or set(body) != {"detach"} or body["detach"] is not True:
                return _refuse(400, "Ở đây chỉ gỡ được nhóm khỏi team.", "This only takes the group off its team.")
            # An answer looks at who is there and is posted in one hold of this lock: who comes in now comes after it.
            with api.runner().people_lock(team_id):
                team = api.teams().detach_business_team(team_id)
            api.runner()._publish({"type": "team_state", "team_id": team_id})
            return {"ok": True, "team": api.view(team)}
        return await api.io(_do)
