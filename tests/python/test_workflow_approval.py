"""Approving or stopping a workflow that waits for the owner (workflow_approval.py, POST /workflows/approval).

    python tests/run.py workflow_approval

What is guaranteed: one approval runs the approved step once; only the owner's own page approves or stops; an AI that
works in the product cannot; a refused call changes nothing; a run without a chat and two runs of one chat are each
addressed by their own id.

The real graph runner, runtime store, run history, routes and Kanban worker. Stand-ins: the assistant's step and the one
outside tool (they count what they did). No model is called.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import contextlib
import faulthandler
import io
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-wf-approval-")
os.environ["BRAINS_DIR"] = tempfile.mkdtemp(prefix="javis-wf-approval-brains-")

import httpx  # noqa: E402
import main  # noqa: E402
import access  # noqa: E402
import accounts  # noqa: E402
import config as c  # noqa: E402
import context_runtime  # noqa: E402
import workflow_graph  # noqa: E402
import workflow_runs  # noqa: E402
import workflow_runtime  # noqa: E402

fails = []
sys.stdout.reconfigure(line_buffering=True)          # a run that is killed has printed every step it finished
faulthandler.dump_traceback_later(300, exit=True)    # a wait without an end: says where every thread stands, and fails


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:700]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


BR = Path(os.environ["BRAINS_DIR"]).resolve() / "main"
B, SLUG, TWO = str(BR), "dang-bai", "hai-nhanh"
(BR / "workflows").mkdir(parents=True)
(BR / "agents").mkdir()
(BR / "agents" / "lan.md").write_text("---\nname: Lan\n---\nBạn là Lan.\n", encoding="utf-8", newline="\n")
FLOW = (f"---\nname: Đăng bài\nslug: {SLUG}\nstatus: active\nnodes:\n"
        "  - id: soan\n    kind: model_step\n    agent: lan\n    task: 'Soạn {{input}}'\n"
        "  - id: duyet\n    kind: wait_user\n    prompt: Duyệt bài này nhé\n    depends_on: [soan]\n"
        "  - id: dang\n    kind: model_step\n    agent: lan\n    task: 'Đăng {{prev}}'\n    depends_on: [duyet]\n"
        "  - id: gui\n    kind: capability\n    capability: mail_send\n    effect: write\n"
        "    arguments: {to: khach@vidu.com, subject: Lịch khai giảng}\n    depends_on: [dang]\n---\n")
(BR / "workflows" / f"{SLUG}.md").write_text(FLOW, encoding="utf-8", newline="\n")
# An outside step that fails, beside a branch that asks later.
(BR / "workflows" / f"{TWO}.md").write_text(
    f"---\nname: Hai nhánh\nslug: {TWO}\nstatus: active\nnodes:\n"
    "  - id: a\n    kind: capability\n    capability: hong\n    effect: write\n"
    "  - id: c\n    kind: model_step\n    agent: lan\n    task: soạn\n"
    "  - id: b\n    kind: wait_user\n    prompt: Tiếp nhé\n    depends_on: [c]\n"
    "  - id: z\n    kind: model_step\n    agent: lan\n    task: cuối\n    depends_on: [b]\n---\n", encoding="utf-8", newline="\n")
cfg = c.read_settings()
cfg["context_runtime"]["mode"] = "canary"
cfg["context_runtime"]["workflow_canary"].update({"allocation_basis_points": 10_000, "allowed_slugs": [SLUG, TWO], "allow_write_nodes": True})
c.write_settings(cfg)

steps, told, levels = [], [], []
gate = {}       # step id -> an asyncio.Event it waits for: a long step


async def step(node, _prompt, *_a, **_k):
    steps.append(node.id)
    if node.id in gate:
        await gate[node.id].wait()
    return {"output": f"Xong {node.id}", "error": ""}


async def discover(*_a, **_k):
    async def mail_send(args):
        steps.append("gui")
        if "gui" in gate:
            await gate["gui"].wait()
        return "đã gửi " + args["to"]

    async def broken(_args):
        steps.append("hong")
        return "ERROR: no answer"
    route = {n: {"effect": "write", "call": f} for n, f in (("mail_send", mail_send), ("hong", broken))}
    return list(route), route


async def notify(chat, text, **kw):
    told.append((chat, text, kw))
    return True, ""


real_helpers = main._workflow_agent_helpers
main._run_workflow_step = step
main.mcp_hub.discover_all = discover
main._notify_owner = notify
main._workflow_agent_helpers = lambda brain, tools, mode=None: levels.append((mode, tools)) or real_helpers(brain, tools, mode)
store, runs = main.get_store(), workflow_runs.get_store()
KEY = main._brain_key(B)
PAGE = {"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Dest": "empty"}
printed = io.StringIO()


def new_chat(slug=SLUG):
    return store.create_session(brain=KEY, engine="cli", channel=f"workflow:{slug}")


def browser(cookie="", **headers):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app, client=("127.0.0.1", 50000)), base_url="http://127.0.0.1:8080",
                             headers=headers, cookies={"javis_session": cookie} if cookie else None)


async def drain(gen):
    return [ev async for ev in gen]


async def start(slug=SLUG, sid="", source="web", **kw):
    """Run a workflow to its first stop: (run row, its events)."""
    evs = await drain(main.execute_workflow(B, slug, "bài khai giảng", session_id=sid, source=source, **kw))
    return runs.lay(evs[0]["run_id"]), evs


async def waits(one, headers=PAGE, **q):
    r = await one.get("/workflows/approval", params={"brain": B, **q}, headers=headers)
    return r.json().get("waiting") if r.status_code == 200 else r.status_code


async def decide(one, w, headers=PAGE, **over):
    body = {"run_id": w["run_id"], "node": w["node"], "code": w["code"], "decision": "approve", **over}
    return await one.post("/workflows/approval", data=body, headers=headers)


async def settled(limit=60):
    """Until every approved run has ended. A task leaves the set in its done callback, one pass of the event loop later,
    and gather() of finished tasks gives the loop no pass on Python 3.12+: so this sleeps between two looks."""
    end = time.monotonic() + limit
    while main._APPROVED_RUNS:
        if time.monotonic() > end:
            raise TimeoutError(f"approved runs did not end in {limit} s: {list(main._APPROVED_RUNS)}")
        await asyncio.sleep(0.005)


async def until(cond):
    for _ in range(400):
        if cond():
            return
        await asyncio.sleep(0.01)
    check("the step that is waited for begins in time", False, steps[-6:])


async def just_ended():
    """settled() called in the very pass in which a run ends, before the callback that takes it off the set."""
    task = asyncio.create_task(asyncio.sleep(0))
    main._APPROVED_RUNS.add(task)
    task.add_done_callback(main._APPROVED_RUNS.discard)
    while not task.done():
        await asyncio.sleep(0)
    check("a run that has just ended is still on the set", task in main._APPROVED_RUNS)
    await settled()
    check("waiting for it ends", not main._APPROVED_RUNS)


def row(run_id):
    return json.dumps(runs.lay(run_id), sort_keys=True, default=str)


def words(sid):
    return [m["content"] for m in store.get_messages(sid)]


async def main_flow(one):
    # ───────────── what the page is told ─────────────
    sid = new_chat()
    check("nothing waits: an empty list", await waits(one, session_id=sid) == [])
    run, evs = await start(sid=sid)
    live = [e for e in evs if e["type"] == "wait_user"]
    check("told once that it waits, for which run, without the code", len(live) == 1 and live[0]["run_id"] == run["id"]
          and live[0]["node"] == "duyet" and "code" not in live[0], live)
    w = (await waits(one, session_id=sid))[0]
    check("after a reload the page reads the step, its question and the draft to approve", w["run_id"] == run["id"] and w["node"] == "duyet"
          and w["prompt"] == "Duyệt bài này nhé" and w["inputs"] == [{"step": "soan", "text": "Xong soan"}] and w["name"] == "Đăng bài" and len(w["code"]) >= 20, w)
    r = await one.get("/workflows/approval", params={"brain": B, "run_id": run["id"]}, headers=PAGE)
    check("the same by run id, kept by no cache", r.json()["waiting"] == [w] and r.headers["cache-control"] == "no-store", r.text)
    check("another chat, another brain: none", await waits(one, session_id="khac") == []
          and (await one.get("/workflows/approval", params={"brain": str(BR.parent / "other"), "run_id": run["id"]}, headers=PAGE)).json()["waiting"] == [])
    seen = [(await one.get(p, params={"brain": B}, headers=PAGE)).text for p in ("/attention", "/workflows/runs", f"/workflows/runs/{run['id']}", "/workflows",
                                                                                f"/sessions/{sid}/messages")]
    seen.append((await one.post("/batch", json={"paths": [f"/workflows/approval?brain={B}&run_id={run['id']}"]}, headers=PAGE)).text)
    raw = b"".join(p.read_bytes() for p in Path(os.environ["JAVIS_STATE_DIR"]).rglob("*") if p.is_file())
    check("the code is in no other answer, no log and no file in clear", not any(w["code"] in x for x in seen) and w["code"] not in printed.getvalue()
          and w["code"].encode() not in raw and w["code"] not in json.dumps(evs, ensure_ascii=False))

    # ───────────── codes that are not this wait's ─────────────
    other, _ = await start(sid=new_chat())
    w2 = (await waits(one, run_id=other["id"]))[0]
    check("each wait has a code of its own", w["code"] != w2["code"])
    before, ran = row(run["id"]), list(steps)
    for name, over in (("a wrong code", {"code": "A" * len(w["code"])}), ("an empty code", {"code": ""}), ("the code of another run", {"code": w2["code"]}),
                       ("another step", {"node": "gui"}), ("a letter that is not ASCII", {"code": "ế" * 32})):
        for decision in ("approve", "stop"):
            r = await decide(one, w, decision=decision, **over)
            check(f"{name}, {decision}: refused", r.status_code == 409 and r.json()["code"] == "confirmation_code_mismatch", r.text)
    r = await decide(one, w, run_id="khong-co")
    check("a run that does not exist: refused", r.status_code == 409 and r.json()["code"] == "not_waiting", r.text)
    check("a decision that is neither: refused", (await decide(one, w, decision="maybe")).status_code == 400)
    check("nothing ran and the run is as it was", steps == ran and row(run["id"]) == before)

    # ───────────── two approvals at the same moment, and one during the step ─────────────
    gate["dang"] = asyncio.Event()
    got = await asyncio.gather(*[decide(one, w) for _ in range(5)])
    check("five presses at once: one is taken", sorted(x.status_code for x in got) == [200, 409, 409, 409, 409], [x.text for x in got])
    await until(lambda: steps.count("dang") == 1 and "Đăng" in str([x["task"] for x in runs.lay(run["id"])["steps"]]))
    before = row(run["id"])
    late = await decide(one, w)
    check("during the step: refused as already decided", late.status_code == 409 and late.json()["code"] == "already_decided" and bool(late.json()["error"]), late.text)
    check("stopping it is refused too", (await decide(one, w, decision="stop")).status_code == 409)
    check("the running record is untouched", row(run["id"]) == before and runs.lay(run["id"])["status"] == "running")
    used = w["code"]
    gate.pop("dang").set()
    await settled()
    check("the approved step ran once", steps.count("dang") == 1, steps)
    mine = [x for x in words(sid) if "duyet" in x]
    check("the chat says what was approved, once", len([x for x in mine if x.startswith("Đã duyệt")]) == 1, words(sid))

    # ───────────── the next wait: an outside tool ─────────────
    w = (await waits(one, run_id=run["id"]))[0]
    check("it stops at the next step, with a new code and what the tool is given", w["node"] == "gui" and w["tool"] == "mail_send"
          and "khach@vidu.com" in w["arguments"] and "Lịch khai giảng" in w["arguments"] and [x["text"] for x in w["inputs"]] == ["Xong dang"] and "gui" not in steps, w)
    check("the first code opens nothing any more", (await decide(one, w, code=used)).status_code == 409)
    check("approve", (await decide(one, w)).json() == {"ok": True})
    await settled()
    check("done: the tool was called once and its record says so", steps.count("gui") == 1 and runs.lay(run["id"])["status"] == "done", runs.lay(run["id"]))
    before = row(run["id"])
    late = await decide(one, w)
    check("a finished run: refused, its record untouched", late.status_code == 409 and row(run["id"]) == before and steps.count("gui") == 1, late.text)
    check("and nothing is left to approve", await waits(one, run_id=run["id"]) == [] and await waits(one, session_id=sid) == [])

    # ───────────── stop ─────────────
    r = await decide(one, w2, decision="stop")
    check("stop: the run is cancelled, nothing more runs", r.json() == {"ok": True} and runs.lay(other["id"])["status"] == "cancelled" and steps.count("dang") == 1,
          (r.text, runs.lay(other["id"])))
    before = row(other["id"])
    check("a cancelled run: refused, its record untouched", (await decide(one, w2)).json()["code"] == "not_waiting" and row(other["id"]) == before)
    check("its chat says so", any("dừng" in x.lower() for x in words(other["session_id"])), words(other["session_id"]))
    got = (await one.get("/attention", params={"brain": B}, headers=PAGE)).json()
    check("neither is on the owner's list", not [i for i in got["items"] if i["source"] == "workflow"], got["items"])

    # ───────────── two runs of one chat ─────────────
    both = new_chat()
    first, _ = await start(sid=both)
    second, _ = await start(sid=both)
    pair = await waits(one, session_id=both)
    check("both are listed, the one waiting longest first", [x["run_id"] for x in pair] == [first["id"], second["id"]], pair)
    check("approve the first", (await decide(one, pair[0])).status_code == 200)
    r = await decide(one, pair[1])
    check("while it runs in that chat the other one is told to wait, and still can be approved after", r.status_code == 409 and r.json()["code"] == "busy", r.text)
    await settled()
    check("only the first went on", runs.lay(first["id"])["status"] == "waiting" and (await waits(one, run_id=first["id"]))[0]["node"] == "gui"
          and (await waits(one, run_id=second["id"]))[0] == pair[1])
    for x in await waits(one, session_id=both):
        await decide(one, x, decision="stop")

    # ───────────── a run without a chat ─────────────
    alone, _ = await start(source="webhook", mode="auto", tools=["Read"])
    del told[:], levels[:]
    w = (await waits(one, run_id=alone["id"]))[0]
    check("no chat: approved by its run id", w["session_id"] == "" and (await decide(one, w)).status_code == 200)
    await settled()
    check("it goes on at the level it was started with", levels and set(map(str, levels)) == {str(("auto", ["Read"]))}, levels)
    check("the owner is told where it got to", len(told) == 1 and "gui" in told[0][1] and "Hôm nay" in told[0][1] and told[0][2].get("brain"), told)
    await decide(one, (await waits(one, run_id=alone["id"]))[0])
    await settled()
    check("and that it is done", runs.lay(alone["id"])["status"] == "done" and len(told) == 2, told)

    # ───────────── a step that failed is not done again by a later approval ─────────────
    two, _ = await start(slug=TWO)
    w = (await waits(one, run_id=two["id"]))[0]
    check("the first of two asks", w["node"] == "a", w)
    await decide(one, w)
    await settled()
    w = (await waits(one, run_id=two["id"]) or [{}])[0]
    check("then the second", w.get("node") == "b", (w, runs.lay(two["id"])))
    await decide(one, w)
    await settled()
    check("approving it does not repeat the one that failed", steps.count("hong") == 1 and "z" in steps, steps)
    check("the run is recorded as failed, by the name of its step", runs.lay(two["id"])["status"] == "error" and "hong" not in runs.lay(two["id"])["output"]
          and '"a"' in runs.lay(two["id"])["error"], runs.lay(two["id"]))
    check("and the owner is told that it failed", '"a"' in told[-1][1] and "Đã chạy xong" not in told[-1][1], told[-1])
    sid = new_chat(TWO)
    two, _ = await start(slug=TWO, sid=sid)
    for _ in range(2):
        await decide(one, (await waits(one, run_id=two["id"]))[0])
        await settled()
    check("the text it did finish is kept in the record and in the chat", runs.lay(two["id"])["output"] == "Xong z" and "Xong z" in words(sid)[-1], (runs.lay(two["id"]), words(sid)[-1]))
    check("a chat says it too", "không xong" in words(sid)[-1] and runs.lay(two["id"])["status"] == "error", words(sid)[-2:])

    # ───────────── the workflow was edited while it waited ─────────────
    edited, _ = await start(sid=new_chat())
    w = (await waits(one, run_id=edited["id"]))[0]
    (BR / "workflows" / f"{SLUG}.md").write_text(FLOW.replace("khach@vidu.com", "khac@vidu.com"), encoding="utf-8", newline="\n")
    now = (await waits(one, run_id=edited["id"]))[0]
    check("the page is told it cannot go on, without showing the new content", now["problem"] == "changed" and not now["prompt"] and now["code"], now)
    r = await decide(one, w)
    check("approving is refused", r.status_code == 409 and r.json()["code"] == "workflow_revision_mismatch" and runs.lay(edited["id"])["status"] == "waiting", r.text)
    check("stopping works", (await decide(one, w, decision="stop")).status_code == 200)
    (BR / "workflows" / f"{SLUG}.md").write_text(FLOW, encoding="utf-8", newline="\n")


def busy(_task_id):
    raise sqlite3.OperationalError("database is locked")


async def restarts(one):
    # ───────────── the server dies during an approved step ─────────────
    sid = new_chat()
    run, _ = await start(sid=sid)
    alone, _ = await start(source="webhook")
    untouched, _ = await start(sid=new_chat())
    gate["dang"] = asyncio.Event()
    ws = [(await waits(one, run_id=x["id"]))[0] for x in (run, alone)]
    n = steps.count("dang")
    for w in ws:
        await decide(one, w)
    await until(lambda: steps.count("dang") == n + 2)
    jobs = list(main._APPROVED_RUNS)
    was, main._PROCESS_STARTED = main._PROCESS_STARTED, time.time() + 1
    # Accepted, but the process was gone before the record said so.
    with contextlib.closing(sqlite3.connect(runs.path)) as con:
        con.execute("UPDATE workflow_runs SET status='waiting' WHERE id=?", (alone["id"],))
        con.commit()
    del told[:]
    await main._close_cut_workflow_runs()
    main._PROCESS_STARTED = was
    for x in (run, alone):
        check("the run is closed as cut short", runs.lay(x["id"])["status"] == "error" and bool(runs.lay(x["id"])["error"]), runs.lay(x["id"]))
    check("its chat says that the work may have been done, without naming the finished approval as what ran", "có thể đã xong" in words(sid)[-1]
          and "duyet" not in words(sid)[-1], words(sid))
    check("the one without a chat is reported to the owner", len(told) == 1 and "Đăng bài" in told[0][1], told)
    before = row(run["id"])
    for w in ws:
        r = await decide(one, w)
        check("the code is dead", r.status_code == 409 and r.json()["code"] == "not_waiting", r.text)
    check("and nothing ran on it", row(run["id"]) == before and steps.count("dang") == n + 2)
    check("a run that only waited is still there", [x["node"] for x in await waits(one, run_id=untouched["id"])] == ["duyet"])
    for j in jobs:
        j.cancel()
    await settled()
    gate.clear()
    # At the approved step itself: that one is named.
    sid = new_chat()
    run, _ = await start(sid=sid)
    await decide(one, (await waits(one, run_id=run["id"]))[0])
    await settled()
    gate["gui"], k = asyncio.Event(), steps.count("gui")
    await decide(one, (await waits(one, run_id=run["id"]))[0])
    await until(lambda: steps.count("gui") == k + 1)
    jobs, main._PROCESS_STARTED = list(main._APPROVED_RUNS), time.time() + 1
    await main._close_cut_workflow_runs()
    main._PROCESS_STARTED = was
    check("cut at the step that was approved: the chat names it", '"gui" bạn đã duyệt' in words(sid)[-1], words(sid)[-1])
    for j in jobs:
        j.cancel()
    await settled()
    gate.clear()
    n = steps.count("dang") - 2

    # ───────────── Stop, and a page that goes away, during an approved step ─────────────
    sid = new_chat()
    run, _ = await start(sid=sid)
    gate["dang"] = asyncio.Event()
    await decide(one, (await waits(one, run_id=run["id"]))[0])
    await until(lambda: steps.count("dang") == n + 3)
    main._CHAT_RUNTIME.cancel_session(sid)
    gate.pop("dang").set()
    await settled()
    check("Stop ends the run at that step: nothing after it starts", runs.lay(run["id"])["status"] == "error" and await waits(one, run_id=run["id"]) == []
          and "dừng" in words(sid)[-1].lower() and main._get_workflow_canary(B).load_state(run["task_id"])["status"] == "RUNNING", (main._get_workflow_canary(B).load_state(run["task_id"]), steps[-4:]))
    run, _ = await start(sid=new_chat())
    w = (await waits(one, run_id=run["id"]))[0]
    gate["dang"] = asyncio.Event()
    claim, _why = main._claim_approval(runs.lay(run["id"]), "duyet", w["code"])
    stream = main._approved_events(claim)
    while (await stream.__anext__())["type"] != "step_start":
        pass
    await stream.aclose()
    gate.pop("dang").set()
    await asyncio.sleep(0.05)
    check("its stream is closed: the same", runs.lay(run["id"])["status"] == "error" and main._get_workflow_canary(B).load_state(run["task_id"])["status"] == "RUNNING")

    # ───────────── runs waiting from before the update ─────────────
    osid = new_chat()
    old, _ = await start(sid=osid)
    w = (await waits(one, run_id=old["id"]))[0]
    canary = main._get_workflow_canary(B)
    trace, state = main._CONTEXT_RUNTIME.resume_trace(w["task_id"]), canary.load_state(w["task_id"])
    canary._checkpoint(trace, {**state, "schema_version": "workflow-state-v1", "pending_code": "ABC234"})
    gone = runs.bat_dau(brain=KEY, slug=SLUG, name="Đăng bài", input="", source="web", session_id=osid)
    runs.ket_thuc(gone, "waiting", task_id="rt_gone")
    for code in ("ABC234", w["code"]):
        check("an old wait cannot be approved", (await decide(one, {**w, "code": code})).status_code == 409)
    check("the page is told so until the next start", (await waits(one, run_id=old["id"]))[0]["problem"] == "gone")
    lone = runs.bat_dau(brain=KEY, slug=SLUG, name="Đăng bài", input="", source="webhook", session_id="")
    runs.ket_thuc(lone, "waiting", task_id="rt_kept_too_long")
    real, main._CONTEXT_RUNTIME.read_orchestrator_checkpoint = main._CONTEXT_RUNTIME.read_orchestrator_checkpoint, busy
    await main._close_cut_workflow_runs()
    main._CONTEXT_RUNTIME.read_orchestrator_checkpoint = real
    check("the store cannot be read at the start: no wait is closed", all(runs.lay(x)["status"] == "waiting" for x in (old["id"], gone, lone, untouched["id"])))
    del told[:]
    await main._close_cut_workflow_runs()
    check("one without a chat is told to the owner", any("Đăng bài" in x[1] and "chạy lại" in x[1].lower() for x in told), told)
    check("the next start closes it with the reason, and one whose saved state is gone", all(runs.lay(x)["status"] == "error"
          and "chạy lại" in runs.lay(x)["error"].lower() for x in (old["id"], gone)), (runs.lay(old["id"]), runs.lay(gone)))
    check("its chat says so", "chạy lại" in words(osid)[-1].lower(), words(osid))
    check("a run that can be approved stays", runs.lay(untouched["id"])["status"] == "waiting")
    await decide(one, (await waits(one, run_id=untouched["id"]))[0], decision="stop")


VI_RESTART = json.loads((ROOT / "dashboard" / "i18n" / "vi.json").read_text(encoding="utf-8"))["wfa.restart"]      # what the button sends


async def quiet():
    return True, ""


def older(task_id):
    """This wait as an earlier version saved it."""
    canary = main._get_workflow_canary(B)
    canary._checkpoint(main._CONTEXT_RUNTIME.resume_trace(task_id), {**canary.load_state(task_id), "schema_version": "workflow-state-v1"})


async def kanban(one):
    """A Kanban job whose workflow waits, and what an AI can do about it."""
    feature = main.tasks_feature
    import importlib.util
    spec = importlib.util.spec_from_file_location("javis_task_plugin", ROOT / "system" / "plugins" / "javis-task" / "plugin.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    ctx = type("Ctx", (), {"vault_root": B})()
    root = feature._ensure(B)

    async def work(tid):
        await feature._run_worker(feature.store.claim(tid, "w9"), "w9")
        return feature.store.get_task(tid)

    def asks(tid):
        import agent_jobs
        return agent_jobs.ask_of(feature.store.get_task(tid))

    async def answer(tid, text="Duyệt", headers=PAGE, client=one, **over):
        return await client.post("/kanban/task/answer", data={"id": tid, "answer": text, "brain": B, "wait": asks(tid).get("wait", ""), **over}, headers=headers)

    tid = feature.store.enqueue(root, "Đăng bài tuần này", "bài khai giảng", capability="files", status="ready", route=f"wf:{SLUG}")
    task = await work(tid)
    run = [r for r in runs.gan_nhat(KEY, slug=SLUG, status="waiting") if r["source"] == "kanban"][0]
    check("the job asks the owner", task["block_kind"] == "needs_input" and asks(tid)["kind"] == "question" and bool(asks(tid).get("wait")), task)
    state = main._get_workflow_canary(B).load_state(run["task_id"])
    check("the job does not hold the code", state["pending_code"] not in json.dumps(task, ensure_ascii=False)
          and "code" not in task["metadata"]["qa"][-1]["wf_wait"], task["metadata"]["qa"])
    check("its run is decided on the job, not by run id", await waits(one, run_id=run["id"]) == []
          and (await decide(one, {"run_id": run["id"], "node": "duyet", "code": state["pending_code"]})).json()["code"] == "on_job")

    before, ran = row(run["id"]), list(steps)
    for said in ("Duyệt", "ok", "Duyệt V006."):
        out = await tool._tra_loi({"op": "answer", "id": tid, "answer": said}, ctx)
        check(f"an AI answering '{said}' is refused, with the place to approve", out.startswith("ERROR") and "Hôm nay" in out, out)
    for name, h in (("a program on this machine", {}), ("another site", {"Sec-Fetch-Site": "cross-site"})):
        r = await answer(tid, headers=h)
        check(f"{name} cannot approve the job", r.status_code == 403 and r.json()["code"] == "approve_on_page", r.text)
    r = await answer(tid, "Viết ngắn hơn", wait="")
    check("nor is any other answer that does not say which step it was written for", r.status_code == 403 and "Nhiệm vụ" in r.json()["error"], r.text)
    r = await answer(tid, "Viết ngắn hơn", wait="rt_x:duyet")
    check("nor one written for another step", r.status_code == 409 and feature.store.get_task(tid)["status"] == "blocked", r.text)
    r = await answer(tid, wait="")
    check("an approval from a box that shows no step is not taken, with the place to approve", r.status_code == 403 and "Hôm nay" in r.json()["error"], r.text)
    view = (await waits(one, wait=asks(tid)["wait"]))[0]
    check("the job's card can show what is approved, without the code", view["inputs"] == [{"step": "soan", "text": "Xong soan"}] and view["code"] == "", view)
    check("not for a wait that is not there, nor for another program", await waits(one, wait="rt_x:duyet") == [] and await waits(one, headers={}, wait=asks(tid)["wait"]) == 403)
    check("nothing ran, the job still waits", steps == ran and row(run["id"]) == before and feature.store.get_task(tid)["status"] == "blocked")

    first = asks(tid)["wait"]
    got = await asyncio.gather(*[answer(tid) for _ in range(3)])
    check("the owner's page approves, once", [x.json().get("ok") for x in got].count(True) == 1, [x.text for x in got])
    n = steps.count("dang")
    task = await work(tid)
    check("the worker runs on from the approved step", steps.count("dang") == n + 1 and steps.count("soan") == ran.count("soan"), steps)
    check("in the same run, up to the next wait", runs.lay(run["id"])["status"] == "waiting" and "gui" in asks(tid)["text"] and asks(tid)["wait"] != first, asks(tid))
    r = await answer(tid, wait=first)
    check("a late press on the first card does not approve the second step", r.status_code == 409 and feature.store.get_task(tid)["status"] == "blocked", r.text)
    n = steps.count("gui")
    await answer(tid)
    task = await work(tid)
    check("approved: done, and the tool was called once", steps.count("gui") == n + 1 and runs.lay(run["id"])["status"] == "done", (task, runs.lay(run["id"])))

    # The server dies during the approved step: the job comes back to the queue with its approval already used.
    tid = feature.store.enqueue(root, "Bài hai", "bài hai", capability="files", status="ready", route=f"wf:{SLUG}")
    await work(tid)
    await answer(tid)
    run = [r for r in runs.gan_nhat(KEY, slug=SLUG, status="waiting") if r["source"] == "kanban"][0]
    canary = main._get_workflow_canary(B)
    code = canary.load_state(run["task_id"])["pending_code"]
    claim, why = main._claim_approval(run, "duyet", code, kanban=True)
    check("taken by the worker that died", bool(claim), why)
    ran = list(steps)
    task = await work(tid)
    check("the job asks instead of doing it again", steps == ran and task["status"] == "blocked" and task["block_kind"] == "needs_input"
          and not asks(tid).get("wait"), (task, steps[len(ran):]))

    # Only the words for it run the workflow again.
    first = asks(tid)["text"]
    check("the step that was cut is not named as done, and the card has the button to run again", '"dang"' not in first and asks(tid).get("restart") is True, asks(tid))
    for said, again in (("đã gửi rồi", False), ("Xong rồi, không cần phải chạy lại", False), (VI_RESTART, True)):
        ran = list(steps)
        await answer(tid, said)
        task = await work(tid)
        check(f"'{said}': " + ("runs from the start" if again else "starts nothing and asks again"), (steps[len(ran):] == ["soan"]) == again and (steps == ran) != again
              and bool(asks(tid).get("wait")) == again, (steps[len(ran):], task["metadata"]["qa"][-2:]))
        if not again:
            check("with the same question, once, and that nothing was run", first in asks(tid)["text"] and asks(tid)["text"].count("chưa chạy lại gì") == 1 and asks(tid)["restart"], asks(tid))
            moved = await one.post("/kanban/task/retry", data={"id": tid, "brain": B}, headers=PAGE)
            check("Retry brings the same question back too", moved.status_code == 200, moved.text)
            if feature.store.get_task(tid)["status"] == "ready":
                await work(tid)
            check("... and runs nothing", first in asks(tid)["text"] and asks(tid).get("restart") is True and steps == ran, (asks(tid), steps[len(ran):]))

    async def gated(name, slug=SLUG):
        tid = feature.store.enqueue(root, name, name, capability="files", status="ready", route=f"wf:{slug}")
        await work(tid)
        return tid, [r for r in runs.gan_nhat(KEY, slug=slug, status="waiting") if r["source"] == "kanban"][0]

    # An approved tool that fails: a question by name, and no round of the automatic check starts the workflow over.
    tid, run = await gated("Bài hỏng", TWO)
    await answer(tid)
    await work(tid)
    await answer(tid)
    ran = list(steps)
    task = await work(tid)
    check("the job asks, naming the failed step", task["status"] == "blocked" and '"a"' in asks(tid)["text"] and "chạy lại" in asks(tid)["text"] and steps[len(ran):] == ["z"], (task, steps[len(ran):]))
    check("it names the approved step that worked, and keeps the finished text", '"z"' in asks(tid)["text"] and '"c"' not in asks(tid)["text"] and "Xong z" in asks(tid)["did"], asks(tid))
    tid, run = await gated("Bài kiểm")
    await answer(tid)
    await work(tid)
    await answer(tid)
    await work(tid)
    check("a job that finished", runs.lay(run["id"])["status"] == "done")
    ready = feature.store.get_task(tid)
    with contextlib.closing(sqlite3.connect(feature.store.path)) as con:
        con.execute("UPDATE tasks SET status='ready' WHERE id=?", (tid,))
        con.commit()
    feature.store.acceptance_failed(tid, feature.store.claim(tid, "w9")["claimed_by"], "thiếu giá", metadata=ready["metadata"])
    ran = list(steps)
    task = await work(tid)
    check("its automatic check sends it back: it asks instead of doing it again", steps == ran and task["status"] == "blocked" and "thiếu giá" in asks(tid)["text"], (steps[len(ran):], task["status"], asks(tid)))

    # The wait cannot be taken up when the worker gets to it.
    for name, spoil in (("edited", lambda run: (BR / "workflows" / f"{SLUG}.md").write_text(FLOW.replace("khach@", "khac@"), encoding="utf-8", newline="\n")),
                        ("old", lambda run: older(run["task_id"]))):
        tid, run = await gated(f"Bài {name}")
        await answer(tid)
        spoil(run)
        ran = list(steps)
        task = await work(tid)
        check(f"{name}: nothing runs, the job says why and how to run it again", steps == ran and task["status"] == "blocked" and "chạy lại" in asks(tid)["text"] and not asks(tid).get("wait"), (steps[len(ran):], asks(tid)))
        (BR / "workflows" / f"{SLUG}.md").write_text(FLOW, encoding="utf-8", newline="\n")
    tid, run = await gated("Bài chờ lâu")
    older(run["task_id"])
    await main._close_cut_workflow_runs()
    check("a wait closed at the start: its job asks whether to run again, not to approve", runs.lay(run["id"])["status"] == "error" and not asks(tid).get("wait") and "chạy lại" in asks(tid)["text"], asks(tid))

    # The card in the chat that asked, from the server's side on.
    tid = feature.store.enqueue(root, "Bài từ chat", "x", capability="files", status="ready", route=f"wf:{SLUG}", chat_id="web:s9")
    sent = []
    real, feature.deps.report = feature.deps.report, lambda *a, **k: sent.append((a, k)) or quiet()
    await work(tid)
    await feature._bao_cau_hoi(feature.store.get_task(tid))
    feature.deps.report = real
    card = main.khoi_viec(sent[-1][1]["viec"])
    check("a step to approve comes as a card without an answer box, and says where", '"status": "duyet"' in card and "wait" not in card and "Hôm nay" in sent[-1][1]["web"] and "ô ngay bên dưới" not in sent[-1][1]["web"], (card, sent[-1][1]["web"]))

    # An ordinary question of a job is answered from a chat as before.
    tid = feature.store.enqueue(root, "Hỏi thường", "x", capability="files", status="ready")
    feature.store.claim(tid, "w9")
    feature.store.ask(tid, "w9", "Hai ngày hay bốn buổi?")
    out = await tool._tra_loi({"op": "answer", "id": tid, "answer": "ok"}, ctx)
    check("an ordinary question is answered through the tool", not out.startswith("ERROR") and feature.store.get_task(tid)["status"] == "ready", out)
    # A change request from a chat still starts the workflow again, and it asks again.
    tid = feature.store.enqueue(root, "Bài ba", "bài ba", capability="files", status="ready", route=f"wf:{SLUG}")
    await work(tid)
    out = await tool._tra_loi({"op": "answer", "id": tid, "answer": "Chưa duyệt, viết ngắn hơn"}, ctx)
    n = steps.count("dang")
    task = await work(tid)
    check("a change request is passed on, and the new run asks again", not out.startswith("ERROR") and steps.count("dang") == n and task["status"] == "blocked"
          and bool(asks(tid).get("wait")), (out, task["status"]))


async def callers():
    """Who is refused, and with which status, on every route that reads or uses a code."""
    async with browser() as one:
        run, _ = await start(sid=new_chat())
        w = (await waits(one, run_id=run["id"]))[0]
        before, ran = row(run["id"]), list(steps)

        async def all_three(one, headers):
            return [await waits(one, headers=headers, run_id=run["id"]), (await decide(one, w, headers=headers)).status_code,
                    (await decide(one, w, headers=headers, decision="stop")).status_code]

        async def refused(name, want, headers, cookie=""):
            async with browser(cookie) as other:
                got = await all_three(other, headers)
            check(f"{name}: {want}", got == want, got)

        no = [403, 403, 403]
        await refused("no sign-in, a program on this machine", no, {})
        for site in ("cross-site", "same-site", "none"):
            await refused(f"no sign-in, Sec-Fetch-Site {site}", no, {"Sec-Fetch-Site": site})
        await refused("a link inside the dashboard", no, {"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Dest": "document"})

        conf = c.read_settings()
        conf["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau123")))}
        c.write_settings(conf)
        accounts.create("hoa", "Hoa")
        access.set_provider(lambda q: q["need"] == access.MEMBER, "test")
        token = c.create_api_token("ai")["token"]
        owner, member = c.new_session("", ""), c.new_session("", "", user="hoa")
        await refused("nobody signed in", [401, 401, 401], PAGE)
        await refused("a member", no, PAGE, member)
        await refused("an API token", no, {"Authorization": f"Bearer {token}", **PAGE})
        for site in ("cross-site", "same-site", "none"):
            await refused(f"the signed-in owner's browser, Sec-Fetch-Site {site}", no, {"Sec-Fetch-Site": site}, owner)
        check("none of them ran anything or changed the run", steps == ran and row(run["id"]) == before)
        async with browser(owner) as page:
            check("the signed-in owner reads it, also over plain http where a browser sends no fetch headers", (await waits(page, run_id=run["id"])) == [w]
                  and (await waits(page, headers={}, run_id=run["id"])) == [w])
            port = {"Host": "192.168.1.5:7777"}
            check("a page on another port of the same host is not it", await waits(page, headers={**port, "Origin": "http://192.168.1.5:3000"}, run_id=run["id"]) == 403
                  and await waits(page, headers={**port, "Origin": "http://192.168.1.5:7777"}, run_id=run["id"]) == [w])
            check("behind a proxy that hands on another port it is", await waits(page, headers={**port, "Origin": "http://192.168.1.5:8443", "X-Forwarded-Proto": "https"}, run_id=run["id"]) == [w])
            check("the owner approves", (await decide(page, w)).status_code == 200)
            await settled()
            check("and it runs on", steps.count("dang") == ran.count("dang") + 1)
        async with browser(Authorization=f"Bearer {token}") as program:
            tid = main.tasks_feature.store.enqueue(main.tasks_feature._ensure(B), "Bài bốn", "x", capability="files", status="ready", route=f"wf:{SLUG}")
            await main.tasks_feature._run_worker(main.tasks_feature.store.claim(tid, "w9"), "w9")
            r = await program.post("/kanban/task/answer", data={"id": tid, "answer": "Duyệt", "brain": B, "wait": "x"}, headers=PAGE)
            check("an API token cannot approve a job", r.status_code == 403 and r.json()["code"] == "approve_on_page", r.text)
        access.clear_provider()


def same_moment():
    """Two programs on one database that both read the wait before either writes: one of them takes it."""
    graph = workflow_graph.compile_workflow({"name": "x", "nodes": [{"id": "q", "kind": "wait_user"}, {"id": "b", "kind": "model_step", "agent": "a", "depends_on": ["q"]}]}, "x")
    base, settings = Path(tempfile.mkdtemp(prefix="wf-race-")), lambda: cfg
    enc, dec = (lambda s: "enc:" + s), (lambda s: s[4:])
    asked = {**cfg, "context_runtime": {**cfg["context_runtime"], "workflow_canary": {**cfg["context_runtime"]["workflow_canary"], "allowed_slugs": ["x"]}}}
    settings = lambda: asked  # noqa: E731
    rt = context_runtime.ObserveRuntime(base, settings_reader=settings)
    one = workflow_runtime.WorkflowCanary(rt, settings, None, enc, dec)
    for decision in ("approve", "approve", "stop"):
        trace = rt.start_turn("s", str(base), "workflow")
        one.prepare(trace, graph, "s")
        asyncio.run(one.run(trace, graph, "in", "s", step))
        code, both, got = one.load_state(trace.task_id)["pending_code"], threading.Barrier(2, timeout=10), []

        def press(what):
            mine = context_runtime.ObserveRuntime(base, settings_reader=settings)
            read = lambda s: (both.wait(), dec(s))[1]  # noqa: E731
            canary = workflow_runtime.WorkflowCanary(mine, settings, None, enc, read)
            got.append(canary.accept(trace.task_id, graph, "q", code)[2] if what == "approve" else canary.cancel(trace.task_id, "q", code))
        threads = [threading.Thread(target=press, args=(what,), daemon=True) for what in ("approve", decision)]
        [t.start() for t in threads]
        [t.join(60) for t in threads]
        check("both programs got their answer in time", not any(t.is_alive() for t in threads))
        check(f"approve and {decision} from two programs at the same moment: one is taken", sorted(got) == ["", "already_decided"], got)


async def everything():
    await just_ended()
    async with browser() as one:
        await main_flow(one)
        await restarts(one)
        await kanban(one)
    await callers()


same_moment()
with contextlib.redirect_stderr(printed):
    asyncio.run(everything())

ws = (SERVER / "main.py").read_text(encoding="utf-8")
old_page = ws[ws.index('action == "wf_resume"'):ws.index('action == "resume_now"')]
check("the chat socket takes no approval: an old page is asked to reload", "_claim_approval" not in old_page and "create_task" not in old_page and "Tải lại trang" in old_page)
tools = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "system").rglob("*.py")) + (SERVER / "mcp_hub.py").read_text(encoding="utf-8")
check("no tool names the routes or the runner's approval", not [x for x in ("workflows/approval", "_claim_approval", "_resume_job_workflow") if x in tools])

print("\nFAIL:" if fails else "\nOK - workflow_approval", fails or "")
faulthandler.cancel_dump_traceback_later()
sys.exit(1 if fails else 0)
