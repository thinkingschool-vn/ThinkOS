"""The plugin's routes under /ext/thinkos-business/. Thin: read the request, run the action off the event loop, answer.

Who may do what is decided in the actions (people.py, views.py). The core lets in signed-in browsers only and refuses
another site's page (its CSRF guard) before a request gets here."""
import asyncio
import json
import sys

from starlette.requests import ClientDisconnect
from starlette.responses import JSONResponse

import accounts
import identity
import security_log

from . import live, pages
from .activity import Activity
from .errors import Refused
from .own_ai import OwnAi
from .people import Actions
from .store import Unreadable
from .views import Views

MAX_BODY = 64 * 1024
# The path of each writing action, and its name in people.Actions.
POSTS = {"api/setup": "setup", "api/invite": "invite", "api/invite-again": "invite_again",
         "api/reset-password": "reset_password", "api/lock": "lock", "api/unlock": "unlock", "api/person": "person",
         "api/team": "team", "api/team-delete": "team_delete", "api/settings": "settings", "api/offboard": "offboard"}
GETS = {"api/state": "state", "api/options": "options"}
ACCOUNT_ERRORS = {"bad_id": "bad_id", "taken": "taken", "unknown": "unknown_person",
                  "owner_has_no_password": "owner_needs_password"}


def register(ctx) -> None:
    pages.register(ctx)
    for path, view in GETS.items():
        ctx.register_http(path, _get(view))
    ctx.register_http("api/owned", _owned)
    ctx.register_http("api/activity", _activity)
    ctx.register_http("api/activity-team", _activity_team)
    ctx.register_http("api/ai", _ai)
    ctx.register_http("api/ai-remove", _ai_remove, methods=("POST",))
    for path, action in POSTS.items():
        ctx.register_http(path, _post(action), methods=("POST",))


def _actions(request, ctx) -> Actions:
    return Actions(live.of(ctx), ctx, identity.of(request), security_log.request_meta(request))


def _get(view: str):
    def handler(request, ctx):      # the core runs a plain function in a worker thread
        actions = _actions(request, ctx)
        return _answer(lambda: getattr(Views(actions, ctx), view)())
    return handler


def _owned(request, ctx):
    views = Views(_actions(request, ctx), ctx)
    return _answer(lambda: views.owned(request.query_params.get("id") or ""))


def _activity(request, ctx):
    return _answer(lambda: _activity_of(request, ctx).overview(request.query_params.get("days")), say=False)


def _activity_team(request, ctx):
    asked = request.query_params
    return _answer(lambda: _activity_of(request, ctx).team(asked.get("id"), asked.get("days"), asked.get("person")), say=False)


def _activity_of(request, ctx) -> Activity:
    return Activity(_actions(request, ctx), live.of(ctx), ctx)


def _own_ai(request, ctx) -> OwnAi:
    return OwnAi(_actions(request, ctx), live.of(ctx), ctx, identity.of(request), security_log.request_meta(request))


def _ai(request, ctx):
    return _answer(lambda: _own_ai(request, ctx).page())


async def _ai_remove(request, ctx):
    body = await _body(request)
    return await asyncio.to_thread(_answer, lambda: _own_ai(request, ctx).remove(body))


def _post(action: str):
    async def handler(request, ctx):
        body = await _body(request)
        return await asyncio.to_thread(_answer, lambda: _actions(request, ctx).run(action, body))
    return handler


def _answer(work, say: bool = True) -> JSONResponse:
    """`say`: the log gets the text of an unexpected error as well. Not where the logs of staff are read: the text may
    quote a line of them."""
    try:
        status, answer = 200, work()
    except Refused as e:
        status, answer = e.status, e.answer()
    except Exception as e:  # noqa: BLE001 - the page gets words, the log gets the error
        refused = _as_refused(e)
        if refused.code in ("failed", "not_saved"):
            print(f"[thinkos-business] {type(e).__name__}" + (f": {e}" if say else ""), file=sys.stderr)
        status, answer = refused.status, refused.answer()
    return JSONResponse(answer, status_code=status, headers={"Cache-Control": "no-store"})


def _as_refused(error: Exception) -> Refused:
    if isinstance(error, Unreadable):
        return Refused("store_broken")
    if isinstance(error, accounts.AccountError):
        return Refused(ACCOUNT_ERRORS.get(error.code, "failed"))
    return Refused("not_saved" if isinstance(error, OSError) else "failed")


async def _body(request):
    """The JSON object of a request, or the Refused to answer with once it is known who asks."""
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        return Refused("bad_body")
    raw = bytearray()
    try:
        async for part in request.stream():
            raw += part
            if len(raw) > MAX_BODY:
                return Refused("bad_body")
        body = json.loads(raw.decode("utf-8"), parse_constant=_no_constant)
        json.dumps(body, ensure_ascii=False).encode("utf-8")    # half a character, written as an escape, is not text
    except (ValueError, RecursionError, ClientDisconnect):
        return Refused("bad_body")
    return body if isinstance(body, dict) else Refused("bad_body")


def _no_constant(name: str):
    raise ValueError(f"{name} is not JSON")
