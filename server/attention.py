"""Everything that waits for the owner in one brain, in one list (GET /attention).

What waits is spread over several stores: the Kanban board, team queues, workflow runs, Auto goals, loops that paused
themselves and incidents. A page that reads some of them says "nothing waits for you" while something does, so this
module gathers all of them under two rules:

- each thing is listed once, even when two assistants share it, when an incident reports a job already listed, or when a
  Kanban job asks for the approval its workflow run waits for;
- a source that cannot be read is named in `errors` and never costs the others, so the page can tell "nothing waits"
  from "could not read".

It only reads. main.py hands in the readers (this module does not import main); what counts as waiting is decided where
it always was: agent_jobs for the assistants' Jobs tab, TaskStore.waits_for_owner for the board.
"""
from __future__ import annotations

import time
from typing import Any, Callable, Optional

import agent_jobs
import javis_core
from task_store import TaskStore

ERROR_CHARS = 200
MESSAGE_CHARS = 240


def _error(source: str, ex: Exception) -> dict:
    """The error line of a source. An OSError prints the path of its file, so only its reason is kept."""
    why = ex.strerror if isinstance(ex, OSError) and ex.strerror else str(ex)
    return {"source": source, "error": f"{type(ex).__name__}: {str(why)[:ERROR_CHARS]}"}


def read(errors: list, source: str, fn: Callable[[], Any], default: Any) -> Any:
    """fn(), or `default` with the failure added to `errors` under `source`."""
    try:
        return fn()
    except Exception as ex:  # noqa: BLE001 - one broken source must not cost the others
        errors.append(_error(source, ex))
        return default


def all_pages(page: Callable[[str], dict]) -> dict:
    """{"jobs", "errors"} of every page of agent_jobs.collect. `page(cursor)` reads one, "" the first."""
    jobs, errors, cursor = [], [], ""
    while True:
        got = page(cursor)
        jobs += got.get("jobs") or []
        errors += got.get("errors") or []
        if not got.get("next"):
            return {"jobs": jobs, "errors": errors}
        cursor = got["next"]


def _seconds(value: Any) -> float:
    try:
        return max(0.0, float(value or 0))
    except (TypeError, ValueError):
        return 0.0


def _item(key: str, source: str, title: str, who: dict, since: Any, **rest: Any) -> dict:
    return {"key": key, "source": source, "title": title, "who": who, "since": _seconds(since),
            "ask": None, "open": None, "job": None, "incident": None, **rest}


def _job_item(job: dict, source: str, who: dict) -> dict:
    return _item(job["id"], source, job.get("title") or "", who, job.get("updated_at"), ask=job.get("ask"),
                 open=job.get("open"), job=job)


def _board_waits(task: dict) -> bool:
    """A Kanban job only the owner can move on, or a finished one whose result asks them something. A job stopped by a
    hitch or a plan limit runs again by itself, so it does not wait for them."""
    return TaskStore.waits_for_owner(task) or (task.get("status") == "done"
                                               and agent_jobs.NEEDS_INPUT in str(task.get("result") or ""))


def _approval_id(task: dict) -> str:
    """The workflow approval this Kanban job asks for now (`wf_wait` of its last question, TaskStore.ask), "" when it
    asks something else."""
    meta = task.get("metadata")
    asked = meta.get("qa") if isinstance(meta, dict) else None
    last = asked[-1] if isinstance(asked, list) and asked and isinstance(asked[-1], dict) else {}
    wait = last.get("wf_wait")
    return str(wait.get("task_id") or "") if isinstance(wait, dict) else ""


class _Gathering:
    def __init__(self, agents: list, known_errors: Optional[list]):
        self.names = {a["slug"]: a.get("name") or a["slug"] for a in agents}
        self.errors = known_errors if known_errors is not None else []
        self.items: dict = {}       # key -> item

    def who(self, slug: str) -> dict:
        slug = slug or javis_core.SLUG
        fallback = javis_core.NAME if slug == javis_core.SLUG else slug
        return {"slug": slug, "name": self.names.get(slug) or fallback}

    def each(self, source: str, rows: list, add: Callable[[Any], None]) -> None:
        """One bad row is an error of its source, not the end of it."""
        for row in rows:
            read(self.errors, source, lambda row=row: add(row), None)

    def add_assistant_job(self, slug: str, job: dict, board: dict) -> None:
        if job.get("bucket") != "needs_you":
            return
        key = job["id"]
        if key.startswith("kanban:"):
            task = board.get(key)
            # Without its row (the board could not be read) the job's own question tells.
            waits = _board_waits(task) if task else (job.get("ask") or {}).get("kind") != "stuck"
            if not waits:
                return
        held = self.items.get(key)
        # A goal is also listed for the assistant that used to review it, who cannot act on it: the one doing it wins,
        # a deleted one included.
        if held is None or held["job"].get("roles") == ["verifier_legacy"]:
            self.items[key] = _job_item(job, job["source"], self.who(slug))

    def add_board_job(self, task: dict) -> None:
        key = f"kanban:{task['id']}"
        if key in self.items or not _board_waits(task):
            return
        # The assistant the Tasks page shows (task-model.js agentOf), else the system assistant.
        meta = task.get("metadata")
        agent = meta.get("agent") if isinstance(meta, dict) else None
        info = agent_jobs.parse_assign(task.get("idempotency_key"))
        slug = str(agent.get("slug") or "") if isinstance(agent, dict) else ""
        job = agent_jobs.kanban_record(task, "needs_you", info=info)
        self.items[key] = _job_item(job, "kanban", self.who(slug or (info or {}).get("slug") or ""))

    def add_loop(self, view: dict, now: float) -> None:
        if not (view.get("enabled") and view.get("auto_paused_reason")):
            return
        slug = str(view.get("agent") or "")
        slug = slug if slug in self.names else javis_core.SLUG
        job = agent_jobs._schedule_jobs(slug, {"loops": [{**view, "agent": slug}]}, now)[0]
        self.items[job["id"]] = _job_item(job, "loop", self.who(slug))

    def add_incident(self, inc: dict) -> None:
        if inc.get("status") != "needs_you":
            return
        source, ref = str(inc.get("source") or ""), str(inc.get("ref") or "")
        # A loop reports itself as "<brain folder>::<slug>" (self_improve._tell_paused).
        if f"{source}:{ref.rsplit('::', 1)[-1] if source == 'loop' else ref}" in self.items:
            return
        message = str(inc.get("message") or "") or str(inc.get("error") or "")[:MESSAGE_CHARS]
        self.items[f"incident:{inc['id']}"] = _item(
            f"incident:{inc['id']}", "incident", str(inc.get("title") or source), self.who(""), inc.get("at"),
            open={"kind": "incident", "id": inc["id"]},
            incident={"id": inc["id"], "source": source, "ref": ref, "message": message})

    def drop_runs_asked_by_jobs(self, board: dict) -> None:
        """A workflow run started by a Kanban job waits for the same approval as that job, which has the question and
        the answer box: the job stays, the run goes."""
        asked = {_approval_id(task) for key, task in board.items() if key in self.items} - {""}
        self.items = {k: i for k, i in self.items.items() if (i["job"] or {}).get("wait_id") not in asked}


def collect(agents: list, *, jobs_of: Callable[[str], dict], kanban: Callable[[], list], loops: Callable[[], list],
            incidents: Callable[[], list], unclaimed: Optional[dict] = None, now: Optional[float] = None,
            known_errors: Optional[list] = None) -> dict:
    """The body of GET /attention: {"ok", "count", "at", "errors", "items"}, what has waited longest first.

    `agents`: [{"slug", "name"}]; `jobs_of(slug)`: agent_jobs.collect of that assistant, every page; `kanban()`: the
    board's live rows; `loops()`: loop views; `incidents()`: this brain's incidents. `unclaimed`: {source: reader of
    [(slug, job)]} of everything that waits in that source whoever it belongs to (agent_jobs.waiting_*), so work whose
    assistant is deleted, missing or not known yet is listed too; the slug is "" when nobody is known. `known_errors`:
    the list the caller puts its own read failures in, also while the readers run. `since` is 0 when the store does not
    know it; those come last, since nothing says they are old."""
    now = now if now is not None else time.time()
    g = _Gathering(agents, known_errors)
    board = {f"kanban:{t['id']}": t for t in read(g.errors, "kanban", kanban, [])}
    for agent in agents:
        slug = agent["slug"]
        got = read(g.errors, f"agent:{slug}", lambda slug=slug: jobs_of(slug), {})
        g.errors += got.get("errors") or []
        g.each(f"agent:{slug}", got.get("jobs") or [], lambda job, slug=slug: g.add_assistant_job(slug, job, board))
    for source, rows in (unclaimed or {}).items():
        g.each(source, read(g.errors, source, rows, []), lambda row: g.add_assistant_job(row[0], row[1], board))
    g.each("kanban", list(board.values()), g.add_board_job)
    g.drop_runs_asked_by_jobs(board)
    g.each("loops", read(g.errors, "loops", loops, []), lambda view: g.add_loop(view, now))
    g.each("incidents", read(g.errors, "incidents", incidents, []), g.add_incident)
    items = sorted(g.items.values(), key=lambda i: (i["since"] <= 0, i["since"], i["key"]))
    errors = list({e["source"]: e for e in reversed(g.errors)}.values())[::-1]      # the first of each source
    return {"ok": True, "count": len(items), "at": now, "errors": errors, "items": items}
