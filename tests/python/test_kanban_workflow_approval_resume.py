"""An approval answered on the Tasks page runs the workflow on from the step it stopped at.

    python tests/python/test_kanban_workflow_approval_resume.py

Owner, 17/11/2026: "SAO TÔI DUYỆT RỒI MÀ CỨ BÁO DUYỆT LẠI HOÀI VẬY". A workflow job queued on Kanban stops at an
approval step. Answering it used to start the workflow again from step one with the answer in the brief, and step one
leads straight back to the same approval step, so every "Duyệt" opened a new run that asked again (six runs of one job
on one afternoon). A plain approval now resumes the stopped run; a change request still starts again with the answer.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
from pathlib import Path

from tasks import TasksDeps, TasksFeature, la_loi_duyet


def _atomic(path, text):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _feature(tmp_path, calls, resume=True, resume_works=True, used_before=False):
    brain = tmp_path / "brain"
    brain.mkdir(parents=True, exist_ok=True)

    async def _workflow(_brain, slug, input="", tools=None, **_k):
        calls.append(("run", slug, input))
        yield {"type": "start"}
        yield {"type": "step_start", "node": "content"}
        yield {"type": "wait_user", "node": "duyet-content", "task_id": "wft_1",
               "prompt": "DUYỆT CONTENT"}

    async def _resume(_brain, slug, task_id, node, tools=None, mode=None):
        calls.append(("resume", slug, task_id, node))
        if not resume_works:
            yield {"type": "error", "refused": "workflow_revision_mismatch", "content": "The workflow was edited."}
            return
        if used_before:
            # main._resume_job_workflow when this approval was taken already.
            yield {"type": "error", "refused": "already_decided", "content": "This step was already decided."}
            return
        yield {"type": "resume", "reused": 2}
        yield {"type": "step_start", "node": "dung-clip"}
        yield {"type": "done", "result": "Đã qua mốc duyệt, chạy xong."}

    deps = TasksDeps(
        brain_root=lambda v: str(brain), atomic_write_text=_atomic, execute_workflow=_workflow,
        workflows_dir=lambda b: Path(brain) / "workflows", build_system_prompt=lambda b: "system",
        aux_model=lambda: None, safe_tools=["Read", "Write"], state_dir=tmp_path / "state",
        scheduler_brains=lambda: [str(brain)],
        execute_workflow_resume=_resume if resume else None,
    )
    return TasksFeature(deps), str(brain)


WAIT = "wft_1:duyet-content"


async def _stop_at_gate(feature, brain):
    """Queue a workflow job and run it once: it stops at the approval step, as on the owner's board."""
    root = feature._ensure(brain)
    tid = feature.store.enqueue(root, "SKY tập 0", "chạy quy trình", capability="files", status="ready",
                                route="wf:san-xuat-clip-sky")
    task = feature.store.get_task(tid)
    result, error, needs_input, meta = await feature._execute(task)
    assert needs_input and not error
    assert feature.store.claim(tid, "w")
    feature.store.ask(tid, "w", "Workflow dừng chờ duyệt bước 'duyet-content'", result=result,
                      qa_extra={"wf_wait": meta["wf_wait"]})
    return tid


def test_plain_approval_resumes_instead_of_starting_again(tmp_path):
    calls = []
    feature, brain = _feature(tmp_path, calls)

    async def go():
        tid = await _stop_at_gate(feature, brain)
        got = await feature.answer(tid, "Duyệt V006.", on_page=True, wait=WAIT)
        assert got["ok"], got
        return await feature._execute(feature.store.get_task(tid))

    result, error, needs_input, _meta = asyncio.run(go())
    assert calls[0][0] == "run"
    assert calls[1] == ("resume", "san-xuat-clip-sky", "wft_1", "duyet-content")
    assert len(calls) == 2, calls                      # never a second fresh run
    assert not needs_input and not error
    assert "chạy xong" in result


def test_change_request_still_starts_again_with_the_answer(tmp_path):
    calls = []
    feature, brain = _feature(tmp_path, calls)

    async def go():
        tid = await _stop_at_gate(feature, brain)
        feature.store.answer(tid, "Chưa duyệt V004. Lập V005 đổi màu cyan.")
        return await feature._execute(feature.store.get_task(tid))

    asyncio.run(go())
    assert [c[0] for c in calls] == ["run", "run"]
    assert "Lập V005 đổi màu cyan" in calls[1][2]


def test_an_approval_that_cannot_be_taken_up_asks_and_starts_nothing(tmp_path):
    calls = []
    feature, brain = _feature(tmp_path, calls, resume_works=False)

    async def go():
        tid = await _stop_at_gate(feature, brain)
        assert (await feature.answer(tid, "duyệt", on_page=True, wait=WAIT))["ok"]
        return await feature._execute(feature.store.get_task(tid))

    result, error, needs_input, meta = asyncio.run(go())
    assert [c[0] for c in calls] == ["run", "resume"]
    assert needs_input and not error and meta["wf_restart"] and "chạy lại" in result


def test_without_resume_wired_the_old_path_is_kept(tmp_path):
    calls = []
    feature, brain = _feature(tmp_path, calls, resume=False)

    async def go():
        tid = await _stop_at_gate(feature, brain)
        assert (await feature.answer(tid, "Duyệt", on_page=True, wait=WAIT))["ok"]
        return await feature._execute(feature.store.get_task(tid))

    asyncio.run(go())
    assert [c[0] for c in calls] == ["run", "run"]


def test_an_approval_that_was_used_is_not_used_again(tmp_path):
    """The approved step was started before and the run did not get to its end: the job asks, and starts nothing."""
    calls = []
    feature, brain = _feature(tmp_path, calls, used_before=True)

    async def go():
        tid = await _stop_at_gate(feature, brain)
        assert (await feature.answer(tid, "ok", on_page=True, wait=WAIT))["ok"]
        return await feature._execute(feature.store.get_task(tid))

    _result, error, needs_input, meta = asyncio.run(go())
    assert [c[0] for c in calls] == ["run", "resume"]
    assert needs_input and not error and "wf_wait" not in meta


def test_only_the_owners_page_approves(tmp_path):
    calls = []
    feature, brain = _feature(tmp_path, calls)

    async def go():
        tid = await _stop_at_gate(feature, brain)
        assert "code" not in feature.store.get_task(tid)["metadata"]["qa"][-1]["wf_wait"]
        refused = await feature.answer(tid, "Duyệt", by="chat")
        late = await feature.answer(tid, "Duyệt", on_page=True, wait="wft_1:another-step")
        # Written past the door: an answer without the page's approval starts the workflow again, it approves nothing.
        feature.store.answer(tid, "Duyệt")
        await feature._execute(feature.store.get_task(tid))
        return refused, late

    refused, late = asyncio.run(go())
    assert refused["code"] == "approve_on_page" and late["code"] == "other_wait"
    assert [c[0] for c in calls] == ["run", "run"]


def test_only_the_command_itself_restarts():
    import json

    from workflow_approval import asks_to_restart
    words = [json.loads((ROOT / "dashboard" / "i18n" / f"{x}.json").read_text(encoding="utf-8"))["wfa.restart"] for x in ("vi", "en")]
    for yes in (*words, "chạy lại", "Chạy lại.", "CHẠY LẠI!", "chay lai", "làm lại từ đầu", "ok chạy lại", "OK, chạy lại đi", "chạy lại nhé", "chạy lại giúp tôi",
                "chạy lại cả quy trình từ đầu nhé", "run again", "Run it again, please", "rerun", "restart", "start over", "ok, restart from the start"):
        assert asks_to_restart(yes), yes
    for no in ("khỏi chạy lại", "không cần phải chạy lại", "Xong rồi, không cần phải chạy lại", "đừng có mà chạy lại", "đừng chạy lại", "tôi đã chạy lại bằng tay rồi",
               "huỷ, chạy lại làm gì", "chạy lại có gửi trùng không?", "chạy lại?", "No need to run again, it was sent", "you don't need to run it again", "cannot run again",
               "I already restarted it by hand", "Chưa xong, chạy lại", "chạy lại, viết ngắn hơn", "đã gửi rồi", "ok", "đi", "", None):
        assert not asks_to_restart(no), no


def test_what_counts_as_a_plain_approval():
    for yes in ("Duyệt", "duyệt V006.", "Duyệt V006", "ok", "OK!", "Đồng ý", "đạt", "approve", "chạy tiếp"):
        assert la_loi_duyet(yes), yes
    for no in ("Chưa duyệt V004. Lập V005", "không duyệt", "duyệt nhưng sửa câu V06", "đừng duyệt",
               "Duyệt V006, đổi màu áo", "duyệt?", "", "Xem lại giúp anh", "ok but fix the logo"):
        assert not la_loi_duyet(no), no


if __name__ == "__main__":
    import sys
    try:
        import pytest
    except ImportError:
        print("bỏ qua: chưa cài pytest")
        sys.exit(0)
    sys.exit(pytest.main([__file__, "-q"]))
