"""The tool loops in Rust do what the ones in engine.py do (docs/dev/rust/dot-4-dac-ta.md, sections 4 and 8).

Without THINKOS_CONTRACT_SERVER_CMD the loops of Python are compared with themselves, and with copies that are wrong on
purpose: that is the proof that the comparison is steady and sees mistakes. More turns: see engine_parity.py, or
THINKOS_PARITY_RANDOM=2000 THINKOS_PARITY_SEED=7.
"""
from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

import engine_compare as compare
import engine_parity
from engine_named_cases import named_cases
from engine_variants import VARIANTS

RUST = bool(os.environ.get("THINKOS_CONTRACT_SERVER_CMD", "").strip())
LINE_OFF = os.environ.get("THINKOS_RUST_ENGINE", "").strip().lower() in ("0", "off", "false", "no")
RANDOM = int(os.environ.get("THINKOS_PARITY_RANDOM") or engine_parity.DEFAULT_RANDOM)
SEED = int(os.environ.get("THINKOS_PARITY_SEED") or engine_parity.DEFAULT_SEED)
NAMES = [case.name for case in named_cases()]


def _report(*arguments) -> dict:
    report = engine_parity.run(*arguments, "--random", str(RANDOM), "--seed", str(SEED))
    return {result["case"]: result for result in report["results"]}


@pytest.fixture(scope="module")
def report() -> dict:
    """Rust against Python when a Rust server is named, otherwise Python against Python."""
    if RUST and LINE_OFF:
        pytest.skip("THINKOS_RUST_ENGINE switches the loops in Rust off")
    return _report("--with", "rust" if RUST else "python")


@pytest.fixture(scope="module")
def variants() -> dict:
    return _report("--with", "variants")


def _said(result: dict) -> str:
    return "\n" + "\n".join(result["differences"])


@pytest.mark.parametrize("name", NAMES)
def test_a_named_turn(report, name):
    assert not report[name]["differences"], _said(report[name])


def test_random_turns(report):
    wrong = [result for name, result in report.items() if name.startswith("random ") and result["differences"]]
    assert len([name for name in report if name.startswith("random ")]) == RANDOM
    assert not wrong, "".join(f"\n{result['case']}{_said(result)}" for result in wrong[:20])


def test_keys_keep_their_order(report):
    wrong = [f"{name}: {result['key_order']}" for name, result in report.items() if result["key_order"]]
    assert not wrong, f"{len(wrong)} turns, such as " + "\n".join(wrong[:3])


@pytest.mark.skipif(not RUST, reason="needs the line to Rust: set THINKOS_CONTRACT_SERVER_CMD")
def test_a_line_that_breaks_ends_the_turn_once(report):
    result = report[engine_parity.LINE_BROKEN]
    assert not result["differences"], _said(result)


@pytest.mark.parametrize("name", VARIANTS)
def test_an_engine_that_is_wrong_on_purpose_is_noticed(variants, name):
    assert not variants[name]["differences"], variants[name]["differences"]


# ---- the comparison itself

def _outcome(**fields) -> SimpleNamespace:
    empty = dict(events=[], requests=[], calls=[], wire=[], told=[], remembered={}, usage_reports=[], savings=[], hung_up=[], waits=[],
                 gaps=[])
    return SimpleNamespace(**{**empty, **fields})


@pytest.mark.parametrize("ours, theirs", [(1, 1.0), (1, True), (None, 0), (0.0, -0.0), (float("nan"), 1.0), ({"a": None}, {}), (["a"], ["a", "b"]), ("ế", "ê")])
def test_values_that_python_calls_equal_or_near_are_not(ours, theirs):
    assert compare.first_difference({"x": ours}, {"x": theirs})
    assert compare.first_difference({"x": ours}, {"x": ours}) is None


def _error(text: str) -> dict:
    return compare.comparable(_outcome(events=[{"type": "error", "content": text}]))["events"][0]["content"]


def test_the_name_of_an_http_library_is_no_difference_but_the_kind_of_problem_is():
    read = _error("Gemini lỗi: ReadError(a (b)) <- OSError(c) (đã thử lại 3 lần) - mạng")
    assert read == _error("Gemini lỗi: RemoteProtocolError(x) (đã thử lại 3 lần) - mạng")
    assert read == _error("Gemini lỗi: ReadError <- ConnectionResetError([WinError 64]) (đã thử lại 3 lần) - mạng")
    assert read != _error("Gemini lỗi: ReadTimeout (đã thử lại 3 lần) - mạng")
    assert read != _error("Gemini lỗi: ReadError")
    assert _error("Gemini 400: bad (x)") == "Gemini 400: bad (x)"


def test_half_an_emoji_equals_the_replacement_character():
    assert _error("a\ud83d") == _error("a\ufffd") != _error("a")


def test_the_order_of_keys_counts_where_a_model_sees_it():
    def sent(tools, **more):
        return _outcome(requests=[["/p", {}, {"tools": tools, **more}]])
    assert compare.key_order(sent([{"a": 1, "b": 2}]), sent([{"b": 2, "a": 1}]))
    assert compare.key_order(sent([], model=1, x=2), _outcome(requests=[["/p", {}, {"x": 2, "model": 1, "tools": []}]])) is None


def test_a_pause_that_is_too_short_is_seen():
    python = _outcome(waits=[(1, 1.2)])
    assert compare.wrong_pauses(_outcome(gaps=[0.1]), python, 1)
    assert not compare.wrong_pauses(_outcome(gaps=[1.0]), python, 1)
    assert not compare.wrong_pauses(_outcome(gaps=[0.1], waits=[(1, 1.1)]), python, 1)
    assert not compare.wrong_pauses(_outcome(gaps=[0.1]), python, 0.1)
