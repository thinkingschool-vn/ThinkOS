"""GET /attention: one read-only list of everything that waits for the owner in a brain.

    python tests/run.py attention

Work that waits for the owner lives in several stores: the Kanban board, team queues, workflow runs, Auto goals, loops
that paused themselves, and incidents. A page that reads only some of them says "nothing waits for you" while something
does. This route gathers them, each thing once, and names every source it could not read.

Real stores through the real route of main (no model is called), then the pure gathering function with fakes.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path

STATE = Path(tempfile.mkdtemp(prefix="javis-attention-")).resolve()
os.environ["JAVIS_STATE_DIR"] = str(STATE)
BRAINS = Path(tempfile.mkdtemp(prefix="javis-attention-brains-")).resolve()
os.environ["BRAINS_DIR"] = str(BRAINS)
BR, OTHER = BRAINS / "main", BRAINS / "other"
OTHER.mkdir()
(BR / "agents").mkdir(parents=True)
for slug, name in (("lan", "Lan"), ("minh", "Minh")):
    (BR / "agents" / f"{slug}.md").write_text(f"---\nname: {name}\nrole: Thành viên\n---\nBạn là {name}.\n",
                                              encoding="utf-8", newline="\n")

import main  # noqa: E402
import access  # noqa: E402
import accounts  # noqa: E402
import agent_jobs  # noqa: E402
import attention  # noqa: E402
import config as c  # noqa: E402
import job_marks  # noqa: E402
import once_ledger  # noqa: E402
import resonance_store  # noqa: E402
import team_retry  # noqa: E402
import workflow_runs  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:700]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


main._TEAM_API.deps.spawn = lambda coro: coro.close()
client = TestClient(main.app, base_url="http://127.0.0.1:8080")
B = str(BR)
store, loops = main.tasks_feature.store, main.loop_feature


def ask():
    r = client.get("/attention", params={"brain": B})
    return r.json() if r.status_code == 200 else {"items": [], "errors": [], "count": None, "http": r.status_code}


def keys_of(j):
    return [i["key"] for i in j["items"]]


def item(j, key):
    return next((i for i in j["items"] if i["key"] == key), {})


# ───────────── nothing waits, and asking creates nothing ─────────────
def state_files():
    return sorted(str(p.relative_to(STATE)) for p in STATE.rglob("*") if p.is_file())


files_before = state_files()
j = ask()
check("an empty brain: no items and no errors", j.get("ok") is True and j["count"] == 0 and j["errors"] == [], j)
made = [f for f in set(state_files()) - set(files_before) if "sessions" not in f]     # the server always has sessions.db
check("asking creates no store", not made, made)
check("nor a board", B not in store.board_roots())
check("asking creates no file in the brain", not (BR / "agents" / "javis-core.md").exists()
      and not (BR / "Javis").exists(), list(BR.rglob("*")))


# ───────────── real stores ─────────────
def job(title, **kw):
    return store.enqueue(B, title, title, status="ready", **kw)


def stop(tid, kind, result=""):
    store.claim(tid, "w1")
    store.block(tid, "w1", kind, "vì sao", result=result)


question = job("Gửi báo giá")
stop(question, "needs_input", "Đã soạn.\n[[NEEDS_INPUT]] Gửi cho chị Lan hay anh Minh?")
transient = job("Tải số liệu")
stop(transient, "transient")
finished_asking = job("Soạn email")
store.claim(finished_asking, "w1")
store.complete(finished_asking, "w1", "Đã soạn 3 email.\n[[NEEDS_INPUT]] Gửi luôn hay chờ duyệt?")
review = job("Viết bài", needs_approval=True)
store.claim(review, "w1")
store.complete(review, "w1", "Bài đã xong", needs_approval=True)
plain_done = job("Dọn ghi chú")
store.claim(plain_done, "w1")
store.complete(plain_done, "w1", "Xong")
job("Còn đang xếp hàng")

# Two jobs given to Lan: one asks, one stopped for a hitch that retries by itself.
owned = client.post("/agents/lan/jobs", params={"brain": B}, json={"text": "Soạn hợp đồng", "nonce": "n1"}).json()["task_id"]
stop(owned, "needs_input", "[[NEEDS_INPUT]] Kỳ hạn mấy tháng?")
owned_hitch = client.post("/agents/lan/jobs", params={"brain": B}, json={"text": "Đọc hộp thư", "nonce": "n2"}).json()["task_id"]
stop(owned_hitch, "transient")

# A team job blocked on Minh, with Lan as its coordinator.
team = client.post("/teams", params={"brain": B}, json={"name": "Ra mắt", "members": ["lan", "minh"],
                                                         "leader_slug": "lan"}).json()["team"]
akey = {m["slug"]: m["agent_key"] for m in team["members"]}
team_job = store.enqueue_team(B, team["team_id"], "Viết thông cáo", "Viết thông cáo", "m1", assignee_key=akey["minh"],
                              coordinator_key=akey["lan"], blocked_kind="needs_input", blocked_reason="Chọn tiêu đề")[0]

# A workflow waiting for approval that both assistants worked on, one run by the system assistant only, and one that a
# Kanban job started and asks about.
runs = workflow_runs.get_store()


def waiting_run(name, slugs, task_id="", source="web"):
    rid = runs.bat_dau(brain=B, slug=name.lower(), name=name, input="", source=source)
    for n, s in enumerate(slugs):
        runs.ghi_buoc(rid, n, agent=s, agent_slug=s, agent_key=akey.get(s, ""), output="ok")
    runs.ket_thuc(rid, "waiting", task_id=task_id)
    return rid


both = waiting_run("Dang-bai", ["lan", "minh"])
core_run = waiting_run("Tong-ket", ["javis-core"])
asked_by_job = waiting_run("Gui-thu", ["lan"], task_id="graph-1", source="kanban")
wf_job = job("Chạy quy trình gửi thư")
store.claim(wf_job, "w1")
store.ask(wf_job, "w1", "Workflow dừng chờ duyệt", qa_extra={"wf_wait": {"task_id": "graph-1", "node": "n1"}})

(BR / "Javis" / "loops").mkdir(parents=True, exist_ok=True)


def loop(slug, enabled=True, agent="", paused="3 lần lỗi liên tiếp"):
    (BR / "Javis" / "loops" / f"{slug}.md").write_text(
        f"---\nname: {slug}\nenabled: {str(enabled).lower()}\nmode: full\ninterval_min: 60\nagent: {agent}\n---\n\nViệc.\n",
        encoding="utf-8", newline="\n")
    loops._update_state(B, slug, auto_paused_reason=paused, last_run=time.time() - 7200)


loop("don-wiki")
loop("sitemap", agent="lan")
loop("da-tat", enabled=False)
loop("dang-chay-tot", paused="")


def incident(iid, source, ref, status="needs_you", brain=B, at=None):
    return {"id": iid, "source": source, "ref": ref, "brain": brain, "status": status, "title": f"Sự cố {iid}",
            "message": "Kết nối hết hạn", "error": "401", "at": at or time.time() - 3600, "last_at": time.time()}


old = [incident(f"old{n}", "reminder", f"o{n}", status="resolved") for n in range(60)]
INCIDENTS = [incident("inc_first", "reminder", "r0", at=time.time() - 90000), *old,
             incident("inc_kanban", "kanban", question), incident("inc_loop", "loop", f"{B}::don-wiki"),
             incident("inc_rem", "reminder", "r1"), incident("inc_open", "reminder", "r2", status="open"),
             incident("inc_other", "reminder", "r3", brain=str(OTHER))]
(STATE / "incidents.json").write_text(json.dumps({"incidents": INCIDENTS}, ensure_ascii=False), encoding="utf-8")

j = ask()
keys = keys_of(j)
sources = {i["source"] for i in j["items"]}
check("every source is read without an error", j["errors"] == [], j["errors"])
check("workflow waiting for review is listed", f"workflow:{both}" in keys, keys)
check("a job of two assistants is listed once", keys.count(f"workflow:{both}") == 1 and len(keys) == len(set(keys)), keys)
check("work of the system assistant is listed too", item(j, f"workflow:{core_run}").get("who", {}).get("slug") == "javis-core", keys)
check("a workflow approval its Kanban job already asks for is listed once",
      f"kanban:{wf_job}" in keys and f"workflow:{asked_by_job}" not in keys, keys)
check("unowned kanban question has an ask", (item(j, f"kanban:{question}").get("ask") or {}).get("kind") == "question", j)
q = item(j, f"kanban:{question}")
check("it belongs to the system assistant, opens on the Tasks page and carries a job record",
      q.get("who") == {"slug": "javis-core", "name": "ThinkOS Core"} and q.get("open") == {"kind": "work", "task_id": question}
      and q.get("source") == "kanban" and q.get("incident") is None, q)
own = item(j, f"kanban:{owned}")
check("an assistant's job says whose it is and keeps its record from the Jobs tab",
      own.get("who") == {"slug": "lan", "name": "Lan"} and own.get("source") == "chat"
      and own["job"]["id"] == f"kanban:{owned}" and own["ask"]["via"] == "answer", own)
check("both kinds of Kanban record have the same fields", set(q.get("job") or {}) == set(own.get("job") or {"x": 1}),
      set(q.get("job") or {}) ^ set(own.get("job") or {}))
check("a finished job that ends in a question is listed",
      (item(j, f"kanban:{finished_asking}").get("ask") or {}).get("via") == "followup", keys)
check("a job waiting for approval is listed", (item(j, f"kanban:{review}").get("ask") or {}).get("kind") == "review", keys)
check("a transient block is not the owner's", f"kanban:{transient}" not in keys and f"kanban:{owned_hitch}" not in keys, keys)
check("finished work is not listed", f"kanban:{plain_done}" not in keys, keys)
check("a team job is listed once, for the member it waits on", keys.count(f"team:{team_job}") == 1
      and item(j, f"team:{team_job}")["who"]["slug"] == "minh", keys)
check("auto-paused loop is listed once", keys.count("loop:don-wiki") == 1, keys)
check("with why it stopped", "3 lần lỗi" in ((item(j, "loop:don-wiki").get("job") or {}).get("last_error") or ""), j)
check("a paused loop of an assistant is listed under it", item(j, "loop:sitemap").get("who") == {"slug": "lan", "name": "Lan"}, keys)
check("a loop switched off, or running well, is not", not {"loop:da-tat", "loop:dang-chay-tot"} & set(keys), keys)
count_for = lambda ref: sum(1 for i in j["items"] if ref in i["key"] or ref in ((i["incident"] or {}).get("ref") or ""))  # noqa: E731
check("incident of the same job is not counted twice", count_for(question) == 1 and count_for("don-wiki") == 1, keys)
check("an incident of nothing else listed is there", (item(j, "incident:inc_rem").get("incident") or {})
      == {"id": "inc_rem", "source": "reminder", "ref": "r1", "message": "Kết nối hết hạn"}, keys)
check("an old incident is not lost behind newer ones", "incident:inc_first" in keys, keys)
check("an incident still being handled is not the owner's", "incident:inc_open" not in keys, keys)
check("incident of another brain is left out", "incident:inc_other" not in keys, keys)
check("count is the number of items", j["count"] == len(j["items"]) > 0, j["count"])
check("oldest first", [i["since"] for i in j["items"]] == sorted(i["since"] for i in j["items"])
      and keys[0] == "incident:inc_first", [(i["key"], i["since"]) for i in j["items"]])
check("every source appears", sources >= {"team", "chat", "workflow", "loop", "kanban", "incident"}, sources)



# ───────────── work whose assistant is gone, missing or not known yet ─────────────
def contents():
    """Every row of every store, to see whether a request changed one."""
    out = {}
    for db in sorted(STATE.rglob("*.sqlite3")) + sorted(STATE.rglob("*.db")):
        with closing(sqlite3.connect(db)) as con:
            out[db.name] = list(con.iterdump())
    return out


resonance = main._resonance_store()
owner = resonance_store.Principal("owner", "owner", B)
gone = {}
for slug in ("hoa", "nga"):     # one to delete, one whose file disappears
    (BR / "agents" / f"{slug}.md").write_text(f"---\nname: {slug.title()}\n---\nx\n", encoding="utf-8", newline="\n")
team2 = client.post("/teams", params={"brain": B}, json={"name": "Nhóm cũ", "members": ["hoa", "nga"],
                                                          "leader_slug": "hoa"}).json()["team"]
key2 = {m["slug"]: m["agent_key"] for m in team2["members"]}


def goal(slug, key, **state):
    gid = f"g_{slug}"
    with closing(resonance._conn()) as con:
        cols = {"id": gid, "brain_id": B, "owner": "owner", "revision": 1, "status": "active", "session_id": "",
                "request_ref": f"Mục tiêu {slug}", "idempotency_key": gid, "output_root": "x",
                "user_constraints_json": "[]", "budget_calls": 0, "calls_used": 0, "paused": 0, "created_at": 100.0,
                "updated_at": 100.0, **state}
        con.execute(f"INSERT INTO goals({','.join(cols)}) VALUES({','.join('?' * len(cols))})", tuple(cols.values()))
        con.execute("INSERT INTO goal_revisions VALUES(?,?,?,?,?,?,?)",
                    (gid, 1, "i1", json.dumps({"understanding": f"Mục tiêu {slug}"}), "tạo", "owner", 100.0))
        if key:
            con.execute("INSERT INTO goal_agents(goal_id,brain_id,agent_key,by,created_at) VALUES(?,?,?,?,?)",
                        (gid, B, key, "owner", 100.0))
        con.commit()
    return f"goal:{gid}"


def team_block(ref, kind, **keys):
    return "team:" + store.enqueue_team(B, team2["team_id"], ref, ref, ref, blocked_kind=kind, blocked_reason="Vì sao", **keys)[0]


gone["no leader"] = (team_block("Việc mất trưởng nhóm", "no_leader", coordinator_key=key2["hoa"]), "hoa")
gone["assignee removed"] = (team_block("Việc mất người làm", "assignee_removed", assignee_key=key2["hoa"]), "hoa")
gone["goal of a deleted assistant"] = (goal("hoa", key2["hoa"], run_state="blocked", block_reason="budget"), "hoa")
gone["team job of a missing assistant"] = (team_block("Việc của người vắng", "needs_input", assignee_key=key2["nga"]), "nga")
gone["goal of a missing assistant"] = (goal("nga", key2["nga"], paused=1), "nga")
gone["goal given to no assistant"] = (goal("khong_ai", "", paused=1), "javis-core")
running_goal = goal("dang_chay", key2["hoa"], run_state="running")
client.post("/agents/delete", data={"slug": "hoa", "brain": B})
(BR / "agents" / "nga.md").unlink()
resonance.agent_mark_missing(B, key2["nga"])
check("the two assistants are as the test means them",
      {a["slug"]: a["status"] for a in resonance.agents(B, include_retired=True) if a["slug"] in ("hoa", "nga")}
      == {"hoa": "retired", "nga": "missing"}, resonance.agents(B, include_retired=True))

gone["run waiting before any assistant step"] = (f"workflow:{waiting_run('Mo-dau', [])}", "javis-core")
gone["run of a deleted assistant"] = (f"workflow:{waiting_run('Nguoi-cu', ['hoa'])}", "javis-core")
crowd = [f"workflow:{waiting_run(f'Dong-{n}', ['minh'])}" for n in range(60)]

before = contents()
j = ask()
check("no request writes to a store", contents() == before, [n for n, v in contents().items() if v != before.get(n)])
check("no error", j["errors"] == [], j["errors"])
for what, (key, who) in gone.items():
    check(f"{what}: listed once, under {who}", keys_of(j).count(key) == 1 and item(j, key)["who"]["slug"] == who,
          (key, item(j, key).get("who")))
check("each of them opens somewhere and carries a job", all(item(j, k).get("open") and item(j, k)["job"]["bucket"] == "needs_you"
                                                           for k, _ in gone.values()))
check("a goal that runs is not the owner's", running_goal not in keys_of(j))
check("more open runs than the Jobs tab reads are all listed", set(crowd) <= set(keys_of(j)))
check("what had an assistant keeps it", item(j, f"team:{team_job}")["who"]["slug"] == "minh"
      and item(j, f"workflow:{both}")["who"]["slug"] == "lan")
(BR / "agents" / "nga.md").write_text("---\nname: Nga\n---\nx\n", encoding="utf-8", newline="\n")
j = ask()
check("a missing assistant whose file is back is still listed, by name",
      item(j, gone["goal of a missing assistant"][0]).get("who") == {"slug": "nga", "name": "Nga"}, item(j, gone["goal of a missing assistant"][0]))
keys = keys_of(j)

# ───────────── a workflow started by a Kanban job: the job speaks for its run ─────────────
# The real worker and the real run history; only the workflow itself is a stand-in that stops at an approval step.
feature = main.tasks_feature


async def gate(_brain, slug, input="", tools=None, source="other", session_id="", mode=None):
    async def steps():
        yield {"type": "start"}
        yield {"type": "wait_user", "node": "duyet", "task_id": f"graph-{time.time_ns()}", "prompt": "Duyệt nhé"}
    async for ev in main._ghi_lich_su(steps(), brain=B, slug=slug, name=slug, input=input, source=source, session_id=session_id):
        yield ev


def work(tid):
    """One round of the Kanban worker on this job."""
    asyncio.run(feature._run_worker(store.claim(tid, "w9"), "w9"))


def runs_of(slug):
    return [r for r in runs.gan_nhat(B, slug=slug) if r["status"] == "waiting"]


def listed(tid, slug):
    """(whether the job is listed, how many of the workflow's runs are)."""
    got = ask()
    mine = {f"workflow:{r['id']}" for r in runs_of(slug)}
    return f"kanban:{tid}" in keys_of(got), len(mine & set(keys_of(got)))


def gated(slug):
    tid = job(f"Chạy {slug}", capability="files", route=f"wf:{slug}")
    work(tid)
    return tid


real_workflow, feature.deps.execute_workflow = feature.deps.execute_workflow, gate
approval = gated("duyet-bai")
check("the worker leaves the run waiting, marked as a Kanban run", [r["source"] for r in runs_of("duyet-bai")] == ["kanban"],
      runs_of("duyet-bai"))
check("job blocked with its question: the job is listed, not the run", listed(approval, "duyet-bai") == (True, 0), store.get_task(approval))
store.answer(approval, "Duyệt")
check("answered and queued: neither is listed", store.get_task(approval)["status"] == "ready"
      and listed(approval, "duyet-bai") == (False, 0), listed(approval, "duyet-bai"))
store.claim(approval, "w9")
check("answered and running: neither is listed", listed(approval, "duyet-bai") == (False, 0))
store.complete(approval, "w9", "Xong", metadata=store.get_task(approval)["metadata"])
check("done: neither is listed", listed(approval, "duyet-bai") == (False, 0))
store.move(approval, "archived")
check("archived: neither is listed", listed(approval, "duyet-bai") == (False, 0))
check("though the run still waits in its store", len(runs_of("duyet-bai")) == 1)
store.purge_terminal(B, statuses=("archived",))
check("job deleted for good: its run is not listed", store.get_task(approval) is None and listed(approval, "duyet-bai") == (False, 0))

changed = gated("doi-mau")
store.answer(changed, "Chưa duyệt, đổi màu xanh")
work(changed)
check("a change request starts a new run while the old one still waits", len(runs_of("doi-mau")) == 2, runs_of("doi-mau"))
check("and only the job is listed", listed(changed, "doi-mau") == (True, 0), listed(changed, "doi-mau"))

noted = gated("them-dan")
store.answer(noted, "Duyệt")
store.followup(noted, "Viết ngắn hơn")
store.claim(noted, "w9")
store.ask(noted, "w9", "Ngắn cỡ nào?")
check("an approval asked before the last question: the job is listed once, its run is not",
      "wf_wait" not in store.get_task(noted)["metadata"]["qa"][-1] and listed(noted, "them-dan") == (True, 0))

real_unknowns, said = once_ledger.unknowns, []
once_ledger.unknowns = lambda _job: said and [{"fp": "f", "tool": "gui_mail", "target": "a", "started_at": 1.0}] or said.append(1) or []
try:
    unsure = gated("gui-mail")
finally:
    once_ledger.unknowns = real_unknowns
t = store.get_task(unsure)
check("an outside action of unknown result: the job asks, without the approval's id",
      t["status"] == "blocked" and t["block_kind"] == "needs_input" and t["metadata"].get("once_pending") is True
      and "wf_wait" not in t["metadata"]["qa"][-1] and len(runs_of("gui-mail")) == 1, t)
check("and the job itself is listed, not its run", listed(unsure, "gui-mail") == (True, 0), listed(unsure, "gui-mail"))
feature.deps.execute_workflow = real_workflow
web_run = waiting_run("Tu-chay", [])
check("a waiting run no Kanban job started is listed", f"workflow:{web_run}" in keys_of(ask()))


# ───────────── a run the owner started in the workflow's chat, and answered ─────────────
# The real resume path and the real run history; only the steps are a stand-in.
seen_while_running = {}


def resume_with(*events):
    """main's resume of this waiting run, with `events` from its steps. What /attention says is read after each one."""
    async def steps(*_a, **_k):
        for ev in events:
            yield ev
    async def go():
        runs.resumed(answered)      # what main._claim_approval does once it has taken the approval
        async for ev in main._approved_events({"run": runs.lay(answered), "state": {}}):
            got = await asyncio.to_thread(ask)
            seen_while_running[ev["type"]] = (f"workflow:{answered}" in keys_of(got), runs.lay(answered)["status"])
    real, main._execute_workflow_resume_raw = main._execute_workflow_resume_raw, steps
    try:
        asyncio.run(go())
    finally:
        main._execute_workflow_resume_raw = real


answered = waiting_run("Tu-dang", ["lan"], task_id="graph-web")
with closing(sqlite3.connect(runs.path)) as con:      # asked yesterday, answered now
    con.execute("UPDATE workflow_runs SET started_at=?, finished_at=? WHERE id=?",
                (time.time() - 90000, time.time() - 80000, answered))
    con.commit()
check("before the answer it is listed", f"workflow:{answered}" in keys_of(ask()))
refused = asyncio.run(main.execute_workflow_resume(B, "tu-dang", "graph-web", "duyet", "ABC").__anext__())
check("a wrong code answers nothing: it stays listed", refused.get("refused") and f"workflow:{answered}" in keys_of(ask()), refused)
resume_with({"type": "resume", "reused": 1}, {"type": "step_start", "i": 1, "agent": "Lan", "agent_slug": "lan"},
            {"type": "wait_user", "node": "duyet-2", "task_id": "graph-web"})
check("approved: it runs and is not listed, however long ago it started",
      seen_while_running["resume"] == (False, "running") and seen_while_running["step_start"] == (False, "running"), seen_while_running)
check("it asks again: listed again", f"workflow:{answered}" in keys_of(ask()))
resume_with({"type": "resume", "reused": 2}, {"type": "done", "result": "Xong"})
check("done: not listed", f"workflow:{answered}" not in keys_of(ask()) and runs.lay(answered)["status"] == "done")

cut_off = waiting_run("Dut-doan", ["lan"])
check("only a waiting run is taken up again", runs.resumed(cut_off) is True and runs.resumed(cut_off) is False
      and runs.resumed(answered) is False and runs.lay(answered)["status"] == "done")
stale_rows = lambda after: [r["id"] for _, r in agent_jobs.waiting_runs(runs.open_runs_to_ask_about(B).rows, None, time.time() + after)]  # noqa: E731
check("a resumed run still running many hours after the approval is the owner's again",
      f"workflow:{cut_off}" not in stale_rows(0) and f"workflow:{cut_off}" in stale_rows(agent_jobs.STALE_RUN + 60))
check("a crash during a resumed run closes it at the next start, as any run", cut_off in
      [r["id"] for r in runs.close_cut(time.time() + 1, "restart")] and runs.lay(cut_off)["status"] == "error")


# ───────────── a team job that runs again by itself ─────────────
retrying = team_block("Gặp lỗi mạng", team_retry.BLOCK_KIND, assignee_key=key2["nga"])
retrying_lan = "team:" + store.enqueue_team(B, team["team_id"], "Lỗi mạng", "Lỗi mạng", "m2", assignee_key=akey["minh"],
                                            blocked_kind=team_retry.BLOCK_KIND, blocked_reason="529")[0]
check("a team job waiting for its own retry is not the owner's", not {retrying, retrying_lan} & set(keys_of(ask())))
checking = team_block("Đang nghiệm thu", "acceptance_checking", assignee_key=key2["nga"])
checking_lan = "team:" + store.enqueue_team(B, team["team_id"], "Đang kiểm", "Đang kiểm", "m3", assignee_key=akey["minh"],
                                            blocked_kind="acceptance_checking", blocked_reason="Đang kiểm")[0]
failed_check = team_block("Kiểm không đạt", "acceptance_failed", assignee_key=key2["nga"])
got = keys_of(ask())
check("nor is one whose result is being checked, until the check fails",
      not {checking, checking_lan} & set(got) and failed_check in got, got)
tab = client.get("/agents/minh/jobs", params={"brain": B, "source": "team"}).json()["jobs"]
check("the Jobs tab still shows both as before",
      [x["bucket"] for x in tab if x["id"] in (retrying_lan, checking_lan)] == ["needs_you"] * 2, tab)
j = ask()
keys = keys_of(j)

# A finished job the owner pressed Done on stays out, as on the Jobs tab.
job_marks.set_state(B, [f"kanban:{plain_done}"], "archived")
check("marked jobs stay out", ask()["count"] == j["count"])


# ───────────── one source breaks: it is named, the rest stays ─────────────
def boom(*_a, **_k):
    raise OSError(13, "Permission denied", "C:/secret/place.json")


def broken(obj, attr, source, gone, kept):
    real = getattr(obj, attr)
    setattr(obj, attr, boom)
    try:
        out = ask()
    finally:
        setattr(obj, attr, real)
    named = [e["source"] for e in out["errors"]]
    check(f"broken {source}: named, the rest stays", source in named and len(named) == len(set(named))
          and gone not in keys_of(out) and kept in keys_of(out), (out.get("http"), named, keys_of(out)))
    check(f"broken {source}: no file path in the error", "secret" not in json.dumps(out["errors"]), out["errors"])


broken(loops, "list_loops", "loops", "loop:don-wiki", f"kanban:{question}")
broken(store, "live_tasks", "kanban", f"kanban:{question}", "loop:don-wiki")
broken(main.incident_desk, "read", "incidents", "incident:inc_rem", "loop:don-wiki")
broken(workflow_runs, "get_store", "workflow", f"workflow:{both}", "loop:don-wiki")
broken(main._TEAM_API, "teams", "team", "nothing", f"team:{team_job}")
broken(store, "blocked_team_jobs", "team", gone["no leader"][0], f"team:{team_job}")
broken(resonance, "waiting_goal_rows", "auto", gone["goal of a deleted assistant"][0], "loop:don-wiki")
broken(main, "agents_index", "agents", "nothing", f"kanban:{owned}")
broken(main, "_resonance_store", "agents", gone["goal of a deleted assistant"][0], f"team:{team_job}")

good = (STATE / "incidents.json").read_text(encoding="utf-8")
(STATE / "incidents.json").write_text("{half", encoding="utf-8")
check("a damaged incident file is an error, not an empty list", [e["source"] for e in ask()["errors"]] == ["incidents"])
check("the desk itself still reads it as empty", main.incident_desk.list() == [])
(STATE / "incidents.json").write_text(good, encoding="utf-8")

state_file = BR / "Javis" / "loop-state.json"
good = state_file.read_text(encoding="utf-8")
state_file.write_text("{half", encoding="utf-8")
ask()
time.sleep(2.1)     # past damaged_store.WRITTEN_WITHIN_S, when a normal read would move the file aside
check("a damaged loop state is an error", "loops" in [e["source"] for e in ask()["errors"]])
check("and asking leaves that file alone", state_file.read_text(encoding="utf-8") == "{half"
      and not list(state_file.parent.glob("*.damaged-*")))
state_file.write_text(good, encoding="utf-8")

lp = BR / "Javis" / "loops" / "don-wiki.md"
good = lp.read_text(encoding="utf-8")
lp.write_text("not a loop file", encoding="utf-8")
out = ask()
check("a paused loop whose file cannot be read is an error, the other loops stay",
      [e["source"] for e in out["errors"]] == ["loops"] and "loop:sitemap" in keys_of(out), out["errors"])
lp.write_text(good, encoding="utf-8")
check("all sources back: the same list again", keys_of(ask()) == keys)


# ───────────── a limit cuts the board ─────────────
real_limit = agent_jobs.KANBAN_LIMIT
size = store.board_size(B)
try:
    agent_jobs.KANBAN_LIMIT = size
    check("a board of exactly the limit is read whole", ask()["errors"] == [])
    agent_jobs.KANBAN_LIMIT = size - 1
    out = ask()
finally:
    agent_jobs.KANBAN_LIMIT = real_limit
check("a board larger than the limit is named, so the page does not say that nothing waits",
      [e["source"] for e in out["errors"]] == ["kanban"] and str(size) in out["errors"][0]["error"] and out["count"] > 0, out["errors"])


# ───────────── the gathering itself, with fakes ─────────────
NOW = 1000.0


def rec(jid, source="auto", at=10.0, **kw):
    return dict({"id": jid, "source": source, "title": jid, "bucket": "needs_you", "updated_at": at, "roles": ["worker"],
                 "open": {"kind": "chat"}}, **kw)


def gather(jobs=None, agents=("a", "b"), **kw):
    src = dict({"kanban": lambda: [], "loops": lambda: [], "incidents": lambda: []}, **kw)
    return attention.collect([{"slug": s, "name": s.upper()} for s in agents],
                             jobs_of=lambda s: (jobs or {}).get(s) or {"jobs": [], "errors": []}, now=NOW, **src)


out = gather({"a": {"jobs": [rec("goal:1", roles=["verifier_legacy"])], "errors": []},
              "b": {"jobs": [rec("goal:1", resume={"goal_id": "1"})], "errors": []}})
check("a goal shared with its old reviewer belongs to the assistant that does it",
      out["count"] == 1 and out["items"][0]["who"]["slug"] == "b" and out["items"][0]["job"].get("resume"), out)
err = {"source": "team", "error": "OperationalError: locked"}
out = gather({"a": {"jobs": [], "errors": [err]}, "b": {"jobs": [rec("goal:2")], "errors": [err]}})
check("errors of the assistants reach the answer, once per source", out["errors"] == [err] and out["count"] == 1, out)


def one_broken(slug):
    if slug == "a":
        raise RuntimeError("bad")
    return {"jobs": [rec("goal:3")], "errors": []}


out = attention.collect([{"slug": "a", "name": "A"}, {"slug": "b", "name": "B"}], jobs_of=one_broken,
                        kanban=lambda: [], loops=lambda: [], incidents=lambda: [], now=NOW)
check("one broken assistant is named, the others stay", [e["source"] for e in out["errors"]] == ["agent:a"]
      and [i["key"] for i in out["items"]] == ["goal:3"], out)
out = gather({"a": {"jobs": [rec("goal:old", at=5), rec("goal:unknown", at=0), rec("goal:new", at=50)], "errors": []}})
check("an unknown time is 0 and sorts last", [i["key"] for i in out["items"]] == ["goal:old", "goal:new", "goal:unknown"]
      and out["items"][-1]["since"] == 0, out)
hand = {"id": "h", "status": "blocked", "block_kind": "handover", "title": "Việc nhận lại", "updated_at": 5}
out = gather({"a": {"jobs": [rec("kanban:h", "chat", ask={"kind": "stuck"})], "errors": []}}, kanban=lambda: [hand])
check("a job handed over waits for the owner", [i["key"] for i in out["items"]] == ["kanban:h"], out)
out = gather(loops=boom, kanban=lambda: [hand])
check("a broken source is named, the rest stays", out["errors"][0]["source"] == "loops" and out["count"] > 0, out)
out = gather(loops=lambda: [None, {"slug": "x", "name": "X", "enabled": True, "auto_paused_reason": "r"}],
             incidents=lambda: [{"id": "i1", "status": "needs_you", "source": "webhook", "ref": "h", "at": "junk", "error": "E"}])
check("one bad row does not hide the others", {"loop:x", "incident:i1"} <= {i["key"] for i in out["items"]}
      and [e["source"] for e in out["errors"]] == ["loops"], out)

pages = {"": {"jobs": [rec("goal:1")], "errors": [], "next": "1"}, "1": {"jobs": [rec("goal:2")], "errors": [err], "next": None}}
got = attention.all_pages(lambda cursor: pages[cursor])
check("every page is read", [x["id"] for x in got["jobs"]] == ["goal:1", "goal:2"] and got["errors"] == [err], got)

many = [store.enqueue(B, f"Việc số {n}", "x", status="ready", idempotency_key=agent_jobs.assign_key(
    akey["minh"], "minh", f"many{n}")) for n in range(agent_jobs.MAX_PAGE + 20)]
for tid in many:
    stop(tid, "needs_input")
check("more waiting jobs than one page holds are all listed", {f"kanban:{t}" for t in many} <= set(keys_of(ask())))


# ───────────── only the owner ─────────────
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau123")))}
c.write_settings(cfg)
accounts.create("hoa", "Hoa")
access.set_provider(lambda q: q["need"] == access.MEMBER, "test")


def status_for(token):
    """A new client each time: the server may answer a request by setting the session cookie again."""
    one = TestClient(main.app)
    if token:
        one.cookies.set("javis_session", token)
    return one.get("/attention", params={"brain": B}).status_code


owner_status = status_for(c.new_session("", ""))
check("the owner is served", owner_status == 200, owner_status)
check("no sign-in is refused", status_for("") == 401)
check("a member is refused", status_for(c.new_session("", "", user="hoa")) == 403)
access.clear_provider()

if fails:
    print(f"\nFAIL - test_attention: {len(fails)}")
    raise SystemExit(1)
print("\nOK - test_attention: all pass")
