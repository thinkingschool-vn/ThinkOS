"""What the Staff page is told. The owner sees everything but keys; a manager sees the teams they run, the people in
them, and no more than that somebody has more from elsewhere."""
from collections.abc import Mapping
from typing import Optional

import account_spend
import config

from . import grants, offboard, rules
from .checks import MAX_LIMIT_USD
from .errors import Refused
from .grants import account_key
from .known import Known
from .store import UNLIMITED, plain


class Views:
    def __init__(self, actions, ctx):
        self._actions, self._ctx, self._accounts = actions, ctx, ctx.accounts()
        self._known: Known = actions.known

    def state(self) -> dict:
        view, who = self._actions.look()
        return {"ok": True, "rev": view["rev"],
                **(self._for_owner(view, who) if who.owner else self._for_manager(view, who))}

    def _for_owner(self, view: Mapping, who: rules.Caller) -> dict:
        company = view["company_brain"]
        return {
            "role": "owner",
            "needs_password": not config.auth_enabled(),
            "company_brain": {"name": company, **self._brain(company)} if company else None,
            "default_spend_usd": view["default_spend_usd"],
            "people": [self._person(view, who, a) for a in self._accounts.listed()],
            # Letting them go stopped at the very end: the account is gone, its record is not. Only offboard takes them.
            "leftovers": [{"id": uid} for uid, record in view["people"].items()
                          if rules.LEAVING in record and self._accounts.get(uid) is None],
            "teams": {tid: {**self._team(view, tid), "spend_usd": team.get("spend_usd")}
                      for tid, team in view["teams"].items()},
        }

    def _for_manager(self, view: Mapping, who: rules.Caller) -> dict:
        people = []
        for account in self._accounts.listed():
            found = grants.effective(view, account["id"], account["created"])
            if who.teams.intersection(found.teams):
                people.append(self._seen_by_manager(view, who, account, found))
        return {
            "role": grants.MANAGER,
            "ready": config.auth_enabled() and view["company_brain"] in self._known.brains,
            "people": people,
            "teams": {tid: self._team(view, tid, signed=False) for tid in view["teams"] if tid in who.teams},
        }

    # ---- people ----

    def _basics(self, view: Mapping, who: rules.Caller, account: Mapping, found: grants.Effective) -> dict:
        record = rules.record_of(view, account)
        joined, waiting = rules.joined(record, account), self._ctx.invite_status(account["id"])
        active = account["status"] == self._accounts.ACTIVE
        locked_by = rules.locked_by(record, account, self._accounts)
        return {
            "id": account["id"], "name": account["name"], "status": account["status"], "role": found.role,
            "joined": joined,
            "invite": {"created": waiting["created"], "expires": waiting["expires"]} if waiting else None,
            "spent_today": round(account_spend.spent_today(account["id"]), 4),
            "limit": UNLIMITED if found.spend_usd is None else found.spend_usd,
            "locked_by": locked_by or None, "leaving": rules.LEAVING in (record or {}),
            "can": {"lock": active and rules.in_hand(who, record, account),
                    "unlock": not active and rules.may_unlock(who, record, account, self._accounts),
                    "invite_again": active and not joined and rules.may_hold_link(who, record, account)},
        }

    def _seen_by_manager(self, view: Mapping, who: rules.Caller, account: Mapping, found: grants.Effective) -> dict:
        record = rules.record_of(view, account)
        return {**self._basics(view, who, account, found), "teams": [t for t in found.teams if t in who.teams],
                "elsewhere": rules.has_own_rights(record) or any(t not in who.teams for t in found.teams)}

    def _person(self, view: Mapping, who: rules.Caller, account: Mapping) -> dict:
        found = grants.effective(view, account["id"], account["created"])
        record = rules.record_of(view, account)
        return {**self._basics(view, who, account, found), "record": record is not None, "teams": list(found.teams),
                "manages": list(grants.manages(view, account["id"])) if record is not None else [],
                "spend_usd": (record or {}).get("spend_usd"), "grants": self._grants((record or {}).get("grants")),
                "sources": self._sources(grants.sources(view, account["id"])) if record is not None else {}}

    def _team(self, view: Mapping, team_id: str, signed: bool = True) -> dict:
        """`signed`: say who shared a plan and when."""
        team = view["teams"][team_id]
        managers = [a["id"] for a in self._accounts.listed() if rules.record_of(view, a) is not None
                    and team_id in grants.manages(view, a["id"])]
        return {"name": str(team.get("name") or team_id), "managers": managers,
                "grants": self._grants(team.get("grants"), signed)}

    # ---- rights, with names and with what is gone ----

    def _brain(self, name: str) -> dict:
        known = self._known.brains
        return {"label": known[name]} if name in known else {"label": name, "missing": True}

    def _account(self, key: tuple) -> dict:
        provider, account, added_at = key
        row = self._known.ai_accounts.get(key)
        named = {"label": row["label"], "kind": row["kind"]} if row else {"label": "", "kind": "", "missing": True}
        return {"provider": provider, "account": account, "added_at": added_at, **named}

    def _grants(self, given: Optional[Mapping], signed: bool = True) -> dict:
        given = plain(given or {})
        brains = given.get("brains") or {}
        connections = self._still_there(given.get("connections") or {})
        rows = [(account_key(row), row) for row in given.get("ai_accounts") or []]
        return {
            "brains": {name: {"level": level, **self._brain(name)} for name, level in brains.items()},
            "connections": {cid: {"level": level, "label": self._known.connection_labels[cid],
                                  **({} if cid in self._known.connections else {"missing": True})}
                            for cid, level in connections.items()},
            "ai_accounts": [{**self._account(key), **({k: row[k] for k in ("by", "at") if k in row} if signed else {})}
                            for key, row in rows if key is not None],
            "models": given.get("models") or {},
            "background": given.get("background") or "",
            "channels": given.get("channels") or [],
        }

    def _still_there(self, by_connection: Mapping) -> dict:
        return {cid: value for cid, value in by_connection.items() if cid in self._known.connection_labels}

    def _sources(self, found: Mapping) -> dict:
        """grants.sources() in shapes JSON has."""
        return {
            **found,
            "connections": self._still_there(found["connections"]),
            "ai_accounts": [{"provider": key[0], "account": key[1], "added_at": key[2], "from": list(by)}
                            for key, by in sorted(found["ai_accounts"].items())],
            "models": {provider: {source: None if names is None else sorted(names) for source, names in by.items()}
                       for provider, by in found["models"].items()},
            "channels": {channel: list(by) for channel, by in found["channels"].items()},
        }

    # ---- what somebody has who may leave ----

    def owned(self, user_id: str = "") -> dict:
        view, who = self._actions.caller()
        if not who.owner:
            raise Refused("forbidden")
        account = self._accounts.get(user_id)
        if account is None or account["id"] != user_id:
            raise Refused("unknown_person")
        has = self._ctx.owned_items(user_id)
        kinds = [kind for kind in has if kind not in ("unsupported", "errors")]
        return {
            "ok": True, "rev": view["rev"], "id": user_id, "name": account["name"],
            "items": {kind: {"count": len(has[kind]), "titles": offboard.titles(has[kind])} for kind in kinds},
            "running": offboard.titles(task for task in has["tasks"] if task["pending"]),
            "ai_accounts": [{"provider": row["provider"], "account": row["account"], "label": row["label"]}
                            for row in offboard.sign_ins(self._ctx, user_id)],
            "private_brains": offboard.private_brains(self._ctx, user_id),
            "unsupported": has["unsupported"], "unreadable": sorted(has["errors"]),
        }

    # ---- what can be given ----

    def options(self) -> dict:
        view, who = self._actions.caller()
        if not who.owner:
            raise Refused("forbidden")
        known = self._known
        return {
            "ok": True, "rev": view["rev"],
            "brains": [{"name": name, "label": label} for name, label in known.brains.items()],
            "connections": list(known.connections.values()),
            "ai_accounts": [{**self._account(key), "signed_in": row["signed_in"]}
                            for key, row in known.ai_accounts.items()],
            "models": known.models, "unpriced": known.unpriced,
            "levels": {"brains": list(grants.BRAIN_LEVELS), "connections": list(grants.CONNECTION_LEVELS),
                       "background": list(grants.BACKGROUND_LEVELS), "channels": list(grants.CHANNELS)},
            "max_limit_usd": MAX_LIMIT_USD,
        }
