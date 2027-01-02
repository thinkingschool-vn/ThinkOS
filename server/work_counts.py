"""How much background work each account has, and what it waits for (2027-01-02, `ctx.background_counts`).

Numbers only, for the page where the owner and team managers see who is stuck: no title, no reason, no error text.
Every store is read once for all accounts: the job board with one query, each loop file and loop state once. An
account's own page reads the items themselves (account_background.own_items)."""
from __future__ import annotations

import sys
from pathlib import Path

import account_activity
import account_background
import identity
import task_store

KEYS = ("running", "waiting", "failed", "asks", "stopped_loops")
# What a blocked job waits for. One blocked as `limit` never goes on alone: the limit stopped it too often, or opens too
# far ahead. (One that goes on when the limit opens again is `ready`.) One handed over waits for its receiver to read it,
# which is no trouble of theirs.
_ASKS = (frozenset(task_store.TaskStore.OWNER_BLOCK_KINDS) | {"limit"}) - {task_store.HANDOVER}
# self_improve._next_state stops a loop after this many failures in a row. A loop paused for another reason (a right taken
# back) has fewer.
_LOOP_FAILURES = 3


def background_counts(user_ids) -> dict:
    """{"readable": bool, "people": {user_id: {"running", "waiting", "failed", "asks", "stopped_loops"}}}, an entry for
    every account asked for (a list of ids; the owner is left out).

    Jobs of the board: `running`; `waiting` in the queue (also until the daily limit opens again) or, just handed
    over, to be read; `asks` for a person (a question, a right, a result to approve, a job the limit stopped for good);
    `failed`, every other blocked one. `stopped_loops`: loops
    still switched on that stopped themselves after failing. Blocking: call it from a thread. Never raises: a store that
    cannot be read, or that this process does not have, gives {"readable": False, "people": {}}."""
    try:
        want = (account_activity._wanted(user_ids) or set()) - {identity.OWNER_ID}
        people = {uid: dict.fromkeys(KEYS, 0) for uid in sorted(want)}
        if people:
            features = account_background._FEATURES
            for uid, status, kind, n in features["tasks"].store.counts_by_user():
                if uid in people:
                    people[uid][_state(status, kind)] += n
            for uid in _stopped_loops(features["loops"], features["brains"](), want):
                people[uid]["stopped_loops"] += 1
        return {"readable": True, "people": people}
    except Exception as e:  # noqa: BLE001 - the text of the error may quote what the store holds
        print(f"[work counts] {type(e).__name__}", file=sys.stderr)
        return {"readable": False, "people": {}}


def _state(status: str, kind: str) -> str:
    if status == "running":
        return "running"
    if status == "review" or (status == "blocked" and kind in _ASKS):
        return "asks"
    return "failed" if status == "blocked" and kind != task_store.HANDOVER else "waiting"


def _stopped_loops(loops, brains, want: set):
    """The account of each loop that stopped itself after errors, once per loop."""
    for root in dict.fromkeys(str(Path(loops.deps.brain_root(b)).resolve()) for b in brains):
        theirs = [(uid, lp) for lp in loops.list_loops(root) if lp["enabled"]
                  and (uid := identity.clean_user_id(lp.get("account"))) in want and account_background.mine(lp, uid)]
        state = loops.read_state(root) if theirs else {}
        for uid, lp in theirs:
            st = state.get(lp["slug"]) or {}
            if st.get("auto_paused_reason") and int(st.get("fail_streak") or 0) >= _LOOP_FAILURES:
                yield uid
