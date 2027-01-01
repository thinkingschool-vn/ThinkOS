"""A server with reminders, scripts and loops that come due within seconds, a fake AI as its model and a fake MCP server
as its tool. Everything goes in through the routes that the dashboard uses. The server can be killed and started again on
the same folders. What is then looked at is in background_evidence.py."""
from __future__ import annotations

import contextlib
import itertools
import json
import os
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import psutil

from chat_world import FULL, OWNER, World, until
from conftest import SESSION_COOKIE
from fake_mcp import FakeMcp
from fake_provider import MODELS, Call, FakeProvider, Reply, Say, Script
from gentle_stop import ask_to_stop
from harness import Server, ServerProcess, build_env, free_port, remove_root, temp_root

HOOKS = Path(__file__).resolve().parent / "server_hooks"
sys.path.append(str(HOOKS))

from inside_server import copy_of, keep_copy  # noqa: E402
TICK_S = 0.3
START_S = 120
STOPS_WITHIN_S = 40
TOOL, LOOK = "create_phieu_nhap", "xem_ton_kho"       # one that changes something, one that only reads
VERIFIER = "You are an independent verifier"
GOOD_CHECK = '{"pass": true, "reason": "ổn"}'
# A script notes that it runs, waits while a file `.gate` is next to it, and prints its name.
SCRIPT = """import pathlib, sys, time
here = pathlib.Path(__file__)
with open(here.with_suffix(".runs"), "a") as runs:
    runs.write("run\\n")
while here.with_suffix(".gate").exists():
    time.sleep(0.02)
sys.stdout.reconfigure(encoding="utf-8")
"""


@dataclass
class Job:
    """One reminder or loop. The AI calls `tool` once and then answers `says`; a Reply there is its first and only answer.
    `gates`: where the run waits for an Event: "first" and "last" answer of the AI, the "check" of a loop, the "tool"."""
    name: str                   # in everything the job leaves behind, and nowhere else
    brain: str
    kind: str = "reminder"
    mode: str = "notify"
    tool: str = TOOL
    says: object = ""
    check: str = GOOD_CHECK
    repeats: bool = False
    reports: bool = True
    id: str = ""
    due: float = 0.0
    mark: str = field(default_factory=lambda: f"[play-{uuid.uuid4().hex[:10]}]")
    gates: dict = field(default_factory=dict)
    script: Script | None = None
    ends: Reply | None = None   # what the AI answers to everything while it is being ended

    def stage(self, body: dict) -> str:
        said = body.get("messages") or []
        if VERIFIER in json.dumps(said[:1]):
            return "check"
        return "last" if any(m.get("role") == "tool" for m in said) else "first"

    def answer(self, request):
        """The same answer to the same question however often it is asked: a run that starts again goes the same way."""
        stage = self.stage(request.body)
        self.wait_at(stage)
        if self.ends:
            return self.ends
        if stage == "check":
            looked = any(m.get("role") == "tool" for m in request.body["messages"])
            return Say(self.check) if looked else Say("", (Call(f"{FULL}__{LOOK}", {"hang": f"kiểm {self.name}"}),))
        if isinstance(self.says, Reply):
            return self.says
        if stage == "first":
            return Say("", (Call(f"{FULL}__{self.tool}", {"hang": self.name}),))
        return Say(self.says or f"Xong {self.name} {self.mark}")

    def wait_at(self, stage: str) -> None:
        if stage in self.gates:
            self.gates[stage].wait(START_S)

    def stop_at(self, stage: str) -> None:
        self.gates[stage] = threading.Event()

    def let_go(self) -> None:
        gates, self.gates = self.gates, {}
        for gate in gates.values():
            gate.set()

    def stages(self) -> list:
        return [self.stage(request.body) for request in list(self.script.requests)]

    @property
    def files(self) -> Path:
        return Path(self.brain) / "Javis"

    @property
    def program(self) -> Path:
        return self.files / "scripts" / f"{self.name}.py"


class JobTool(FakeMcp):
    """The tool of the jobs. The answer waits at the gate "tool" of the job that is named in the arguments."""

    def __init__(self, jobs: list):
        super().__init__()
        self._jobs = jobs

    def reply(self, message: dict, session):
        answer = super().reply(message, session)
        if message.get("method") == "tools/call":
            wanted = (message["params"].get("arguments") or {}).get("hang")
            for job in [job for job in self._jobs if job.name == wanted]:
                job.wait_at("tool")
        return answer


def _put_in_place(beside: Path, path: Path) -> None:
    """Windows refuses while the server reads the file, which takes it moments."""
    until = time.monotonic() + 5
    while True:
        try:
            return os.replace(beside, path)
        except PermissionError:
            if time.monotonic() > until:
                raise
            time.sleep(0.005)


class BackgroundWorld(World):
    """`command`: as in ServerProcess. `mistakes`: part of a brain's path -> a name in server_hooks/broken_server.py.
    `share`: another world whose AI, tool and jobs this one uses too. `folders`: the root of another world, to run on
    the same data."""

    def __init__(self, command=None, tick: float = TICK_S, mistakes: dict | None = None, extra: dict | None = None,
                 share: "BackgroundWorld | None" = None, folders: Path | None = None):
        self.root, self._own_root = folders or temp_root(), folders is None
        self.jobs = share.jobs if share else []
        self.provider, self.full = (share.provider, share.full) if share else (FakeProvider(), JobTool(self.jobs))
        self._own_fakes, self._command = share is None, command
        self._process, self.server, self.owner, self.cookie = None, None, None, {}
        self.control = self.root / f"control-{uuid.uuid4().hex[:6]}"
        self.control.mkdir(parents=True)
        self.before_first_start = lambda _state, _brains: None
        self.extra = {"PYTHONPATH": str(HOOKS), "THINKOS_TEST_HOOKS": str(self.control), "THINKOS_TEST_TICK": str(tick),
                      "THINKOS_TEST_BREAK": json.dumps(mistakes or {}),
                      "JAVIS_BG_LEAN_PROMPT": "0",      # otherwise one background run in ten gets another prompt
                      **(extra or {})}

    def __enter__(self) -> "BackgroundWorld":
        try:
            self.start(prepare=self.before_first_start)
            self._settle_in()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_exc) -> None:
        self.kill()
        for job in self.jobs:
            job.let_go()
        if self._own_fakes:
            self.provider.__exit__()
            self.full.__exit__()
        if self._own_root:
            remove_root(self.root)

    def rest(self) -> None:
        """The Rust server starts Python again a few times in five minutes, then no more: begin anew before that."""
        if self._python_ends >= 3:
            self.end()

    def start(self, prepare=None) -> None:
        self._python_ends = 0
        (self.control / "ticking").unlink(missing_ok=True)
        self._copy_files()
        super().start(prepare)
        self.wait_for_clock()

    def _new_process(self, prepare) -> ServerProcess:
        return ServerProcess(prepare=prepare, root=self.root, command=self._command, extra=self.extra)

    def _copy_files(self) -> None:
        for path in (self.root / "state" / "inbox.json", *(self.root / "brains").glob("*/Javis/*.json")):
            if path.exists():
                keep_copy(self.control, path)

    def read(self, path: Path, missing):
        """What the server last wrote into one of the files that inside_server.py watches."""
        for _ in range(100):
            try:
                return json.loads(copy_of(self.control, path).read_text("utf-8"))
            except FileNotFoundError:
                return missing
            except (PermissionError, ValueError):       # being replaced right now
                time.sleep(0.01)
        raise AssertionError(f"the copy of {path.name} cannot be read")

    def wait_for_clock(self) -> None:
        until((self.control / "ticking").exists, START_S, "the clock of background work did not start: does "
              "server_hooks/inside_server.py still fit `_scheduler_loop` in server/main.py?")

    def _settle_in(self) -> None:
        self._post("/provider/openai-compat/connect", {"base": self.provider.url + "/v1", "key": "khoa-gia"})
        for role in ("main", "auxiliary"):
            model = {role: {"provider": "openai-compat", "model": MODELS[0]}}
            answer = self.owner.post("/settings", data={"section": "model", "data": json.dumps(model)})
            assert answer.json().get("ok"), answer.text
        self._post("/mcp/add", {"name": FULL, "url": self.full.url, "transport": "http", "perm": "full"})

    # ---- what the user sets up

    def new_brain(self, name: str) -> str:
        answer = self.owner.post("/brains/new", data={"name": name}).json()
        assert answer.get("ok"), answer
        return answer["path"]

    def allow(self, brain: str) -> dict:
        """The button of the Tasks page: the work of this brain may start by itself on this server."""
        answer = self.owner.post("/brains/allow-background", data={"brain": brain}).json()
        assert answer.get("ok"), answer
        return answer

    def _play(self, job: Job) -> None:
        job.script = self.provider.play(*itertools.repeat(job.answer, 200), marker=job.mark)
        self.jobs.append(job)

    def remind(self, job: Job, **fields) -> Job:
        self._play(job)
        job.due = fields.pop("due", None) or time.time()
        if job.mode == "script":
            prints = job.says or f"print({job.name!r})\n"
            job.program.parent.mkdir(parents=True, exist_ok=True)
            job.program.write_text(SCRIPT + prints, encoding="utf-8")
            fields["script"] = job.program.name
        when = {} if "cron" in fields else {"due_at": str(job.due)}
        job.repeats = bool(fields.get("cron") or fields.get("repeat_min"))
        answer = self.owner.post("/reminders", json={
            "text": f"Nhập hàng {job.name} {job.mark}", "label": job.name, "mode": job.mode, "brain": job.brain,
            "allow_no_channel": True, **when, **fields}).json()
        assert answer.get("ok"), answer
        job.id = answer["id"]
        return job

    def loop(self, job: Job, **fields) -> Job:
        self._play(job)
        job.kind, job.mode, job.repeats, job.due = "loop", fields.get("mode", "full"), True, time.time()
        answer = self.owner.post("/loops", data={
            "name": job.name, "enabled": "1", "mode": job.mode, "interval_min": "60", "brain": job.brain,
            "body": f"Nhập hàng {job.name} {job.mark}", **fields}).json()
        assert answer.get("ok"), answer
        job.id = answer["loop"]["slug"]
        return job

    def switch_on(self, job: Job) -> None:
        """As a person who edits the file of the loop: the server is asked nothing."""
        path = job.files / "loops" / f"{job.id}.md"
        text = path.read_text("utf-8")
        assert "enabled: false" in text
        beside = path.with_suffix(".edit")
        beside.write_text(text.replace("enabled: false", "enabled: true"), encoding="utf-8")
        _put_in_place(beside, path)

    def make_due(self, job: Job, due: float | None = None) -> None:
        """Time goes by: the next run of this job is due now. Only while nothing else writes the files of its brain."""
        job.due = due or time.time()
        path = job.files / ("loop-state.json" if job.kind == "loop" else "reminders.json")
        stored = json.loads(path.read_text("utf-8"))
        if job.kind == "loop":
            stored[job.id]["last_run"] = job.due - 3600
        else:
            next(r for r in stored["reminders"] if r["id"] == job.id)["due_at"] = job.due
        beside = path.with_suffix(".edit")
        beside.write_text(json.dumps(stored, ensure_ascii=False, indent=2), encoding="utf-8")
        _put_in_place(beside, path)
        keep_copy(self.control, path)

    # ---- moments and ends

    def stop_at(self, moment: str) -> None:
        """The server stands still at the next such moment (server_hooks/inside_server.py)."""
        for name in ("held", "go"):
            (self.control / name).unlink(missing_ok=True)
        beside = self.control / "hold.new"
        beside.write_text(moment, encoding="utf-8")
        _put_in_place(beside, self.control / "hold")

    def stands_still(self) -> bool:
        return (self.control / "held").exists()

    def go_on(self) -> None:
        (self.control / "hold").unlink(missing_ok=True)
        (self.control / "go").touch()

    def python_side(self) -> list:
        """The Python that the Rust server under test started; nothing for a server that is Python itself."""
        with contextlib.suppress(psutil.NoSuchProcess):
            return [child for child in psutil.Process(self.server.pid).children(recursive=True)
                    if "thinkos_bridge" in " ".join(child.cmdline())]
        return []

    def end(self, who: str = "all", before_start=lambda: None) -> None:
        """Kill "all", only "python", or only "rust", and have a whole server again. Nothing waits at a gate any more,
        unless `before_start` puts up a new one."""
        python = self.python_side()
        if who == "all" or not python:
            self.kill()
            self._let_all_go()
            before_start()
            return self.start()
        (self.control / "ticking").unlink(missing_ok=True)
        if who == "python":
            self._python_ends += 1
            for process in python:
                process.kill()
            psutil.wait_procs(python, 30)
            self._copy_files()
            self._let_all_go()
            self.wait_for_clock()
            return self._sign_in_again()
        psutil.Process(self.server.pid).kill()
        self._let_all_go()
        gone, alive = psutil.wait_procs(python, 30)
        for process in alive:
            process.kill()
        assert not alive, "Python went on without its Rust server"
        self.kill()
        self.start()

    def end_gently(self, meanwhile=lambda: None) -> None:
        """Ask the server to stop, as a service manager or Ctrl+Break does, and start it again. `meanwhile()` runs once
        it was asked."""
        ask_to_stop(self.server.pid)
        meanwhile()
        until(self.has_left, STOPS_WITHIN_S, "the server did not stop when it was asked to")
        self._let_all_go()
        self.kill()
        self.start()

    def _let_all_go(self) -> None:
        for job in self.jobs:
            job.let_go()
            job.program.with_suffix(".gate").unlink(missing_ok=True)
        self.go_on()

    def start_beside(self, other: "BackgroundWorld") -> None:
        """Start on the folders of a server that runs, and do not wait: it may have to stay out."""
        self._process, self.owner, self.cookie = self._new_process(None), other.owner, other.cookie
        port = free_port()
        self._process._spawn(port, {**build_env(self.root, port), **self.extra})
        self.server = Server(f"http://127.0.0.1:{port}", self.root / "state", self.root / "brains")

    def serves(self) -> bool:
        """Whether its Python answers. Rust alone cannot answer this route."""
        try:
            return httpx.get(f"{self.server.base_url}/reminders", headers=self.cookie, timeout=3,
                             trust_env=False).status_code == 200
        except httpx.HTTPError:
            return False

    def exit_code(self) -> int | None:
        return self._process._process.poll()

    def has_left(self) -> bool:
        return self.exit_code() is not None

    def log(self) -> str:
        return self._process.log_tail(20_000)

    def _sign_in_again(self) -> None:
        def signed_in():
            with contextlib.suppress(httpx.HTTPError):
                return self.owner.post("/auth/login", data=OWNER).status_code == 200
        until(signed_in, START_S, "the server did not come back after its Python ended")
        self.cookie = {"Cookie": f"{SESSION_COOKIE}={self.owner.cookies[SESSION_COOKIE]}"}
