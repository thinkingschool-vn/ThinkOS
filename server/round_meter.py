"""What each model round of an API turn used, told to whoever pays for the turn.

A staff account will have a daily spending limit, and the tool loops of engine.py add tokens up over all
rounds, so a long turn could only be counted after it ended. A caller binds a meter around its turn; the
loops then hand it every round and stop the turn when it gives a reason. With no meter bound nothing changes.
A context variable, so one turn's meter is never heard by another."""
import contextvars
import sys
from typing import Callable

import localefmt

_METER: contextvars.ContextVar = contextvars.ContextVar("round_meter", default=None)


def bind(fn: Callable[[int, int], str]) -> contextvars.Token:
    """`fn(tokens_in, tokens_out)` records a round and returns why the turn must stop, or ""."""
    return _METER.set(fn)


def reset(token: contextvars.Token) -> None:
    _METER.reset(token)


def active() -> bool:
    return _METER.get() is not None


def note(tokens_in: int, tokens_out: int) -> str:
    """The reason to stop after this round, or "". A meter that fails stops the turn: nothing says the
    limit still holds."""
    fn = _METER.get()
    if fn is None or not (tokens_in or tokens_out):
        return ""
    try:
        return fn(tokens_in, tokens_out) or ""
    except Exception as e:
        print(f"[round meter] {type(e).__name__}: {e}", file=sys.stderr)
        return localefmt.chu("Chưa kiểm được hạn mức.", "The limit could not be checked.")
