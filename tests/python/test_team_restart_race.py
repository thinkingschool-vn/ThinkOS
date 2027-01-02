"""A job that starts while the recovery after a restart is still at work is not taken for one the restart cut.

    python tests/run.py team_restart_race -v      (no network, no model)

The server takes requests before its first tick has ended `TeamRunner.recover`. A job claimed in that time used to look
like a cut one: its step ran a second time, paid twice, and the job stopped. Real stores, a stand-in engine.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-team-race-")
os.environ.pop("JAVIS_RESUME_AFTER_RESTART", None)
STATE = Path(os.environ["JAVIS_STATE_DIR"])

import sessions  # noqa: E402
import task_store  # noqa: E402
import team_runner as TR  # noqa: E402
import team_store  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:600]}" if extra != "" and not cond else ""))
    if not cond:
        fails.append(name)


async def until(what, limit=10.0):
    end = asyncio.get_running_loop().time() + limit
    while not what():
        if asyncio.get_running_loop().time() > end:
            return False
        await asyncio.sleep(0.01)
    return True


async def race(name, recover):
    """One job whose first model call waits for the gate, and `recover(world)` while it does. What came of it."""
    d = STATE / name
    d.mkdir()
    ss, ts = sessions.SessionStore(db_path=d / "sessions.db"), task_store.TaskStore(d / "kanban.sqlite3")
    tm, calls, gate = team_store.TeamStore(d / "team.sqlite3"), [], asyncio.Event()

    def engine_for(team, agent_key, role):
        async def run(req):
            calls.append(role)
            await gate.wait()
            return {"text": f"{role} xong", "tokens_in": 1, "tokens_out": 1}
        return "fake", "fake-model", run

    r = TR.TeamRunner(teams=tm, tasks=ts, sessions=ss, engine_for=engine_for,
                      agent_info=lambda brain, key: {"slug": "lan", "name": "Lan", "system": ""})
    tid = team_store.new_team_id()
    tm.create_team("B", name, "", ss.create_session(brain="B", channel=f"team:{tid}", title=name), team_id=tid,
                   members=[("ag_lan", "lan")], leader_key="ag_lan")
    job = r.submit(tid, "Viết bài", mentions=["ag_lan"], as_job=True, client_msg_id="j")["task_id"]
    await r.dispatch_once(wait=False)
    assert await until(lambda: calls), "the job did not start"
    rep = await recover(r, tm, ts, gate, job)
    gate.set()
    if rep["resumed"]:
        await r.resume_jobs(rep["resumed"])
    await r.wait_jobs()
    cut = [m["content"] for m in ss.get_team_messages_page(tm.get(tid)["session_id"], limit=100)["messages"]
           if "khởi động lại" in m["content"]]
    return {"rep": rep, "calls": calls, "status": ts.get_task(job)["status"], "cut": cut,
            "steps": [s["status"] for s in tm.steps(job)], "turns": [t["status"] for t in tm.turns(tid)]}


def unharmed(got):
    return (got["status"] == "done" and len(got["calls"]) == len(set(got["calls"])) and got["cut"] == []
            and set(got["steps"]) == {"done"} and not {"interrupted", "refunded"} & set(got["turns"])
            and not got["rep"]["resumed"] and not got["rep"]["blocked"])


async def outlives(r, tm, ts, gate, job):
    return await asyncio.to_thread(r.recover)


def ends_during(reader):
    async def recover(r, tm, ts, gate, job):
        """The job ends right after `reader` has read it as running."""
        loop, store = asyncio.get_running_loop(), tm if reader == "open_turns" else ts
        real = getattr(store, reader)

        def then_it_ends():
            rows = real()
            loop.call_soon_threadsafe(gate.set)
            asyncio.run_coroutine_threadsafe(until(lambda: ts.get_task(job)["status"] == "done" and not r._pool), loop).result()
            return rows
        setattr(store, reader, then_it_ends)
        try:
            return await asyncio.to_thread(r.recover)
        finally:
            setattr(store, reader, real)
    return recover


for name, how in (("outlives", outlives), ("ends after its turn was read", ends_during("open_turns")),
                  ("ends after its row was read", ends_during("team_running_tasks"))):
    got = asyncio.run(race(name.replace(" ", "-"), how))
    check(f"a job that {name}: each step once, not cut, done", unharmed(got), got)

print("ALL OK" if not fails else f"FAILED: {fails}")
raise SystemExit(1 if fails else 0)
