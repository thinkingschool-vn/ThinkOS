"""Says where two outcomes of the same case differ, and nothing about why."""
from __future__ import annotations

import json
import re

# Which of these a cut connection ends in depends on the moment and the system, also between two runs of Python. What
# stands in brackets after the name is the text of an HTTP library.
_NETWORK = "ReadError|RemoteProtocolError|ConnectError|WriteError|CloseError"
_PROBLEM = re.compile(
    r"^(?P<who>.{1,40}? (?:lỗi|error): )(?P<kind>\w+)(?:(?:\(| <- ).*?)?(?P<retried> \((?:đã thử lại \d+ lần|retried \d+ times)\).*)?$",
    re.DOTALL)
_MADE_UP_ID = re.compile(r"call_[0-9a-f]{12}")
_LONE_SURROGATE = re.compile("[\ud800-\udfff]")
_FIELDS = ("events", "requests", "calls", "wire", "told", "remembered", "usage_reports", "savings", "hung_up")
JITTER = 1.3        # engine.py adds up to 30 percent to a pause
LATE_S = 3.0        # a busy machine

# Differences that are wanted or come from a flaw of Python. `Case.known` names one; the other side must then end well.
KNOWN = {
    "arguments as an object": "Python ends the turn with a TypeError when an answer that is not streamed gives the "
                              "arguments as an object and not as text",
    "line separators": "httpx also ends a line at U+2028, so Python loses the piece of text that holds one",
    "early answer": "outside Windows httpx gives up on a request it cannot finish sending, without reading the answer that "
                    "is there, and Python sends it again",
}


def _tidy(text: str, ids: dict) -> str:
    """U+FFFD for half a character (the line cannot carry it), and the same made up id for the same call."""
    text = _LONE_SURROGATE.sub("\ufffd", text)
    return _MADE_UP_ID.sub(lambda match: ids.setdefault(match[0], f"<made up id {len(ids) + 1}>"), text)


def _walk(value, ids: dict):
    if isinstance(value, str):
        return _tidy(value, ids)
    if isinstance(value, dict):
        return {_tidy(k, ids) if isinstance(k, str) else k: _walk(v, ids) for k, v in value.items()}
    return [_walk(item, ids) for item in value] if isinstance(value, (list, tuple)) else value


def _problem(event: dict) -> dict:
    found = _PROBLEM.match(event["content"]) if event.get("type") == "error" else None
    if not found:
        return event
    kind = "<network>" if re.fullmatch(_NETWORK, found["kind"]) else found["kind"]
    return {**event, "content": found["who"] + kind + (found["retried"] or "")}


def _numbered(reports: list) -> list:
    """The reports for the usage ledger with their random ids counted instead."""
    seen = {}
    return [{**r, "event_id": seen.setdefault(r.get("event_id"), len(seen) + 1)} for r in reports]


def comparable(outcome) -> dict:
    ids = {}
    plain = {name: getattr(outcome, name) for name in _FIELDS}
    plain["events"] = [_problem(event) for event in plain["events"]]
    plain["usage_reports"] = _numbered(plain["usage_reports"])
    return {name: _walk(plain[name], ids) for name in ("requests", *(f for f in _FIELDS if f != "requests"))}


def first_difference(ours, theirs, where: str = "") -> str | None:
    """Strict: 1 is not 1.0 and not True. The order of keys is left to `key_order`."""
    if type(ours) is not type(theirs):
        return f"{where}: {_show(ours)} instead of {_show(theirs)}"
    if isinstance(ours, dict):
        for key in [*theirs, *(k for k in ours if k not in theirs)]:
            if key not in ours or key not in theirs:
                side = ("missing", theirs) if key not in ours else ("extra", ours)
                return f"{where}.{key}: {side[0]}, {_show(side[1][key])}"
            found = first_difference(ours[key], theirs[key], f"{where}.{key}")
            if found:
                return found
        return None
    if isinstance(ours, list):
        for at, (a, b) in enumerate(zip(ours, theirs)):
            found = first_difference(a, b, f"{where}[{at}]")
            if found:
                return found
        if len(ours) != len(theirs):
            rest = ours[len(theirs):] or theirs[len(ours):]
            return f"{where}: {len(ours)} items instead of {len(theirs)}, the first too many or missing: {_show(rest[0])}"
        return None
    if isinstance(ours, float):     # NaN is NaN, and -0.0 is not 0.0
        return None if repr(ours) == repr(theirs) else f"{where}: {ours!r} instead of {theirs!r}"
    if ours != theirs:
        return f"{where}: {_show_text(ours, theirs) if isinstance(ours, str) else f'{ours!r} instead of {theirs!r}'}"
    return None


def _show(value) -> str:
    text = json.dumps(value, ensure_ascii=False, default=repr)
    return text if len(text) < 200 else f"{text[:200]}... ({len(text)})"


def _show_text(ours: str, theirs: str) -> str:
    at = next((i for i, (a, b) in enumerate(zip(ours, theirs)) if a != b), min(len(ours), len(theirs)))
    start = max(0, at - 40)
    return f"at character {at} of {len(ours)}/{len(theirs)}: {ours[start:at + 60]!r} instead of {theirs[start:at + 60]!r}"


def differences(ours, theirs) -> list:
    """Both are an Outcome, `theirs` that of Python."""
    a, b = comparable(ours), comparable(theirs)
    return [found for name in a if (found := first_difference(a[name], b[name], name))]


def key_order(ours, theirs) -> str | None:
    """The first object whose keys come in another order. Models read a schema from the top, and a provider's cache
    compares the beginning of a request."""
    def orders(value, where):
        if isinstance(value, dict):
            yield where, list(value)
            for key, item in value.items():
                yield from orders(item, f"{where}.{key}")
        elif isinstance(value, list):
            for at, item in enumerate(value):
                yield from orders(item, f"{where}[{at}]")

    def parts(outcome):
        # The order of the request's own fields means nothing: what a model gets to see starts below them.
        for at, (_path, _headers, body) in enumerate(comparable(outcome)["requests"]):
            for name in ("messages", "tools"):
                yield from orders((body or {}).get(name), f"requests[{at}].{name}")
        yield from orders(outcome.calls, "calls")

    for (where, a), (_, b) in zip(parts(ours), parts(theirs)):
        if a != b:
            return f"{where}: keys {a} instead of {b}"
    return None


def wrong_pauses(ours, theirs, scale: float) -> list:
    """Python wrote its pauses down instead of waiting. The other side really waits, `scale` times as long, except for
    the pauses that Python makes around it (`thu_lai_khi_tam_thoi`), which are in its own list."""
    found, around = [], {after for after, _seconds in ours.waits}
    for after, seconds in theirs.waits:
        if after in around or not 0 < after <= len(ours.gaps):
            continue        # without a further request nothing shows how long it waited
        gap, least, most = ours.gaps[after - 1], seconds / JITTER * scale, seconds * JITTER * scale + LATE_S
        if not least * 0.9 <= gap <= most:
            found.append(f"pause before request {after + 1}: {gap:.2f} s, expected {least:.2f} to {most:.2f} s")
    return found


def unexpected_end(ours, known: str = "") -> str | None:
    """For a case in KNOWN: the other side must do better than Python, not merely differ."""
    if known == "early answer":
        if len(ours.requests) != 1:
            return f"an early answer must be read the first time, not after {len(ours.requests)} requests"
        told = any(event["type"] == "limit_exceeded" for event in ours.events)
        return None if told else "an early answer must say which limit it was"
    bad = [event for event in ours.events if event["type"] in ("raised", "error")]
    return f"a known difference must end well: {_show(bad[0])}" if bad else None
