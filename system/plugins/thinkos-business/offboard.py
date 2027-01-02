"""A person leaves: their account is locked, their work goes to the owner, their own AI sign-ins go, then the account and
its record.

One action, pressed again when something is left: every step looks at what is true now, none at how far the last press
came. Nothing is rolled back: after the first step the person is locked out, whatever fails later."""
import sys
from collections.abc import Mapping
from typing import Callable, Optional

from .errors import Refused
from .rules import LEAVING

LOCK, HAND_OVER, AI_ACCOUNTS, REMOVE = "lock", "hand_over", "ai_accounts", "remove"


class Stopped(Exception):
    """A step did not finish. `left`: {kind: [titles]} of what is still there."""

    def __init__(self, step: str, code: str, left: dict):
        super().__init__(step)
        self.step, self.code, self.left = step, code, left


def titles(rows) -> list:
    return [str(row.get("title") or row.get("slug") or "") for row in rows]


def sign_ins(ctx, user_id: str) -> list:
    """The AI accounts this person signed in themselves. Account 1 of a plan card is the card's own sign-in, always the
    owner's: the Models page gives a person's sign-in an id of its own."""
    return [row for row in ctx.ai_accounts() if row["holder"] == user_id]


def account_name(row: Mapping) -> str:
    return row["label"] or f"{row['provider']}|{row['account']}"


def private_brains(ctx, user_id: str) -> list:
    return [{"folder": brain["folder"], "label": brain["label"]} for brain in ctx.own_sub_brains().find(user_id)]


def is_known(doc: Mapping, user_id: str) -> bool:
    """Does the register still name this person anywhere, as after a last step that could not be written."""
    return (user_id in doc["people"] or any(user_id in (team.get("managers") or ()) for team in doc["teams"].values())
            or any(person.get("link_by") == user_id for person in doc["people"].values()))


def without(doc: Mapping, user_id: str) -> dict:
    """The register with no mention of this person left."""
    def row(person: Mapping) -> Mapping:
        return {k: v for k, v in person.items() if k != "link_by"} if person.get("link_by") == user_id else person

    def team(entry: Mapping) -> Mapping:
        return {**entry, "managers": [m for m in entry.get("managers") or [] if m != user_id]}
    return {**doc, "people": {uid: row(person) for uid, person in doc["people"].items() if uid != user_id},
            "teams": {tid: team(entry) for tid, entry in doc["teams"].items()}}


class Offboard:
    """`account`: as the core has it, None when only the register still names the person. `end_links`: takes back the
    invite links a manager may hold no more, and gives the ids of those people."""

    def __init__(self, ctx, store, user_id: str, account: Optional[Mapping], end_links: Callable[[], list]):
        self._ctx, self._store, self._id, self._account, self._end_links = ctx, store, user_id, account, end_links
        self._accounts = ctx.accounts()
        self._told = {"id": user_id, "private_brains": [], "links_ended": [], "unsupported": []}

    def run(self) -> dict:
        """The answer, or Refused with the steps that are done and what is left."""
        told = self._told
        done: list = []
        try:
            if self._account is not None:
                told["private_brains"] = private_brains(self._ctx, self._id)
                for step, work in ((LOCK, self._lock), (HAND_OVER, self._hand_over), (AI_ACCOUNTS, self._ai_accounts)):
                    told.update(self._step(step, work) or {})
                    done.append(step)
            else:       # removed some other way: the links they held as a manager are still out there
                told["links_ended"] = self._step(REMOVE, self._end_links)
            self._step(REMOVE, self._remove)
            done.append(REMOVE)
        except Stopped as e:
            raise Refused(e.code, extra={**told, "done": done, "left": e.left, "stopped_at": e.step}) from None
        return {**told, "done": done, "left": {}}

    def _step(self, step: str, work: Callable[[], Optional[dict]]) -> Optional[dict]:
        try:
            return work()
        except Stopped:
            raise
        except Exception as e:  # noqa: BLE001 - said in the answer, and the next press tries again
            print(f"[thinkos-business] {step} of {self._id}: {type(e).__name__}: {e}", file=sys.stderr)
            now = self._accounts.get(self._id)
            is_open = now is not None and now["status"] == self._accounts.ACTIVE
            raise Stopped(step, "failed" if is_open else "not_finished", {}) from e

    def _lock(self) -> None:
        """Lock first, whatever can be written: that also ends their sessions, their running turns and the invite link
        made for them (the core does). It is a new lock even when they were locked already, so no note of a manager's
        lock holds any more and only the owner can open it. Then the mark, with which nobody else can do anything."""
        record = self._store.read()["people"].get(self._id)
        locked = self._account["status"] == self._accounts.LOCKED
        if not (locked and record is not None and LEAVING in record):       # else: done by an earlier press
            try:
                self._accounts.set_status(self._id, self._accounts.LOCKED)
            except Exception:
                if locked:      # a manager's lock may still hold: the mark alone keeps that manager from opening it
                    self._mark(record)
                raise
        self._told["links_ended"] = self._end_links()
        self._mark(record)

    def _mark(self, record: Optional[Mapping]) -> None:
        if record is not None and LEAVING not in record:
            self._store.change(lambda doc: {**doc, "people": {
                **doc["people"], self._id: {**doc["people"][self._id], LEAVING: True}}})

    def _hand_over(self) -> dict:
        result = self._ctx.hand_over(self._id, "")
        # What is still theirs now says more than what was reported as moved: a running job moves when it stops.
        now = self._ctx.owned_items(self._id)
        kinds = [kind for kind in result["moved"] if now.get(kind) or result["skipped"].get(kind)]
        unread = [kind for kind in {**result["errors"], **now["errors"]} if kind not in kinds]
        if kinds or unread:
            left = {**{kind: titles(now.get(kind) or result["skipped"].get(kind)) for kind in kinds},
                    **{kind: [] for kind in unread}}
            waits = kinds == ["tasks"] and not unread and now["tasks"] and all(task["pending"] for task in now["tasks"])
            raise Stopped(HAND_OVER, "still_running" if waits else "work_left", left)
        return {"unsupported": list(result["unsupported"])}

    def _ai_accounts(self) -> None:
        stay = [row for row in sign_ins(self._ctx, self._id)
                if not self._ctx.remove_ai_account(row["provider"], row["account"])]
        if stay:
            raise Stopped(AI_ACCOUNTS, "not_finished", {"ai_accounts": [account_name(row) for row in stay]})

    def _remove(self) -> None:
        if self._account is not None:
            try:
                self._accounts.remove(self._id)
            except Exception as e:  # noqa: BLE001
                print(f"[thinkos-business] removing {self._id}: {type(e).__name__}: {e}", file=sys.stderr)
                raise Stopped(REMOVE, "not_finished", {"account": [self._account["name"]]}) from e
        try:
            self._store.change(lambda doc: without(doc, self._id))
        except Exception as e:  # noqa: BLE001
            print(f"[thinkos-business] record of {self._id}: {type(e).__name__}: {e}", file=sys.stderr)
            raise Stopped(REMOVE, "not_finished", {"record": [self._id]}) from e
