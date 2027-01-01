"""What the tests of background work change inside the Python of a server under test.

- The clock of background work ticks every THINKOS_TEST_TICK seconds instead of every 30. Nothing else gets faster.
- `hold`: a file with the name of a moment. The process stops there, writes `held`, and waits for `go` or for its end.
  Moments: "before reminders.json" and "after reminders.json" (each file of FILES), and for each frame of the clock line
  "got fire" (read and not yet acted on) and "says outcome" (not yet sent).
- `spoil`: a file. The next answer about what is due becomes a frame that the Rust server cannot read, so it closes the
  clock line while Python goes on.
- `busy`: a number of seconds. The next round of the clock starts that much later, as when one of its steps is slow.
- `copies`: what the server last wrote into each file of FILES. On Windows a test that opens the file itself makes the
  next write of the server fail, so the tests read the copies while a server runs.
- THINKOS_TEST_BREAK: the mistakes of broken_server.py, as {"text in the path of the brain": "mistake"}.

It relies on the operating system calls and on the frames of docs/dev/rust/dot-5-dac-ta.md, section 3, not on names in
server/, apart from the coroutine `_scheduler_loop` of main.py."""
import asyncio
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

CLOCK_S = 30
HELD_AT_MOST_S = 60
FILES = ("reminders.json", "loop-state.json", "inbox.json")
_replace = os.replace
FRAMES = ("due", "fire", "refused", "outcome", "kept", "settled", "finish", "give_up")


def install(folder: str) -> None:
    control = Path(folder)
    _tick_faster(control, float(os.environ.get("THINKOS_TEST_TICK") or CLOCK_S))
    _watch_files(control)
    _watch_frames(control)


def _reached(control: Path, moment: str) -> None:
    hold = control / "hold"
    try:
        if hold.read_text("utf-8") != moment:
            return
        hold.rename(control / "held")       # one thread wins
    except OSError:
        return
    deadline = time.monotonic() + HELD_AT_MOST_S
    while not (control / "go").exists() and time.monotonic() < deadline:
        time.sleep(0.01)


def _busy_for(control: Path) -> float:
    try:
        seconds = float((control / "busy").read_text("utf-8"))
        (control / "busy").unlink()
        return seconds
    except (OSError, ValueError):
        return 0.0


def _tick_faster(control: Path, pause: float) -> None:
    sleep, begun = asyncio.sleep, []

    def quicker(delay, result=None):
        if delay != CLOCK_S or sys._getframe(1).f_code.co_name != "_scheduler_loop":
            return sleep(delay, result)
        if not begun:
            begun.append(True)
            _break(json.loads(os.environ.get("THINKOS_TEST_BREAK") or "{}"))
            (control / "ticking").touch()
        return sleep(pause + _busy_for(control), result)

    asyncio.sleep = quicker


def _break(wanted: dict) -> None:
    if wanted:
        import broken_server
        for brain, mistake in wanted.items():
            broken_server.MISTAKES[mistake](brain)


def copy_of(control: Path, path) -> Path:
    return control / "copies" / f"{hashlib.md5(os.path.normcase(os.path.realpath(path)).encode()).hexdigest()}.json"


def _replace_at_last(source, target) -> None:
    """Windows refuses while any program reads the target. Only for the copies of these hooks: the server has to cope by
    itself."""
    for _ in range(400):
        try:
            return _replace(source, target)
        except PermissionError:
            time.sleep(0.005)
    return _replace(source, target)


def keep_copy(control: Path, path) -> None:
    kept = copy_of(control, path)
    kept.parent.mkdir(exist_ok=True)
    beside = kept.with_suffix(f".{time.time_ns()}")
    shutil.copyfile(path, beside)
    _replace_at_last(beside, kept)


def _watch_files(control: Path) -> None:
    def watched(source, target, **more):
        name = os.path.basename(os.fspath(target))
        if name not in FILES:
            return _replace(source, target, **more)
        _reached(control, f"before {name}")
        _replace(source, target)
        keep_copy(control, target)
        _reached(control, f"after {name}")

    os.replace = watched


def _watch_frames(control: Path) -> None:
    loads, dumps = json.loads, json.dumps

    def is_frame(value) -> bool:
        return isinstance(value, dict) and value.get("type") in FRAMES and ("key" in value or "id" in value)

    def read(text, **more):
        value = loads(text, **more)
        if is_frame(value):
            _reached(control, f"got {value['type']}")
        return value

    def written(value, **more):
        if is_frame(value):
            _reached(control, f"says {value['type']}")
            if value["type"] == "due" and (control / "spoil").exists():
                (control / "spoil").unlink()
                value = {**value, "items": "spoiled"}
        return dumps(value, **more)

    json.loads, json.dumps = read, written
