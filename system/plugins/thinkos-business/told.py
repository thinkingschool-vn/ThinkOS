"""Staff are told what the owner and the managers see about their use of AI, before any number of theirs is shown.

Somebody invited reads it on the invite page (ctx.set_invite_note) and is marked when they come in (dates.came_in).
Everybody else gets one notice in their bell, here. The mark is written for one person at a time, right after that
person was told: a stop in between tells them twice, never not at all."""
import sys
import threading
import time
from collections.abc import Mapping
from typing import Optional

import access
import accounts as core_accounts
import inbox
import lang_registry
import user_prefs

from . import dates, rules
from .store import Unreadable

VI = ("Chủ và quản lý team của bạn thấy bạn dùng AI và kết nối nào, bao nhiêu, và lần dùng gần nhất, kể cả việc "
      "cho team khác. Quản lý không thấy nội dung chat riêng.")
EN = ("The owner and the managers of your team see which AI and connections you use, how much, and when you last did, "
      "work for other teams included. Managers do not see what you write in private chats.")
TITLE = {"vi": "Ai thấy việc bạn dùng AI", "en": "Who sees how you use AI"}
REQUEST_S = 2.0     # how long a request tells people; whoever is left is told by the next one


def is_told(record: Optional[Mapping]) -> bool:
    return bool((record or {}).get(dates.TOLD))


def why_not(record: Optional[Mapping], account: Mapping) -> str:
    """Why this person was not told. "": they were, or there is nothing to tell, as they never came in or have no record
    here and so no rights. "locked": they are locked or being let go, and are told when they are open again. "failed":
    they should have been by now and were not, so the next tell_all tries again."""
    if record is None or is_told(record) or not rules.joined(record, account):
        return ""
    return "locked" if account["status"] != core_accounts.ACTIVE or rules.LEAVING in record else "failed"


def start(live, ctx) -> None:
    """Put the sentence on the invite page, and tell the people from before in a thread of its own, once each time the
    plugin is turned on. The core registers the plugin again for every brain; that starts nothing more. Turned off in a
    way that runs no on_unload (plugins_host._settle_provider) and on again: nothing starts here, and the tell_all before
    any number is shown does it."""
    ctx.set_invite_note(VI, EN)

    def turned_off() -> None:
        live.told_at_start = False
    ctx.on_unload(turned_off)
    if not live.told_at_start:
        live.told_at_start = True
        threading.Thread(target=tell_all, args=(live, ctx, None), name="thinkos-business-told", daemon=True).start()


def tell_all(live, ctx, limit_s: Optional[float] = REQUEST_S) -> None:
    """Tell everybody who came in and was not told yet, for at most about `limit_s` seconds (None: until done). Never
    raises. Call it in a worker thread, and not from inside an action (it waits for the one that runs)."""
    ends = None if limit_s is None else time.monotonic() + limit_s
    failed: set = set()
    try:
        while _answers(ctx):        # asked again for each person: the plugin may be turned off meanwhile
            left = -1 if ends is None else ends - time.monotonic()
            if (ends is not None and left <= 0) or not live.acting.acquire(timeout=left):
                return
            try:
                if not _tell_next(live, ctx, failed):
                    return
            finally:
                live.acting.release()
    except Unreadable:
        pass                        # provider.py has said it
    except Exception as e:  # noqa: BLE001 - whoever is left is told next time
        print(f"[thinkos-business] telling staff what is seen about them: {type(e).__name__}", file=sys.stderr)


def _answers(ctx) -> bool:
    """Does this plugin answer the permission questions now."""
    return access.provider_active() and access.provider_name() == ctx.slug


def _tell_next(live, ctx, failed: set) -> bool:
    """Tell one person. False when nobody is left. `failed`: who could not be told in this pass. Nobody is told while an
    earlier mark cannot be written: that raises."""
    if live.told_unwritten:
        _write(live)
    accounts, view = ctx.accounts(), live.store.read()
    for account in accounts.listed():
        uid, record = account["id"], rules.record_of(view, account)
        if why_not(record, account) != "failed" or uid in failed or uid in live.leaving:
            continue
        news = dates.came_in(record, account, ctx.slug)
        if dates.TOLD not in news:
            # Who came in was written down without that mark, but they have read the sentence on the invite page.
            if account["invite_note"] != ctx.slug and not _notify(ctx, accounts, uid):
                failed.add(uid)
                return True
            news = {**news, dates.TOLD: dates.now()}
        live.told_unwritten[uid, account["created"]] = news
        _write(live)
        return True
    return False


def _notify(ctx, accounts, uid: str) -> bool:
    lang = user_prefs.get(uid).get("ui_lang") or accounts.default_language(uid)
    try:
        item = ctx.notify_account(uid, lang_registry.chon_ban_dich(lang, TITLE),
                                  lang_registry.chon_ban_dich(lang, {"vi": VI, "en": EN}))
        arrived = inbox.get(item["id"], user=uid) is not None       # the bell does not say when it could not save
    except Exception as e:  # noqa: BLE001
        print(f"[thinkos-business] a notice to one person did not arrive: {type(e).__name__}", file=sys.stderr)
        return False
    return arrived


def _write(live) -> None:
    """Write down who was told. Raises when that cannot be done: it stays in memory, so nobody is told twice in this
    run, and their numbers stay hidden until it is written."""
    news = dict(live.told_unwritten)

    def edit(doc: dict) -> dict:
        found = {uid: {**doc["people"][uid], **marks} for (uid, since), marks in news.items()
                 if (doc["people"].get(uid) or {}).get("since") == since}
        return {**doc, "people": {**doc["people"], **found}}
    live.store.change(edit, quiet=True)
    live.told_unwritten.clear()
