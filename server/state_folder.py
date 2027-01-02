"""JAVIS_STATE_DIR that is only in .env (docs/dev/rust/dot-6-dac-ta.md, section 6).

main.py loads .env after server_lock.py and config.py have picked their folder, so such an install kept its settings in
server/ and its chats in the folder of .env. `settle()` runs before them:

- no data in server/ yet: the folder of .env is used for everything;
- data in server/: nothing changes, and one line names both folders. Nothing is moved.

The updater of a release before this one hands on what its server had loaded from .env, so there the variable is set and
still means "only in .env".
"""
from __future__ import annotations

import datetime
import json
import os
import sys
from pathlib import Path

import env_file

NAME = "JAVIS_STATE_DIR"
DEFAULT = Path(__file__).parent
# What a ThinkOS that has run leaves in its state folder. None of it is in git.
DATA = ("settings.json", ".secret_key", ".accounts.json", "*.db", "*.sqlite3")

UPDATE_WITHIN_S = 2 * 60 * 60

_settled = False


def has_data(folder: Path) -> bool:
    return any(next(folder.glob(pattern), None) is not None for pattern in DATA)


def settle(quiet: bool = False) -> None:
    """Run before anything imports config. Every call after the first does nothing."""
    global _settled
    if _settled:
        return
    _settled = True
    given = os.environ.get(NAME)
    if given is not None and not _older_update_runs():
        return
    wanted = env_file.read().get(NAME)
    if not wanted or given is not None and not _same(given, wanted):
        return
    os.environ.pop(NAME, None)
    same = _same(wanted, DEFAULT)
    if same or not has_data(DEFAULT):
        os.environ[NAME] = wanted
    elif not quiet:
        print(_both(os.path.abspath(wanted)), file=sys.stderr, flush=True)


def _same(one, other) -> bool:
    return os.path.normcase(os.path.abspath(one)) == os.path.normcase(os.path.abspath(other))


def _older_update_runs() -> bool:
    """server/ holds the record of an update that a server of an older release has just begun. It wrote that into the folder
    it used for its settings, so these are in server/, whatever its updater hands on. Releases that know this module
    also write `locked`."""
    try:
        state = json.loads((DEFAULT / "update_state.json").read_text(encoding="utf-8"))
        age = datetime.datetime.now() - datetime.datetime.fromisoformat(state["started_at"])
        return (state["phase"] == "preparing" and not state.get("result") and "locked" not in state
                and abs(age.total_seconds()) < UPDATE_WITHIN_S)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _both(wanted: str) -> str:
    return (f"[state-folder] {NAME} trong .env là {wanted}, nhưng {DEFAULT} đã có dữ liệu. ThinkOS dùng cả hai thư mục "
            f"như trước và không chuyển gì. / {NAME} in .env is {wanted}, but {DEFAULT} already holds data. ThinkOS uses "
            "both folders as before and moves nothing.")
