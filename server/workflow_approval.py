"""Approving or stopping a workflow that waits for the owner: who may, what the owner is shown, and the words.

The decision itself is `WorkflowCanary.accept` and `cancel` (workflow_runtime.py): one atomic write, before anything
runs. main.py has the routes and starts what was approved.

Rules:
- The code of a wait stays in the encrypted checkpoint. GET /workflows/approval is the one place that gives it out, to
  the owner's own page (`owner_page`). It is in no event, tool, log, chat or job.
- No tool and no chat channel approves. A Kanban job whose workflow waits is approved on the job's card, by the same
  page (TasksFeature.answer), and the worker then goes through the same `accept`.
- A run is addressed by its id, so a run without a chat and two runs of one chat are each decided on their own.
"""
from __future__ import annotations

import json
import re
from typing import Any, Optional

import identity
import localefmt
import web_security
import workflow_runtime as wr

# Refusals of the host, beside those of workflow_runtime.
BUSY = "busy"           # the chat of the run is answering something else
ON_JOB = "on_job"       # a Kanban job started the run: it is decided on that job's card


def _from_own_page(request) -> bool:
    site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    dest = (request.headers.get("sec-fetch-dest") or "").strip().lower()
    return site == "same-origin" and dest in ("", "empty")


def owner_page(request) -> bool:
    """Whether this request comes from the dashboard the owner has open.

    With sign-in: the owner's session cookie. An API token is not enough, nor is another account. A browser says where
    a request started (Sec-Fetch-Site) and anything but the dashboard's own code is refused. Over plain http to another
    machine browsers leave that header out, and the cookie also goes along from a page on another port of the same host.
    Such a request is taken on the cookie unless its Origin names another port (web_security.other_port); the answer of
    a read cannot be read by that page, and a decision needs the code or the wait from it.

    Without sign-in everything on this machine is the owner (main._auth_guard), and the header is then what tells the
    dashboard from other programs. It must be there. A program that runs on this machine and writes the header itself
    looks the same as the browser: on a machine with programs the owner does not trust, sign-in is what separates them."""
    who = identity.of(request)
    if not who.is_owner:
        return False
    if who.via == "session":
        return _from_own_page(request) or not (request.headers.get("sec-fetch-site") or web_security.other_port(request.headers))
    return who.via == "local" and _from_own_page(request)


def _pretty(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1, default=str) if value else ""


def _made_before(graph, node, state: dict) -> list:
    """What each step `node` depends on produced: [{"step", "text"}]. An approval step hands on the run's own input, which
    carries context that is not for reading, so the steps before it stand in its place."""
    out, seen, todo = [], set(), list(node.depends_on)
    while todo:
        nid = todo.pop(0)
        before = graph.node(nid)
        if nid in seen or before is None:
            continue
        seen.add(nid)
        if before.kind == "wait_user":
            todo = list(before.depends_on) + todo
            continue
        text = str((state["nodes"].get(nid) or {}).get("output") or "")
        if text:
            out.append({"step": nid, "text": text})
    return out


def describe(run: dict, state: Optional[dict], graph) -> dict:
    """What the card of a waiting run shows, and the code that goes back with the decision.

    `tool` and `arguments`: the outside step that runs once approved. `inputs`: [{step, text}], what each
    step before this one produced, in full: that is what the owner approves. `problem`: "changed" (the workflow was edited since) or "gone" (nothing saved to go on
    from): it can only be stopped."""
    view = {"run_id": run["id"], "task_id": run["task_id"], "slug": run["slug"], "name": run["name"],
            "session_id": run["session_id"], "started_at": run["started_at"], "since": run["finished_at"] or run["started_at"],
            "node": "", "code": "", "prompt": "", "tool": "", "arguments": "", "inputs": [], "problem": ""}
    if state is None or state.get("status") != "WAITING_USER":
        return {**view, "problem": "gone"}
    view.update(node=state["pending_node_id"], code=state["pending_code"])
    node = graph.node(view["node"]) if graph is not None else None
    if node is None or state.get("workflow_revision") != graph.revision:
        return {**view, "problem": "changed"}
    return {**view, "prompt": node.prompt or node.task, "tool": node.capability_name or node.capability_id,
            "arguments": _pretty(node.arguments), "inputs": _made_before(graph, node, state)}


def refusal(why: str) -> str:
    """Why a press did nothing, for the owner."""
    words = {
        wr.NOT_WAITING: ("Lần chạy này không còn chờ duyệt.", "This run no longer waits for approval."),
        wr.ALREADY_DECIDED: ("Bước này đã được quyết rồi.", "This step was already decided."),
        wr.CODE_MISMATCH: ("Quy trình đang chờ ở một bước khác. Xem lại rồi quyết.",
                           "The workflow now waits at another step. Look again before you decide."),
        wr.REVISION_MISMATCH: ("Quy trình đã được sửa trong lúc chờ nên không chạy tiếp được. Dừng lần này rồi chạy lại.",
                               "The workflow was edited while this run waited, so it cannot go on. Stop this run and start it again."),
        BUSY: ("Cuộc trò chuyện của quy trình đang bận. Đợi xong rồi duyệt.",
               "The workflow's chat is busy. Wait for it to finish, then approve."),
        ON_JOB: ("Lần chạy này thuộc một việc ở trang Nhiệm vụ. Duyệt trên thẻ của việc đó.",
                 "This run belongs to a job on the Tasks page. Approve it on that job's card."),
    }
    vi, en = words.get(why) or words[wr.NOT_WAITING]
    return localefmt.chu(vi, en)


def job_cannot_go_on(why: str) -> str:
    """The question of a Kanban job whose approval could not be taken up. Nothing ran."""
    text = cannot_go_on() if why == wr.NOT_WAITING else refusal(wr.CODE_MISMATCH) if why != wr.REVISION_MISMATCH else localefmt.chu(
        "Quy trình đã được sửa trong lúc chờ duyệt nên lần chạy này không tiếp tục được.",
        "The workflow was edited while it waited for approval, so this run cannot go on.")
    return text + " " + how_to_restart()


def how_to_restart() -> str:
    return localefmt.chu("Muốn chạy lại cả quy trình từ đầu thì trả lời \"chạy lại\", không thì huỷ việc.",
                         "To run the whole workflow from the start, answer \"run again\"; otherwise cancel the job.")


_RESTART = re.compile(r"chạy lại|chay lai|làm lại từ đầu|lam lai tu dau|run (it )?again|re-?run|restart|start over|from the start|from scratch", re.I)
_NO_RESTART = re.compile(r"(đừng|dung|không|khong|chưa|chua|don'?t|do not|\bnot\b|\bnever\b)\s+(\S+\s+)?(chạy|chay|làm|lam|run|re-?run|restart|start)", re.I)


def asks_to_restart(text: str) -> bool:
    """Whether an answer to such a question says to run the workflow from the start."""
    return bool(_RESTART.search(str(text or ""))) and not _NO_RESTART.search(str(text or ""))


def approve_on_page() -> str:
    """For an approval that came from anywhere but the owner's page."""
    return localefmt.chu("Bước chờ duyệt của quy trình chỉ duyệt được trong ThinkOS: chủ tự bấm Duyệt ở trang Hôm nay, trên thẻ "
                         "của việc ở trang Nhiệm vụ, hoặc trong khung chat của quy trình.",
                         "A workflow step that waits for approval is approved in ThinkOS only: the owner presses Approve on the Today page, "
                         "on the job's card on the Tasks page, or in the workflow's chat.")


def tried_once(why: str = "") -> str:
    """The question of a Kanban job whose approved step was started already, and whose work did not end well (`why`)."""
    why = " ".join(str(why or "").split())
    return ((why.rstrip(".") + ". " if why else "") + localefmt.chu(
        "Bước đã duyệt đã được chạy một lần nên ThinkOS không tự làm lại. Kiểm tra xem bước đó đã xong chưa.",
        "The approved step was already started once, so ThinkOS does not do it again by itself. Check whether that step is done.")
        + " " + how_to_restart())


def cannot_go_on() -> str:
    """A run that waited, and whose saved state cannot be taken up by this version."""
    return localefmt.chu("Lần chạy này chờ duyệt từ trước bản cập nhật hoặc đã chờ quá lâu, nên không chạy tiếp được. Chạy lại quy trình nếu vẫn cần.",
                         "This run has waited since before an update, or for too long, so it cannot go on. Run the workflow again if you still need it.")
