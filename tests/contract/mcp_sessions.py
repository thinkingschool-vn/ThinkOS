"""The MCP sessions of Python and the ones in the Rust server, used the same way by server/mcp_client.py.

    THINKOS_CONTRACT_SERVER_CMD="... --port {port}" python tests/contract/mcp_sessions.py [name ...]

Each scenario gives a value that says what happened. Runs in a process of its own with the environment of
harness.build_env, because it loads modules of server/. Used by test_mcp_sessions.py."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mcp_servers_that_wait as servers  # noqa: E402
from harness import SERVER_DIR, build_env, free_port, temp_root  # noqa: E402

INSIDE = "THINKOS_MCP_SESSIONS_INSIDE"
GATE = {"rule": {}, "perm": "full", "mode": "full", "account": False, "approved": False}
SILENCE_S = 1
SOON_S = 1.5        # an answer that waits for nobody


class Connection:
    """One connection of the user's own, with its server."""

    def __init__(self, pool, kind: str, *flags):
        self.pool, self.kind = pool, kind
        self.web = servers.Web(*flags) if kind == "http" else None
        self._log = Path(f"calls-{kind}-{time.monotonic_ns()}")
        self.spec = {"key": str(self._log), "transport": kind, "label": "x"}
        if self.web:
            self.spec.update(url=self.web.url, headers={})
        else:
            self.spec.update(command=sys.executable, args=[servers.__file__, str(self._log.resolve()), *flags], env={})

    async def call(self, tool: str, arguments=None, gate=None):
        import mcp_client
        with mcp_client.hub_gate(self.spec, tool, gate or GATE):
            route = {"f": {"spec": self.spec, "tool": tool}}
            return await mcp_client.call_route(route, "f", arguments or {})

    def start(self, tool: str, arguments=None) -> asyncio.Task:
        return asyncio.ensure_future(self.call(tool, arguments))

    @property
    def session(self):
        return self.pool._sessions[self.spec["key"]]["obj"]

    def notes(self, name: str) -> list:
        lines = self._log.read_text("utf-8").splitlines() if self._log.exists() else []
        return [note[name] for note in map(json.loads, lines) if name in note]

    def called(self) -> list:
        return [tool for tool, *_ in self.web.calls] if self.web else self.notes("call")

    async def until_called(self, tool: str) -> None:
        for _ in range(500):
            if tool in self.called():
                return
            await asyncio.sleep(0.02)
        raise AssertionError(f"{tool} was never called")


async def _stop(task: asyncio.Task) -> None:
    task.cancel()
    await asyncio.wait([task])


async def stop_and_go_on(pool, kind):
    """A turn is stopped during a slow call; another turn uses the same connection."""
    connection = Connection(pool, kind)
    slow = connection.start("slow", {"wait": 2})
    await connection.until_called("slow")
    await _stop(slow)
    started = time.monotonic()
    said = await connection.call("quick")
    in_time = time.monotonic() - started < SOON_S
    await asyncio.sleep(2.5)
    return {"said": said.split()[0], "in time": in_time, "called": connection.called()}


async def stop_twice(pool, kind):
    """The turn that came after a stopped one is stopped too: the server must get nothing after that."""
    connection = Connection(pool, kind)
    slow = connection.start("slow", {"wait": 2})
    await connection.until_called("slow")
    await _stop(slow)
    send = connection.start("send", {"wait": 4})
    await asyncio.sleep(0.5)
    await _stop(send)
    before = connection.called()
    await asyncio.sleep(3)
    return {"at the stop": before, "later": connection.called()}


async def one_session(pool, kind):
    connection = Connection(pool, kind)
    await asyncio.gather(*(connection.start(f"t{n}", {"wait": 0.3}) for n in range(5)))
    await connection.call("after")
    return {"sessions": connection.web.sessions, "used": sorted({session for _, session, _ in connection.web.calls})}


async def pings(pool, kind):
    """The server says something all the time, and the result takes longer than it may be silent."""
    connection = Connection(pool, kind)
    alive = await connection.call("pings", {"wait": 3})
    silent = await connection.call("slow", {"wait": 2.5})
    return {"alive": alive.split()[0], "silent": "ReadTimeout" in silent}


async def numbers(pool, kind):
    connection = Connection(pool, kind)
    await connection.call("t", {"n": [123456789012345678901234567890123456789012345, 2 ** 64, -2 ** 63 - 1, 0.1, 1e22]})
    line = connection.web.calls[0][2] if connection.web else connection.notes("line")[0]
    return line[line.index("["):line.index("]")].replace(" ", "")


async def refused_greeting(pool, kind):
    return await pool.list_tools(Connection(pool, kind, "refuse").spec)


async def left_while_idle(pool, kind):
    connection = Connection(pool, kind)
    await pool.list_tools(connection.spec)
    first = connection.session
    await connection.call("leave")
    await asyncio.sleep(1)
    return {"alive": first.alive(), "remembered": pool.cached_tools(connection.spec), "next": await connection.call("t")}


async def close_during_a_call(pool, kind):
    import mcp_orphans
    alive = []
    for _ in range(3):
        connection = Connection(pool, kind)
        pids = [int(await connection.call("child")), *connection.notes("pid")]
        slow = connection.start("slow", {"wait": 30})
        await connection.until_called("slow")
        assert all(map(mcp_orphans.pid_alive, pids))
        await pool.close_now(connection.spec["key"])
        alive += [pid for pid in pids if mcp_orphans.pid_alive(pid)]
        await asyncio.wait([slow], timeout=5)
        assert slow.done()
    return {"alive after close_now": len(alive)}


async def unknown_level(pool, kind):
    """Python takes a level it does not know for full. The last check in Rust does not."""
    connection = Connection(pool, kind)
    said = await connection.call("read_it", gate={**GATE, "perm": "sieu-quyen"})
    return {"refused": said.startswith("ERROR: Tool"), "called": connection.called()}


async def incomplete_gate(pool, kind):
    connection = Connection(pool, kind)
    slow = connection.start("slow", {"wait": 0.6})
    await connection.until_called("slow")
    if kind == "stdio":             # one call at a time there
        await slow
    gate = {name: value for name, value in GATE.items() if name != "account"}
    said = await connection.call("t", gate=gate)
    session = connection.session
    await slow
    return {"refused": said.startswith("ERROR: "), "goes on": not slow.result().startswith("ERROR"),
            "called": connection.called(), "same session": await connection.call("t2") and connection.session is session}


async def too_deep(pool, kind):
    connection, arguments = Connection(pool, kind), {}
    for _ in range(servers.DEEP):
        arguments = {"a": arguments}
    said = await connection.call("t", arguments)
    after = (await connection.call("t")).split()[0]
    answered = None
    if kind == "stdio":
        started = time.monotonic()
        answered = (await connection.call("deep")).startswith("ERROR: ") and time.monotonic() - started < SOON_S
    return {"not sent": "chưa được gửi" in said, "after": after, "called": connection.called(), "answered": answered}


async def sticky_cookie(pool, kind):
    return await Connection(pool, kind, "sticky").call("t")


async def decimal_ids(pool, kind):
    connection = Connection(pool, kind, "decimal")
    return [(await connection.call("t")).split()[0], connection.called()]


async def long_number(pool, kind):
    """An answer that Python cannot read, next to a call that is still running."""
    connection = Connection(pool, kind)
    slow = connection.start("slow", {"wait": 0.6})
    await connection.until_called("slow")
    said = await connection.call("long_number")
    return {"refused": said.startswith("ERROR"), "slow": (await slow).split()[0],
            "after": (await connection.call("t")).split()[0], "called": connection.called()}


async def last_word(pool, kind):
    """The server leaves without a line break behind its answer."""
    return await Connection(pool, kind).call("last_word")


async def charset(pool, kind):
    return await Connection(pool, kind).call("latin")


async def private_key(pool, kind):
    """serde_json takes an object with this key for a number."""
    connection = Connection(pool, kind)
    await connection.call("t")
    session, said = connection.session, []
    for value in ("5", "abc"):
        said.append(await connection.call("odd", {"x": [{"$serde_json::private::Number": value}]}))
    text = await connection.call("text", {"x": '"$serde_json::private::Number":'})
    return {"not sent": ["chưa được gửi" in one for one in said], "text": text.split()[0],
            "called": connection.called(), "same session": connection.session is session}


async def files(pool, kind):
    return json.loads(await Connection(pool, kind).call("files"))


BOTH, STDIO, HTTP = ("stdio", "http"), ("stdio",), ("http",)
SCENARIOS = {stop_and_go_on: BOTH, stop_twice: BOTH, one_session: HTTP, pings: HTTP, numbers: BOTH,
             refused_greeting: STDIO, left_while_idle: STDIO, close_during_a_call: STDIO, unknown_level: BOTH,
             incomplete_gate: BOTH, too_deep: BOTH, sticky_cookie: HTTP, decimal_ids: BOTH, long_number: BOTH,
             last_word: STDIO, charset: HTTP, private_key: BOTH, files: STDIO}
NAMES = [f"{scenario.__name__}-{kind}" for scenario, kinds in SCENARIOS.items() for kind in kinds]


def _play_all(names: list, rust: bool) -> dict:
    import mcp_client
    import mcp_rust_sessions

    async def play(scenario, kind):
        pool = mcp_client.pool = mcp_client.SessionPool()
        try:
            return await asyncio.wait_for(scenario(pool, kind), 60)
        except Exception as problem:    # noqa: BLE001 - shown by the test that compares
            return repr(problem)
        finally:
            sessions = [entry["obj"] for entry in pool._sessions.values()]
            await pool.close_all()
            used = [type(session) for session in sessions if getattr(session, "_lane", None) is not None]
            assert bool(used) == (rust and bool(sessions)), used

    class Quick(mcp_client.McpHttpSession):
        def _new_client(self):
            return mcp_client.httpx.AsyncClient(timeout=mcp_client.httpx.Timeout(SILENCE_S, connect=10))

    mcp_client.McpHttpSession._new_client = Quick._new_client
    mcp_rust_sessions._HTTP_SILENCE_S = SILENCE_S
    return {f"{scenario.__name__}-{kind}": asyncio.run(play(scenario, kind))
            for scenario, kinds in SCENARIOS.items() for kind in kinds
            if not names or f"{scenario.__name__}-{kind}" in names}


def _inside(names: list) -> dict:
    sys.path.insert(0, str(SERVER_DIR))
    import thinkos_line
    from engine_line import RustLine
    report = {"python": _play_all(names, rust=False)}
    command = os.environ.get("THINKOS_CONTRACT_SERVER_CMD", "").strip()
    if command:
        with RustLine(command) as relay:
            relay.step_aside()
            report["rust"] = _play_all(names, rust=True)
            thinkos_line.configure(None, None)
    return report


def run(*names) -> dict:
    """{"python": {scenario: what happened}, "rust": the same, when a server is named}."""
    root = temp_root()
    try:
        env = build_env(root, free_port())
        env.update({name: value for name, value in os.environ.items() if name.startswith("THINKOS_")})
        env.update({INSIDE: "1", "THINKOS_RUST_ENGINE": "mcp"})
        done = subprocess.run([sys.executable, str(Path(__file__).resolve()), *names], env=env, cwd=root,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if done.returncode:
            raise RuntimeError(f"mcp_sessions.py ended with {done.returncode}:\n{done.stderr[-3000:]}")
        return json.loads(done.stdout.splitlines()[-1])
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    if os.environ.get(INSIDE):
        print(json.dumps(_inside(sys.argv[1:])))
    else:
        for side, seen in run(*sys.argv[1:]).items():
            for name, value in seen.items():
                print(f"{side:7} {name:30} {value}")
