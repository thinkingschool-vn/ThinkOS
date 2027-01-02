"""The actions on people, teams and rights. Every one checks who asks, against the register of that moment (rules.py),
before it says anything about the request; the page and the core's own guard are only walls in front of it.

One action runs at a time (Live.acting), so what was checked still holds when it is written. They read and write the
disk: call them in a worker thread."""
import sys
from collections.abc import Mapping
from typing import Callable, Optional

import config
import identity
import invites
import localefmt
import security_log
import user_prefs

from . import checks, rules, team_chat
from .errors import Refused, lock_hint
from .grants import MANAGER, MEMBER
from .known import OWNER, Known
from .offboard import Offboard, is_known
from .store import Conflict, Unreadable, plain

EVENT = "people_changed"
WAIT_S = 10.0               # how long an action waits for the one before it; each waiting one holds a worker thread
MANAGER_TEAM_MAX = 30       # a manager invites into a team up to this many people; the sentence of "team_full" says it


def _stripped(doc: Mapping, user_id: str, keep: Optional[set] = None) -> dict:
    """The teams without this person among their managers, but for the teams in `keep`."""
    def without(team: Mapping) -> dict:
        return {**team, "managers": [m for m in team.get("managers") or [] if m != user_id]}
    return {tid: team if tid in (keep or ()) else without(team) for tid, team in doc["teams"].items()}


def _new_record(account: Mapping, joined: bool, **more) -> dict:
    return {"since": account["created"], "joined": joined, "role": MEMBER, "teams": [], "grants": {}, "spend_usd": None,
            **more}


def _with_person(doc: Mapping, account: Mapping, record: Optional[Mapping], changes: dict) -> dict:
    """The register with one person changed. They run a team only while they are a manager and in it."""
    if record is None:
        # An account made some other way gets its record here. Nobody knows whether it ever came in: that counts as yes.
        row = _new_record(account, joined=True, **changes)
    else:
        row = {**plain(record), **changes}
    runs = set(row.get("teams") or ()) if record is not None and row.get("role") == MANAGER else set()
    return {**doc, "teams": _stripped(doc, account["id"], keep=runs), "people": {**doc["people"], account["id"]: row}}


def _start_in_this_language(user_id: str) -> None:
    """A new account opens in English unless told otherwise (accounts.default_language). Somebody invited here opens in
    the language of the page they were invited from, and changes it in the menu."""
    try:
        user_prefs.update(user_id, {"ui_lang": localefmt.ngon_ngu_giao_dien()})
    except (OSError, ValueError) as e:      # only a language: the invite stands
        print(f"[thinkos-business] language of {user_id}: {type(e).__name__}: {e}", file=sys.stderr)


def _marked(doc: Mapping, news: Mapping) -> dict:
    """The register with these fields of some people set, or taken out where the value is None."""
    def row(uid: str, person: Mapping) -> Mapping:
        kept = {**person, **news.get(uid, {})}
        return {key: value for key, value in kept.items() if value is not None or key not in news.get(uid, {})}
    return {**doc, "people": {uid: row(uid, person) for uid, person in doc["people"].items()}}


class Actions:
    """One request. `principal`: who asks (identity.of). `where`: (ip, user agent) for the security log."""

    def __init__(self, live, ctx, principal, where: tuple = ("", "")):
        self._live, self._ctx, self._principal, self._where = live, ctx, principal, where
        self._store, self._accounts = live.store, ctx.accounts()
        self.known = Known(ctx)
        self._rev = 0

    # ---- what each action starts and ends with ----

    def run(self, action: str, body) -> dict:
        """The answer of one action. `body`: the request's object, or the Refused it could not be read with."""
        self._refuse_leaving(action, body)
        if not self._live.acting.acquire(timeout=WAIT_S):
            self.caller()
            raise Refused("busy")
        try:
            return {"ok": True, **getattr(self, action)(body), "rev": self._store.read()["rev"]}
        finally:
            self._live.acting.release()

    def _refuse_leaving(self, action: str, body) -> None:
        """An action on somebody who is being let go at this moment is refused, not queued behind it."""
        if not self._live.leaving or not isinstance(body, dict):
            return
        named = body.get("managers") if action in ("team", "team_delete") else [body.get("id")]
        if not isinstance(named, list) or not any(isinstance(u, str) and u in self._live.leaving for u in named):
            return
        view, who = self.caller()
        if not who.owner and action != "invite":
            if action not in ("lock", "unlock", "invite_again"):
                raise Refused("forbidden")
            self._target(view, who, body, rules.in_hand)
        raise Refused("leaving")

    def caller(self) -> tuple:
        """(the register, who asks)."""
        try:
            view = self._store.read()
        except Unreadable:
            raise Refused("store_broken" if self._principal.is_owner else "forbidden") from None
        return view, rules.caller(view, self._principal, self._accounts)

    def _begin(self, body, fields: tuple, manager: bool = False) -> tuple:
        view, who = self.caller()
        if not who.owner and not manager:
            raise Refused("forbidden")
        if isinstance(body, Refused):
            raise body
        checks.only_fields(body, ("rev", *fields))
        rev = body.get("rev")
        if type(rev) is not int or rev < 0:
            raise Refused("no_rev")
        if rev != view["rev"]:
            raise Refused("stale", extra={"rev": view["rev"]})
        self._rev = rev
        return view, who

    def _change(self, edit: Callable[[dict], dict]) -> Mapping:
        """Write against the revision this action has seen, and give the register after it."""
        try:
            self._rev = self._store.change(edit, self._rev)["rev"]
        except Conflict:
            raise Refused("stale", extra={"rev": self._store.read()["rev"]}) from None
        return self._store.read()

    def _log(self, who: rules.Caller, what: str) -> None:
        ip, agent = self._where
        security_log.record(EVENT, ip=ip, ua=agent, user=who.id, detail=what)

    # ---- people ----

    def _target(self, view: Mapping, who: rules.Caller, body: Mapping, allowed: Callable) -> tuple:
        """(account, record) of the person a request names. A manager learns nothing about somebody not theirs."""
        user_id = body.get("id")
        is_id = isinstance(user_id, str) and identity.clean_user_id(user_id) == user_id
        account = self._accounts.get(user_id) if is_id else None
        record = rules.record_of(view, account) if account else None
        if not who.owner and (account is None or not allowed(who, record, account)):
            raise Refused("forbidden")
        if account is None:
            raise Refused("unknown_person")
        return account, record

    def note_joined(self, view: Mapping) -> Mapping:
        """Write down everybody who has a password by now as joined: the core does not remember it once the password is
        taken away, and nothing here ever takes the mark back."""
        news = {a["id"]: {"joined": True} for a in self._accounts.listed()
                if a["has_password"] and (rules.record_of(view, a) or {}).get("joined") is False}
        if not news:
            return view
        self._rev = view["rev"]
        return self._change(lambda doc: _marked(doc, news))

    def look(self) -> tuple:
        """`caller` for a page that only reads, with who came in written down when that can be done now."""
        if not self._live.acting.acquire(blocking=False):
            return self.caller()        # an action runs: the page does not wait for it, and it writes this itself
        try:
            view, who = self.caller()
            try:
                return self.note_joined(view), who
            except (OSError, Refused) as e:     # the next one writes it; has_password says it meanwhile
                print(f"[thinkos-business] who came in is not written yet: {type(e).__name__}: {e}", file=sys.stderr)
                return view, who
        finally:
            self._live.acting.release()

    def invite(self, body) -> dict:
        view, who = self._begin(body, ("id", "name", "role", "teams"), manager=True)
        role, teams = body.get("role", MEMBER), body.get("teams", [])
        if not who.owner and (role != MEMBER or not isinstance(teams, list) or not teams
                              or not all(isinstance(t, str) and t in who.teams for t in teams)):
            raise Refused("forbidden")
        user_id, name = checks.person_id(body.get("id")), checks.name(body.get("name"))
        role, teams = checks.role(role), checks.team_ids(teams, view["teams"])
        if not config.auth_enabled():
            raise Refused("owner_needs_password")
        company = view["company_brain"]
        if company not in self.known.brains:
            raise Refused("no_company_brain")
        if not who.owner and any(self._size(view, team) >= MANAGER_TEAM_MAX for team in teams):
            raise Refused("team_full")
        undo: list = []
        try:
            account = self._accounts.create(user_id, name)
            undo.append(lambda: self._accounts.remove(user_id))
            row = _new_record(account, joined=False, role=role, teams=teams,
                              **({} if who.owner else {"link_by": who.id}))
            undo.append(lambda: self._forget_record(user_id, account["created"]))
            self._change(lambda doc: {**doc, "teams": _stripped(doc, user_id),
                                      "people": {**doc["people"], user_id: row}})
            brain = self._ctx.own_sub_brains().create(user_id, company)
            if brain["created"]:
                undo.append(lambda: self._ctx.own_sub_brains().take_back(brain["folder"]))
            undo.append(lambda: self._ctx.revoke_invites(user_id))
            link = self._link(user_id)
        except BaseException:
            _take_back(user_id, undo)
            raise
        _start_in_this_language(user_id)
        self._log(who, f"invite person:{user_id} role={role} teams={','.join(teams)}")
        if not who.owner:
            self._tell_owner(view, who, name, user_id, teams)
        return {"id": user_id, "private_brain": brain["folder"], **link}

    def _size(self, view: Mapping, team: str) -> int:
        """How many people are in a team now. A record whose account is gone is nobody."""
        records = (rules.record_of(view, account) for account in self._accounts.listed())
        return sum(1 for record in records if record is not None and team in (record.get("teams") or ()))

    def _tell_owner(self, view: Mapping, who: rules.Caller, name: str, user_id: str, teams: list) -> None:
        by = (self._accounts.get(who.id) or {}).get("name") or who.id
        words = {"by": f"{by} ({who.id})", "name": f"{name} ({user_id})",
                 "teams": ", ".join(str(view["teams"][team].get("name") or team) for team in teams)}
        try:
            self._ctx.notify_owner(
                localefmt.chu("Có người mới được mời", "Somebody was invited"),
                localefmt.chu("{by} đã mời {name} vào team {teams}.", "{by} invited {name} into the team {teams}.", **words))
        except Exception as e:  # noqa: BLE001 - the invite stands, and the security log has it too
            print(f"[thinkos-business] notice of an invite: {type(e).__name__}: {e}", file=sys.stderr)

    def _forget_record(self, user_id: str, since: float) -> None:
        row = self._store.read()["people"].get(user_id)
        if row is not None and row.get("since") == since:
            self._store.change(lambda doc: {**doc, "people": {k: v for k, v in doc["people"].items() if k != user_id}})

    def _link(self, user_id: str, reset: bool = False) -> dict:
        try:
            made = self._ctx.create_invite(user_id, reset=reset)
        except invites.InviteError as e:
            raise Refused({"locked": "locked", "has_password": "joined", "unknown": "unknown_person",
                           "owner_has_no_password": "owner_needs_password"}.get(e.code, "failed")) from None
        return {"url_path": made["url_path"], "expires": made["expires"]}

    def invite_again(self, body) -> dict:
        view, who = self._begin(body, ("id",), manager=True)
        view = self.note_joined(view)
        account, record = self._target(view, who, body, rules.may_hold_link)
        if rules.joined(record, account):
            raise Refused("joined", status=0 if who.owner else 403)
        if account["status"] != self._accounts.ACTIVE:
            raise Refused("locked")
        # Who holds the link is written down while the manager does not have it yet, and while the owner has it already.
        if not who.owner:
            self._set_link_by(account["id"], who.id)
        link = self._link(account["id"])
        if who.owner and "link_by" in record:
            self._set_link_by(account["id"], None)
        self._log(who, f"new link person:{account['id']}")
        return {"id": account["id"], **link}

    def _set_link_by(self, user_id: str, holder: Optional[str]) -> None:
        def edit(doc):
            row = {k: v for k, v in doc["people"][user_id].items() if k != "link_by"}
            return {**doc, "people": {**doc["people"], user_id: {**row, **({"link_by": holder} if holder else {})}}}
        self._change(edit)

    def reset_password(self, body) -> dict:
        view, who = self._begin(body, ("id",))
        view = self.note_joined(view)       # before the password goes: afterwards nobody could tell
        account, record = self._target(view, who, body, rules.in_hand)
        link = self._link(account["id"], reset=True)
        if record is not None and "link_by" in record:
            self._set_link_by(account["id"], None)
        self._log(who, f"reset password person:{account['id']}")
        return {"id": account["id"], **link}

    def lock(self, body) -> dict:
        """The lock comes first and stands, whatever can be written after it. The owner's needs no note: a lock without
        one is the owner's. Theirs is made once more over a manager's, which makes that one's note void."""
        view, who = self._begin(body, ("id",), manager=True)
        account, record = self._target(view, who, body, rules.in_hand)
        user_id, by = account["id"], rules.locked_by(record, account, self._accounts)
        answer = {"id": user_id, "status": self._accounts.LOCKED, "links_ended": [], "locked_by": by or OWNER}
        if not by or (who.owner and by != OWNER):
            account = self._accounts.set_status(user_id, self._accounts.LOCKED)
            self._log(who, f"lock person:{user_id}")
            answer = {**answer, "locked_by": OWNER}
            if not who.owner:
                answer.update(self._note_lock(account))
        return {**answer, "links_ended": self._end_links(self._store.read())}

    def _note_lock(self, account: Mapping) -> dict:
        """Write down that a manager made this very lock. When that fails only the owner can open it, and the answer
        says so."""
        note = {rules.LOCKED_BY: MANAGER, rules.LOCKED_AT: account["status_changed"]}
        try:
            self._store.change(lambda doc: _marked(doc, {account["id"]: note}))
        except Exception as e:  # noqa: BLE001 - the lock stands
            print(f"[thinkos-business] note of a lock of {account['id']}: {type(e).__name__}: {e}", file=sys.stderr)
            return {"hint": lock_hint()}
        return {"locked_by": MANAGER}

    def unlock(self, body) -> dict:
        view, who = self._begin(body, ("id",), manager=True)
        account, record = self._target(view, who, body, self._may_unlock)
        marks = {key: None for key in (rules.LEAVING, rules.LOCKED_BY, rules.LOCKED_AT) if key in (record or {})}
        if marks:       # before it opens: if this fails nothing has changed
            self._change(lambda doc: _marked(doc, {account["id"]: marks}))
        if account["status"] != self._accounts.ACTIVE:
            self._accounts.set_status(account["id"], self._accounts.ACTIVE)
            self._log(who, f"unlock person:{account['id']}")
        return {"id": account["id"], "status": self._accounts.ACTIVE, "links_ended": [], "locked_by": None}

    def _may_unlock(self, who: rules.Caller, record: Optional[Mapping], account: Mapping) -> bool:
        return rules.may_unlock(who, record, account, self._accounts)

    def person(self, body) -> dict:
        view, who = self._begin(body, ("id", "name", "role", "teams", "grants", "spend_usd", "confirm_plan"))
        view = self.note_joined(view)
        account, record = self._target(view, who, body, rules.in_hand)
        user_id, changes, plans = account["id"], {}, []
        name = checks.name(body["name"]) if "name" in body else ""
        if "role" in body:
            changes["role"] = checks.role(body["role"])
        if "teams" in body:
            changes["teams"] = checks.team_ids(body["teams"], view["teams"])
        if "grants" in body:
            changes["grants"], plans = checks.grants(body["grants"], (record or {}).get("grants") or {}, self.known,
                                                     body.get("confirm_plan") is True)
        if "spend_usd" in body:
            changes["spend_usd"] = checks.limit(body["spend_usd"])
        ended: list = []
        renamed = name and name != account["name"]
        if changes or record is None:
            ended = self._write(view, lambda doc: _with_person(doc, account, record, changes),
                                first=lambda: self._accounts.rename(user_id, name) if renamed else None,
                                undo=lambda: self._accounts.rename(user_id, account["name"]) if renamed else None)
        elif renamed:
            self._accounts.rename(user_id, name)
        if name or changes or record is None:
            self._log(who, f"edit person:{user_id} {_what(body, plans)}")
        return {"id": user_id, "links_ended": ended}

    def offboard(self, body) -> dict:
        view, who = self._begin(body, ("id",))
        user_id = body.get("id")
        is_id = isinstance(user_id, str) and identity.clean_user_id(user_id) == user_id and user_id != identity.OWNER_ID
        account = self._accounts.get(user_id) if is_id else None
        if not is_id or (account is None and not is_known(view, user_id)):
            raise Refused("unknown_person")
        self._live.leaving.add(user_id)
        try:
            answer = Offboard(self._ctx, self._store, user_id, account,
                              end_links=lambda: self._end_links(self._store.read())).run()
        except Refused as e:
            self._log(who, f"offboard person:{user_id} stopped at {e.extra['stopped_at']}")
            raise Refused(e.code, extra={**e.extra, "rev": self._store.read()["rev"]}) from None
        finally:
            self._live.leaving.discard(user_id)
        self._log(who, f"offboard person:{user_id}")
        return answer

    # ---- teams, the setup, the common limit ----

    def team(self, body) -> dict:
        view, who = self._begin(body, ("id", "name", "managers", "grants", "spend_usd", "confirm_plan"))
        team_id = body.get("id")
        if "id" in body:
            if not isinstance(team_id, str):
                raise Refused("unknown_team")
            if team_id not in view["teams"]:
                raise Refused("unknown_team", status=404)
        before = view["teams"][team_id] if team_id else {"name": "", "managers": [], "grants": {}, "spend_usd": None}
        row, plans = plain(before), []
        if "name" in body or not team_id:
            row["name"] = checks.name(body.get("name"))
        if "managers" in body:
            row["managers"] = self._managers(view, body["managers"])
        if "grants" in body:
            row["grants"], plans = checks.grants(body["grants"], before.get("grants") or {}, self.known,
                                                 body.get("confirm_plan") is True)
        if "spend_usd" in body:
            row["spend_usd"] = checks.limit(body["spend_usd"])
        row = team_chat.with_uid(row)
        is_new = not team_id
        team_id = team_id or checks.new_team_id(row["name"], view["teams"])
        added = set(row["managers"]) if "managers" in body else set()       # who runs a team is in it

        def edit(doc):
            def joining(row: Mapping) -> dict:
                return {**row, "teams": list(dict.fromkeys([*(row.get("teams") or []), team_id]))}
            people = {uid: joining(doc["people"][uid]) for uid in added}
            return {**doc, "people": {**doc["people"], **people}, "teams": {**doc["teams"], team_id: row}}
        ended = self._write(view, edit)
        self._log(who, f"{'new' if is_new else 'edit'} team:{team_id} {_what(body, plans)}")
        return {"id": team_id, "links_ended": ended}

    def _managers(self, view: Mapping, value) -> list:
        if not isinstance(value, list):
            raise Refused("not_a_manager", name="")
        for user_id in value:
            account = self._accounts.get(user_id) if isinstance(user_id, str) else None
            record = rules.record_of(view, account) if account and account["id"] == user_id else None
            if record is None or record.get("role") != MANAGER:
                raise Refused("not_a_manager", name=user_id)
        return list(dict.fromkeys(value))

    def team_delete(self, body) -> dict:
        view, who = self._begin(body, ("id",))
        team_id = body.get("id")
        if not isinstance(team_id, str) or team_id not in view["teams"]:
            raise Refused("unknown_team", status=404)
        ended = self._write(view, lambda doc: {
            **doc, "teams": {tid: team for tid, team in doc["teams"].items() if tid != team_id},
            "people": {uid: {**p, "teams": [t for t in p.get("teams") or [] if t != team_id]}
                       for uid, p in doc["people"].items()}})
        self._log(who, f"delete team:{team_id}")
        return {"id": team_id, "links_ended": ended}

    def setup(self, body) -> dict:
        view, who = self._begin(body, ("company_brain",))
        brain = body.get("company_brain")
        if not isinstance(brain, str) or brain not in self.known.brains:
            raise Refused("unknown_brain", name=brain)
        if brain != view["company_brain"]:
            self._change(lambda doc: {**doc, "company_brain": brain})
            self._log(who, f"settings company_brain={brain}")
        return {"company_brain": brain, "private_brains_elsewhere": self.known.private_brains_elsewhere(brain)}

    def settings(self, body) -> dict:
        _view, who = self._begin(body, ("default_spend_usd",))
        usd = checks.limit(body.get("default_spend_usd"), may_be_empty=False)
        self._change(lambda doc: {**doc, "default_spend_usd": usd})
        self._log(who, "settings default_spend_usd")
        return {"default_spend_usd": usd}

    # ---- links in the hands of a manager ----

    def _write(self, view: Mapping, edit: Callable[[dict], dict], first: Callable = lambda: None,
               undo: Callable = lambda: None) -> list:
        """Change what somebody may do. The links the new register forbids end first: if that fails nothing is written,
        and nobody opens a link with more rights than its holder gives. `first` is done just before the write, and
        `undo` takes it back when the write fails. Gives the ids of `_end_links`."""
        ended = self._end_links(edit(plain(view)))
        first()
        try:
            self._change(edit)
        except BaseException:
            undo()
            raise
        return ended

    def _end_links(self, view: Mapping) -> list:
        """Take back the link of everybody whose manager, who has it, may no longer hold it: the person got more rights
        than that manager gives, or the manager runs the team no more. Gives the ids of those people."""
        ended = []
        for account in self._accounts.listed():
            record = rules.record_of(view, account)
            holder = (record or {}).get("link_by")
            if not holder or rules.joined(record, account):
                continue
            manager = rules.manager(view, holder, self._accounts)
            if (manager is None or not rules.may_hold_link(manager, record, account)) \
                    and self._ctx.revoke_invites(account["id"]):
                ended.append(account["id"])
        return ended


def _what(body: Mapping, plans: list) -> str:
    fields = ", ".join(key for key in ("name", "role", "teams", "managers", "grants", "spend_usd") if key in body)
    return "; ".join([*(f"shares plan {plan}" for plan in plans), fields])


def _take_back(user_id: str, undo: list) -> None:
    """Undo the steps of an invite that did not finish, the last one first. Each stands alone."""
    for step in reversed(undo):
        try:
            step()
        except Exception as e:  # noqa: BLE001 - without its record or account nothing left over opens anything
            print(f"[thinkos-business] taking back the invite of {user_id}: {type(e).__name__}: {e}", file=sys.stderr)
