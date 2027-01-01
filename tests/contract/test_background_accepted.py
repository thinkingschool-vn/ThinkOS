"""Work starts by itself only in brains that the owner of this server has (docs/dev/rust/dot-5-dac-ta.md, section 2). The
same tests run against Python alone and against THINKOS_CONTRACT_SERVER_CMD."""
from __future__ import annotations

import os
import sys

import pytest

import background_accepted as accepted
from background_plays import Plays

pytestmark = pytest.mark.skipif(bool(os.environ.get("THINKOS_CONTRACT_BASE_URL", "").strip()),
                                reason="starts servers of its own: use THINKOS_CONTRACT_SERVER_CMD")
WAITS = len(accepted.WAYS)


@pytest.fixture(scope="module")
def play(request):
    """Everything that the chosen tests need begins at once."""
    chosen = {item.originalname for item in request.session.items if item.module is request.module}
    begun = Plays(*((getattr(accepted, name.removeprefix("test_")),) for name in sorted(chosen)))
    yield begun
    begun.close()


def test_copied_by_hand(play):
    """Nothing starts, whatever page is opened or switch is moved. The bell says it once. The click starts it all."""
    assert play(accepted.copied_by_hand) == {
        "waits": {"Chép tay": WAITS}, "the switch says so": [False, True], "ran before the click": [], "told": 1,
        "ran after a restart": [], "broke after the click": [], "waits then": {}, "told in all": 1}


def test_run_by_hand(play):
    assert play(accepted.run_by_hand) == {"ran": True, "still waits": True}


def test_updated(play):
    assert play(accepted.updated) == {"ran before": [], "broke": [], "loop is named": 1, "later ran": [], "waits": {"Đến sau": WAITS}}


def test_new_install(play):
    assert play(accepted.new_install) == {"broke": [], "ran": [], "waits": {"Mang sang": WAITS}}


def test_deleted_and_copied_again(play):
    assert play(accepted.deleted_and_copied_again) == {"ran": [], "waits": {"Trở lại": WAITS}}


def test_second_server(play):
    assert play(accepted.second_server) == {"ran by itself": 0, "broke after the click": []}


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
