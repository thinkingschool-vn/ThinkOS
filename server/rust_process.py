"""Programs that the Rust server runs for Python (docs/dev/rust/dot-4-dac-ta.md, section 6).

`HeldProcess` is one program on one line, for asyncio. `popen` gives the same to threads, with the part of
`subprocess.Popen` that the Codex engine uses. claude_rust_process.py puts a HeldProcess under the Claude Agent SDK.

A program that ends by itself leaves its background work running. `stop`, or the end of the line, takes all it started.
The `left` frame says that it ended by itself: from then on nothing here can reach what it left, and its output may go on.
On Unix `pid` is the guard of the Rust server, which leads the process group and the session of the program.
Frames are `ToProcess` and `FromProcess` of rust/crates/thinkos-types/src/line.rs.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import io
import os
import re
import shutil
import subprocess
import threading
from collections import deque

import thinkos_line

START_LIMIT_S = 60
STOP_LIMIT_S = 20                  # longer than the Rust server takes to end a tree: then the line is cut
INPUT_CHUNK = 1024 * 1024          # characters in one frame: escaped as JSON they stay far below the longest line
MAX_WAITING_OUTPUT = 8 * 1024 * 1024
# What subprocess reports for a program it killed. The number of another signal does not come over the line.
KILLED = 1 if os.name == "nt" else -9

_SURROGATE = re.compile("[\ud800-\udfff]")
_held: dict = {}                   # pid -> HeldProcess, while it runs


def holds(pid) -> bool:
    """Whether `pid` is a program that the Rust server runs for this process right now."""
    return pid in _held


class _Output:
    """Text of one pipe, between the line and whoever reads it. Above the limit the line waits, and so does the program."""

    def __init__(self):
        self._parts = deque()
        self._size = 0
        self._limit = MAX_WAITING_OUTPUT
        self._ended = False
        self._changed = asyncio.Event()
        self.sink = None           # called with the text instead of keeping it

    async def _until(self, ready) -> None:
        while not ready():
            self._changed.clear()
            await self._changed.wait()

    async def put(self, text: str) -> None:
        if self.sink is not None:
            self.sink(text)
            return
        if not text:
            return
        await self._until(lambda: self._size < self._limit)
        self._parts.append(text)
        self._size += len(text)
        self._changed.set()

    async def get(self) -> str:
        """The next piece, "" when there will be none."""
        await self._until(lambda: self._parts or self._ended)
        if not self._parts:
            return ""
        text = self._parts.popleft()
        self._size -= len(text)
        self._changed.set()
        return text

    def lift_limit(self) -> None:
        self._limit = float("inf")
        self._changed.set()

    def discard(self) -> None:
        """Nobody reads this any more."""
        self.sink = lambda _text: None
        self.lift_limit()

    def end(self) -> None:
        self._ended = True
        self._changed.set()


class HeldProcess:
    """Belongs to the event loop that started it."""

    def __init__(self, line, pid: int):
        self.pid = pid
        self.returncode = None
        self.stdout, self.stderr = _Output(), _Output()
        self._line = line
        self._loop = asyncio.get_running_loop()
        self._gone = asyncio.Event()        # the program, not yet its output
        self._writing = asyncio.Lock()
        self._input_closed = self._stopping = False
        _held[pid] = self
        self._listening = self._loop.create_task(self._listen())

    @classmethod
    async def start(cls, argv, cwd, env):
        """The running program, or None when Python has to start it. Raises the OSError subprocess would."""
        job = _job(argv, cwd, env)
        line = await thinkos_line.open_line("process", job) if job else None
        if line is None:
            return None
        try:
            return cls(line, await asyncio.wait_for(_started(line, job), START_LIMIT_S))
        except BaseException as exc:
            line.close()
            if isinstance(exc, (thinkos_line.LineLost, asyncio.TimeoutError)):
                raise OSError(f"the ThinkOS server did not start {job['program']} ({type(exc).__name__})") from exc
            raise

    async def _listen(self) -> None:
        code = KILLED
        try:
            while True:
                frame = await self._line.receive()
                kind = frame.get("type")
                if kind in ("stdout", "stderr"):
                    await getattr(self, kind).put(str(frame.get("text") or ""))
                elif kind == "left":
                    self._has_left(_exit_code(frame.get("code")))
                elif kind == "exited":
                    code = _exit_code(frame.get("code"))
                    return
        except thinkos_line.LineLost:
            pass
        finally:
            if self.returncode is None:
                self._has_left(code)
            self.stdout.end()
            self.stderr.end()
            self._line.close()

    def _has_left(self, code: int) -> None:
        self.returncode = code
        if _held.get(self.pid) is self:
            del _held[self.pid]
        # Little can follow, and maybe nobody reads it.
        self.stdout.lift_limit()
        self.stderr.lift_limit()
        self._gone.set()

    async def write(self, text: str) -> None:
        async with self._writing:
            for at in range(0, len(text), INPUT_CHUNK):
                if self._input_closed or self.returncode is not None:
                    raise BrokenPipeError("the program takes no more input")
                try:
                    await self._line.send({"type": "stdin", "text": text[at:at + INPUT_CHUNK]})
                except thinkos_line.LineLost as exc:
                    raise BrokenPipeError("the line to the ThinkOS server is gone") from exc

    def close_input(self) -> None:
        """The polite end: the program may finish, and what it left running stays."""
        if not self._input_closed:
            self._input_closed = True
            self._line.post({"type": "close_stdin"})

    def stop(self) -> None:
        """Everything the program started goes. A second call does not wait for the Rust server to say so."""
        if self.returncode is not None:
            return
        self.stdout.lift_limit()
        self.stderr.lift_limit()
        if self._stopping:
            self._line.close()
            return
        self._stopping = True
        self._line.post({"type": "kill"})
        self._loop.call_later(STOP_LIMIT_S, self._line.close)

    async def wait(self) -> int:
        self.stdout.lift_limit()     # the end comes behind the output that waits
        self.stderr.lift_limit()
        await self._gone.wait()
        return self.returncode


def _job(argv, cwd, env):
    """None for what the line would change: bytes that are not UTF-8 reach Python as surrogates. And for a batch file with
    a line break in an argument, which Rust does not start."""
    argv = [os.fspath(part) for part in argv]
    if str(argv[0]).lower().endswith((".cmd", ".bat")) and any("\n" in str(part) or "\r" in str(part) for part in argv[1:]):
        return None
    env = os.environ if env is None else env
    job = {"program": argv[0], "args": argv[1:], "env": [[str(name), str(value)] for name, value in env.items()],
           "cwd": os.fspath(cwd or os.getcwd())}
    texts = [*argv, job["cwd"], *(part for pair in job["env"] for part in pair)]
    return None if any(not isinstance(text, str) or _SURROGATE.search(text) for text in texts) else job


async def _started(line, job) -> int:
    why = ""
    while True:
        frame = await line.receive()
        kind = frame.get("type")
        if kind == "started":
            return int(frame["pid"])
        if kind == "stderr":
            why += str(frame.get("text") or "")
        elif kind == "exited":
            raise _start_error(job, why.strip())


def _start_error(job, why: str) -> OSError:
    if not os.path.isdir(job["cwd"]):
        if os.name == "nt":
            return OSError(None, "The directory name is invalid", None, 267)
        return FileNotFoundError(2, "No such file or directory", job["cwd"])
    path = next((value for name, value in job["env"] if name.upper() == "PATH"), None)
    if shutil.which(os.path.join(job["cwd"], job["program"])) is None and shutil.which(job["program"], path=path) is None:
        return FileNotFoundError(2, "No such file or directory", job["program"])
    return OSError(why or f"cannot start {job['program']}")


def _exit_code(code) -> int:
    if not isinstance(code, int):
        return KILLED
    return code & 0xFFFFFFFF if os.name == "nt" else code      # unsigned, as subprocess has it


# ---- for threads ----

_loop = None
_loop_lock = threading.Lock()


def _own_loop():
    """The event loop of the programs that threads use. It is not the one of the server: a caller there may block."""
    global _loop
    with _loop_lock:
        if _loop is None:
            _loop = asyncio.new_event_loop()
            threading.Thread(target=_loop.run_forever, name="rust-process", daemon=True).start()
        return _loop


def _ask(coroutine, timeout=None):
    return asyncio.run_coroutine_threadsafe(coroutine, _own_loop()).result(timeout)


class _Input:
    def __init__(self, held: HeldProcess):
        self._held = held
        self.closed = False

    def write(self, text: str) -> int:
        if self.closed:
            raise ValueError("I/O operation on closed file.")
        # As a text pipe of subprocess writes it.
        _ask(self._held.write(text.replace("\n", os.linesep).encode("utf-8", "replace").decode("utf-8")))
        return len(text)

    def flush(self) -> None:
        """Nothing is kept back."""

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            _own_loop().call_soon_threadsafe(self._held.close_input)


def _lines(output: _Output):
    """The lines of a text pipe, each with its line break."""
    newlines = io.IncrementalNewlineDecoder(None, translate=True)
    pieces = []
    while True:
        text = _ask(output.get())
        *ended, rest = newlines.decode(text, final=not text).split("\n")
        for line in ended:
            yield "".join(pieces) + line + "\n"
            pieces = []
        if rest:
            pieces.append(rest)
        if not text:
            break
    if pieces:
        yield "".join(pieces)


class HeldPopen:
    """What the Codex engine uses of subprocess.Popen."""

    def __init__(self, args, held: HeldProcess):
        self.args, self.pid, self._held = args, held.pid, held
        self.stdin, self.stdout, self.stderr = _Input(held), _lines(held.stdout), _lines(held.stderr)

    @property
    def returncode(self):
        return self._held.returncode

    def poll(self):
        return self._held.returncode

    def wait(self, timeout=None) -> int:
        waiting = asyncio.run_coroutine_threadsafe(self._held.wait(), _own_loop())
        try:
            return waiting.result(timeout)
        except concurrent.futures.TimeoutError:
            waiting.cancel()
            raise subprocess.TimeoutExpired(self.args, timeout) from None

    def terminate(self) -> None:
        _own_loop().call_soon_threadsafe(self._held.stop)

    kill = terminate


def popen(args, creationflags=0, **options):
    """subprocess.Popen, with the program in the Rust server when that takes it. For text on three pipes."""
    if thinkos_line.available("process"):
        held = _ask(HeldProcess.start(args, options.get("cwd"), options.get("env")))
        if held is not None:
            return HeldPopen(args, held)
    return subprocess.Popen(args, creationflags=creationflags, **options)


def stop_tree(process) -> bool:
    """End a program with all it started when the Rust server holds it. False for any other: the caller does it."""
    if not isinstance(process, HeldPopen):
        return False
    process.terminate()
    return True
