"""The dashboard reads from the text of the loop log whether a round went well (dashboard/task-model.js, ROUND_BAD): the log
carries no status. Here the real self_improve writes every kind of round and the real task-model.js reads it back, so a
changed sentence on either side fails here and not on the owner's screen.

    python tests/run.py loop_log_marks     (needs node; no network, no engine)
"""
from _paths import ROOT, SERVER  # noqa: F401
import asyncio
import json
import os
import subprocess
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-loop-marks-")

import pytest  # noqa: E402

import account_background  # noqa: E402
import localefmt  # noqa: E402
import self_improve  # noqa: E402

READ = """
const model = require(process.argv[1]);
const entries = JSON.parse(require("fs").readFileSync(0, "utf8"));
console.log(JSON.stringify(model.model({ loopLog: { entries } }).log.map((x) => ({ ok: x.ok, text: x.text }))));
"""
LOOP = "---\nname: Soi kho\ngoal: custom\nmode: {mode}\nenabled: true\ninterval_min: 60\nnotify: false\n---\nĐếm hàng tồn."


class Engine:
    """Says `events` to the round, then `check` to the one who checks it. An exception is raised where it stands."""
    def __init__(self, events):
        self.events = events
        self.max_wall_s = 0

    def is_available(self):
        return True

    async def query(self, _prompt):
        for ev in self.events:
            if isinstance(ev, Exception):
                raise ev
            yield ev


@pytest.fixture(params=["vi", "en"])
def feat(request, monkeypatch, tmp_path):
    monkeypatch.setattr(localefmt, "chu", lambda vi, en, **kw: vi if request.param == "vi" else en)
    (tmp_path / "Javis" / "loops").mkdir(parents=True)

    def write(path, text):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(text, encoding="utf-8")
    made = self_improve.LoopFeature(self_improve.LoopDeps(
        build_system_prompt=lambda brain: "SYS", brain_root=lambda brain: str(tmp_path), aux_model=lambda: None,
        atomic_write_text=write, project_root=Path("."), state_dir=tmp_path / "state", safe_tools=["Read"],
        readonly_tools=["Read"]))
    made.root = tmp_path
    return made


def final(text):
    return {"type": "final", "content": text}


def rounds(feat, monkeypatch, events, check=(), mode="auto", times=1, limit=None):
    """Run `times` real rounds and settle them. Returns what the dashboard shows of each, the oldest first."""
    (feat.root / "Javis" / "loops" / "soi-kho.md").write_text(LOOP.format(mode=mode), encoding="utf-8")
    monkeypatch.setattr(feat, "_make_cli", lambda *_a, for_verify=False, **_k: Engine(check if for_verify else events))
    if limit:
        monkeypatch.setattr(account_background, "spend_stop", limit)

    async def run():
        for _ in range(times):
            await feat.settle_round("b", await feat.run_round("b", "soi-kho", feat.get_loop("b", "soi-kho"), "manual2"))
    asyncio.run(run())
    return shown(feat)


def shown(feat):
    entries = feat._read_log_entries("b")
    done = subprocess.run(["node", "-e", READ, str(ROOT / "dashboard" / "task-model.js")], input=json.dumps(entries),
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)[::-1]


PASS = (final('{"pass": true, "reason": "đủ số"}'),)
GOOD = {
    "done and checked": ([final("Còn 12 món.")], PASS),
    "done, nothing new": ([final("Không có việc mới.")], ()),
    "the answer quotes an error": ([final("Đã xem nhật ký.\nLỗi: hết giấy in, đã báo.")], PASS),
    "the check gave no verdict": ([final("Còn 12 món.")], (final("không rõ"),)),
}
BAD = {
    "the engine said an error": ([{"type": "error", "content": "401"}], ()),
    "the engine broke": ([RuntimeError("mất mạng")], ()),
    "no answer": ([], ()),
    "the check failed": ([final("Còn 12 món.")], (final('{"pass": false, "reason": "thiếu số"}'),)),
    "the check broke": ([final("Còn 12 món.")], (RuntimeError("mất mạng"),)),
}


@pytest.mark.parametrize("name", GOOD)
def test_a_good_round_reads_as_good(feat, monkeypatch, name):
    got = rounds(feat, monkeypatch, *GOOD[name])
    assert [x["ok"] for x in got] == [True], got


@pytest.mark.parametrize("name", BAD)
def test_a_bad_round_reads_as_bad(feat, monkeypatch, name):
    got = rounds(feat, monkeypatch, *BAD[name])
    assert [x["ok"] for x in got] == [False], got


def test_the_pause_after_three_failures(feat, monkeypatch):
    got = rounds(feat, monkeypatch, *BAD["the check failed"], times=3)
    assert [x["ok"] for x in got] == [False] * 3 and "⚠ **" in got[2]["text"], got
    # The pause line alone is a mark too: read without the lines above it.
    line = next(x for x in got[2]["text"].split("\n") if x.startswith("⚠"))
    feat._log_append("b", {"title": "soi-kho · loop (custom/auto) - scheduled", "body": "Còn 12 món.\n\n" + line})
    assert shown(feat)[-1]["ok"] is False


class Stop(str):
    said, lasts = "Mới đếm được một nửa.", False


def test_a_round_the_daily_limit_cut_off(feat, monkeypatch):
    got = rounds(feat, monkeypatch, [final("x")], limit=lambda *_a: Stop("hết hạn mức"))
    assert [x["ok"] for x in got] == [False], got


def test_a_round_skipped_by_the_daily_limit_writes_nothing(feat, monkeypatch):
    class Nothing(Stop):
        said = ""
    assert rounds(feat, monkeypatch, [], limit=lambda *_a: Nothing("hết hạn mức")) == []


def test_a_round_without_data_is_no_failure(feat, monkeypatch):
    async def no_data(_loop):
        return "", "Chưa có số liệu."
    monkeypatch.setattr(feat, "_build_prompt", no_data)
    got = rounds(feat, monkeypatch, [])
    assert [x["ok"] for x in got] == [True], got


def test_a_round_the_server_went_down_in(feat):
    (feat.root / "Javis" / "loops" / "soi-kho.md").write_text(LOOP.format(mode="auto"), encoding="utf-8")
    out = feat.cut_short("b", "soi-kho", self_improve._slot(feat.read_state("b").get("soi-kho", {})), 3)
    asyncio.run(feat.settle_round("b", out))
    assert [x["ok"] for x in shown(feat)] == [False]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
