"""One scene with the Claude or the Codex engine of server/, in a process of its own (test_cli_process.py).

    python cli_player.py SCENE python|rust ROOT

`rust` starts the real Rust server and hands it the processes; `python` leaves them to Python. Prints one line of JSON.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path

import psutil

import fake_claude
import fake_codex
from engine_line import RustLine
from fake_cli import install, notes
from harness import SERVER_DIR

sys.path.insert(0, str(SERVER_DIR))

WAIT_S = 30
TAG = "chat:c1"


def alive(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


async def until(what, wait: float = WAIT_S) -> bool:
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if what():
            return True
        await asyncio.sleep(0.05)
    return False


class Scene:
    def __init__(self, root: Path, server=None):
        self.root, self.server = root, server       # the RustLine, or None when Python holds the processes
        self.brain = root / "brain"
        self.brain.mkdir(exist_ok=True)
        self.claude = install(root / "programs", "claude", fake_claude.__file__)
        self.codex = install(root / "programs", "codex", fake_codex.__file__)
        os.environ.update(JAVIS_CLAUDE_CLI=str(self.claude), JAVIS_CLAUDE_BIN=str(self.claude),
                          JAVIS_CODEX_BIN=str(self.codex), SCENE_MARK="tiếng Việt")

    # ---- engines

    def claude_engine(self, **options):
        import claude_cli
        return claude_cli.claude_engine(system_prompt="Be brief.", cwd=str(self.brain), tag=TAG, **options)

    def codex_engine(self):
        import claude_cli
        engine = claude_cli.CodexCLI(cwd=str(self.brain), tag=TAG, instructions="Be brief.\nAlways.")
        engine.extra_config = ['mcp_servers.javis.http_headers.X-Javis-Vault="a b%20c"']
        return engine

    async def play(self, events) -> list:
        return [event async for event in events]

    def pids(self, program: Path, what: str) -> list:
        return [n["pid"] for n in notes(program) if n["what"] == what]

    async def gone(self, *pids) -> bool:
        return await until(lambda: not any(map(alive, pids)))

    async def running(self, program: Path) -> tuple:
        """(pid of the program, pid of what it left behind), once both are there."""
        assert await until(lambda: self.pids(program, "left")), notes(program)
        return self.pids(program, "start")[-1], self.pids(program, "left")[-1]

    # ---- scenes of claude

    async def claude_turn(self):
        engine = self.claude_engine()
        events = await self.play(engine.query("[bash ls] [say  xong ạ]"))
        return {"events": events, "notes": notes(self.claude)}

    async def claude_gated(self):
        engine = self.claude_engine(allowed_tools=["Read"])
        events = await self.play(engine.query("[bash ls]"))
        engine = self.claude_engine(allowed_tools=["Bash"])
        events += await self.play(engine.query("[bash ls]"))
        return {"events": events, "notes": notes(self.claude)}

    async def claude_exit(self):
        return {"events": await self.play(self.claude_engine().query("[exit 3]"))}

    async def claude_missing(self):
        os.environ["JAVIS_CLAUDE_CLI"] = str(self.root / "programs" / "nowhere.exe")
        first = await self.play(self.claude_engine().query("[say a]"))
        os.environ["JAVIS_CLAUDE_CLI"] = str(self.claude)
        engine = self.claude_engine()
        engine.cwd = str(self.root / "no such folder")
        return {"events": first + await self.play(engine.query("[say a]"))}

    async def claude_long(self):
        """Much text both ways, and a line that is longer than the SDK takes."""
        text = "áo 👕 " * 200_000
        engine = self.claude_engine()
        good = await self.play(engine.query(f"[say {text}]"))
        engine = self.claude_engine()
        options = engine._options

        def small():
            made = options()
            made.max_buffer_size = 50_000
            return made
        engine._options = small
        bad = await self.play(engine.query(f"[say {text}]"))
        final = next(e for e in good if e["type"] == "final")
        return {"whole": final["content"] == text, "events": [e for e in bad if e["type"] == "error"]}

    async def claude_leaves(self):
        events = await self.play(self.claude_engine().query("[leave] [say ok]"))
        program, left = await self.running(self.claude)
        return {"events": events, "ended": await self.gone(program), "left": await self.still(left)}

    async def still(self, pid: int) -> bool:
        await asyncio.sleep(1.5)
        return alive(pid)

    async def claude_interrupted(self):
        import claude_cli
        turn = asyncio.ensure_future(self.play(self.claude_engine().query("[leave] [hang]")))
        program, left = await self.running(self.claude)
        stopped = claude_cli.cancel_all("chat")
        events = await turn
        return {"stopped": stopped, "events": events, "ended": await self.gone(program), "left": await self.still(left),
                "heard": any(n["what"] == "interrupt" for n in notes(self.claude))}

    async def claude_deaf(self):
        """The turn is dropped; the program does not go when it is asked to."""
        turn = asyncio.ensure_future(self.play(self.claude_engine().query("[leave] [deaf]")))
        program, left = await self.running(self.claude)
        turn.cancel()
        await asyncio.wait([turn])
        return {"ended": await self.gone(program), "left": await self.still(left)}

    async def server_dies(self, engine, program: Path):
        turn = asyncio.ensure_future(self.play(engine.query("[leave] [deaf]")))
        running, left = await self.running(program)
        self.server._process.kill()
        events = await asyncio.wait_for(turn, WAIT_S)
        return {"events": events, "ended": await self.gone(running, left)}

    async def claude_server_dies(self):
        return await self.server_dies(self.claude_engine(), self.claude)

    async def claude_warm(self):
        """Two turns on one process, which leaves something running after the first."""
        import claude_warm
        import rust_process
        import tien_trinh_nen
        import warm_pool
        engine = self.claude_engine()
        first = await self.play(claude_warm.query(engine, "[leave] [say one]", "c1"))
        program, left = await self.running(self.claude)
        slot = warm_pool.POOL.peek("c1")
        held = slot.handle.client._transport._process.pid
        adopted = tien_trinh_nen.nhan_nuoi_theo_tag(TAG, str(self.brain), "web:c1")
        nice = [os.getpriority(os.PRIO_PROCESS, pid) for pid in (held, program)] if os.name != "nt" else [10, 10]
        known = rust_process.holds(held)
        second = await self.play(claude_warm.query(engine, "[say two]", "c1"))
        starts = len(self.pids(self.claude, "start"))
        await warm_pool.POOL.peek("c1").handle.close()
        return {"events": first + second, "starts": starts, "ended": await self.gone(program),
                "left": await self.still(left), "nice": nice, "held": known, "still_held": rust_process.holds(held),
                "adopted": [job["pgid"] == os.getpgid(left) for job in adopted]}

    # ---- scenes of codex

    async def codex_turn(self):
        engine = self.codex_engine()
        events = await self.play(engine.query("Xin chào\n[say xong ạ]"))
        return {"events": events + await self.play(engine.query("[say again]")), "notes": notes(self.codex)}

    async def codex_exit(self):
        return {"events": await self.play(self.codex_engine().query("[exit 3]"))}

    async def codex_leaves(self):
        events = await self.play(self.codex_engine().query("[leave] [say ok]"))
        program, left = await self.running(self.codex)
        import tien_trinh_nen
        adopted = tien_trinh_nen.nhan_nuoi_theo_tag(TAG, str(self.brain), "web:c1")
        return {"events": events, "ended": await self.gone(program), "left": await self.still(left),
                "adopted": [job["pgid"] == os.getpgid(left) for job in adopted]}

    async def codex_stopped(self):
        import claude_cli
        turn = asyncio.ensure_future(self.play(self.codex_engine().query("[leave] [hang]")))
        program, left = await self.running(self.codex)
        stopped = claude_cli.cancel_all("chat")
        events = await turn
        return {"stopped": stopped, "events": events, "ended": await self.gone(program), "left": await self.still(left),
                "registered": len(claude_cli._ACTIVE_PROCS)}

    async def codex_times_out(self):
        import claude_cli
        os.environ["JAVIS_CLAUDE_TOOL_TIMEOUT"] = "2"
        events = await self.play(self.codex_engine().query("[leave] [hang]"))
        program, left = await self.running(self.codex)
        return {"events": events, "ended": await self.gone(program), "left": await self.still(left),
                "registered": len(claude_cli._ACTIVE_PROCS)}

    async def codex_server_dies(self):
        return await self.server_dies(self.codex_engine(), self.codex)

    async def codex_app_server(self):
        import codex_steer
        engine = self.codex_engine()
        events = await self.play(codex_steer.run(engine, "[leave] [say xong ạ]"))
        program, left = await self.running(self.codex)
        return {"events": events, "ended": await self.gone(program), "left": await self.still(left),
                "notes": notes(self.codex)}


def _clean(value, scene: Scene):
    """Without what differs from one run to the next."""
    return json.loads(json.dumps(value, ensure_ascii=False, default=str).replace(
        json.dumps(str(scene.root))[1:-1], "ROOT"))


def main() -> None:
    name, side, root = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    if side == "python":
        scene, relay = Scene(root), None
        result = asyncio.run(getattr(scene, name)())
    else:
        server = RustLine(os.environ["THINKOS_CONTRACT_SERVER_CMD"])
        with server as relay:
            relay.use(True)
            scene = Scene(root, server)
            result = asyncio.run(getattr(scene, name)())
    left = [pid for program in (scene.claude, scene.codex) for pid in scene.pids(program, "left") if alive(pid)]
    for pid in left:
        psutil.Process(pid).kill()
    print("RESULT " + json.dumps({**_clean(result, scene), "lines": relay.connections if relay else 0}), flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
