"""Background work from outside: reminders, scripts and loops of a real server (docs/dev/rust/dot-5-dac-ta.md, section 8,
gate 5). The same tests run against Python alone and against THINKOS_CONTRACT_SERVER_CMD.

    THINKOS_CRASH_RUNS=200 THINKOS_CRASH_SEED=7 python -m pytest tests/contract/test_background_work.py -k random"""
from __future__ import annotations

import os

import pytest

import background_pairs as pairs
import background_plays as plays
import background_turns as turns
from background_crash import MOMENTS, random_cuts
from background_evidence import differences
from background_switch import CLOCK, REQUIRED, RUST, WAVE_5_MERGED, has_clock, need_clock, new_behaviour
from background_world import BackgroundWorld

pytestmark = pytest.mark.skipif(bool(os.environ.get("THINKOS_CONTRACT_BASE_URL", "").strip()),
                                reason="starts servers of its own: use THINKOS_CONTRACT_SERVER_CMD")
RUNS, SEED = int(os.environ.get("THINKOS_CRASH_RUNS") or 0), int(os.environ.get("THINKOS_CRASH_SEED") or 1)
SIDES = ("python", "rust")
CUTS = [(way, moment) for way, moments in MOMENTS.items() for moment in moments]
# A loop that is cut repeats what it did, and its report is lost when the server ends right after the file is written.
NEW_CUTS = {("loop", moment) for moment in MOMENTS["loop"] if moment not in ("first", "after inbox.json")}
JOBS = ("lich", "huy", "dung", "nhac", "nhac-lap", "viec", "kich-ban", "vong", "viec-lap", "viec-doc", "viec-loi",
        "viec-im", "kich-ban-im", "kich-ban-loi", "vong-doc", "vong-sai")


@pytest.fixture(scope="module")
def play(request):
    """Everything that the chosen tests need begins at once."""
    chosen = {item.originalname for item in request.session.items if item.module is request.module}
    ahead = {
        # The longest first.
        "test_only_one_side_is_killed": [(plays.part_killed, who) for who in SIDES] if CLOCK else [],
        "test_a_cut_run": [(plays.cuts, group) for group in range(plays.CUTS_IN_GROUPS)],
        "test_one_state_folder": [(pairs.one_state_folder,)], "test_one_brains_folder": [(pairs.one_brains_folder,)],
        "test_a_second_server_gives_up": [(pairs.waits_then_leaves,)],
        "test_a_mistake_is_seen": [(plays.mistakes,)], "test_a_mistake_is_seen_after_a_cut": [(plays.mistakes_after_a_cut,)],
        "test_punctual": [(plays.punctual,)], "test_same_as_python": [(plays.same_work_on_python,)] if RUST else [],
        "test_each_job": [(plays.same_work,)], "test_cut_again_and_again": [(plays.cut_again_and_again,)],
        "test_broken_files": [(pairs.broken_files,)], "test_cancelled_while_it_waits": [(pairs.cancelled_while_it_waits,)],
        "test_a_loop_made_again": [(turns.loop_made_again,)], "test_records_by_hand": [(turns.records_by_hand,)],
        "test_the_line_closes": [(turns.line_closed,)] if CLOCK else [], "test_half_written": [(turns.half_written,)],
        "test_paused_while_it_runs": [(turns.paused_while_it_runs,)], "test_stopped_gently": [(turns.stopped_gently,)],
        "test_the_ai_ends_with_the_server": [(turns.ai_ends_with_the_server,)],
        "test_told_by_the_next_server": [(pairs.told_by_the_next_server,)] if CLOCK else [],
    }
    begun = plays.Plays(*(one for name in ahead if name in chosen for one in ahead[name]))
    yield begun
    begun.close()


# ---- nothing goes wrong

@pytest.mark.parametrize("name", JOBS)
def test_each_job(play, name):
    """Runs once, reports once, is filed."""
    assert not play(plays.same_work)["one"][name]["problems"]


@pytest.mark.parametrize("name", JOBS)
def test_the_comparison_is_steady(play, name):
    """The same work in another brain of the same server tells the same story."""
    seen = play(plays.same_work)
    assert not differences(seen["one"][name]["story"], seen["other"][name]["story"])


@pytest.mark.skipif(not RUST, reason="compares a Rust server with Python alone: THINKOS_CONTRACT_SERVER_CMD")
@pytest.mark.parametrize("name", JOBS)
def test_same_as_python(play, name):
    """The same reports, files, requests to the AI and calls of the tool."""
    python, rust = play(plays.same_work_on_python)["one"][name], play(plays.same_work)["one"][name]
    assert not differences(python["story"], rust["story"])


def test_rust_keeps_the_time(play):
    """All other tests would pass just as well if the server quietly left the time to Python."""
    need_clock(play(plays.same_work)["clock"])


def test_the_switch_is_on_when_everything_is_there(play):
    seen = play(plays.same_work)
    everything = seen["lock"] and seen["clock"]
    assert WAVE_5_MERGED or not everything, "set WAVE_5_MERGED in background_switch.py to True"


# ---- the tests see mistakes

@pytest.mark.parametrize("name", [name for name in plays.MISTAKES if name not in plays.ONLY_AFTER_A_CUT])
def test_a_mistake_is_seen(play, name):
    sets = play(plays.mistakes)
    good, wrong = sets["none"], sets[name]
    assert not [job for job in good.values() if job["problems"]]
    assert any(wrong[job]["problems"] or differences(good[job]["story"], wrong[job]["story"]) for job in good)


def test_no_mistake_is_seen_where_there_is_none(play):
    """Each mistake touches the reminders or the loop of its brain; the others tell the story of the good brain."""
    sets = play(plays.mistakes)
    untouched = [("two turns", "nhac"), ("two turns", "vong"), ("two script runs", "viec"), ("uncounted round", "viec")]
    for name, job in untouched:
        assert not differences(sets["none"][job]["story"], sets[name][job]["story"]), (name, job)


@pytest.mark.parametrize("name", plays.ONLY_AFTER_A_CUT)
def test_a_mistake_is_seen_after_a_cut(play, name):
    assert play(plays.mistakes_after_a_cut)[name]


# ---- a server that ends in the middle

@pytest.mark.parametrize("way, moment", [pytest.param(*cut, marks=new_behaviour if cut in NEW_CUTS else ()) for cut in CUTS])
def test_a_cut_run(play, way, moment):
    """No work is lost, no report and no call of the tool comes twice."""
    assert not play(plays.cuts, CUTS.index((way, moment)) % plays.CUTS_IN_GROUPS)[way, moment]


@pytest.mark.skipif(not CLOCK, reason="needs the clock line of a Rust server")
@pytest.mark.parametrize("who", SIDES)
def test_only_one_side_is_killed(play, who):
    seen = dict(play(plays.part_killed, who))
    need_clock(seen.pop("clock"))
    assert not {cut: broke for cut, broke in seen.items() if broke}


def test_cut_again_and_again(play):
    """Three attempts, then one report that it was given up. Python alone has no count: it begins every time."""
    seen = play(plays.cut_again_and_again)
    if not CLOCK:
        assert seen["seen"]["turns"] == 5 and seen["seen"]["bell"] == 1 and not seen["seen"]["still due"]
        return
    need_clock(seen["clock"])
    assert (seen["seen"]["turns"], seen["seen"]["bell"], seen["seen"]["still due"]) == (3, 1, False)


@pytest.mark.skipif(not RUNS, reason="long: THINKOS_CRASH_RUNS=<number>, THINKOS_CRASH_SEED=<number>")
def test_random_cuts():
    with BackgroundWorld() as world:
        if CLOCK:
            need_clock(has_clock(world))
        broke = [(name, what) for name, what in random_cuts(world, world.new_brain("Não"), RUNS, SEED) if what]
    if not REQUIRED:        # what the named cuts of a loop already show
        broke = [(name, what) for name, what in broke if ": loop," not in name]
    assert not broke


# ---- two servers

@new_behaviour
def test_one_state_folder(play):
    seen = play(pairs.one_state_folder)
    assert (seen["lock"], seen["both served"], seen["broke"], seen["takes over"]) == (True, False, [], True)


@new_behaviour
def test_a_second_server_gives_up(play):
    """After a minute, with the exit code of server_lock.py and one line that says why. Behind Rust too."""
    seen = play(pairs.waits_then_leaves)
    assert seen["lock"] and seen["left"] == 75 and 50 < seen["after"] < 90
    assert seen["said"].count("[server-lock]") == 1, seen["said"]


@new_behaviour
def test_one_brains_folder(play):
    seen = play(pairs.one_brains_folder)
    assert (seen["lock"], seen["broke"], seen["takes over"]) == (True, [], True)


@pytest.mark.skipif(not CLOCK, reason="needs the ledger of a Rust server")
def test_told_by_the_next_server(play):
    """A run that was cut may be done again there. Its report still comes once."""
    seen = play(pairs.told_by_the_next_server)
    need_clock(seen["clock"])
    assert seen == {"clock": True, "second told": True, "first tells": 0, "turns": 2, "reports": 1}


# ---- time

def test_punctual(play):
    """Python looks every 30 s and then goes through all of its steps. Rust asks every 5 s whatever Python does."""
    seen = play(plays.punctual)
    at_rest, busy = (10, 10) if CLOCK and (seen["clock"] or REQUIRED) else (45, 65)
    assert 0 <= seen["at rest"] < at_rest and 0 <= seen["busy"] < busy


# ---- repairs

@new_behaviour
def test_cancelled_while_it_waits(play):
    assert play(pairs.cancelled_while_it_waits) == {"cancelled": True, "turns": 0, "tool": 0}


@new_behaviour
def test_broken_files(play):
    """Kept beside, told once each, and no loop takes the lost file for a reason to run."""
    assert play(pairs.broken_files) == {"kept": [True, True], "told": [1, 1], "loops began": [0, 0]}


def test_a_loop_made_again(play):
    """It shares the name of the old loop and nothing else."""
    assert play(turns.loop_made_again) == {"paused": True, "forgotten": True, "turns": 1, "told": 1, "failures": 0,
                                           "rounds": 1}


def test_records_by_hand(play):
    """What can be read runs, what cannot is named once in the log, and nothing stops the rest."""
    assert play(turns.records_by_hand) == {"same brain": [], "other brain": [], "by hand": ["done", "done", "pending"],
                                           "log lines": 1}


@pytest.mark.skipif(not CLOCK, reason="needs the clock line of a Rust server")
def test_the_line_closes(play):
    """Python opens another one. What runs meanwhile was not cut short."""
    seen = play(turns.line_closed)
    need_clock(seen["clock"])
    assert seen == {"clock": True, "others": [], "turns meanwhile": 1, "broke": []}


def test_half_written(play):
    assert play(turns.half_written) == {"broke": [], "put aside": 0}


def test_paused_while_it_runs(play):
    assert play(turns.paused_while_it_runs) == {
        ended: {"status": "done", "new turns": 1, "new reports": 1} for ended in ("stopped", "failed")}


def test_stopped_gently(play):
    """The run that was going on is done again, and is not reported as a failure."""
    assert play(turns.stopped_gently) == {"task": [], "loop": [], "script": []}


def test_the_ai_ends_with_the_server(play):
    """A signal to the whole process group ends the AI as well. That is a cut, not a failure of the work."""
    assert play(turns.ai_ends_with_the_server) == {"task": [], "loop": [], "kanban spec": [], "kanban first": []}
