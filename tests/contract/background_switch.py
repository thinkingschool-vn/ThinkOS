"""Which behaviour of docs/dev/rust/dot-5-dac-ta.md the server under test must have.

WAVE_5_MERGED is the one switch. False: a test of new behaviour runs all the same and may fail (xfail), and a test that
needs the clock line is skipped when the server has none. True: nothing of that is allowed any more. Whoever merges the
last part sets it to True; `test_the_switch_is_on_when_everything_is_there` fails until that is done."""
from __future__ import annotations

import os

import pytest

WAVE_5_MERGED = True

REQUIRED = WAVE_5_MERGED or os.environ.get("THINKOS_WAVE_5", "").strip() == "1"
RUST = bool(os.environ.get("THINKOS_CONTRACT_SERVER_CMD", "").strip())
_PARTS = os.environ.get("THINKOS_RUST_ENGINE", "").strip().lower() or "api,mcp,jobs"
# Rust is meant to keep the time of reminders and loops. Whether it does is asked from the server: `has_clock`.
CLOCK = RUST and "jobs" in {part.strip() for part in _PARTS.split(",")}

new_behaviour = pytest.mark.xfail(not REQUIRED, reason="comes with wave 5: see background_switch.py",
                                  raises=AssertionError, strict=False)


def has_clock(world) -> bool:
    return (world.root / "state" / "firings.sqlite3").exists()


def has_lock(world) -> bool:
    return (world.root / "state" / "server.lock").exists()


def need_clock(found: bool) -> None:
    """Skip where Rust is not meant to keep the time. Fail where it is meant to and does not."""
    if not CLOCK:
        pytest.skip("only with a Rust server that keeps the time: THINKOS_CONTRACT_SERVER_CMD, part `jobs`")
    if not found and not REQUIRED:
        pytest.skip("this Rust server does not keep the time yet: see background_switch.py")
    assert found, "the Rust server must keep the time of background work (firings.sqlite3), and does not"
