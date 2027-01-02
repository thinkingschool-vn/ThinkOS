"""Did an assistant start this turn by itself, with nobody asking.

Kept out of turn_context.py on purpose: that file is pinned by the native qualification evidence
(improvement_claude.PROFILE_SOURCES), so any change to it switches improvement trials off on existing installs.
"""
from __future__ import annotations

from typing import Optional


def self_woken(turn: Optional[dict]) -> bool:
    """True for an assistant's own wake (pulse), and for the turn of a job such a turn made. The host stamps those jobs
    (`self_woken`: Kanban metadata, reminder, loop) and carries the stamp into the turn they start, which stamps what it
    makes in turn. A job without the stamp counts as the owner's."""
    return bool(turn) and (turn.get("kenh") == "pulse" or bool(turn.get("self_woken")))
