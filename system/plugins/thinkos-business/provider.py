"""The answers to the core's permission questions (server/access.py).

Only an exact True (or, for the daily limit, a number) opens something. Everything not listed here, every person
without a record and every question while the register cannot be read is a no. An answer costs a look at the register's
view in memory and at the core's account record, and nothing goes to the network. One question may cost more, now and
then: the first one about a person's own sign-in after a change reads the core's list of AI accounts, which stamps
accounts that have no stamp yet in settings.json (sign_ins.py keeps what it read)."""
import sys
import threading
from typing import Callable, Mapping, Optional

from . import grants, pages, team_chat
from .sign_ins import CARDS, SignIns
from .store import Store, Unreadable

# The newer kinds the core asks only a provider that declares them.
KINDS = ["background", "spend", "agent", "ai_account", "model_limit", "team_chat"]

# The plugin's own pages and routes, under this address, and who may open them.
ROOT = "/ext/thinkos-business"
EVERYONE_PATHS = frozenset({pages.EVERYONE_FILE, "api/ai", "api/ai-remove"})
MANAGER_PATHS = frozenset({"", *pages.FILES, "api/state", "api/invite", "api/invite-again", "api/lock", "api/unlock",
                           "api/activity", "api/activity-team"})


class _People:
    """Who has what right now. What was worked out is kept as long as the register's view is the same object."""

    def __init__(self, store: Store, accounts):
        self._store, self._accounts = store, accounts
        self._kept: tuple = (None, {})          # (the view, {(user id, since): Effective}), replaced as one
        self._broken = False
        self._broken_lock = threading.Lock()

    def view(self) -> Optional[Mapping]:
        """The register as it is now, None while it cannot be read."""
        try:
            view, why = self._store.read(), ""
        except Unreadable as e:
            view, why = None, str(e)
        if bool(why) != self._broken:
            with self._broken_lock:
                starts, self._broken = bool(why) and not self._broken, bool(why)
            if starts:
                print(f"[thinkos-business] the register cannot be read, every account but the owner's is refused: "
                      f"{why}", file=sys.stderr)
        return view

    def find(self, user_id, view: Optional[Mapping]) -> tuple:
        """(what the person has by this view, when their account was made). NOBODY without a record, for a locked account
        and while the register cannot be read."""
        account = self._accounts.get(user_id) if view is not None and isinstance(user_id, str) else None
        if not account or account["status"] != self._accounts.ACTIVE:
            return grants.NOBODY, 0.0
        since = account["created"]
        if self._kept[0] is not view:
            self._kept = (view, {})
        kept_view, known = self._kept
        if kept_view is not view:               # another thread moved on to a newer register meanwhile
            return grants.effective(view, user_id, since), since
        if (user_id, since) not in known:
            known[user_id, since] = grants.effective(view, user_id, since)
        return known[user_id, since], since


def _word(q: Mapping, field: str) -> str:
    """One field of a question as text, "" for anything else."""
    value = q.get(field)
    return value if isinstance(value, str) else ""


def _covers(levels: tuple, granted: str, asked: str) -> bool:
    return granted in levels and asked in levels and levels.index(granted) >= levels.index(asked)


def _plugin_path(person: grants.Effective, path: str) -> bool:
    """The exact addresses only: no other spelling of one is accepted, whatever the router would make of it."""
    if path == ROOT:
        path = ROOT + "/"
    if not path.startswith(ROOT + "/"):
        return False
    rest = path[len(ROOT) + 1:]
    return rest in EVERYONE_PATHS or (person.role == grants.MANAGER and rest in MANAGER_PATHS)


def _ai_account(person: grants.Effective, since: float, q: Mapping) -> bool:
    action, provider, holder = _word(q, "action"), _word(q, "provider"), _word(q, "holder")
    if provider in grants.NEVER_SHARED:
        return False
    if action == "add":
        return provider in CARDS
    if action != "use":
        return False
    exact = grants.account_key({"provider": provider, "account": q.get("account"), "added_at": q.get("added_at")})
    if exact is None:
        return False
    if holder == q.get("user_id"):
        return exact[2] >= since        # an older sign-in was made by an earlier account of the same id
    return holder == "owner" and exact in person.ai_accounts


def _model(person: grants.Effective, since: float, q: Mapping, sign_ins: Optional[SignIns]) -> bool:
    provider, model = _word(q, "provider"), q.get("model")
    if not isinstance(model, str):
        return False                    # "" is a question of its own: every model of the card
    if provider in person.models:
        # An account of the owner's is open to them here. Its list, if any, also holds for a plan of their own on this
        # card: the question does not say which account will pay for the turn.
        names = person.models[provider]
        return names is None or model in names
    return sign_ins is not None and sign_ins.holds(q["user_id"], provider, since)


def _member(person: grants.Effective, since: float, q: Mapping, sign_ins: Optional[SignIns]) -> bool:
    kind, brain = _word(q, "kind"), _word(q, "brain")
    if kind in ("route", "socket"):
        return True
    if kind in ("brain", "brain_write"):
        return _covers(grants.BRAIN_LEVELS, person.brains.get(brain, ""), "view" if kind == "brain" else "edit")
    if kind == "connection":
        granted = person.connections.get(_word(q, "connection"), "")
        return _covers(grants.CONNECTION_LEVELS, granted, _word(q, "level"))
    if kind == "model":
        return _model(person, since, q, sign_ins)
    if kind == "ai_account":
        return _ai_account(person, since, q)
    if kind == "agent":
        return q.get("what") == "agent" and q.get("action") == "use" and brain in person.brains
    if kind == "background":
        return _covers(grants.BACKGROUND_LEVELS, person.background, _word(q, "level"))
    if kind == "channel":
        return _word(q, "channel") in person.channels
    return False


def make(store: Store, accounts, sign_ins: Optional[SignIns] = None) -> Callable[[dict], object]:
    """The provider for `ctx.register_permission_provider`. `accounts`: the core's account store. `sign_ins`: who has
    a plan of their own on which card; without it nobody is taken to have one."""
    people = _People(store, accounts)

    def answer(question: dict) -> object:
        need, kind = question.get("need"), question.get("kind")
        if need == "member" and kind == "model_limit":
            # A limit, not a right: a no would lift it, so it is a yes for everyone, also while the register cannot be
            # read.
            return True
        view = people.view()
        person, since = people.find(question.get("user_id"), view)
        if need == "member" and kind == "team_chat":
            return view is not None and team_chat.answer(view, person, question, accounts)
        if need == "member" and kind == "spend":
            return True if person.spend_usd is None else person.spend_usd
        if not person.role:
            return False
        if need == "plugin":
            return kind == "route" and _plugin_path(person, _word(question, "path"))
        return need == "member" and _member(person, since, question, sign_ins)

    return answer
