"""Which AI cards a person signed in to with a plan of their own.

The register does not know this, the core does (`ctx.ai_accounts()`), and its list reads the settings and each sign-in
from disk. So the list is read once and kept until the core says an account was signed in or removed (`forget`).
Whether a login still works is not looked at: the core says nothing when one lapses or is renewed, and checks it itself
before every turn."""
import time
from typing import Callable, Optional

# The cards a person may sign in to themselves: the plans with a sign-in of their own per person.
CARDS = ("anthropic-cli", "openai-oauth", "grok-cli")
EMPTY_FOR_S = 5.0       # the core gives [] on an error too, so an empty list is asked for again after this long


class SignIns:
    def __init__(self, listing: Callable[[], list]):
        self._listing = listing
        self._kept: Optional[tuple] = None      # ({(holder, provider): newest added_at}, when to ask again or None)
        self._changes = 0

    def forget(self) -> None:
        self._changes += 1
        self._kept = None

    def holds(self, user_id: str, provider: str, since: float) -> bool:
        """Did this person, whose account was made at `since`, sign in to this card. An older sign-in was made by an
        earlier account of the same id."""
        return provider in CARDS and self._newest().get((user_id, provider), 0) >= since > 0

    def _newest(self) -> dict:
        kept = self._kept
        if kept is not None and (kept[1] is None or time.monotonic() < kept[1]):
            return kept[0]
        # No lock: the list takes the core's settings lock, and a thread holding that one may be asking here.
        changes, rows = self._changes, self._listing()
        newest: dict = {}
        for row in rows:
            key = row["holder"], row["provider"]
            newest[key] = max(newest.get(key, 0), row["added_at"])
        if changes == self._changes:
            self._kept = newest, None if rows else time.monotonic() + EMPTY_FOR_S
        return newest
