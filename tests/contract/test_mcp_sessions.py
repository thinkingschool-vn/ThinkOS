"""The MCP sessions in the Rust server do what the ones of mcp_client.py do (docs/dev/rust/dot-4-dac-ta.md, section 5).

Without THINKOS_CONTRACT_SERVER_CMD only those of Python are looked at. What happens is played by mcp_sessions.py."""
from __future__ import annotations

import os

import pytest

import mcp_sessions

RUST = bool(os.environ.get("THINKOS_CONTRACT_SERVER_CMD", "").strip())
needs_rust = pytest.mark.skipif(not RUST, reason="needs the line to Rust: set THINKOS_CONTRACT_SERVER_CMD")
BOTH = ("stdio", "http")


@pytest.fixture(scope="module")
def report() -> dict:
    return mcp_sessions.run()


def _numbers() -> str:
    big = "123456789012345678901234567890123456789012345"
    return f"[{big},18446744073709551616,-9223372036854775809,0.1,1e+22"


EXPECTED = {
    "stop_and_go_on-stdio": {"said": "quick", "in time": True, "called": ["slow", "quick"]},
    "stop_and_go_on-http": {"said": "quick", "in time": True, "called": ["slow", "quick"]},
    "stop_twice-stdio": {"at the stop": ["slow", "send"], "later": ["slow", "send"]},
    "stop_twice-http": {"at the stop": ["slow", "send"], "later": ["slow", "send"]},
    "one_session-http": {"sessions": 1, "used": ["s1"]},
    "pings-http": {"alive": "pings", "silent": True},
    "numbers-stdio": _numbers(),
    "numbers-http": _numbers(),
    "refused_greeting-stdio": [{"name": "t"}],
    "left_while_idle-stdio": {"alive": False, "remembered": None, "next": "t"},
    "sticky_cookie-http": "t in s1",
    "decimal_ids-stdio": ["t", ["t"]],
    "decimal_ids-http": ["café", ["t"]],
    "long_number-stdio": {"refused": True, "slow": "slow", "after": "t", "called": ["slow", "long_number", "t"]},
    "long_number-http": {"refused": True, "slow": "slow", "after": "t", "called": ["slow", "long_number", "t"]},
    "last_word-stdio": "last_word",
    "charset-http": "café in s1",
    "close_during_a_call-stdio": {"alive after close_now": 0},
}


@pytest.mark.parametrize("side", ["python", pytest.param("rust", marks=needs_rust)])
@pytest.mark.parametrize("name", EXPECTED)
def test_both_sides_do_the_same(report, name, side):
    assert report[side][name] == EXPECTED[name]


@needs_rust
@pytest.mark.parametrize("kind", BOTH)
def test_the_last_check_is_in_rust(report, kind):
    """Python lets this call pass: it takes a level it does not know for full."""
    assert report["python"][f"unknown_level-{kind}"] == {"refused": False, "called": ["read_it"]}
    assert report["rust"][f"unknown_level-{kind}"] == {"refused": True, "called": []}


@needs_rust
@pytest.mark.parametrize("kind", BOTH)
def test_a_gate_with_a_missing_field_refuses_one_call(report, kind):
    assert report["rust"][f"incomplete_gate-{kind}"] == {
        "refused": True, "goes on": True, "called": ["slow"], "same session": True}


@needs_rust
@pytest.mark.parametrize("kind", BOTH)
def test_what_is_too_deep_fails_at_once_and_alone(report, kind):
    """Rust reads 128 levels, Python more. It says so instead of losing the session or waiting for the time limit."""
    seen = report["rust"][f"too_deep-{kind}"]
    assert (seen["not sent"], seen["after"]) == (True, "t")
    assert seen["called"] == (["t", "deep"] if kind == "stdio" else ["t"])
    assert seen["answered"] is (True if kind == "stdio" else None)


@needs_rust
@pytest.mark.parametrize("kind", BOTH)
def test_arguments_that_rust_would_change_are_not_sent(report, kind):
    """Python sends them as they are. What the owner approved must be what goes out."""
    assert report["python"][f"private_key-{kind}"]["called"] == ["t", "odd", "odd", "text"]
    assert report["rust"][f"private_key-{kind}"] == {
        "not sent": [True, True], "text": "text", "called": ["t", "text"], "same session": True}


@pytest.mark.skipif(os.name != "nt", reason="Windows hands handles down")
@pytest.mark.parametrize("side", ["python", pytest.param("rust", marks=needs_rust)])
def test_a_server_gets_no_open_file_of_ours(report, side):
    assert report[side]["files-stdio"] == []
