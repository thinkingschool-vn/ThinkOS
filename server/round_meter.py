"""What each model round of an API turn used, told to whoever pays for the turn.

A staff account will have a daily spending limit, and the tool loops of engine.py add tokens up over all
rounds, so a long turn could only be counted after it ended. A caller binds a meter around its turn; the
loops then hand it every round and stop the turn when it gives a reason. With no meter bound nothing changes.
A context variable, so one turn's meter is never heard by another.

A round may end without the provider saying what it used: stopped, cut, or a gateway that never sends `usage`. It was
paid for all the same, so the loops also tell the meter what goes out and comes in (`begin`, `sending`, `refused`,
`received`, `seen`), and a round left open is noted as an estimate when the next one begins or the meter is taken
off. That needs no code in the generators, which may be closed at any point."""
import contextlib
import contextvars
import json
import sys
from typing import Callable, Iterator, Optional

import localefmt

_METER: contextvars.ContextVar = contextvars.ContextVar("round_meter", default=None)


_CHARS_PER_TOKEN = 4
# A picture travels as base64, which is not read as text: it counts as about what providers bill for a large one.
_PICTURE = "x" * (1600 * _CHARS_PER_TOKEN)
_TEXT = ("content", "text", "thinking", "reasoning_content", "reasoning", "arguments", "partial_json")
_INSIDE = ("message", "delta", "content", "tool_calls", "function")


def _tokens(chars: int) -> int:
    return -(-chars // _CHARS_PER_TOKEN)


def _without_pictures(value):
    if isinstance(value, str):
        return _PICTURE if value.startswith("data:") and ";base64," in value[:100] else value
    if isinstance(value, list):
        return [_without_pictures(v) for v in value]
    if isinstance(value, dict):
        if value.get("type") == "base64":
            return {**value, "data": _PICTURE}
        return {k: _without_pictures(v) for k, v in value.items()}
    return value


def _written(reply) -> int:
    """Characters of text, reasoning and tool arguments in a reply or a piece of one, in either API's shape."""
    if isinstance(reply, list):
        return sum(_written(part) for part in reply)
    if not isinstance(reply, dict):
        return 0
    chars = 0
    for key, value in reply.items():
        if key == "reasoning" and reply.get("reasoning_content"):
            continue                  # some gateways send the same thought under both names
        if isinstance(value, str):
            chars += len(value) if key in _TEXT else 0
        elif key in _INSIDE:
            chars += _written(value)
        elif key in ("input", "arguments") and value:
            chars += len(json.dumps(value, ensure_ascii=False))
    return chars


class _Round:
    """One model round, its repeated sends included."""

    def __init__(self, payload):
        self.payload = payload
        self.sent = self.sent_before = False
        self.chars = self.tokens_in = self.tokens_out = 0

    def tokens(self, tokens_in, tokens_out, reply=None) -> tuple:
        """What to note: the provider's numbers, an estimate where it gave none."""
        if self.tokens_in and not self.tokens_out:
            tokens_out = 0            # the stream ended before its real output count: what came with the start is none
        if not (tokens_in or self.tokens_in):
            tokens_in = _tokens(len(json.dumps(_without_pictures(self.payload), ensure_ascii=False, default=str)))
        return (tokens_in or self.tokens_in,
                tokens_out or self.tokens_out or _tokens(max(self.chars, _written(reply))))


class _Meter:
    def __init__(self, fn):
        self.fn = fn
        self.round: Optional[_Round] = None


def bind(fn: Callable[[int, int], str]) -> contextvars.Token:
    """`fn(tokens_in, tokens_out)` records a round and returns why the turn must stop, or ""."""
    return _METER.set(_Meter(fn))


def reset(token: contextvars.Token) -> None:
    """Take the meter off, after noting a round that did not end."""
    try:
        _settle(_METER.get())
    finally:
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


def begin(payload: dict) -> str:
    """A round with this request starts. Returns why it must not, when the one before broke and used the limit up."""
    meter = _METER.get()
    if meter is None:
        return ""
    stop = _settle(meter)
    meter.round = _Round(payload)
    return stop


def _open() -> Optional[_Round]:
    meter = _METER.get()
    return meter.round if meter is not None else None


def sending() -> None:
    """The request goes out now: from here on it may be billed."""
    rnd = _open()
    if rnd is not None:
        rnd.sent_before, rnd.sent = rnd.sent, True


def refused() -> None:
    """The last send cost nothing: the provider refused it, or was never reached."""
    rnd = _open()
    if rnd is not None:
        rnd.sent = rnd.sent_before


def failed() -> None:
    """The provider reported an error of its own inside the reply. Before any output or usage that is a refusal; after
    some, the round was paid for."""
    rnd = _open()
    if rnd is not None and not (rnd.chars or rnd.tokens_in or rnd.tokens_out):
        refused()


def received(piece) -> None:
    """A streamed piece of the reply."""
    rnd = _open()
    if rnd is not None:
        rnd.chars += _written(piece)


def seen(tokens_in, tokens_out) -> None:
    """Usage numbers that came before the round's end; None or 0 for one not told yet."""
    rnd = _open()
    if rnd is not None:
        rnd.tokens_in, rnd.tokens_out = tokens_in or rnd.tokens_in, tokens_out or rnd.tokens_out


def _settle(meter: Optional[_Meter]) -> str:
    """Note the round left open, if its request went out."""
    if meter is None or meter.round is None:
        return ""
    rnd, meter.round = meter.round, None
    return _ask(meter, lambda: rnd.tokens(0, 0)) if rnd.sent else ""


def note(tokens_in: int, tokens_out: int, reply=None) -> str:
    """A round ended: the reason to stop after it, or "". A number the provider did not give is estimated, the output
    from `reply` when nothing was streamed. A meter that fails stops the turn: nothing says the limit still holds."""
    meter = _METER.get()
    if meter is None:
        return ""
    rnd, meter.round = meter.round, None
    return _ask(meter, lambda: rnd.tokens(tokens_in, tokens_out, reply) if rnd and rnd.sent else (tokens_in, tokens_out))


def _ask(meter: _Meter, tokens: Callable[[], tuple]) -> str:
    try:
        return meter.fn(*tokens()) or ""
    except Exception as e:
        print(f"[round meter] {type(e).__name__}: {e}", file=sys.stderr)
        return localefmt.chu("Chưa kiểm được hạn mức.", "The limit could not be checked.")
