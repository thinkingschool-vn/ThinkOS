"""AI accounts on the Models page: who uses each (the owner), what a person may use, and removing an own sign-in.

Rights are given on the Staff page, never here. A person is told about the accounts they may use and nothing about
anybody else."""
import security_log

from . import checks, grants, rules
from .errors import Refused
from .grants import account_key
from .known import OWNER
from .people import EVENT
from .sign_ins import CARDS


class OwnAi:
    def __init__(self, actions, live, ctx, principal, where: tuple = ("", "")):
        self._actions, self._live, self._ctx, self._who, self._where = actions, live, ctx, principal, where
        self._accounts = ctx.accounts()

    def page(self) -> dict:
        """What ai.js draws. `supported`, `own_accounts` and `may_add` are words of dashboard/ai-share-slot.js."""
        told = {"ok": True, "supported": True, "own_accounts": True}
        if self._who.is_owner:
            return {**told, "role": OWNER, "may_add": [], "accounts": self._for_owner()}
        self._person()
        return {**told, "role": grants.MEMBER, "may_add": list(CARDS),
                "accounts": [self._seen(row) for row in self._ctx.ai_accounts() if self._may_use(row)]}

    def _person(self) -> str:
        """The id of an open account with a record here, or Refused."""
        view = self._live.store.read()
        account = self._accounts.get(self._who.user_id) if self._who.known and not self._who.is_owner else None
        if account is None or account["status"] != self._accounts.ACTIVE or rules.record_of(view, account) is None:
            raise Refused("forbidden")
        return account["id"]

    def _may_use(self, row: dict) -> bool:
        """The very answer the core gets before a turn."""
        return self._live.provider({"need": "member", "kind": "ai_account", "action": "use", "user_id": self._who.user_id,
                                    **{k: row[k] for k in ("provider", "account", "holder", "added_at")}}) is True

    def _seen(self, row: dict) -> dict:
        mine = row["holder"] == self._who.user_id
        return {**_named(row), "mine": mine, "name": "" if mine else row["label"],
                **({"own_name": row["label"]} if mine else {})}

    # ---- the owner ----

    def _for_owner(self) -> list:
        view, _who = self._actions.caller()
        people = [(a, grants.effective(view, a["id"], a["created"])) for a in self._accounts.listed()
                  if a["status"] == self._accounts.ACTIVE]
        return [self._used(view, people, row) for row in self._ctx.ai_accounts()]

    def _used(self, view, people: list, row: dict) -> dict:
        """`at`: where on the Staff page this account's rights are: a team that gives it, else a person who has it."""
        if row["holder"] != OWNER:
            holder = self._accounts.get(row["holder"]) or {"name": row["holder"]}
            return {**_named(row), "users": [], "teams": [], "of": holder["name"], "at": f"#people/{row['holder']}"}
        key = account_key(row)
        users = [account for account, has in people if key in has.ai_accounts]
        teams = [tid for tid, team in view["teams"].items()
                 if key in {account_key(given) for given in (team.get("grants") or {}).get("ai_accounts") or ()}]
        at = f"#teams/{teams[0]}" if teams else f"#people/{users[0]['id']}" if users else ""
        return {**_named(row), "users": [a["name"] for a in users],
                "teams": [str(view["teams"][tid].get("name") or tid) for tid in teams], "at": at}

    # ---- an own sign-in ----

    def remove(self, body) -> dict:
        """Sign out and remove one account the person who asks signed in themselves."""
        if self._who.is_owner:
            raise Refused("not_your_sign_in")       # the owner's own are removed on the card, a person's with the person
        user_id = self._person()
        if isinstance(body, Refused):
            raise body
        checks.only_fields(body, ("provider", "account"))
        asked = body.get("provider"), body.get("account")
        if not any(row["holder"] == user_id and (row["provider"], row["account"]) == asked for row in self._ctx.ai_accounts()):
            raise Refused("not_your_sign_in")
        if not self._ctx.remove_ai_account(*asked):
            raise Refused("failed")
        ip, agent = self._where
        security_log.record(EVENT, ip=ip, ua=agent, user=user_id, detail=f"remove own sign-in {asked[0]}|{asked[1]}")
        return {"ok": True}


def _named(row: dict) -> dict:
    return {"provider": row["provider"], "key": f"{row['provider']}|{row['account']}"}
