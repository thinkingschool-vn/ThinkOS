"""What a server and `updater.py --rollback` make of the record an update left (server/update_state.py)."""
import os
import sys
import tempfile

from _paths import ROOT, SERVER  # noqa: F401

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="thinkos-cut-test-")

import pytest  # noqa: E402

import file_lock  # noqa: E402
import update_state as us  # noqa: E402

CUT = {"locked": True, "result": None, "old_version": "1.0.0", "old_sha": "a", "error": None}


def settle(current, **state):
    us.STATE_FILE.unlink(missing_ok=True)
    us.LOCK_FILE.touch()
    us.write_state({**CUT, **state})
    return us.settle_interrupted(current, "now", lambda vi, en: en), us.read_state()


def test_the_new_version_runs_after_all():
    done, state = settle("2.0.0", phase="health_check")
    assert done and (state["phase"], state["result"]) == ("done", "success")


@pytest.mark.parametrize("phase", ["preparing", "pulling", "rolling_back"])
def test_the_old_version_still_runs(phase):
    done, state = settle("1.0.0", phase=phase)
    assert done and state["result"] == "error" and "Press Update" in state["error"] and state["phase"] not in us.ACTIVE


def test_new_code_whose_libraries_may_be_missing():
    done, state = settle("2.0.0", phase="installing")
    assert done and "--rollback" in state["error"]


@pytest.mark.parametrize("state", [{"phase": "done"}, {"phase": "pulling", "result": "error"},
                                   {"phase": "health_check", "locked": False}])     # the last: an updater from before
def test_nothing_to_end(state):
    assert settle("2.0.0", **state)[0] is False


def test_an_updater_that_still_works_is_left_alone(monkeypatch):
    monkeypatch.setattr(file_lock, "take", lambda path: file_lock.Got(file_lock.BUSY))
    assert settle("2.0.0", phase="health_check")[0] is False


@pytest.mark.parametrize("state, head, target", [
    ({"result": "success", "phase": "done", "old_sha": "a"}, "b", "a"),
    ({"result": "rolled_back", "phase": "done", "old_sha": "b", "kept_sha": "a"}, "b", "a"),
    ({"result": "pull_failed", "phase": "error", "old_sha": "b"}, "b", ""),
    ({"result": None, "phase": "pulling", "old_sha": "b", "kept_sha": "a"}, "b", "b"),      # cut short: repair it
    ({"result": "error", "phase": "error", "old_sha": "b", "merging": "c", "kept_sha": "a"}, "b", "b"),    # half merged
    ({"result": "error", "phase": "error", "old_sha": "b", "stash": "c"}, "b", "b"),
    ({}, "b", "")])
def test_where_a_rollback_goes(state, head, target):
    assert us.rollback_target(state, head)[0] == target


@pytest.mark.parametrize("state, target", [
    ({"phase": "preparing", "old_sha": "a"}, "a"),                                    # the button has just been pressed
    ({"phase": "preparing", "old_sha": "b", "kept_sha": "a"}, "a"),                   # after an update that was undone
    ({"phase": "error", "old_sha": "b", "merging": "c", "kept_sha": "a"}, "a"),       # cut short, and put right since
    ({"phase": "done", "old_sha": "b"}, "")])
def test_what_an_update_from_b_keeps_for_later(state, target):
    assert us.version_before(state, "b")[0] == target


def test_the_port_is_the_one_of_the_last_start():
    us.record_boot_version("1.0.0", port="7999")
    us.record_boot_version("1.0.0")                 # the updater, which does not know it
    assert us.read_state()["port"] == "7999"
    us.record_boot_version("1.0.0", port="")        # a start without the line that named it
    assert us.read_state()["port"] == ""


def test_an_update_of_an_older_release_that_kept_its_record_elsewhere_is_ended():
    """JAVIS_STATE_DIR only in .env: its updater writes into that folder, and the page would wait here."""
    us.STATE_FILE.write_text('{"phase": "preparing", "result": null, "old_version": "1.0.0", "old_sha": "a"}', "utf-8")
    assert us.settle_interrupted("1.0.0", "now", lambda vi, en: en) is False      # not yet, or undone
    assert us.settle_interrupted("2.0.0", "now", lambda vi, en: en) is True
    assert (us.read_state()["result"], us.read_state()["old_sha"]) == ("success", "a")


def test_the_record_is_never_half_written(monkeypatch):
    """A rollback and a repair have nothing else to go by."""
    us.write_state({"old_sha": "a"})

    def power_cut(source, target):
        raise OSError("gone")
    monkeypatch.setattr(us.replace_file, "replace", power_cut)
    us.write_state({"old_sha": "b"})
    assert us.read_state()["old_sha"] == "a"
    assert [path.name for path in us.STATE_DIR.glob("update_state*")] == ["update_state.json"]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
