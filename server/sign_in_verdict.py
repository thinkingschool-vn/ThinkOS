"""A sign-in check made by the Rust server, held against the settings Python reads itself.

Contract: docs/dev/rust/dot-2-dac-ta.md, section 2.4. Python never has to believe the verdict: it counts only when the
account settings, the password and the code it was made for are the ones at hand here (three digests), and only when it
says yes. For a no Python checks again, so a refused sign-in takes the time it always took, and the form does not tell
which name is the owner's by answering faster.

Nothing here reads a file on import: thinkos_bridge.py loads this module before main.py has read .env.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Optional

import totp

SCOPE_KEY = "thinkos.sign_in"
VERSION = 1
MAX_BYTES = 4096
_DIGEST = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class Verdict:
    auth: str = field(repr=False)              # digests: one of them is a fast hash of the password
    password_sha256: str = field(repr=False)
    code_sha256: str = field(repr=False)
    password_ok: bool
    totp_step: Optional[int]   # the time step of the matching 6-digit code


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _is_digest(value) -> bool:
    return isinstance(value, str) and _DIGEST.fullmatch(value) is not None


def parse(raw: bytes) -> Optional[Verdict]:
    """The header as a Verdict, None when anything about it is odd."""
    if len(raw) > MAX_BYTES:
        return None
    try:
        said = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not isinstance(said, dict) or type(said.get("v")) is not int or said["v"] != VERSION:
        return None
    digests = [said.get(name) for name in ("auth", "password_sha256", "code_sha256")]
    ok, step = said.get("password_ok"), said.get("totp_step")
    if not all(map(_is_digest, digests)) or type(ok) is not bool:
        return None
    if step is not None and (type(step) is not int or step < 0):
        return None
    return Verdict(*digests, password_ok=ok, totp_step=step)


def _or(value, default):
    return default if value is None else value


def auth_digest(cfg: dict) -> Optional[str]:
    """Digest of everything a sign-in is checked against. None when a value is missing or has another type."""
    auth = cfg.get("auth")
    second = _or(auth.get("totp"), {}) if isinstance(auth, dict) else None
    if not isinstance(second, dict):
        return None
    codes = _or(second.get("recovery"), [])
    if not isinstance(codes, list) or not all(isinstance(one, dict) for one in codes):
        return None
    pairs = [(one.get("hash"), one.get("salt")) for one in codes]
    needed = [auth.get("password_hash"), auth.get("salt"), *(value for pair in pairs for value in pair)]
    secret = _or(second.get("secret"), "")
    if not all(isinstance(value, str) and value for value in needed) or not isinstance(secret, str):
        return None
    return _digest("\n".join([auth["password_hash"], auth["salt"], "1" if second.get("enabled") else "0", secret,
                              *(f"{stored}:{salt}" for stored, salt in pairs)]))


def confirmed(verdict: Optional[Verdict], cfg: dict, password: str, code: str) -> Optional[Verdict]:
    """`verdict` when it says the password is right and was made for exactly this sign-in, else None."""
    if verdict is None or not verdict.password_ok or not password.strip():   # blank never counts, as in config
        return None
    try:
        here = (auth_digest(cfg), _digest(password), _digest(code))
    except UnicodeEncodeError:   # a lone surrogate from the form
        return None
    return verdict if here == (verdict.auth, verdict.password_sha256, verdict.code_sha256) else None


def fresh_step(verdict: Optional[Verdict], last_step: int) -> Optional[int]:
    """The time step to spend, None when it was used before or is not about now.

    A step far in the future would be stored as the last one used and lock the owner out of every code until then."""
    if verdict is None or verdict.totp_step is None or verdict.totp_step <= last_step:
        return None
    away = verdict.totp_step - totp.buoc_hien_tai()
    # One step more into the past than totp.kiem allows: the clock can tick between the two servers.
    return verdict.totp_step if -totp.CUA_SO - 1 <= away <= totp.CUA_SO else None
