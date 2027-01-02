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
from typing import Any, Optional

import identity
import localefmt
import workflow_runtime as wr

CONTENT_CHARS = 6000
ARGUMENT_CHARS = 4000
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
    machine browsers leave that header out; such a request is taken on the cookie, which other sites cannot send along
    with a script's request, and a decision needs the code besides.

    Without sign-in everything on this machine is the owner (main._auth_guard), and the header is then what tells the
    dashboard from other programs. It must be there. A program that runs on this machine and writes the header itself
    looks the same as the browser: on a machine with programs the owner does not trust, sign-in is what separates them."""
    who = identity.of(request)
    if not who.is_owner:
        return False
    if who.via == "session":
        return _from_own_page(request) or not request.headers.get("sec-fetch-site")
    return who.via == "local" and _from_own_page(request)


def _pretty(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1, default=str)[:ARGUMENT_CHARS] if value else ""


def _made_before(graph, node, state: dict) -> str:
    """The output of the nearest step before `node` that worked. An approval step hands on the run's own input, which
    carries context that is not for reading, so it is passed over."""
    while node is not None and node.depends_on:
        node = graph.node(node.depends_on[0])
        if node is not None and node.kind != "wait_user":
            return str((state["nodes"].get(node.id) or {}).get("output") or "")
    return ""


def describe(run: dict, state: Optional[dict], graph) -> dict:
    """What the card of a waiting run shows, and the code that goes back with the decision.

    `tool` and `arguments`: the outside step that runs once approved. `content`: what the last working step
    before this one produced, which is what the owner approves. `problem`: "changed" (the workflow was edited since) or "gone" (nothing saved to go on
    from): it can only be stopped."""
    view = {"run_id": run["id"], "task_id": run["task_id"], "slug": run["slug"], "name": run["name"],
            "session_id": run["session_id"], "started_at": run["started_at"], "since": run["finished_at"] or run["started_at"],
            "node": "", "code": "", "prompt": "", "tool": "", "arguments": "", "content": "", "problem": ""}
    if state is None or state.get("status") != "WAITING_USER":
        return {**view, "problem": "gone"}
    view.update(node=state["pending_node_id"], code=state["pending_code"])
    node = graph.node(view["node"]) if graph is not None else None
    if node is None or state.get("workflow_revision") != graph.revision:
        return {**view, "problem": "changed"}
    return {**view, "prompt": node.prompt or node.task, "tool": node.capability_name or node.capability_id,
            "arguments": _pretty(node.arguments), "content": _made_before(graph, node, state)[:CONTENT_CHARS]}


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


def approve_on_page() -> str:
    """For an approval that came from anywhere but the owner's page."""
    return localefmt.chu("Bước chờ duyệt của quy trình chỉ duyệt được trong ThinkOS: chủ tự bấm Duyệt ở trang Hôm nay, trên thẻ "
                         "của việc ở trang Nhiệm vụ, hoặc trong khung chat của quy trình.",
                         "A workflow step that waits for approval is approved in ThinkOS only: the owner presses Approve on the Today page, "
                         "on the job's card on the Tasks page, or in the workflow's chat.")


def tried_once() -> str:
    """The question of a Kanban job whose approved step was started, and the run did not get to its end."""
    return localefmt.chu("Bước đã duyệt đã được chạy một lần nhưng quy trình dừng giữa chừng, nên ThinkOS không tự làm lại. Kiểm tra xem bước "
                         "đó đã xong chưa. Muốn chạy lại cả quy trình từ đầu thì trả lời \"chạy lại\", không thì huỷ việc.",
                         "The approved step was started once, but the workflow stopped before its end, so ThinkOS does not do it again by itself. "
                         "Check whether that step is done. To run the whole workflow from the start, answer \"run again\"; otherwise cancel the job.")


def cannot_go_on() -> str:
    """A run that waited, and whose saved state cannot be taken up by this version."""
    return localefmt.chu("Lần chạy này chờ duyệt từ trước bản cập nhật hoặc đã chờ quá lâu, nên không chạy tiếp được. Chạy lại quy trình nếu vẫn cần.",
                         "This run has waited since before an update, or for too long, so it cannot go on. Run the workflow again if you still need it.")
