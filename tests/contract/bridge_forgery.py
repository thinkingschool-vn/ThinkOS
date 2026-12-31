"""The private headers between the Rust server and the Python one, as somebody outside would forge them.

The format is in docs/dev/rust/dot-2-dac-ta.md, sections 2.2 and 2.4."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

KEY = "x-thinkos-key"
PEER = "x-thinkos-peer"
SIGN_IN = "x-thinkos-sign-in"
MADE_UP_KEY = "0123456789abcdef" * 4


def stored_auth(state_dir: Path) -> dict:
    return json.loads((state_dir / "settings.json").read_text(encoding="utf-8"))["auth"]


def verdict(auth: dict, password: str, code: str = "", *, password_ok: bool = True, totp_secret: str = "",
            totp_step: int | None = None, recovery: str | None = None) -> str:
    """A verdict whose three digests are all right, so that only the missing key gives it away."""
    totp = auth.get("totp") or {}
    lines = [auth["password_hash"], auth["salt"], "1" if totp.get("enabled") else "0", totp_secret]
    lines += [f"{entry['hash']}:{entry['salt']}" for entry in totp.get("recovery") or []]
    return json.dumps({"v": 1, "auth": _sha256("\n".join(lines)), "password_sha256": _sha256(password),
                       "code_sha256": _sha256(code), "password_ok": password_ok, "totp_step": totp_step,
                       "recovery": recovery}, separators=(",", ":"))


def forged_headers(sign_in: str) -> dict:
    return {KEY: MADE_UP_KEY, PEER: "127.0.0.1 50000", SIGN_IN: sign_in}


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
