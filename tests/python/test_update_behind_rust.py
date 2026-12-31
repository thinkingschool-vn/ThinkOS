"""Behind the Rust server the app does not update itself: the updater would stop and start the wrong process.

    python tests/run.py update_behind_rust      (no network)
"""
from _paths import ROOT  # noqa: F401

import asyncio
import json
import os
import sys
import tempfile

if "main" not in sys.modules:   # run as a script, pytest imports this file a second time
    os.environ["THINKOS_BEHIND_RUST"] = "1"   # as thinkos_bridge.py does before it loads the app
os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="thinkos-update-test-")

import pytest  # noqa: E402

import main  # noqa: E402


@pytest.fixture
def started(monkeypatch):
    """What the update would have started."""
    calls = []
    monkeypatch.setattr(main.release_channel, "configured", lambda: True)
    monkeypatch.setattr(main, "_write_update_state", lambda state: calls.append(state))

    async def latest(_current):
        raise RuntimeError("went on with the update")
    monkeypatch.setattr(main, "_latest_remote_version", latest)
    return calls


def test_what_the_bridge_said_is_heard_and_not_passed_on():
    assert main._BEHIND_RUST is True and "THINKOS_BEHIND_RUST" not in os.environ


@pytest.mark.parametrize("mode", ["windows", "native"])
def test_it_is_refused_before_anything_happens(monkeypatch, started, mode):
    monkeypatch.setattr(main, "_BEHIND_RUST", True)
    monkeypatch.setattr(main, "_deploy_mode", lambda: mode)
    answer = asyncio.run(main._update_core())
    assert answer.status_code == 409 and not started
    said = json.loads(answer.body)
    assert said["ok"] is False and said["error"] and said["manual"]


@pytest.mark.parametrize("behind, mode", [(False, "windows"), (True, "docker")])
def test_otherwise_it_goes_on(monkeypatch, started, behind, mode):
    monkeypatch.setattr(main, "_BEHIND_RUST", behind)
    monkeypatch.setattr(main, "_deploy_mode", lambda: mode)
    with pytest.raises(RuntimeError, match="went on"):
        asyncio.run(main._update_core())
    assert started


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
