"""The Claude Agent SDK with its `claude` in the Rust server (docs/dev/rust/dot-4-dac-ta.md, section 6).

The SDK's own transport stays in charge: it builds the command and the environment, frames the messages, watches their
size, names the errors and closes. It starts the program with one call, `anyio.open_process` in
`SubprocessCLITransport.connect`. `install` makes that call give a program held by the Rust server instead. When the line
does not take it, the SDK starts it as before.

`connect` runs with another `anyio` in its globals, so nothing in anyio or in the SDK's module changes for anybody else.
The improvement runs (improvement_native_sdk.py) have a transport class of their own and keep their own process.
"""
from __future__ import annotations

import functools
import sys
import types

import anyio

import rust_process
import thinkos_line

_MARK = "_held_by_rust"


class _Receive:
    def __init__(self, output):
        self._output = output

    async def receive(self, max_bytes: int = 65536) -> bytes:
        text = await self._output.get()
        if not text:
            raise anyio.EndOfStream
        return text.encode("utf-8")

    async def aclose(self) -> None:
        self._output.discard()


class _Send:
    def __init__(self, held):
        self._held = held

    async def send(self, data: bytes) -> None:
        try:
            await self._held.write(data.decode("utf-8"))
        except BrokenPipeError as exc:
            raise anyio.BrokenResourceError(str(exc)) from exc

    async def aclose(self) -> None:
        self._held.close_input()


class LineProcess:
    """A rust_process.HeldProcess with the surface of anyio.abc.Process."""

    def __init__(self, held, stderr: bool):
        self._held = held
        self.pid = held.pid
        self.stdin, self.stdout = _Send(held), _Receive(held.stdout)
        self.stderr = _Receive(held.stderr) if stderr else None
        if not stderr:             # it would have gone where the server's own goes
            held.stderr.sink = sys.stderr.write

    @property
    def returncode(self):
        return self._held.returncode

    async def wait(self) -> int:
        return await self._held.wait()

    def terminate(self) -> None:
        self._held.stop()

    kill = terminate

    def send_signal(self, _signal) -> None:
        self._held.stop()


class _Anyio:
    """anyio for `connect`, which starts its program in the Rust server when that takes it."""

    def __init__(self, real):
        self._real = real

    def __getattr__(self, name):
        return getattr(self._real, name)

    async def open_process(self, command, *, stderr=None, cwd=None, env=None, user=None, **options):
        if user is None:
            held = await rust_process.HeldProcess.start(command, cwd, env)
            if held is not None:
                return LineProcess(held, stderr is not None)
        return await self._real.open_process(command, stderr=stderr, cwd=cwd, env=env, user=user, **options)


def install() -> bool:
    """Once; does nothing without the Rust server. False when this SDK starts its program in another way."""
    if not thinkos_line.available("process"):
        return True
    from claude_agent_sdk._internal.transport import subprocess_cli
    transport = subprocess_cli.SubprocessCLITransport
    original = transport.connect
    if getattr(original, _MARK, False):
        return True
    if not {"anyio", "open_process"} <= set(original.__code__.co_names):
        return False

    @functools.wraps(original)
    async def connect(self):
        if type(self) is not transport or not thinkos_line.available("process"):
            return await original(self)
        names = {**original.__globals__, "anyio": _Anyio(original.__globals__["anyio"])}
        return await types.FunctionType(original.__code__, names, closure=original.__closure__)(self)

    setattr(connect, _MARK, True)
    transport.connect = connect
    return True
