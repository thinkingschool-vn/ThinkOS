"""Kanban jobs in the proof of gate 5 (docs/dev/rust/dot-5-dac-ta.md, section 8): a job with a tool call, cut at every
moment, and two servers at once. And a few cuts at random moments of everything that runs in the background, in every
run of the tests. The long random run is in background_kanban.py and test_background_work.py."""
from __future__ import annotations

import os

import pytest

import background_kanban as kanban
from background_plays import Plays
from background_switch import RUST

pytestmark = pytest.mark.skipif(bool(os.environ.get("THINKOS_CONTRACT_BASE_URL", "").strip()),
                                reason="starts servers of its own: use THINKOS_CONTRACT_SERVER_CMD")
ONE_SIDE = [(who, kanban.ONE_SIDE[half::2]) for who in ("python", "rust") for half in (0, 1)]
RANDOM = [(seed, 2) for seed in (11, 12, 13, 14)]       # (seed, cuts), each on a server of its own


@pytest.fixture(scope="module")
def play(request):
    """Everything that the chosen tests need begins at once."""
    chosen = {item.originalname for item in request.session.items if item.module is request.module}
    ahead = {
        "test_random_moments": [(kanban.few_random_cuts, *one) for one in RANDOM],
        "test_a_cut_job": [(kanban.cuts, group) for group in range(kanban.GROUPS)],
        "test_only_one_side_is_killed": [(kanban.part_killed, *one) for one in ONE_SIDE] if RUST else [],
        "test_one_state_folder": [(kanban.one_state_folder,)], "test_one_brains_folder": [(kanban.one_brains_folder,)],
        "test_a_job": [(kanban.undisturbed,)],
    }
    begun = Plays(*(one for name in ahead if name in chosen for one in ahead[name]))
    yield begun
    begun.close()


def test_a_job(play):
    """The way it goes when nothing happens: prepared, one call of the tool, checked, one report."""
    assert play(kanban.undisturbed) == {"broke": [], "status": "done", "tool": 1,
                                        "stages": ["spec", "first", "last", "check"]}


@pytest.mark.parametrize("moment", kanban.MOMENTS)
def test_a_cut_job(play, moment):
    """Not lost, no report twice, and never a second call of the tool."""
    assert not play(kanban.cuts, kanban.MOMENTS.index(moment) % kanban.GROUPS)[moment]


@pytest.mark.skipif(not RUST, reason="needs a Rust server: THINKOS_CONTRACT_SERVER_CMD")
@pytest.mark.parametrize("who, moments", ONE_SIDE)
def test_only_one_side_is_killed(play, who, moments):
    seen = play(kanban.part_killed, who, moments)
    assert seen and not {moment: broke for moment, broke in seen.items() if broke}


def test_one_state_folder(play):
    assert play(kanban.one_state_folder) == {"broke": [], "status": "done"}


def test_one_brains_folder(play):
    assert play(kanban.one_brains_folder) == {"broke": [], "ends": ["done", "done"]}


@pytest.mark.parametrize("seed, runs", RANDOM)
def test_random_moments(play, seed, runs):
    seen = play(kanban.few_random_cuts, seed, runs)
    assert len(seen) == runs and not {name: broke for name, broke in seen.items() if broke}
