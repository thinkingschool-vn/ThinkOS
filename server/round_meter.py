"""What each model round of an API turn used, told to whoever pays for the turn.

A staff account will have a daily spending limit, and the tool loops of engine.py add tokens up over all
rounds, so a long turn could only be counted after it ended. A caller binds a meter around its turn; the
loops then hand it every round and stop the turn when it gives a reason. With no meter bound nothing changes.
A context variable, so one turn's meter is never heard by another."""
import contextlib
import contextvars
import sys
from typing import Callable, Iterator

import localefmt

_METER: contextvars.ContextVar = contextvars.ContextVar("round_meter", default=None)


def bind(fn: Callable[[int, int], str]) -> contextvars.Token:
    """`fn(tokens_in, tokens_out)` records a round and returns why the turn must stop, or ""."""
    return _METER.set(fn)


def reset(token: contextvars.Token) -> None:
    _METER.reset(token)


def active() -> bool:
    return _METER.get() is not None


@contextlib.contextmanager
def paused() -> Iterator[None]:
    """No meter inside, nor in a task started there: a tool that calls a model of its own has another price,
    and that call is recorded on its own path."""
    token = _METER.set(None)
    try:
        yield
    finally:
        _METER.reset(token)


def note(tokens_in: int, tokens_out: int) -> str:
    """The reason to stop after this round, or "". A meter that fails stops the turn: nothing says the
    limit still holds.
    A round of 0/0 is asked about too: a gateway may send no `usage`, and another turn may have used up the limit."""
    fn = _METER.get()
    if fn is None:
        return ""
    try:
        return fn(tokens_in, tokens_out) or ""
    except Exception as e:
        print(f"[round meter] {type(e).__name__}: {e}", file=sys.stderr)
        return localefmt.chu("Chưa kiểm được hạn mức.", "The limit could not be checked.")
