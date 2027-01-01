"""Stand-ins for the `claude` and `codex` programs, and what the two of them share.

`install` makes a program that runs a Python file, because the engines only start a real executable. Next to it the fake
writes `<name>.jsonl`, one line for each start and for each thing worth checking. Words in the prompt say what to play:

    [say TEXT]       the answer
    [bash COMMAND]   ask before a tool, as Claude Code does, and tell what came back
    [leave]          start a program that outlives the turn, as `nohup render &` would
    [hang]           no end of the turn until it is interrupted
    [deaf]           as [hang], but nothing helps, not even the end of stdin
    [exit N]         a line on stderr and this exit code
"""
from __future__ import annotations

import io
import json
import os
import re
import shlex
import subprocess
import sys
import time
import zipfile
from pathlib import Path

LEFT_BEHIND_S = 120        # so a failed test leaves nothing for long
_LEFT = f"import time; time.sleep({LEFT_BEHIND_S})"


def install(folder: Path, name: str, source: str) -> Path:
    """An executable `name` in `folder` that runs the Python file `source`."""
    folder.mkdir(parents=True, exist_ok=True)
    source = Path(source)
    code = f"import sys\nsys.path.insert(0, {str(source.parent)!r})\nimport {source.stem}\n{source.stem}.main()\n"
    if os.name != "nt":
        program = folder / name
        program.write_text(f"#!{sys.executable}\n{code}", encoding="utf-8")
        program.chmod(0o755)
        return program
    # What pip does for the commands of a package: a small launcher, the interpreter, and the code as a zip.
    program, packed = folder / f"{name}.exe", io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        archive.writestr("__main__.py", code)
    program.write_bytes(_launcher() + f'#!"{sys.executable}"\r\n'.encode() + packed.getvalue())
    return program


def _launcher() -> bytes:
    wheel = next((Path(sys.base_prefix) / "Lib" / "ensurepip" / "_bundled").glob("pip-*.whl"))
    with zipfile.ZipFile(wheel) as archive:
        return archive.read("pip/_vendor/distlib/t64.exe")


def notes(program: Path) -> list:
    """What the fake wrote down so far."""
    path = program.with_suffix(".jsonl")
    lines = path.read_text("utf-8").splitlines() if path.exists() else []
    return [json.loads(line) for line in lines]


# ---- inside the fake program

def note(**what) -> None:
    with open(Path(sys.argv[0]).with_suffix(".jsonl"), "a", encoding="utf-8") as log:
        log.write(json.dumps(what) + "\n")


def started() -> None:
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    sys.stdin.reconfigure(encoding="utf-8")
    note(what="start", pid=os.getpid(), argv=sys.argv[1:], cwd=os.getcwd(), env=dict(os.environ))


def say(frame: dict) -> None:
    sys.stdout.write(json.dumps(frame, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def wanted(prompt: str) -> list:
    """[(word, argument)] of the marks in a prompt. ThinkOS puts words of earlier chats in front of a message, so a test
    that has several starts its message with "(play ...)"."""
    return re.findall(r"\[(say|bash|leave|hang|deaf|exit) ?([^\]]*)\]", prompt.rpartition("(play ")[2])


def leave_running() -> None:
    """Without the pipes of the fake. On Unix as `claude` runs `command &`: in a session of its own, from a shell that
    is gone at once."""
    command, quiet = [sys.executable, "-c", _LEFT], {"stdin": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        child = subprocess.Popen(command, stdout=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW, **quiet)
        note(what="left", pid=child.pid)
    else:
        said = subprocess.run(["sh", "-c", f"{shlex.join(command)} > /dev/null & echo $!"], stdout=subprocess.PIPE,
                              start_new_session=True, **quiet)
        note(what="left", pid=int(said.stdout))


def be_deaf() -> None:
    time.sleep(LEFT_BEHIND_S)
    os._exit(0)
