"""The one store and the one provider of this process, and what they do when the core says something is gone.

The core runs plugin.py again for every brain it loads plugins for; this module is imported once.

A deletion the core reports counts at once, even when the register cannot be written then (Store.hold). Not covered: a
brain deleted while the plugin is off or, after such a failed write, before a restart. Its grants stay, and a brain made
later under the same name is open to them. Grants on a brain that is merely missing are never dropped for that: its
drive may just not be mounted."""
import sys
import threading
from typing import Callable, Mapping, Optional

from . import provider
from .grants import account_key
from .known import OWNER
from .sign_ins import SignIns
from .store import FILE_NAME, Store, Unreadable

_lock = threading.Lock()
_live: dict = {}        # data folder -> Live


class Live:
    def __init__(self, folder, accounts, listing: Callable[[], list]):
        self.store = Store(folder / FILE_NAME)
        self.acting = threading.Lock()      # one action of people.py at a time
        self.leaving: set = set()           # who is being let go right now: nobody gives them anything meanwhile
        self.sign_ins = SignIns(listing)
        self._accounts = accounts
        self.provider = provider.make(self.store, accounts, self.sign_ins)

    # The three below are called by the core, maybe from a worker thread. The two about something gone never raise.

    def brain_deleted(self, name: str) -> None:
        """A brain made later under this name is a new one: no grant may carry over to it."""
        self._clean(f"the grants on the deleted brain {name}", lambda doc: _without_brain(doc, name))

    def ai_account_added(self, holder: str, *_about) -> None:
        """A new sign-in is shared with nobody until the owner says so. One that ends after its person was locked or
        left is refused by raising, which makes the core remove it again."""
        self.sign_ins.forget()
        if holder != OWNER and (self._accounts.get(holder) or {}).get("status") != self._accounts.ACTIVE:
            raise PermissionError(f"the account {holder} is not open")

    def ai_account_removed(self, provider_id: str, account: str, added_at: Optional[float] = None) -> None:
        self.sign_ins.forget()
        self._clean(f"the grants on the removed AI account {provider_id}|{account}",
                    lambda doc: _without_account(doc, provider_id, account, added_at))

    def _clean(self, what: str, edit: Callable[[Mapping], dict]) -> None:
        try:
            if self._is_done(edit):     # nothing points there: no new revision, no copy used up
                return
            self.store.hold(edit)
            self.store.change(lambda doc: doc)
        except Exception as e:  # noqa: BLE001 - it counts already, only the file is behind
            print(f"[thinkos-business] refused from now on, but not written yet: {what}: {type(e).__name__}: {e}",
                  file=sys.stderr)

    def _is_done(self, edit: Callable[[Mapping], dict]) -> bool:
        try:
            now = self.store.read()
        except Unreadable:
            return False                # what it holds is not known: the edit waits for the file to be repaired
        return edit(now) == now


def of(ctx) -> Live:
    folder = ctx.data_dir
    with _lock:
        if str(folder) not in _live:
            _live[str(folder)] = Live(folder, ctx.accounts(), ctx.ai_accounts)
        return _live[str(folder)]


def _each_grants(doc: Mapping, edit: Callable[[Mapping], Mapping]) -> dict:
    """The register with `edit` applied to the grants of every person and team. Malformed rows stay as they are."""
    def row(value):
        if not isinstance(value, Mapping) or not isinstance(value.get("grants"), Mapping):
            return value
        return {**value, "grants": edit(value["grants"])}
    return {**doc, **{part: {key: row(value) for key, value in doc[part].items()} for part in ("people", "teams")}}


def _without_brain(doc: Mapping, name: str) -> dict:
    def edit(given):
        brains = given.get("brains")
        if not isinstance(brains, Mapping) or name not in brains:
            return given
        return {**given, "brains": {brain: level for brain, level in brains.items() if brain != name}}
    return {**_each_grants(doc, edit), "company_brain": "" if doc["company_brain"] == name else doc["company_brain"]}


def _without_account(doc: Mapping, provider_id: str, account: str, added_at: Optional[float]) -> dict:
    """`added_at` None: the core kept no stamp of the sign-in, so every grant on that account goes."""
    def points_there(row) -> bool:
        key = account_key(row)
        return key is not None and key[:2] == (provider_id, account) and added_at in (None, key[2])

    def edit(given):
        rows = given.get("ai_accounts")
        if not isinstance(rows, (list, tuple)) or not any(map(points_there, rows)):
            return given
        return {**given, "ai_accounts": [row for row in rows if not points_there(row)]}
    return _each_grants(doc, edit)
