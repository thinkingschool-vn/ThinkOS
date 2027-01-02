"""The answers of assistants in group chats with people: who waits, who runs, who may stop or ask again.

One row of `team_replies` with an `asker` is one answer: one assistant asked by one message. The row is the truth, this
object only runs it:

    queued -> running -> done                       (the answer is a message, `result_msg_id`)
       |         +-----> error, with a reason code of group_turn.reason_text
       +---------------> error
    error -> queued, `attempt` + 1                  (only `retry`, only by the asker)

- Rows end under `lock`. The post looks at the row again under the same lock, so an answer whose row has ended is never
  posted and a posted one is never called stopped. `stop` and `sweep` end the row, then stop the engine. `drop_person`
  stops the engines first and ends the rows right after; a turn that was cut posts nothing, whatever its row says.
- At most MAX_RUNNING answers of one person run at once, their private chats counted (`running`). The rest wait, oldest
  first; one person's line holds up nobody else.
- Nothing runs by itself after a restart: the rows that are open when this object is made are never started, `sweep`
  ends them. No clock is asked.
- An answer may take ANSWER_MAX_S. A lane that does not stop when told is left after CANCEL_WAIT_S: its place is given
  back and what it still says goes nowhere.
- An answer is posted under an id made of its question and its assistant. One question never gets two answers from the
  same assistant, also when the server died between the message and the row.

Threads. `_turns`, `_dropping`, `hold` and `release` belong to the event loop. `pump` and `drop_person` may be
called from anywhere; `add`, `stop`, `retry` and `sweep` read and write the store, so call them on a worker thread. Lock
order: the mandate's lock, then `lock` (TeamRunner.accept_lock), then the store's own transaction. Nothing waits for the
loop under `lock`.
"""
from __future__ import annotations

import asyncio
import contextvars
import sys
import threading
from typing import Any, Callable, Optional

import group_turn
import identity
import localefmt
import member_chat
from io_offload import run_io
from sessions import GROUP_ANSWER
from team_store import TeamError

WAITING_MAX = 10                            # answers that wait in one group
MAX_RUNNING = member_chat.MAX_RUNNING       # answers of one person at once, private chats counted
ASKED_MAX = 3                               # assistants one message may call
ANSWER_MAX_S = 900                          # one answer, from the start of its engine
CANCEL_WAIT_S = 30                          # how long a stopped lane may take to end


class GroupFull(TeamError):
    """No room for another question in this group. Its text is for who asked."""


def full_text() -> str:
    return localefmt.chu("Nhóm đang có nhiều câu hỏi chờ trả lời. Đợi một lát rồi gửi lại.",
                         "Many questions are waiting in this group. Wait a moment, then send again.")


def too_many_text() -> str:
    return localefmt.chu("Trong nhóm có người, mỗi tin gọi tối đa {n} trợ lý.",
                         "In a group with people, one message calls at most {n} assistants.", n=ASKED_MAX)


def turn_key(row: dict) -> str:
    """The key of an answer among the running turns. Never that of a private chat: a chat id has no colon
    (member_chat.new_chat_id)."""
    return f"group:{row['team_id']}:{int(row['message_id'])}:{row['agent_key']}"


def _try_of(row: dict) -> tuple:
    return turn_key(row), int(row["attempt"])


def _answer_id(row: dict) -> str:
    return f"group-answer:{int(row['message_id'])}:{row['agent_key']}"


def _posted(teams, sessions, row: dict) -> int:
    """The id of the message that holds this answer, 0 when there is none."""
    team = teams.get(row["team_id"])
    msg = sessions.message_by_client_id(team["session_id"], _answer_id(row)) if team else None
    return int(msg["id"]) if msg else 0


def settle_posted(teams, sessions) -> list:
    """After a restart (TeamRunner.recover, before it cuts what is open): an answer that is in the chat is done, also
    when the server died before its row said so. Returns the (team id, message id) of each, for the pages."""
    settled = []
    try:
        for row in teams.group_open():
            posted = _posted(teams, sessions, row)
            if posted:
                teams.settle_reply(row["team_id"], row["message_id"], row["agent_key"], "done", attempt=row["attempt"],
                                   result_msg_id=posted)
                settled.append((row["team_id"], int(row["message_id"])))
    except Exception as e:  # noqa: BLE001 - `retry` finds the answer as well
        _log("answers posted before the restart", e)
    return settled


def _log(what: str, error: BaseException) -> None:
    """Only the kind of error: its text may quote messages."""
    print(f"[group queue] {what}: {type(error).__name__}", file=sys.stderr)


class _Turn:
    """One answer this process is working on."""

    def __init__(self, row: dict):
        self.row, (self.key, self.attempt) = row, _try_of(row)
        self.tag = f"{self.key}:{self.attempt}"     # of this attempt alone: one left behind may still be running
        self.claimed = False            # the row is `running` under `attempt`
        self.cut = ""                   # why it was stopped, "" while it was not
        self.told = asyncio.Event()     # set with `cut`
        self.lang = ""                  # the asker's own language, for the words the lane writes to them
        self.call: Optional[asyncio.Future] = None      # the answer being written
        self.task: Optional[asyncio.Future] = None      # the whole turn; asyncio itself keeps only a weak hold on it


class GroupQueue:
    """`answer(GroupAsk) -> GroupResult` (async), cancelled to stop it.
    `may_ask(asker, team, agent_key) -> str`: "" or a reason code; always "" for the owner.
    `present(team_id)`: group_turn.present. `slug_of(team, agent_key)`: the assistant's slug now, "" when it is gone.
    `running(user_id)`, `hold(key, entry)`, `release(key)`: the turns of people, private chats and answers together.
    `publish(event)`: to the owner's pages, from any thread, never waiting. `view(team, message)`: what of a stored
    message goes into that event (TeamRunner.message_view).
    `lock`: TeamRunner.accept_lock, held as well wherever a person is put in a team."""

    def __init__(self, teams, sessions, *, answer: Callable, may_ask: Callable, present: Callable, slug_of: Callable,
                 running: Callable, hold: Callable, release: Callable, publish: Callable, view: Callable, lock):
        self.teams, self.sessions = teams, sessions
        self._answer, self._may_ask, self._present, self._slug_of = answer, may_ask, present, slug_of
        self._running, self._hold, self._release = running, hold, release
        self._publish_fn, self._view, self._lock = publish, view, lock
        self._left_over = {_try_of(r) for r in teams.group_open()}      # of a process before this one
        self._turns: dict = {}                      # turn_key -> _Turn
        self._dropping: list = []                   # (asker, team id or "") being dropped right now
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._pumping: Optional[asyncio.Future] = None
        self._again = False
        self._deaf: set = set()                     # calls that did not stop, held until they end

    # ---- asking ----
    def room(self, team_id: str, n: int) -> bool:
        """May `n` more answers wait in this group. Hold `lock` over this, storing the message and `add`, or two
        messages sent together both find the last place."""
        return int(n) <= 0 or self.teams.group_waiting(team_id) + int(n) <= WAITING_MAX

    def add(self, team: dict, message_id: int, asker: str, agent_keys: list) -> None:
        """Ask these assistants the message `message_id`, which `asker` wrote. A message that was asked before changes
        nothing, so a resend costs nothing."""
        self.teams.queue_group_replies(team["team_id"], message_id, agent_keys, asker)
        self._publish_rows(team["team_id"], message_id)
        self.pump()

    def retry(self, team_id: str, message_id: int, agent_key: str, by: str) -> bool:
        """Ask again after an answer that failed. Only the asker: it costs them. False when nothing was queued: not
        theirs, not failed, or no room. The owner's reply that was dropped when people joined becomes an answer of this
        lane."""
        with self._lock:
            row = self.teams.reply(team_id, message_id, agent_key)
            if not row or not by or not self.room(team_id, 1):
                return False
            old_lane = not row["asker"] and by == identity.OWNER_ID and bool(self.teams.people(team_id))
            if row["asker"] != by and not old_lane:
                return False
            if not self.teams.retry_group_reply(team_id, message_id, agent_key, row["asker"], by):
                return False
        self._publish_rows(team_id, message_id)
        self.pump()
        return True

    # ---- stopping ----
    def stop(self, team_id: str, message_id: int, agent_key: str, by: str) -> bool:
        """Stop an answer that waits or is being written. The owner and the asker may (PermissionError for anybody
        else). False when it had ended already."""
        with self._lock:
            row = self.teams.reply(team_id, message_id, agent_key)
            if not row or not row["asker"]:
                return False
            if by != identity.OWNER_ID and by != row["asker"]:
                raise PermissionError("only who asked, or the owner, stops an answer")
            return self._end(row, "stopped")

    def drop_person(self, user_id: str, team_id: str = "") -> None:
        """This person may not ask any more, in this team or (no team named) anywhere: their answers stop now and the
        waiting ones are dropped. On the loop the rows are ended on a worker thread, so this never waits there."""
        uid = str(user_id or "")
        if not uid:
            return
        whose = (uid, str(team_id or ""))
        self._on_loop(self._cut_person, whose)
        if self._here():
            self._spawn(self._quietly(self._end_rows_of, whose))
        else:
            self._end_rows_of(whose)

    def drop_team(self, team_id: str) -> None:
        """This group was archived: its answers stop now and the waiting ones are dropped. Its status is stored before
        this, so what is asked meanwhile ends by the rules before it starts."""
        for row in self.teams.group_open():
            if row["team_id"] == team_id:
                try:
                    with self._lock:
                        self._end(row, "access")
                except Exception as e:  # noqa: BLE001 - the others still end; `sweep` ends this one
                    _log("dropping an answer", e)

    @staticmethod
    def _is_of(row: dict, whose: tuple) -> bool:
        return row["asker"] == whose[0] and whose[1] in ("", row["team_id"])

    def _end_rows_of(self, whose: tuple) -> None:
        try:
            for row in self.teams.group_open():
                if self._is_of(row, whose):
                    try:
                        with self._lock:
                            self._end(row, "access")
                    except Exception as e:  # noqa: BLE001 - the others still end; its turn or `sweep` ends this one
                        _log("dropping an answer", e)
        finally:
            self._on_loop(self._dropped, whose)

    def _cut_person(self, whose: tuple) -> None:
        self._dropping.append(whose)        # until their rows are ended, no place they free starts the next one
        for turn in list(self._turns.values()):
            if self._is_of(turn.row, whose):
                self._cut(turn.key, None, "access")

    def _dropped(self, whose: tuple) -> None:
        if whose in self._dropping:
            self._dropping.remove(whose)
        self.pump()

    def sweep(self) -> int:
        """Ask again for every open answer whether it may run, and end those that may not. Ends as well what nobody
        runs. Returns how many it ended.

        A check that raises ends nothing here: one failed read must not cost an answer that is running and paid for.
        That is safe, because the sweep only stops early what could not be posted anyway: the same rules are asked again
        before the post, where a check that raises is a no, and the hub asks at every tool call."""
        held = {k: t.attempt for k, t in list(self._turns.items()) if t.claimed}     # before the rows are read
        rows, ended = self.teams.group_open(), 0
        alive = {turn_key(r): int(r["attempt"]) for r in rows if r["status"] == "running"}
        for key, attempt in held.items():
            if alive.get(key) != attempt:           # its row was closed by somebody else
                self._on_loop(self._cut, key, attempt, "stopped")
        for row in rows:
            try:
                if _try_of(row) in self._left_over:
                    why = "restart"
                elif row["status"] == "running" and turn_key(row) not in self._turns:
                    why = "engine"                  # its end could not be written
                else:
                    why = self._rules(row)[1]
                if why:
                    with self._lock:
                        ended += self._end(row, why)
            except Exception as e:  # noqa: BLE001 - one bad row does not keep the others running
                _log("sweep", e)
        return ended

    def _end(self, row: dict, reason: str, detail: str = "", **made) -> bool:
        """End an open answer without a post: its row first, then its engine. Under `lock`. False when it was not open
        any more in this attempt, or its answer is in the chat already (then the row says so)."""
        ids = (row["team_id"], row["message_id"], row["agent_key"])
        posted = _posted(self.teams, self.sessions, row)
        if posted:
            closed = self.teams.settle_reply(*ids, "done", attempt=row["attempt"], result_msg_id=posted, **made)
        else:
            closed = self.teams.settle_reply(*ids, "error", attempt=row["attempt"], reason=reason, detail=detail, **made)
        if closed:
            self._on_loop(self._cut, turn_key(row), int(row["attempt"]), reason)
            self._publish_rows(row["team_id"], row["message_id"])
        return bool(closed and not posted)

    def _cut(self, key: str, attempt: Optional[int], why: str) -> None:
        """Stop the engine of a turn (on the loop). Its row says why, or will: `_run` ends one that is still open."""
        turn = self._turns.get(key)
        if turn is None or (attempt is not None and turn.attempt != attempt) or turn.cut:
            return
        turn.cut = why
        turn.told.set()
        if turn.call is not None:
            turn.call.cancel()

    # ---- the rules, asked before an answer starts, while it runs and before it is posted ----
    def _refusal(self, row: dict) -> tuple:
        """`_rules`, and in doubt, no."""
        try:
            return self._rules(row)
        except Exception as e:  # noqa: BLE001
            _log("may it run", e)
            return None, "access"

    def _rules(self, row: dict) -> tuple:
        """(team, "") when this answer may go on, else (team or None, a reason code). Raises when it cannot be told."""
        team = self.teams.get(row["team_id"])
        if not team or team["status"] == "archived":
            return team, "access"
        if team["status"] != "active":
            return team, "team_paused"
        why = self._may_ask(row["asker"], team, row["agent_key"])
        if why != "":
            return team, str(why or "access")
        if not self.teams.is_active_member(team["team_id"], row["agent_key"]) or not self._slug_of(
                team, row["agent_key"]):
            return team, "agent_gone"
        return team, ""

    def _question(self, team: dict, row: dict) -> Optional[str]:
        """The text of the message that asks, None when it is not the asker's own."""
        msg = self.sessions.team_message(team["session_id"], row["message_id"]) or {}
        mine = (msg.get("author_kind") == "owner" if row["asker"] == identity.OWNER_ID else
                msg.get("author_kind") == "member" and msg.get("author_ref") == row["asker"])
        return str(msg.get("content") or "") if mine else None

    # ---- running (on the loop) ----
    def pump(self) -> None:
        """Start what may start. Cheap, and safe to call at any time from any thread. Called from another thread before
        it ever ran on the loop, it leaves the work to the next call from there (TeamApi.tick)."""
        self._on_loop(self._pump_soon)

    def _pump_soon(self) -> None:
        self._again = True
        if self._pumping is None or self._pumping.done():
            self._pumping = self._spawn(self._pump())

    async def _pump(self) -> None:
        while self._again:
            self._again = False
            try:
                rows = await run_io(self.teams.group_open)
            except Exception as e:  # noqa: BLE001 - the next tick asks again
                _log("waiting line", e)
                return
            for row in rows:
                if row["status"] == "queued" and _try_of(row) not in self._left_over:
                    self._try_start(row)

    def _try_start(self, row: dict) -> None:
        """No await between the count and the hold: two turns never take the same place."""
        turn = _Turn(row)
        if (turn.key in self._turns or self._running(row["asker"]) >= MAX_RUNNING
                or any(self._is_of(row, whose) for whose in self._dropping)):
            return
        self._hold(turn.key, {"user": row["asker"], "task": None, "tag": turn.tag, "text": "", "own": False})
        self._turns[turn.key] = turn
        turn.task = self._spawn(self._run(turn))

    async def _run(self, turn: _Turn) -> None:
        go_on = False
        try:
            ask = await run_io(self._start, turn)
            go_on = True
            if ask is not None:
                await run_io(self._finish, turn, *await self._ask(turn, ask))
        except Exception as e:  # noqa: BLE001 - the row must not stay open
            _log("an answer", e)
            if turn.claimed:
                await self._quietly(self._finish, turn, None, "engine")
        finally:
            if turn.call is not None and not turn.call.done():
                turn.call.cancel()                  # the server is stopping
            self._turns.pop(turn.key, None)
            self._release(turn.key)
        if go_on:                                   # a store that fails is asked again by the next tick, not at once
            self.pump()

    async def _ask(self, turn: _Turn, ask) -> tuple:
        """What `_finish` takes: (the result, "") or (None, a reason code, words for the asker). The call is a task of
        its own: stopping it never cuts off the writing around it, and one that does not stop is left behind."""
        if turn.cut:
            return None, turn.cut
        context = contextvars.copy_context()
        if turn.lang:
            context.run(localefmt.dat_ngon_ngu_yeu_cau, turn.lang)
        turn.call = context.run(asyncio.ensure_future, self._answer(ask))
        told = asyncio.ensure_future(turn.told.wait())
        try:
            await asyncio.wait({turn.call, told}, timeout=ANSWER_MAX_S, return_when=asyncio.FIRST_COMPLETED)
        finally:
            told.cancel()
        detail = ""
        if not turn.call.done():
            if not turn.cut:
                detail = context.run(localefmt.chu, "Câu trả lời mất quá nhiều thời gian nên đã được dừng.",
                                     "The answer took too long, so it was stopped.")
                await self._quietly(self._finish, turn, None, "engine", detail)
            self._cut(turn.key, turn.attempt, "engine")     # once: a second cancel would break into its clean-up
            await asyncio.wait({turn.call}, timeout=CANCEL_WAIT_S)
            if not turn.call.done():
                _log("a lane that does not stop", TimeoutError())
                self._deaf.add(turn.call)
                turn.call.add_done_callback(self._heard)
                return None, turn.cut or "engine", detail
        error = None if turn.call.cancelled() else turn.call.exception()
        if turn.cut or detail or turn.call.cancelled():
            return None, turn.cut or "engine", detail
        if error is not None:
            _log("the lane", error)
            return None, "engine"
        return turn.call.result(), ""

    def _heard(self, call: asyncio.Future) -> None:
        """A lane left behind ended after all. Its result goes nowhere."""
        self._deaf.discard(call)
        if not call.cancelled():
            call.exception()                        # read, or asyncio reports it as lost

    # ---- running (on a worker thread) ----
    def _start(self, turn: _Turn):
        """Take the row in the attempt this turn was made for, ask the rules, and say what to ask. None: there is
        nothing to run (stopped, or stopped and asked again: that is another turn's)."""
        row = turn.row
        if self.teams.claim_reply(row["team_id"], row["message_id"], row["agent_key"], asker=row["asker"],
                                  attempt=turn.attempt) is None:
            return None
        turn.claimed = True
        team, why = self._refusal(row)
        text = None if why else self._question(team, row)
        if text is None or _posted(self.teams, self.sessions, row):
            with self._lock:
                self._end(row, why or "access")
            return None
        if row["asker"] != identity.OWNER_ID:
            turn.lang = localefmt.job_languages(row["asker"]).get("interface") or ""
        self._publish_rows(row["team_id"], row["message_id"])
        return group_turn.GroupAsk(team=team, agent_key=row["agent_key"], slug=self._slug_of(team, row["agent_key"]),
                                   asker=row["asker"], message_id=int(row["message_id"]), text=text,
                                   answer_id=turn.tag, tag=turn.tag)

    def _finish(self, turn: _Turn, res, why: str, detail: str = "") -> None:
        """Post the answer, or end the row with the reason. Everything is asked again under `lock`, which is held too
        where a person is put in the team: they are in before this looks, or come after the answer."""
        row, posted = turn.row, 0
        made = {k: str(getattr(res, k, "") or "") for k in ("engine", "model")}
        with self._lock:
            now = self.teams.reply(row["team_id"], row["message_id"], row["agent_key"])
            if not now or now["status"] != "running" or int(now["attempt"]) != turn.attempt:
                return                              # ended meanwhile; whoever did it said why
            team, why = None, turn.cut or why       # cut after its answer came in: nothing is posted
            if not why:
                team, why = self._refusal(row)
            if not why and not (isinstance(res, group_turn.GroupResult) and res.ok and res.text.strip()):
                why, detail = str(getattr(res, "reason", "") or "engine"), str(getattr(res, "detail", "") or "")
            audience = None
            if not why:
                why, audience = self._readers(row, res)
            if why:
                self._end(row, why, detail, **made)
                return
            meta = {"asker": row["asker"], **({} if audience is None else {"audience": audience})}
            posted, _new = self.sessions.append_team_message(
                team["session_id"], GROUP_ANSWER, res.text, author_kind=GROUP_ANSWER, author_ref=row["agent_key"],
                client_msg_id=_answer_id(row), reply_to=int(row["message_id"]), meta=meta)
            self.teams.settle_reply(row["team_id"], row["message_id"], row["agent_key"], "done", attempt=turn.attempt,
                                    result_msg_id=posted, **made)
        msg = self.sessions.team_message(team["session_id"], posted)
        self._publish({"type": "team_message", "team_id": row["team_id"], "message": self._view(team, msg)})
        self._publish_rows(row["team_id"], row["message_id"])

    def _readers(self, row: dict, res) -> tuple:
        """("", who may read the answer; None for everybody) or (a reason code, None)."""
        team_id = row["team_id"]
        present = self._present(team_id)
        if present is None or (row["asker"] != identity.OWNER_ID and row["asker"] not in present):
            return "access", None
        open_to_all = {str(c["id"]) for c in res.used} <= set(group_turn.shared_ids(team_id, res.used))
        again = self._present(team_id)
        if again is None or set(again) != set(present):
            return "not_shared", None               # an account was opened or locked while this was asked
        what, audience = group_turn.verdict(
            used=res.used, present_then=res.present_then, present_now=present, history_read=res.history_read,
            restricted_read=res.restricted_read, connections_ok=open_to_all)
        return ("", audience) if what == "post" else (what, None)

    # ---- telling the pages, and the loop ----
    def _publish(self, event: dict) -> None:
        try:
            self._publish_fn(event)
        except Exception as e:  # noqa: BLE001 - a page that misses a frame reads the store
            _log("publish", e)

    def _publish_rows(self, team_id: str, message_id: int) -> None:
        try:
            rows = self.teams.replies_of(team_id, message_id)
        except Exception as e:  # noqa: BLE001 - what changed is stored already
            return _log("publish", e)
        self._publish({"type": "team_replies", "team_id": team_id, "message_id": int(message_id), "replies": rows})

    def _here(self) -> bool:
        """Is this the loop's thread. Remembers the loop when it is."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return False
        self._loop = loop
        return True

    def _on_loop(self, fn: Callable, *args) -> None:
        if self._here():
            fn(*args)
        elif self._loop is not None and not self._loop.is_closed():
            try:
                self._loop.call_soon_threadsafe(fn, *args)
            except RuntimeError:                    # it closed in between: nothing runs any more
                pass

    @staticmethod
    def _spawn(coro) -> asyncio.Future:
        """A task with an empty context. What wakes the queue is often somebody's request, and an answer must not run
        with the account, the language or the turn of whoever that was."""
        return contextvars.Context().run(asyncio.ensure_future, coro)

    async def _quietly(self, fn: Callable, *args: Any) -> None:
        try:
            await run_io(fn, *args)
        except Exception as e:  # noqa: BLE001 - `sweep` ends what is left open
            _log("ending an answer", e)
