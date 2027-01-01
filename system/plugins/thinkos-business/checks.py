"""What a request may ask for, checked as a whole before anything is written. Each function gives the clean value or
raises Refused; nothing here writes or knows who is asking."""
import math
import re
import time
import unicodedata
from collections.abc import Mapping
from typing import Iterable, Optional

import identity

from .errors import Refused
from .grants import (BACKGROUND_LEVELS, BRAIN_LEVELS, CHANNELS, CONNECTION_LEVELS, MANAGER, MEMBER, NEVER_SHARED,
                     RESERVED_TEAM_IDS, account_key)
from .known import OWNER, Known
from .store import UNLIMITED

MAX_NAME = 60
MAX_LIMIT_USD = 10_000
MAX_MODEL_NAME = 200
MAX_TEAM_ID = 40
JOINERS = "\u200c\u200d"
JOINING_SCRIPTS = ("ARABIC", "SYRIAC", "NKO", "MONGOLIAN", "DEVANAGARI", "BENGALI", "GURMUKHI", "GUJARATI", "ORIYA", "TAMIL",
                   "TELUGU", "KANNADA", "MALAYALAM", "SINHALA", "KHMER", "MYANMAR", "TIBETAN")
BLANK_LETTERS = "\u115f\u1160\u3164\uffa0\u2800"      # letters and signs by category, but nothing to see
GRANT_KEYS = ("brains", "connections", "ai_accounts", "models", "background", "channels")


def only_fields(body: Mapping, allowed: Iterable[str]) -> None:
    for field in body:
        if field not in allowed:
            raise Refused("unknown_field", field=field)


def person_id(value) -> str:
    if not isinstance(value, str) or not value or identity.clean_user_id(value) != value:
        raise Refused("bad_id")
    return value


def name(value) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not text or len(text) > MAX_NAME or any(map(_hidden, text, " " + text, text[1:] + " ")):
        raise Refused("bad_name")
    return text


def _hidden(char: str, before: str, after: str) -> bool:
    """A character that does not show, or that turns the direction of the words around it: with one a name can look
    like another. A joiner between two letters of a script that writes with them belongs to the name."""
    if char in JOINERS:
        return not (_joins(before) and _joins(after))
    return char in BLANK_LETTERS or unicodedata.category(char) in ("Cc", "Cf", "Cs", "Zl", "Zp")


def _joins(char: str) -> bool:
    return unicodedata.category(char)[0] in "LM" and unicodedata.name(char, "").startswith(JOINING_SCRIPTS)


def role(value) -> str:
    if value not in (MANAGER, MEMBER):
        raise Refused("bad_role")
    return value


def team_ids(value, teams: Mapping) -> list:
    """Each id once, all of teams that exist."""
    if not isinstance(value, list) or not all(isinstance(t, str) and t in teams for t in value):
        raise Refused("unknown_team")
    return list(dict.fromkeys(value))


def new_team_id(text: str, taken: Iterable[str]) -> str:
    """ASCII words of the name joined by hyphens, with a number when that id is taken or reserved."""
    plain = unicodedata.normalize("NFKD", text.replace("đ", "d").replace("Đ", "D")).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:MAX_TEAM_ID - 5].strip("-") or "team"
    used, candidate, number = {*taken, *RESERVED_TEAM_IDS}, base, 2
    while candidate in used:
        candidate, number = f"{base}-{number}", number + 1
    return candidate


def limit(value, may_be_empty: bool = True):
    """USD a day, UNLIMITED, or None (the next level decides) where that is allowed."""
    if value is None and may_be_empty:
        return None
    if isinstance(value, str) and value == UNLIMITED:
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= MAX_LIMIT_USD \
            or not math.isfinite(value):
        raise Refused("bad_limit")
    return value


# ---- rights ----

def grants(value, stored: Mapping, known: Known, confirmed: bool) -> tuple:
    """(the grants of one place as they are kept, the personal plans newly shared there as "provider|account").

    `stored`: what the place has now. Something that no longer exists may stay as it was and is never newly given; a
    connection that is gone is dropped."""
    if not isinstance(value, dict):
        raise Refused("bad_grants", field="grants")
    only_fields(value, GRANT_KEYS)
    accounts, plans = _accounts(value.get("ai_accounts", []), _items(stored.get("ai_accounts")), known, confirmed)
    clean = {
        "brains": _brains(value.get("brains", {}), _map(stored.get("brains")), known),
        "connections": _connections(value.get("connections", {}), _map(stored.get("connections")), known),
        "ai_accounts": accounts,
        "models": _models(value.get("models", {}), {a["provider"] for a in accounts}, _map(stored.get("models"))),
        "background": _background(value.get("background")),
        "channels": _channels(value.get("channels", [])),
    }
    return {key: item for key, item in clean.items() if item}, plans


def _map(value) -> Mapping:
    return value if isinstance(value, Mapping) else {}


def _items(value) -> tuple:
    return tuple(value) if isinstance(value, (list, tuple)) else ()


def _levels(value, field: str, levels: tuple) -> dict:
    if not isinstance(value, dict) or not all(isinstance(level, str) and level in levels for level in value.values()):
        raise Refused("bad_grants", field=field)
    return value


def _brains(value, stored: Mapping, known: Known) -> dict:
    for brain, level in _levels(value, "brains", BRAIN_LEVELS).items():
        if brain not in known.brains and stored.get(brain) != level:
            raise Refused("unknown_brain", name=brain)
    return dict(value)


def _connections(value, stored: Mapping, known: Known) -> dict:
    kept = {}
    for connection, level in _levels(value, "connections", CONNECTION_LEVELS).items():
        exists = connection in known.connection_labels
        if connection in known.connections or (exists and stored.get(connection) == level):
            kept[connection] = level
        elif exists or connection not in stored:
            raise Refused("unknown_connection", name=connection)
    return kept


def _accounts(value, stored: tuple, known: Known, confirmed: bool) -> tuple:
    if not isinstance(value, list):
        raise Refused("bad_grants", field="ai_accounts")
    before = {account_key(row): row for row in stored}
    rows, plans = {}, []
    for item in value:
        if not isinstance(item, dict):
            raise Refused("bad_grants", field="ai_accounts")
        only_fields(item, ("provider", "account", "added_at"))
        if item.get("provider") in NEVER_SHARED:
            raise Refused("unknown_ai_account", name=item["provider"])
        key = account_key(item)
        if key is None:
            raise Refused("bad_grants", field="ai_accounts")
        if key in before:
            rows[key] = {**before[key]}
            continue
        if key not in known.ai_accounts:
            raise Refused("unknown_ai_account", name="|".join(key[:2]))
        rows[key] = {"provider": key[0], "account": key[1], "added_at": item["added_at"]}
        if known.ai_accounts[key]["kind"] == "plan":
            if not confirmed:
                raise Refused("plan_needs_confirm", extra={"provider": key[0], "account": key[1]})
            rows[key] = {**rows[key], "by": OWNER, "at": time.time()}
            plans.append("|".join(key[:2]))
    return list(rows.values()), plans


def _models(value, providers: set, stored: Mapping) -> dict:
    if not isinstance(value, dict):
        raise Refused("bad_grants", field="models")
    kept = {}
    for provider, names in value.items():
        if not isinstance(names, list) or not names or not all(
                isinstance(n, str) and n.strip() == n and 0 < len(n) <= MAX_MODEL_NAME for n in names):
            raise Refused("bad_grants", field="models")
        if provider in providers:
            kept[provider] = list(dict.fromkeys(names))
        elif provider not in stored:        # left from an account that was removed: dropped
            raise Refused("models_without_account", name=provider)
    return kept


def _background(value) -> Optional[str]:
    if value is None or (isinstance(value, str) and value in ("", *BACKGROUND_LEVELS)):
        return value or None
    raise Refused("bad_grants", field="background")


def _channels(value) -> list:
    if not isinstance(value, list) or not all(isinstance(c, str) and c in CHANNELS for c in value):
        raise Refused("bad_grants", field="channels")
    return list(dict.fromkeys(value))
