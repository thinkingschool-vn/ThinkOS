"""`claude` and `codex` held by the Rust server (dot-4-dac-ta.md, section 6), with a fake Rust end.

    python tests/run.py rust_process

The fake end plays the program, so none is started. tests/contract/test_cli_process.py has the real server and real
processes.
"""
from _paths import ROOT  # noqa: F401

import asyncio
import json
import os
import subprocess
import sys
import threading

import pytest

if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

import anyio  # noqa: E402
from claude_agent_sdk import (ClaudeAgentOptions, CLIConnectionError, CLIJSONDecodeError, CLINotFoundError,  # noqa: E402
                              ProcessError)
from claude_agent_sdk._internal.transport import subprocess_cli  # noqa: E402
from claude_agent_sdk._internal.transport.subprocess_cli import SubprocessCLITransport  # noqa: E402

import claude_cli  # noqa: E402
import claude_rust_process  # noqa: E402
import cpu_yield  # noqa: E402
import rust_process  # noqa: E402
import thinkos_line  # noqa: E402
import tien_trinh_nen  # noqa: E402
from test_thinkos_line import KEY, FakeRust, run  # noqa: E402

PID = 4_000_001        # above what an operating system gives out by default


@pytest.fixture(autouse=True)
def the_sdk_as_it_was(monkeypatch):
    monkeypatch.setenv(thinkos_line.SWITCH, "process")
    connect = SubprocessCLITransport.connect
    yield
    SubprocessCLITransport.connect = connect
    thinkos_line.configure(None, None)


def program(*frames, after=None, log=None):
    """A program that says `frames`, then leaves when its input ends (`after`: its exit code) or is killed."""
    async def script(peer):
        await peer.say({"type": "started", "pid": PID}, *frames)
        while (heard := await peer.hear()) is not None:
            if log is not None:
                log.append(heard)
            if heard["type"] == "kill" or (heard["type"] == "close_stdin" and after is not None):
                await peer.say({"type": "exited", "code": None if heard["type"] == "kill" else after})
                return
    return script


def out(text):
    return {"type": "stdout", "text": text}


def claude(**options) -> SubprocessCLITransport:
    """The transport as the SDK makes it."""
    options = {"cwd": str(ROOT), "cli_path": sys.executable, "env": {"ONLY": "here"}, **options}
    claude_cli.hold_claude_in_rust()
    return SubprocessCLITransport(prompt="", options=ClaudeAgentOptions(**options))


async def messages(transport) -> list:
    return [message async for message in transport.read_messages()]


# ---- the transport of the SDK

def test_the_sdk_builds_the_same_command_and_environment(monkeypatch):
    asked = []

    async def refuse(command, **options):
        asked.append((list(command), options))
        raise FileNotFoundError

    async def go():
        async with FakeRust(program(after=0)) as rust:
            transport = claude(model="opus", resume="3f8a7c1e-0000-4000-8000-000000000000", stderr=print)
            await transport.connect()
            assert transport._process.pid == PID and transport.is_ready() and rust_process.holds(PID)
            await transport.close()
            assert not rust_process.holds(PID)
            job = rust.job
        monkeypatch.setattr(subprocess_cli.anyio, "open_process", refuse)
        with pytest.raises(CLINotFoundError):
            await transport.connect()
        return job
    job = run(go())
    command, options = asked[0]
    assert [job["program"], *job["args"]] == command and "--model=opus" in command
    assert dict(job["env"]) == options["env"] and options["env"]["ONLY"] == "here"
    assert job["cwd"] == options["cwd"]


def test_messages_go_both_ways_and_stderr_comes_by_lines():
    log, errors = [], []

    async def go():
        frames = [out('{"type": "a", "x": "áo'), {"type": "stderr", "text": "one\ntw"}, out(' nâu"}\nnoise\n{"type"'),
                  {"type": "stderr", "text": "o\n"}, out(': "b"}\n')]
        async with FakeRust(program(*frames, after=0, log=log)):
            transport = claude(stderr=errors.append)
            await transport.connect()
            await transport.write('{"say": "ạ"}\n')
            await transport.end_input()
            got = await messages(transport)
            await transport.close()
            return got
    assert run(go()) == [{"type": "a", "x": "áo nâu"}, {"type": "b"}]
    assert log == [{"type": "stdin", "text": '{"say": "ạ"}\n'}, {"type": "close_stdin"}]
    assert errors == ["one", "two"]


def test_an_exit_code_and_a_message_that_is_too_long_are_the_errors_of_the_sdk():
    async def go(frames, **options):
        async def script(peer):
            await peer.say({"type": "started", "pid": PID}, *frames)
            await peer.hear()
        async with FakeRust(script):
            transport = claude(**options)
            await transport.connect()
            try:
                await messages(transport)
            finally:
                await transport.close()
    with pytest.raises(ProcessError) as left:
        run(go([{"type": "exited", "code": 7}]))
    assert left.value.exit_code == 7
    with pytest.raises(CLIJSONDecodeError, match="maximum buffer size"):
        run(go([out("{" + "x" * 2000), {"type": "exited", "code": 0}], max_buffer_size=1000))


def test_a_lost_line_ends_the_program_for_the_sdk():
    async def go():
        async def script(peer):
            await peer.say({"type": "started", "pid": PID}, out('{"type": "a"}\n'))
        async with FakeRust(script):
            transport = claude()
            await transport.connect()
            with pytest.raises(ProcessError):
                await messages(transport)
            assert transport._process.returncode == rust_process.KILLED and not rust_process.holds(PID)
            with pytest.raises(CLIConnectionError):
                await transport.write("x")
            await transport.close()
    run(go())


def test_a_program_that_does_not_start():
    async def go(**options):
        async def script(peer):
            await peer.say({"type": "stderr", "text": "why not\n"}, {"type": "exited", "code": None})
        async with FakeRust(script) as rust:
            transport = claude(**options)
            try:
                await transport.connect()
            finally:
                assert len(rust.peers) == 1
    with pytest.raises(CLINotFoundError, match="nowhere"):
        run(go(cli_path=str(ROOT / "nowhere.exe")))
    with pytest.raises(CLIConnectionError, match="why not"):
        run(go())
    with pytest.raises(CLIConnectionError):
        run(go(cwd=str(ROOT / "nowhere")))


def test_a_program_that_stays_after_its_input_ended_is_killed(monkeypatch):
    monkeypatch.setattr(subprocess_cli, "_EXIT_GRACE_SECONDS", 0.2)
    log = []

    async def go():
        async with FakeRust(program(log=log)):
            transport = claude()
            await transport.connect()
            await transport.close()
    run(go())
    assert log == [{"type": "close_stdin"}, {"type": "kill"}]


def test_a_second_stop_cuts_the_line():
    async def go():
        async def deaf(peer):
            await peer.say({"type": "started", "pid": PID})
            while await peer.hear() is not None:
                pass
        async with FakeRust(deaf) as rust:
            held = await rust_process.HeldProcess.start([sys.executable], None, {})
            held.stop()
            await asyncio.sleep(0.1)
            assert held.returncode is None
            held.stop()
            assert await asyncio.wait_for(held.wait(), 5) == rust_process.KILLED
            await asyncio.wait_for(rust.peers[0].closed.wait(), 5)
    run(go())


def test_the_exit_is_known_before_the_output_is_over():
    """Background work holds the pipes open: the program has left, and a stop finds nothing to end."""
    log = []

    async def go():
        over = asyncio.Event()

        async def script(peer):
            await peer.say({"type": "started", "pid": PID}, out("one"), {"type": "left", "code": 4})
            listening = asyncio.ensure_future(peer.hear())
            await over.wait()
            await peer.say(out(" two"), {"type": "exited", "code": 4})
            log.append(await listening)
        async with FakeRust(script) as rust:
            held = await rust_process.HeldProcess.start([sys.executable], None, {})
            assert await asyncio.wait_for(held.wait(), 5) == held.returncode == 4
            assert not rust_process.holds(PID)
            held.stop()
            with pytest.raises(BrokenPipeError):
                await held.write("x")
            over.set()
            assert [await held.stdout.get() for _ in range(3)] == ["one", " two", ""]
            assert await held.stderr.get() == ""
            await asyncio.wait_for(rust.peers[0].closed.wait(), 5)
            await asyncio.sleep(0.05)
    run(go())
    assert log == [None]


def test_what_is_left_to_read_does_not_hold_the_line(monkeypatch):
    monkeypatch.setattr(rust_process, "MAX_WAITING_OUTPUT", 1000)

    async def go():
        async def script(peer):
            await peer.say({"type": "started", "pid": PID}, {"type": "left", "code": 0}, *[out("x" * 600)] * 10,
                           {"type": "exited", "code": 0})
            await peer.hear()
        async with FakeRust(script):
            held = await rust_process.HeldProcess.start([sys.executable], None, {})
            await asyncio.wait_for(held._listening, 5)
            assert held.stdout._size == 6000
    run(go())


def test_output_that_nobody_reads_holds_the_program_back(monkeypatch):
    monkeypatch.setattr(rust_process, "MAX_WAITING_OUTPUT", 1000)

    async def go():
        async with FakeRust(program(*[out("x" * 600)] * 10, after=0)):
            held = await rust_process.HeldProcess.start([sys.executable], None, {})
            await asyncio.sleep(0.2)
            assert held.stdout._size == 1200
            assert await held.stdout.get() == "x" * 600
            held.close_input()
            assert await asyncio.wait_for(held.wait(), 5) == 0
            assert held.stdout._size == 5400
    run(go())


def test_the_sdk_starts_it_itself_when_the_line_does_not(monkeypatch):
    started = []

    async def local(command, **options):
        started.append(command)
        raise FileNotFoundError
    monkeypatch.setattr(subprocess_cli.anyio, "open_process", local)

    async def go(peers=None, **options):
        transport = claude(**options)
        with pytest.raises(CLINotFoundError):
            await transport.connect()

    async def with_rust(answer, **options):
        async with FakeRust(program(), answer=answer) as rust:
            await go(**options)
            return len(rust.peers)
    run(go())
    assert SubprocessCLITransport.connect.__module__ == subprocess_cli.__name__, "nothing changes without the server"
    assert run(with_rust({"type": "refused", "why": "off"})) == 1
    assert run(with_rust({"type": "ready"}, env={"BYTES": "\udcff"})) == 0, "the line cannot carry these"
    thinkos_line.configure(1, KEY)
    run(go())
    assert len(started) == 4


def test_a_transport_of_somebody_else_keeps_its_own_process(monkeypatch):
    async def go():
        async with FakeRust(program()) as rust:
            claude_cli.hold_claude_in_rust()

            class Own(SubprocessCLITransport):
                pass
            monkeypatch.setattr(subprocess_cli.anyio, "open_process", lambda *a, **k: 1 / 0)
            with pytest.raises(CLIConnectionError):
                await Own(prompt="", options=ClaudeAgentOptions(cli_path=sys.executable)).connect()
            assert not rust.peers
    run(go())


def test_an_sdk_that_starts_its_process_differently_is_left_alone(monkeypatch, capsys):
    async def other(self):
        """No anyio here."""
    claude_cli._stays_in_python.cache_clear()
    monkeypatch.setattr(SubprocessCLITransport, "connect", other)
    thinkos_line.configure(1, KEY)
    claude_cli.hold_claude_in_rust()
    claude_cli.hold_claude_in_rust()
    assert SubprocessCLITransport.connect is other
    assert capsys.readouterr().err.count("stays in Python") == 1


def test_without_a_callback_stderr_goes_where_the_server_writes(capfd):
    async def go():
        async with FakeRust(program({"type": "stderr", "text": "said\n"}, after=0)):
            transport = claude()
            await transport.connect()
            assert transport._process.stderr is None
            await transport.close()
    run(go())
    assert "said\n" in capfd.readouterr().err


# ---- for threads

def in_thread(work):
    """The fake end needs the event loop while `work` blocks, as the Codex engine does."""
    async def go(script, answer=None):
        async with FakeRust(script, **({"answer": answer} if answer else {})) as rust:
            return await asyncio.to_thread(work), rust
    return lambda *args, **kwargs: run(go(*args, **kwargs))


PIPES = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "text": True,
         "encoding": "utf-8", "errors": "replace", "bufsize": 1}


def test_popen_has_the_lines_and_the_end_of_subprocess():
    log = []

    def work():
        process = rust_process.popen([sys.executable, "a b"], cwd=str(ROOT), env={"A": "1"}, **PIPES)
        assert (process.pid, process.poll(), process.returncode) == (PID, None, None)
        with pytest.raises(subprocess.TimeoutExpired):
            process.wait(timeout=0.05)
        process.stdin.write("một\nhai")
        process.stdin.flush()
        process.stdin.close()
        process.stdin.close()
        with pytest.raises(ValueError):
            process.stdin.write("x")
        lines = list(process.stdout), list(process.stderr)
        assert process.wait(timeout=5) == process.poll() == 3
        return lines
    frames = [out("one\r"), out("\ntwo\n\nthr"), {"type": "stderr", "text": "bad"}, out("ee")]
    lines, rust = in_thread(work)(program(*frames, after=3, log=log))
    assert lines == (["one\n", "two\n", "\n", "three"], ["bad"])
    assert log == [{"type": "stdin", "text": "một\nhai".replace("\n", os.linesep)}, {"type": "close_stdin"}]
    assert rust.job == {"program": sys.executable, "args": ["a b"], "env": [["A", "1"]], "cwd": str(ROOT)}


def test_stop_and_timeout_of_the_engines_end_the_tree_through_the_line(monkeypatch):
    monkeypatch.setattr(claude_cli.subprocess, "run", lambda *a, **k: pytest.fail("killed by its pid"))

    def stop(process):
        claude_cli._ACTIVE_PROCS[process] = "chat:x"
        assert claude_cli.cancel_all("chat") == 1
        del claude_cli._ACTIVE_PROCS[process]

    for end in (stop, claude_cli._kill_tree):
        log = []

        def work():
            process = rust_process.popen([sys.executable], **PIPES)
            end(process)
            assert process.wait(timeout=5) == rust_process.KILLED
            with pytest.raises(OSError):
                process.stdin.write("x")
        in_thread(work)(program(log=log))
        assert log == [{"type": "kill"}]


def test_popen_is_subprocess_when_the_line_does_not_take_it():
    def work():
        process = rust_process.popen([sys.executable, "-c", "print(input())"], **PIPES)
        assert type(process) is subprocess.Popen and not rust_process.stop_tree(process)
        return process.communicate("x\n", timeout=30)[0]
    assert work() == "x\n"
    assert in_thread(work)(program(), {"type": "refused", "why": "no"})[0] == "x\n"


def test_popen_raises_what_subprocess_raises():
    async def script(peer):
        await peer.say({"type": "stderr", "text": "no such program\n"}, {"type": "exited", "code": None})

    def work():
        with pytest.raises(FileNotFoundError):
            rust_process.popen([str(ROOT / "nowhere.exe")], **PIPES)
    in_thread(work)(script)


@pytest.mark.parametrize("name, argument, peers", [
    ("x.cmd", "one\ntwo", 0), ("x.BAT", "one\rtwo", 0), ("x.cmd", "one two", 1), ("x.exe", "one\ntwo", 1)])
def test_a_batch_file_with_a_line_break_in_an_argument_is_started_by_python(name, argument, peers):
    """Rust refuses it, subprocess cuts the argument there."""
    async def go():
        async with FakeRust(program()) as rust:
            held = await rust_process.HeldProcess.start([name, argument], None, {})
            assert (held is None) is (peers == 0)
            return len(rust.peers)
    assert run(go()) == peers


@pytest.mark.parametrize("said", [None, "1", "api,mcp"])
def test_nothing_of_a_program_crosses_the_line_unless_the_part_is_named(monkeypatch, said):
    monkeypatch.delenv(thinkos_line.SWITCH) if said is None else monkeypatch.setenv(thinkos_line.SWITCH, said)

    def work():
        claude_cli.hold_claude_in_rust()
        process = rust_process.popen([sys.executable, "-c", "print(input())"], **PIPES)
        return process.communicate("x\n", timeout=30)[0]
    said, rust = in_thread(work)(program())
    assert said == "x\n" and not rust.peers
    assert SubprocessCLITransport.connect.__module__ == subprocess_cli.__name__


def _codex_that_starts(monkeypatch, popen):
    import codex_rebuild
    import codex_steer
    monkeypatch.setattr(codex_rebuild, "launch", lambda factory, *args, **options: popen())
    monkeypatch.setattr(claude_cli, "_yield_cpu", lambda _process: None)
    monkeypatch.setattr(claude_cli, "codex_env", lambda _home: {})
    return codex_steer


def test_starting_codex_does_not_hold_the_server_up(monkeypatch):
    free = threading.Event()
    codex_steer = _codex_that_starts(monkeypatch, lambda: free.wait(10) and "process")

    async def go():
        starting = asyncio.ensure_future(codex_steer._start([], "", None))
        await asyncio.sleep(0.05)
        assert not starting.done()
        free.set()
        return await starting
    assert run(go()) == "process"


def test_a_codex_whose_turn_was_stopped_while_it_started_is_closed(monkeypatch):
    free, closed = threading.Event(), []
    codex_steer = _codex_that_starts(monkeypatch, lambda: free.wait(10) and "process")
    monkeypatch.setattr(codex_steer, "_close_proc", closed.append)

    async def go():
        starting = asyncio.ensure_future(codex_steer._start([], "", None))
        await asyncio.sleep(0.05)
        starting.cancel()
        await asyncio.sleep(0.05)
        free.set()
        with pytest.raises(asyncio.CancelledError):
            await starting
        for _ in range(200):
            if closed:
                return
            await asyncio.sleep(0.01)
    run(go())
    assert closed == ["process"]


# ---- who may be touched by pid

def test_a_held_process_counts_as_ours(monkeypatch):
    monkeypatch.setattr(cpu_yield, "_identity", lambda pid: (1, "start"))
    assert not cpu_yield._is_our_child(PID)
    monkeypatch.setitem(rust_process._held, PID, object())
    assert cpu_yield._is_our_child(PID)


def test_an_engine_under_its_guard_is_not_background_work_and_its_orphans_are(monkeypatch):
    guard, engine, shell, orphan = PID, PID + 1, PID + 2, PID + 3
    processes = [
        {"pid": guard, "ppid": 50, "pgid": guard, "state": "S", "cmd": "thinkos-server guard 50 claude"},
        {"pid": engine, "ppid": guard, "pgid": guard, "state": "S", "cmd": "claude"},
        {"pid": shell, "ppid": engine, "pgid": shell, "state": "S", "cmd": "node server.js"},
        {"pid": orphan, "ppid": guard, "pgid": orphan, "state": "S", "cmd": "ffmpeg -i a b"}]
    monkeypatch.setattr(tien_trinh_nen, "POSIX", True)
    monkeypatch.setattr(tien_trinh_nen, "_marked", lambda mark: processes)
    monkeypatch.setattr(tien_trinh_nen.os, "getpgrp", lambda: 7, raising=False)
    monkeypatch.setitem(rust_process._held, guard, object())
    assert tien_trinh_nen.groups_left_by_mark("chat:x") == [orphan]
