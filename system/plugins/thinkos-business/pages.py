"""The Staff page and its files, from a fixed list of names: nothing else in this folder is ever served.

Who may open them is the core's question (provider.py): the owner and managers, and ai.js everybody with a record."""
from pathlib import Path

from starlette.responses import FileResponse, HTMLResponse

HERE = Path(__file__).resolve().parent
VERSION = HERE.parents[2] / "VERSION"       # of the app: its own files are kept by browsers until this changes
JS, CSS = "text/javascript", "text/css"
FILES = {"page.css": CSS, **{name: JS for name in (
    "page.js", "page-theme.js", "page-words.js", "page-ui.js", "page-people.js", "page-invite.js", "page-rights.js",
    "page-teams.js", "page-activity.js", "page-setup.js", "page-leave.js", "page-app.js")}}
EVERYONE_FILE = "ai.js"     # drawn on the Models page of the dashboard (dashboard/ai-share-slot.js), for everybody with a record
# Scripts and styles from this server only. The dashboard shows the page in a frame of its own site, nobody else may.
POLICY = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; "
          "base-uri 'none'; form-action 'none'; frame-ancestors 'self'")


def register(ctx) -> None:
    ctx.register_http("", _page)
    for name, kind in {**FILES, EVERYONE_FILE: JS}.items():
        ctx.register_http(name, _file(name, kind))


def _page(_request, _ctx) -> HTMLResponse:
    html = (HERE / "page.html").read_text(encoding="utf-8").replace("?v=0", "?v=" + _app_version())
    return HTMLResponse(html, headers={"Cache-Control": "no-store", "Content-Security-Policy": POLICY,
                                       "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"})


def _app_version() -> str:
    try:
        return VERSION.read_text(encoding="utf-8").strip() or "0"
    except OSError:
        return "0"


def _file(name: str, kind: str):
    def handler(_request, _ctx) -> FileResponse:
        return FileResponse(HERE / name, media_type=kind,
                            headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})
    return handler
