"""The report of a Kanban job that was over when its server ended, before the report was out (tasks.py, task_store.py)."""
import asyncio
import os
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="thinkos-cut-report-"))

import pytest

from _paths import SERVER  # noqa: F401

import tasks as tasks_mod
import thinkos_line


def feature(tmp_path, told):
    async def report(chat_id, text, **more):
        told.append((text, more))
        return True, ""
    brain = tmp_path / "brain"
    brain.mkdir(exist_ok=True)
    return tasks_mod.TasksFeature(tasks_mod.TasksDeps(
        brain_root=lambda _b: str(brain), atomic_write_text=lambda p, t: None, execute_workflow=None,
        workflows_dir=None, build_system_prompt=None, aux_model=None, safe_tools=[], state_dir=tmp_path,
        scheduler_brains=lambda: [str(brain)], report=report)), str(brain.resolve())


def over(one, root, title, how="done"):
    """A job whose run is over, and nothing after that."""
    job = one.store.enqueue(root, title, title, status="ready")
    one.store.claim(job, "w")
    if how == "done":
        one.store.complete(job, "w", "Kết quả")
    else:
        one.store.block(job, "w", "capability", "cần quyền")
    return job


async def start_and_tick(one):
    one.start()
    await one.tick()
    await asyncio.gather(*list(one._bg))


def test_it_is_told_once_at_the_next_start(tmp_path):
    first, root = feature(tmp_path, [])
    job = over(first, root, "Viết bài")
    before = first.store.get_task(job)
    first.store.close()

    async def starts():
        counts = []
        for _ in range(2):
            told = []
            one, _root = feature(tmp_path, told)
            await start_and_tick(one)
            counts.append(len(told))
            if told:
                assert "Viết bài" in told[0][0] and told[0][1]["dedup"] == f"task:{job}:done:{before['updated_at']}"
            assert one.store.get_task(job)["updated_at"] == before["updated_at"]    # part of the key of the report
            await one.shutdown()
        return counts
    assert asyncio.run(starts()) == [1, 0]


def test_a_blocked_job_is_told_after_the_wait_for_others_was_cut(tmp_path, monkeypatch):
    first, root = feature(tmp_path, [])
    job = over(first, root, "Gửi thư", "blocked")
    monkeypatch.setattr(tasks_mod, "BAO_GOM_GIAY", 0.05)

    async def first_server():
        await first._report_once(first.store.get_task(job))     # in the basket, and the server ends
        for waiting in first._hen_bao.values():
            waiting.cancel()
        first._ro_bao.clear()
        assert first.store.unreported() == [job]
        first.store.close()

    async def next_server():
        told = []
        one, _root = feature(tmp_path, told)
        await start_and_tick(one)
        await asyncio.gather(*list(one._hen_bao.values()))
        assert len(told) == 1 and "Gửi thư" in told[0][0] and one.store.unreported() == []
        await one.shutdown()
    asyncio.run(first_server())
    asyncio.run(next_server())


@pytest.mark.parametrize("change", ["archived", "ready"])
def test_a_job_that_moved_on_is_not_told(tmp_path, change):
    first, root = feature(tmp_path, [])
    job = over(first, root, "Cũ")
    assert first.store.move(job, change)
    assert first.store.unreported() == []
    first.store.close()


@pytest.mark.parametrize("how", ["done", "failed"])
def test_a_voice_job_is_not_told_again(tmp_path, how):
    """main.py closes its card by itself and tells the chat of the call."""
    first, root = feature(tmp_path, [])
    job = first.store.enqueue(root, "Hỏi giá", "Hỏi giá", status="running", created_by="voice")
    first.store.complete(job, "", "đã đọc") if how == "done" else first.store.block(job, "", "voice_bg", "hỏng")
    assert first.store.unreported() == []
    first.store._db.execute("UPDATE tasks SET report_due=1")        # as the first build of this version marked it
    first.store._db.commit()
    assert first.store.unreported() == []
    first.store.close()


@pytest.mark.parametrize("part", ["_specify", "_execute", "_check_acceptance"])
@pytest.mark.parametrize("breaks", [False, True])
@pytest.mark.parametrize("empty", [True, False])
def test_a_job_cut_by_the_stop_goes_back_to_the_queue(tmp_path, monkeypatch, part, breaks, empty):
    """With Python alone. The AI was ended with the server: no attempt is counted and nobody is told."""
    told = []
    one, root = feature(tmp_path, told)
    job = one.store.enqueue(root, "Viết bài", "Viết bài", status="ready",
                            capability="auto" if part == "_specify" else "files")

    async def ended(_task, *_more):
        thinkos_line.stop()
        if breaks:
            raise RuntimeError("ended by signal 15")
        return {"_specify": (one._heuristic_spec(one.store.get_task(job)), ""),
                "_execute": ("", "ended by signal 15", False, {}),
                "_check_acceptance": (False, "", "empty") if empty else (True, "", "unverified")}[part]

    async def ran(_task):
        return ("" if part == "_check_acceptance" and not breaks and empty else "Kết quả"), "", False, {}
    monkeypatch.setattr(one, "_execute", ran)
    monkeypatch.setattr(one, part, ended)

    async def play():
        assert await one._claim_and_spawn(job)
        await asyncio.gather(*list(one._workers.values()))
        assert not await one._claim_and_spawn(job)          # the next server starts it
    try:
        asyncio.run(play())
    finally:
        thinkos_line.configure(None, None)
    card = one.store.get_task(job)
    assert (card["status"], card["attempts"], told) == ("ready", 0, []), card
    one.store.close()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
