"""Work that Python hands to the Rust server over the line (dot-4-dac-ta.md, sections 3 to 5), with a fake Rust end.

    python tests/run.py thinkos_line

`FakeRust` takes connections as the Rust server does and plays a script on each. Nothing leaves this machine, and no
process of an MCP server is started.
"""
from _paths import ROOT  # noqa: F401

import asyncio
import contextvars
import json
import os
import sys
import tempfile
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="line-"))
os.environ["JAVIS_RESULT_REPEAT_REFS"] = "1"

import certifi  # noqa: E402
import httpx  # noqa: E402

import engine  # noqa: E402
import fast_mode  # noqa: E402
import limit_learner  # noqa: E402
import mcp_client  # noqa: E402
import mcp_hub  # noqa: E402
import mcp_rust_sessions  # noqa: E402
import once_ledger  # noqa: E402
import steer_inbox  # noqa: E402
import thinkos_line  # noqa: E402

KEY = "ab" * 32
READY = {"type": "ready"}


class Peer:
    """One connection at the Rust end."""

    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.opening = None
        self.closed = asyncio.Event()

    async def hear(self):
        try:
            line = await self.reader.readline()
        except ConnectionError:
            line = b""
        if not line:
            self.closed.set()
            return None
        return json.loads(line)

    async def say(self, *frames):
        for frame in frames:
            self.writer.write(json.dumps(frame).encode() + b"\n")
        await self.writer.drain()


class FakeRust:
    """`script(peer)` runs on every connection after `answer` was sent; then the connection is closed."""

    def __init__(self, script=None, answer=READY):
        self.script, self.answer = script, answer
        self.peers, self.failed = [], []

    async def __aenter__(self):
        self.server = await asyncio.start_server(self._serve, "127.0.0.1", 0, limit=2 ** 26)
        thinkos_line.configure(self.server.sockets[0].getsockname()[1], KEY)
        return self

    async def __aexit__(self, *exc):
        thinkos_line.configure(None, None)
        self.server.close()
        for peer in self.peers:
            peer.writer.close()
        assert exc[0] or not self.failed, self.failed

    async def _serve(self, reader, writer):
        peer = Peer(reader, writer)
        self.peers.append(peer)
        try:
            peer.opening = await peer.hear()
            if self.answer is not None:
                await peer.say(self.answer)
            if self.script:
                await self.script(peer)
        except (ConnectionError, asyncio.CancelledError):
            pass
        except Exception as exc:    # noqa: BLE001 - shown by the test that waits
            self.failed.append(exc)
        finally:
            writer.close()

    @property
    def job(self):
        return self.peers[0].opening["job"]


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, 30))


async def soon(check):
    for _ in range(500):
        if check():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("it never happened")


@pytest.fixture(autouse=True)
def clean():
    yield
    thinkos_line.configure(None, None)
    engine._KHONG_STREAM_VONG.clear()
    engine._THINKING_BINDING_OFF.clear()
    limit_learner.reset()


# ---- the line ----

def test_without_the_rust_server_nothing_is_handed_over():
    assert not thinkos_line.available("engine")
    assert run(thinkos_line.open_line("engine", {})) is None
    session = mcp_client.SessionPool()._make({"transport": "stdio", "command": "x"})
    assert type(session) is mcp_client.McpStdioSession


def test_the_first_line_holds_the_key_and_the_job():
    async def go():
        async with FakeRust() as rust:
            line = await thinkos_line.open_line("engine", {"text": "dài \ud83d\ude00 \ud800."})
            assert line is not None
            line.close()
            assert rust.peers[0].opening == {"v": 1, "key": KEY, "open": "engine",
                                             "job": {"text": "dài \U0001f600 \ufffd."}}
    run(go())


def test_a_key_that_rust_takes_for_a_number_stays_in_python():
    async def go(job):
        async with FakeRust() as rust:
            await thinkos_line.open_line("engine", job)
            return len(rust.peers)
    key = "$serde_json::private::Number"
    assert run(go({"messages": [{"x": {"a": 1, key: "5"}}]})) == 0
    assert run(go({"messages": [{"x": [key, f'{{"{key}":"5"}}']}]})) == 1


def test_a_kind_that_is_off_is_asked_for_once():
    async def go():
        async with FakeRust(answer={"type": "refused", "why": "off"}) as rust:
            assert await thinkos_line.open_line("mcp", {}) is None
            assert not thinkos_line.available("mcp") and thinkos_line.available("engine")
            assert await thinkos_line.open_line("mcp", {}) is None
            assert len(rust.peers) == 1
        async with FakeRust(answer={"type": "refused", "why": "another reason"}) as rust:
            assert await thinkos_line.open_line("mcp", {}) is None
            assert thinkos_line.available("mcp")
    run(go())


def test_no_answer_and_no_server_leave_the_work_to_python(monkeypatch, capsys):
    monkeypatch.setattr(thinkos_line, "OPEN_TIMEOUT_S", 0.2)

    async def go():
        async def hold(peer):
            await peer.hear()
        async with FakeRust(hold, answer=None) as rust:
            assert await thinkos_line.open_line("engine", {"secret": "marker"}) is None
            await asyncio.wait_for(rust.peers[0].closed.wait(), 5)
        async with FakeRust(answer=None):       # closes without a word, as for a wrong key
            assert await thinkos_line.open_line("engine", {"secret": "marker"}) is None
        thinkos_line.configure(1, KEY)
        assert await thinkos_line.open_line("engine", {"secret": "marker"}) is None
        assert await thinkos_line.open_line("engine", {"bad": float("nan")}) is None
        assert await thinkos_line.open_line("engine", {"bad": object()}) is None
    run(go())
    said = capsys.readouterr()
    assert "marker" not in said.err + said.out and KEY not in said.err + said.out


PROXIES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR")


@pytest.fixture
def network(monkeypatch):
    """Sets the variables of the network. Nothing of this machine counts, its system settings neither."""
    for name in PROXIES:
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    monkeypatch.setattr("httpx._utils.getproxies", urllib.request.getproxies_environment)

    def use(**variables):
        for name in PROXIES:
            monkeypatch.setenv(name, variables[name]) if name in variables else monkeypatch.delenv(name, raising=False)
    return use


def _proxy_of(url):
    proxy = thinkos_line.net_for(url)["proxy"]
    return proxy and f"{proxy['scheme']} {proxy['host']} {proxy['port']} {proxy['auth']}"


def test_the_proxy_is_the_one_of_httpx(network):
    network()
    assert _proxy_of("https://ai.test/v1") is None
    network(HTTP_PROXY="plain.test:3128", HTTPS_PROXY="http://an:b%3A%E1%BA%BF@secure.test", ALL_PROXY="socks5://[::1]")
    assert _proxy_of("http://ai.test/v1") == "http plain.test 3128 None"
    assert _proxy_of("https://ai.test/v1") == "http secure.test 80 ['an', 'b:ế']"
    network(ALL_PROXY="socks5://[::1]", NO_PROXY="other.test, 10.0.0.1")
    assert _proxy_of("http://ai.test/v1") == "socks5 ::1 1080 None"
    assert _proxy_of("http://api.other.test") is None and _proxy_of("http://10.0.0.1:8000") is None
    assert _proxy_of("http://another.test") == "socks5 ::1 1080 None"
    network(ALL_PROXY="http://p.test", NO_PROXY="*")
    assert _proxy_of("http://ai.test/v1") is None


def test_the_proxy_agrees_with_the_transport_httpx_picks(network):
    hosts = ("ai.test", "api.ai.test", "xai.test", "127.0.0.1", "localhost", "[::1]")
    for exceptions in ("", "ai.test", ".ai.test", "127.0.0.1,localhost", "::1", "http://ai.test", "*", "AI.test:8000"):
        network(HTTP_PROXY="http://one.test", HTTPS_PROXY="https://two.test", NO_PROXY=exceptions)
        client = httpx.AsyncClient(verify=False)
        for url in (f"{scheme}://{host}{port}/v1" for scheme in ("http", "https") for host in hosts for port in ("", ":8000")):
            direct = client._transport_for_url(httpx.URL(url)) is client._transport
            assert (_proxy_of(url) is None) is direct, (exceptions, url)


def test_the_certificates_are_the_ones_of_httpx(network, tmp_path):
    file = tmp_path / "ca.pem"
    file.write_text("x")
    network()
    assert thinkos_line.net_for("https://ai.test")["ca_file"] == certifi.where()
    network(SSL_CERT_FILE=str(file), SSL_CERT_DIR=str(tmp_path))
    assert thinkos_line.net_for("https://ai.test") == {"proxy": None, "ca_file": str(file)}
    network(SSL_CERT_FILE=str(tmp_path / "gone.pem"), SSL_CERT_DIR=str(tmp_path))
    assert thinkos_line.net_for("https://ai.test") == {"proxy": None, "ca_dir": str(tmp_path)}


def test_settings_that_httpx_refuses_leave_the_work_in_python(network, capsys):
    async def go():
        async with FakeRust() as rust:
            return await thinkos_line.open_line("engine", {"url": "http://ai.test"}), len(rust.peers)
    network(ALL_PROXY="gopher://an:secret@p.test")
    assert run(go()) == (None, 0)
    assert "secret" not in capsys.readouterr().err


@pytest.mark.parametrize("said, parts", [
    (None, "engine mcp"), ("", "engine mcp"), ("ON", "engine mcp"), ("0", ""), ("off", ""),
    (" API , process", "engine process"), ("mcp", "mcp")])
def test_the_switch_of_the_env_file_turns_parts_off(monkeypatch, said, parts):
    """main.py loads .env into this process only: the Rust server does not see it."""
    thinkos_line.configure(1, KEY)
    monkeypatch.delenv(thinkos_line.SWITCH, raising=False)
    if said is not None:
        monkeypatch.setenv(thinkos_line.SWITCH, said)
    assert [kind for kind in ("engine", "mcp", "process") if thinkos_line.available(kind)] == parts.split()


@pytest.mark.parametrize("number", [2**64 - 1, -2**63, 2**64, -2**63 - 1, 10**30])
def test_an_engine_job_goes_to_rust_with_every_digit_of_an_integer(number):
    async def go():
        async with FakeRust() as rust:
            await thinkos_line.open_line("engine", {"tools": [{"maximum": number}]})
            return rust.job["tools"]
    assert run(go()) == [{"maximum": number}]


@pytest.mark.parametrize("text, args", [('{"a": 123456789012345678901234567890, "b": [1e400, -0]}',
                                         {"a": 123456789012345678901234567890, "b": [float("inf"), 0]}),
                                        ("[" * 200 + "]" * 200, json.loads("[" * 200 + "]" * 200)), ("null", None),
                                        ('{"a": ', {}), ("", {})])
def test_the_arguments_of_a_call_are_read_by_python(text, args):
    async def script(peer):
        await peer.say({"type": "call", "id": 1, "name": "shop__list", "args": text})
        await peer.hear()
        await peer.say({"type": "end"})

    async def go():
        async with FakeRust(script):
            return await collect(cc())
    got = [event["input"] for event in run(go()) if event["type"] == "tool_call"]
    assert got == [args]


def test_a_repeat_that_rust_saved_is_counted(monkeypatch):
    counted = []
    monkeypatch.setattr(engine.tool_result_reuse, "note_saving", lambda *saving: counted.append(saving))

    async def script(peer):
        await peer.say({"type": "note", "what": "saving", "kind": "repeat", "tool": "t", "raw_chars": 900, "sent_chars": 200},
                       {"type": "end"})

    async def go():
        async with FakeRust(script):
            return await collect(cc())
    run(go())
    assert counted == [("repeat", "t", 900, 200)]


# ---- a turn of an API provider ----

CONTEXT = contextvars.ContextVar("of_the_turn", default="lost")
TOOL = {"fn": "shop__list", "description": "d", "schema": {"type": "object", "properties": {}}}


def route(answer="ok", calls=None):
    async def call(args):
        if calls is not None:
            calls.append((args, CONTEXT.get()))
        return answer
    return {"shop__list": {"call": call}, "javis_schedule": {"call": call}}


def cc(messages=None, mcp_route=None, **more):
    return engine._cc_tool_loop("http://127.0.0.1:9/x", {"Authorization": "Bearer k"}, "m-1",
                                messages or [{"role": "user", "content": "đơn hôm nay"}], [TOOL], mcp_route or route(),
                                more.pop("reasoning_extra", {}), "Groq", **more)


async def collect(events):
    return [event async for event in events]


def test_a_turn_runs_in_rust_and_its_tools_in_the_context_of_the_turn():
    calls, heard = [], []

    async def script(peer):
        await peer.say({"type": "event", "event": {"type": "delta", "content": "a"}},
                       {"type": "call", "id": 7, "name": "shop__list", "args": '{"b": 1, "a": 2}'})
        heard.append(await peer.hear())
        await peer.say({"type": "call", "id": 8, "name": "javis_schedule", "args": '{"op": "cancel"}'})
        heard.append(await peer.hear())
        await peer.say({"type": "steer"})
        heard.append(await peer.hear())
        await peer.say({"type": "event", "event": {"type": "text", "content": "xong", "streamed": False}},
                       {"type": "end"})
        await peer.hear()

    async def go():
        CONTEXT.set("the turn")
        async with FakeRust(script) as rust:
            events = await collect(cc(mcp_route=route("x" * 20_000, calls), reasoning_extra={"reasoning_effort": "low"}))
            await asyncio.wait_for(rust.peers[0].closed.wait(), 5)
            return events, rust.job

    events, job = run(go())
    assert events == [{"type": "delta", "content": "a"},
                      {"type": "tool_call", "name": "shop__list", "input": {"b": 1, "a": 2}},
                      {"type": "text", "content": "xong", "streamed": False}]
    assert calls == [({"b": 1, "a": 2}, "the turn")]
    assert heard[0]["type"] == "result" and heard[0]["id"] == 7
    assert heard[0]["text"] == engine._clip_tool_result("x" * 20_000, ten="shop__list")
    assert heard[1] == {"type": "result", "id": 8, "text": engine._schedule_tool_blocked_result()}
    assert heard[2] == {"type": "steer", "text": ""}
    assert job["messages"] == [{"role": "user", "content": "đơn hôm nay"}]
    assert job["tools"] == engine._mcp_to_openai_tools([TOOL])
    assert (job["wire"], job["label"], job["provider"], job["model"]) == ("cc", "Groq", "Groq", "m-1")
    assert job["headers"] == [["Authorization", "Bearer k"]] and job["extra"] == {"reasoning_effort": "low"}
    assert (job["max_rounds"], job["budget_chars"], job["stream"], job["lang"]) == (30, 200_000, True, "vi")
    assert job["repeat_refs"] is True and job["observe"] is False
    assert job["thinking_fallback"] is None and job["required_tool"] is None


def test_what_the_owner_sends_meanwhile_reaches_the_turn(monkeypatch):
    monkeypatch.setattr(steer_inbox.INBOX, "take_note_current", lambda: "thêm nhé")
    heard = []

    async def script(peer):
        await peer.say({"type": "steer"})
        heard.append(await peer.hear())
        await peer.say({"type": "end"})

    async def go():
        async with FakeRust(script):
            await collect(cc())
    run(go())
    assert heard == [{"type": "steer", "text": "thêm nhé"}]


def test_what_a_turn_learns_is_remembered():
    seen = []

    async def script(peer):
        await peer.say({"type": "note", "what": "limit", "kind": "tpm", "limit": 12000, "requested": 15000, "raw": "r"},
                       {"type": "note", "what": "fast", "state": "fallback", "reason": "no"},
                       {"type": "note", "what": "no_stream"}, {"type": "note", "what": "binding_off"},
                       {"type": "note", "what": "request", "event_id": "e", "input": None, "output": None},
                       {"type": "note", "what": "of a later version"}, {"type": "end"})

    async def go():
        token = engine.TEAM_REQUEST_OBSERVER.set(seen.append)
        async with FakeRust(script) as rust:
            assert await collect(cc()) == []
            engine.TEAM_REQUEST_OBSERVER.reset(token)
            return rust.job
    assert run(go())["observe"] is True
    fact = limit_learner.learned("Groq", "m-1")
    assert (fact.kind, fact.limit, fact.requested, fact.raw) == ("tpm", 12000, 15000, "r")
    assert fast_mode.states()["groq"] == {"state": "fallback", "reason": "no"}
    assert engine._KHONG_STREAM_VONG == {"Groq"} and engine._THINKING_BINDING_OFF == {"Groq"}
    assert seen == [{"event_id": "e", "input": None, "output": None}]


def test_a_turn_cut_off_is_one_error_and_is_not_run_again():
    calls = []

    async def script(peer):
        await peer.say({"type": "call", "id": 1, "name": "shop__list", "args": "{}"})
        await peer.hear()

    async def go():
        async with FakeRust(script) as rust:
            events = await collect(engine.thu_lai_khi_tam_thoi(lambda: cc(mcp_route=route(calls=calls))))
            return events, len(rust.peers)
    events, turns = run(go())
    assert [event["type"] for event in events] == ["tool_call", "error"]
    assert "tam_thoi" not in events[1] and "mang" not in events[1]
    assert turns == 1 and len(calls) == 1


def test_stopping_a_turn_closes_the_line():
    for stop in ("cancel", "leave"):
        async def script(peer):
            await peer.say({"type": "event", "event": {"type": "delta", "content": "a"}})
            await peer.hear()

        async def go():
            async with FakeRust(script) as rust:
                events = cc()
                assert (await anext(events))["type"] == "delta"
                if stop == "cancel":
                    waiting = asyncio.ensure_future(anext(events))
                    await asyncio.sleep(0.05)
                    waiting.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await waiting
                else:
                    await events.aclose()
                await asyncio.wait_for(rust.peers[0].closed.wait(), 5)
        run(go())


def test_stopping_during_a_tool_sends_no_result():
    async def script(peer):
        await peer.say({"type": "call", "id": 1, "name": "shop__list", "args": "{}"})
        assert await peer.hear() is None

    async def slow(args):
        await asyncio.sleep(60)

    async def go():
        async with FakeRust(script) as rust:
            events = cc(mcp_route={"shop__list": {"call": slow}})
            assert (await anext(events))["type"] == "tool_call"
            waiting = asyncio.ensure_future(anext(events))
            await asyncio.sleep(0.05)
            waiting.cancel()
            await asyncio.wait_for(rust.peers[0].closed.wait(), 5)
    run(go())


class Provider(BaseHTTPRequestHandler):
    """Chat Completions with one answer, for the turns that stay in Python."""

    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        body = json.dumps({"choices": [{"message": {"content": "từ Python"}}]}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def test_python_runs_the_turn_when_rust_does_not_take_it():
    server = HTTPServer(("127.0.0.1", 0), Provider)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def turn(**more):
        return engine._cc_tool_loop(f"http://127.0.0.1:{server.server_port}/", {}, "m", [{"role": "user", "content": "x"}],
                                    [TOOL], route(), {}, "Groq", **more)

    async def go():
        async with FakeRust(answer={"type": "refused", "why": "no"}):
            refused = await collect(turn())
        async with FakeRust() as rust:
            own_transport = await collect(turn(transport=httpx.AsyncHTTPTransport()))
            return refused, own_transport, len(rust.peers)
    try:
        refused, own_transport, asked = run(go())
    finally:
        server.shutdown()
    assert [e["content"] for e in refused if e["type"] == "text"] == ["từ Python"]
    assert [e["content"] for e in own_transport if e["type"] == "text"] == ["từ Python"]
    assert asked == 0


def test_an_anthropic_turn_is_handed_over_with_its_system_text_apart():
    async def script(peer):
        await peer.say({"type": "event", "event": {"type": "text", "content": "ok"}}, {"type": "end"})

    async def go(**more):
        async with FakeRust(script) as rust:
            events = await collect(engine.anthropic_chat_with_mcp(
                "k", "claude-opus-5", [{"role": "system", "content": "S"}, {"role": "user", "content": "x"}], "high",
                [TOOL], route(), **more))
            return events, rust.job
    events, job = run(go())
    assert events == [{"type": "meta", "model": "claude-opus-5"}, {"type": "text", "content": "ok"}]
    assert (job["wire"], job["provider"], job["system"]) == ("anthropic", "anthropic", "S")
    assert job["messages"] == [{"role": "user", "content": "x"}]
    assert job["tools"][-1]["cache_control"] == {"type": "ephemeral"}
    assert job["extra"] == engine._anthropic_reasoning("claude-opus-5", "high")
    assert job["thinking_binding"] is True
    engine._THINKING_BINDING_OFF.add("anthropic")
    assert run(go())[1]["thinking_binding"] is False
    _, job = run(go(compat=True))
    assert (job["provider"], job["label"]) == ("anthropic-compat", "Anthropic Compatible")
    assert job["thinking_binding"] is False and job["fast_headers"] == []


# ---- MCP sessions ----

STDIO = {"key": "c1", "transport": "stdio", "command": sys.executable, "args": ["-V"], "env": {"TOKEN": "t"},
         "label": "Shop"}
HTTP = {"key": "c2", "transport": "http", "url": "http://127.0.0.1:9/mcp", "headers": {"Authorization": "one"}}


def text(said):
    return {"outcome": "ok", "result": {"content": [{"type": "text", "text": said}]}}


def mcp_script(seen, call=None, closing=0.0):
    """An MCP session as the Rust server runs one: requests side by side, each answered when it is done, and no answer
    for one that was cancelled. `call(request)` gives the outcome of a tool call. After the end of the input it takes
    `closing` seconds to end its process, and only then closes the line."""
    async def answer(peer, request, cancelled):
        outcome = {"outcome": "ok", "result": {"capabilities": {}}}
        if request["ask"] == "list_tools":
            outcome = {"outcome": "ok", "result": {"tools": [{"name": "send_it"}]}}
        if request["ask"] == "call_tool":
            given = call(request) if call else None
            outcome = (await given if asyncio.iscoroutine(given) else given) or text("done")
        if request["id"] not in cancelled:
            await peer.say({"id": request["id"], **outcome})

    async def script(peer):
        running, cancelled = [], set()
        try:
            while (request := await peer.hear()) is not None:
                seen.append(request)
                if request["ask"] == "cancel":
                    cancelled.add(request["id"])
                else:
                    running.append(asyncio.ensure_future(answer(peer, request, cancelled)))
            await asyncio.sleep(closing)
        finally:
            for task in running:
                task.cancel()
    return script


@pytest.fixture(autouse=True)
def no_disk(monkeypatch):
    monkeypatch.setattr(mcp_client.mcp_orphans, "reap_all", lambda: None)
    monkeypatch.setattr(mcp_client.child_env, "for_mcp", lambda: {"BASE": "b"})


@pytest.mark.parametrize("spec", [STDIO, HTTP], ids=["stdio", "http"])
def test_a_session_lives_in_rust_and_its_calls_carry_a_gate(spec):
    seen = []

    async def go():
        pool = mcp_client.SessionPool()
        async with FakeRust(mcp_script(seen)) as rust:
            assert await pool.list_tools(spec) == [{"name": "send_it"}]
            assert await pool.call_tool(spec, "send_it", {"to": "dài"}) == "done"
            assert pool.epoch(spec) and not pool.is_starting(spec) and not pool.init_error(spec)
            assert pool.cached_tools(spec) == [{"name": "send_it"}]
            assert len(rust.peers) == 1
            await pool.close_all()
            await asyncio.wait_for(rust.peers[0].closed.wait(), 5)
            return rust.job
    job = run(go())
    assert [request["ask"] for request in seen] == ["initialize", "list_tools", "call_tool"]
    assert [request["id"] for request in seen] == [1, 2, 3]
    assert seen[2]["args"] == {"to": "dài"} and seen[2]["gate"] is None and "gate" in seen[2]
    if spec is STDIO:
        assert job["program"] == sys.executable and job["args"] == ["-V"] and job["cwd"] == os.getcwd()
        env = dict(job["env"])
        assert env["BASE"] == "b" and env["TOKEN"] == "t"
        assert [request["timeout_ms"] for request in seen] == [90_000, 60_000, 120_000]
    else:
        assert job == {"transport": "http", "label": "127.0.0.1", "url": HTTP["url"],
                       "headers": [["Authorization", "one"]], "net": thinkos_line.net_for(HTTP["url"])}


def test_personal_zalo_stays_in_python():
    thinkos_line.configure(1, KEY)
    make = mcp_client.SessionPool()._make
    zalo = {"transport": "stdio", "command": "npx", "args": ["-y", "javis-zalo", "mcp", "start"], "env": {"HOME": "h"}}
    assert type(make(zalo)) is mcp_client.McpStdioSession
    assert type(make(STDIO)) is mcp_rust_sessions.RustStdioSession
    assert type(make(HTTP)) is mcp_rust_sessions.RustHttpSession
    assert type(make({"transport": "internal", "internal": "http_api"})) is mcp_client.McpInternalSession


def test_a_renewed_sign_in_goes_out_with_the_next_request():
    seen = []

    async def go():
        pool = mcp_client.SessionPool()
        oauth = dict(HTTP, oauth_conn_id="c2")
        pool._oauth_fresh = lambda spec, **_: asyncio.sleep(0, spec)
        async with FakeRust(mcp_script(seen)) as rust:
            await pool.list_tools(oauth)
            await pool.call_tool(dict(oauth, headers={"Authorization": "two"}), "t", {})
            assert len(rust.peers) == 1
    run(go())
    assert "headers" not in seen[1] and seen[2]["headers"] == [["Authorization", "two"]]


def test_two_http_calls_at_once_do_not_wait_for_each_other():
    seen = []

    async def go():
        both = asyncio.Event()

        async def call(request):
            if sum(r["ask"] == "call_tool" for r in seen) == 2:
                both.set()
            await asyncio.wait_for(both.wait(), 5)
            return {"outcome": "ok", "result": {"content": [{"type": "text", "text": request["tool"]}]}}
        pool = mcp_client.SessionPool()
        async with FakeRust(mcp_script(seen, call)) as rust:
            said = await asyncio.gather(pool.call_tool(HTTP, "a", {}), pool.call_tool(HTTP, "b", {}))
            assert len(rust.peers) == 1, "one line is one MCP session"
            return said
    assert run(go()) == ["a", "b"]
    assert [request["ask"] for request in seen].count("initialize") == 1


@pytest.mark.parametrize("spec", [STDIO, HTTP], ids=["stdio", "http"])
@pytest.mark.parametrize("failure, text, sends", [
    ({"outcome": "denied", "why": "Tool bị chặn."}, "ERROR: Tool bị chặn.", 1),
    ({"outcome": "rpc_error", "error": {"code": -1, "message": "no"}}, 'ERROR: {"code": -1, "message": "no"}', 1),
    ({"outcome": "failed", "kind": "TimeoutError", "message": "m", "sent": True},
     "ERROR: gọi tool lỗi: TimeoutError: m", 1),
    ({"outcome": "failed", "kind": "McpHttpError", "message": "HTTP 500: m", "sent": True},
     "ERROR: gọi tool lỗi: McpHttpError: HTTP 500: m", 1),
    # Whatever the class says: what may have gone out is not sent again.
    ({"outcome": "failed", "kind": "ConnectError", "message": "m", "sent": True},
     "ERROR: gọi tool lỗi: RuntimeError: ConnectError: m (connection lost)", 1),
    ({"outcome": "failed", "kind": "ConnectError", "message": "m", "sent": False},
     "ERROR: gọi tool lỗi: ConnectError: m", 2),
    ({"outcome": "failed", "kind": "SystemExit", "message": "m", "sent": False},
     "ERROR: gọi tool lỗi: RuntimeError: SystemExit: m", 1),
])
def test_an_error_reads_as_before_and_only_an_unsent_call_is_sent_again(spec, failure, text, sends):
    seen = []

    async def go():
        async with FakeRust(mcp_script(seen, lambda _: failure)):
            return await mcp_client.SessionPool().call_tool(spec, "t", {})
    assert run(go()) == text
    assert sum(request["ask"] == "call_tool" for request in seen) == sends


@pytest.mark.parametrize("spec", [STDIO, HTTP], ids=["stdio", "http"])
def test_a_line_that_breaks_during_a_call_is_not_followed_by_a_second_call(spec):
    seen = []

    async def go():
        async def script(peer):
            while (request := await peer.hear()) is not None:
                seen.append(request)
                if request["ask"] == "call_tool":
                    return
                await peer.say({"id": request["id"], "outcome": "ok", "result": {}})
        async with FakeRust(script):
            return await mcp_client.SessionPool().call_tool(spec, "t", {})
    said = run(go())
    assert said.startswith("ERROR: gọi tool lỗi: RuntimeError")
    assert once_ledger._UNCERTAIN_RE.search(said)       # a job that runs again must not repeat it
    assert sum(request["ask"] == "call_tool" for request in seen) == 1


def test_a_session_that_ended_while_idle_is_replaced_before_the_call():
    seen = []

    async def go():
        pool = mcp_client.SessionPool()
        async with FakeRust(mcp_script(seen)) as rust:
            await pool.list_tools(STDIO)
            rust.peers[0].writer.close()
            await soon(lambda: not pool._sessions["c1"]["obj"].alive())
            assert pool.cached_tools(STDIO) is None
            assert await pool.call_tool(STDIO, "t", {}) == "done"
            assert len(rust.peers) == 2
    run(go())


def test_a_process_that_ended_while_idle_is_known_at_once():
    """The Rust server keeps the line and says so in a frame that answers nobody."""
    seen = []

    async def go():
        pool = mcp_client.SessionPool()
        async with FakeRust(mcp_script(seen)) as rust:
            await pool.list_tools(STDIO)
            assert pool.cached_tools(STDIO)
            session = pool._sessions["c1"]["obj"]
            await rust.peers[0].say({"id": 0, "outcome": "failed", "kind": "ConnectionError",
                                     "message": "process chết (no more work)", "sent": False})
            await soon(lambda: not session.alive())
            assert pool.cached_tools(STDIO) is None
            with pytest.raises(ConnectionError, match="no more work"):
                await session.list_tools()
            assert await pool.call_tool(STDIO, "t", {}) == "done"
            assert len(rust.peers) == 2
    run(go())
    assert sum(request["ask"] == "call_tool" for request in seen) == 1


@pytest.mark.parametrize("spec", [STDIO, HTTP], ids=["stdio", "http"])
def test_a_caller_that_leaves_takes_its_request_back(spec):
    """Whatever the Rust server has not sent by then must stay unsent, and nobody waits behind it."""
    seen = []

    async def go():
        async def call(request):
            if request["tool"] == "slow":
                await asyncio.sleep(60)
        pool = mcp_client.SessionPool()
        async with FakeRust(mcp_script(seen, call)) as rust:
            waiting = asyncio.ensure_future(pool.call_tool(spec, "slow", {}))
            await soon(lambda: any(r.get("tool") == "slow" for r in seen))
            waiting.cancel()
            await asyncio.wait([waiting])
            assert await asyncio.wait_for(pool.call_tool(spec, "t", {}), 5) == "done"
            assert len(rust.peers) == 1
    run(go())
    slow = next(request["id"] for request in seen if request.get("tool") == "slow")
    after = seen[[request["id"] for request in seen].index(slow) + 1:]
    assert after[0] == {"id": slow, "ask": "cancel"}
    assert [request["ask"] for request in after] == ["cancel", "call_tool"]


@pytest.mark.parametrize("spec", [STDIO, HTTP], ids=["stdio", "http"])
def test_closing_during_a_call_ends_the_call_and_opens_nothing(spec):
    seen = []

    async def go():
        async def call(_request):
            await asyncio.sleep(60)
        pool = mcp_client.SessionPool()
        async with FakeRust(mcp_script(seen, call, closing=0.4)) as rust:
            await pool.list_tools(spec)
            session = pool._sessions[spec["key"]]["obj"]
            waiting = asyncio.ensure_future(pool.call_tool(spec, "slow", {}))
            await soon(lambda: any(r.get("tool") == "slow" for r in seen))
            start = asyncio.get_running_loop().time()
            assert await pool.close_now(spec["key"])
            if spec is STDIO:       # the process is gone when close_now returns
                assert asyncio.get_running_loop().time() - start >= 0.39
            assert once_ledger._UNCERTAIN_RE.search(await asyncio.wait_for(waiting, 5))
            with pytest.raises(ConnectionError):
                await session.list_tools()
            assert len(rust.peers) == 1
    run(go())
    assert sum(request["ask"] == "call_tool" for request in seen) == 1


def test_a_call_on_an_http_line_that_broke_before_gets_a_new_one():
    seen = []

    async def go():
        pool = mcp_client.SessionPool()
        async with FakeRust(mcp_script(seen)) as rust:
            await pool.list_tools(HTTP)
            rust.peers[0].writer.close()
            await soon(lambda: pool._sessions["c2"]["obj"]._lane.lost)
            both = await asyncio.gather(pool.call_tool(HTTP, "a", {}), pool.call_tool(HTTP, "b", {}))
            assert both == ["done", "done"] and len(rust.peers) == 2
    run(go())
    assert [request["ask"] for request in seen].count("initialize") == 2


def test_a_caller_that_gives_up_leaves_the_stdio_call_running():
    seen = []

    async def go():
        release = asyncio.Event()

        async def call(request):
            if request["tool"] == "slow":
                await release.wait()
                return text("late")
        pool = mcp_client.SessionPool()
        async with FakeRust(mcp_script(seen, call)) as rust:
            waiting = asyncio.ensure_future(pool.call_tool(STDIO, "slow", {}))
            await soon(lambda: any(r.get("tool") == "slow" for r in seen))
            assert pool.dang_goi_tool(STDIO)
            waiting.cancel()
            await asyncio.wait([waiting])
            release.set()
            assert await pool.call_tool(STDIO, "t", {}) == "done"
            assert len(rust.peers) == 1
    run(go())


def test_a_server_that_changed_its_tools_is_asked_again():
    async def go():
        async def script(peer):
            while (request := await peer.hear()) is not None:
                changed = {"tools_changed": True} if request["ask"] == "call_tool" else {}
                await peer.say({"id": request["id"], "outcome": "ok", "result": {"tools": [{"name": "t"}]}, **changed})
        pool = mcp_client.SessionPool()
        async with FakeRust(script):
            await pool.list_tools(STDIO)
            assert pool.cached_tools(STDIO)
            await pool.call_tool(STDIO, "t", {})
            assert pool.cached_tools(STDIO) is None
    run(go())


def test_a_failed_handshake_is_told_and_the_process_is_replaced():
    async def go():
        async def script(peer):
            request = await peer.hear()
            await peer.say({"id": request["id"], "outcome": "failed", "kind": "RuntimeError",
                            "message": "process đóng stdout (boom)", "sent": True})
            await peer.hear()
        pool = mcp_client.SessionPool()
        async with FakeRust(script) as rust:
            with pytest.raises(RuntimeError, match="boom"):
                await pool.list_tools(STDIO)
            assert "boom" in pool.init_error(STDIO)
            assert len(rust.peers) == 2                 # the one retry of a list
            await asyncio.wait_for(rust.peers[0].closed.wait(), 5)
    run(go())


# ---- the gate ----

def guarded(mode="full", perm="safe", connector_id="custom", url="", spec=STDIO):
    conn = {"id": "c1", "label": "Shop", "perm": perm, "connector_id": connector_id, "url": url}
    return mcp_hub._guard({"conn": conn, "tool": "send_it", "spec": spec}, "shop__send_it", mode)


@pytest.fixture
def own_pool(monkeypatch):
    pool = mcp_client.SessionPool()
    monkeypatch.setattr(mcp_client, "pool", pool)
    monkeypatch.setattr(mcp_hub, "_audit_append", lambda record: None)
    return pool


def gates(call, script_call=None):
    seen = []

    async def go():
        async with FakeRust(mcp_script(seen, script_call)):
            return await call()
    return run(go()), [request["gate"] for request in seen if request["ask"] == "call_tool"]


def test_the_hub_says_by_which_rule_a_call_was_checked(own_pool):
    _, sent = gates(lambda: guarded()({"a": 1}))
    assert sent == [{"rule": {}, "perm": "safe", "mode": "full", "account": False, "approved": False}]
    _, sent = gates(lambda: guarded(mode="write", perm="full")({}))
    assert sent[0]["mode"] == "full"
    _, sent = gates(lambda: guarded(mode="suggest", perm="full")({}))
    assert sent == []                                   # refused in Python already


def test_what_is_added_for_one_connection_is_in_the_rule(own_pool):
    url = "https://mcp.supabase.com/mcp?read_only=true&project_ref=p"
    _, sent = gates(lambda: guarded(connector_id="supabase", url=url)({}))
    assert sent[0]["rule"]["sql_read_tools"] == ["execute_sql"]


def test_an_account_is_sent_with_the_level_it_holds(own_pool, monkeypatch):
    monkeypatch.setattr(mcp_hub, "_hub_account", lambda: "u1")
    monkeypatch.setattr(mcp_hub, "_account_level", lambda who, conn: "safe")
    _, sent = gates(lambda: guarded(perm="full")({}))
    assert (sent[0]["perm"], sent[0]["account"]) == ("safe", True)


def test_an_approved_call_says_so(own_pool, monkeypatch):
    monkeypatch.setattr(mcp_hub.team_gate, "hub_check", lambda fn, args, what: (True, ""))
    _, sent = gates(lambda: guarded(mode="gated", perm="full")({}))
    assert (sent[0]["mode"], sent[0]["approved"]) == ("gated", True)


def test_a_call_that_no_check_stands_behind_is_not_sent(own_pool):
    entry = {"shop__send_it": {"spec": STDIO, "tool": "send_it"}}
    said, sent = gates(lambda: mcp_client.call_route(entry, "shop__send_it", {}))
    assert said.startswith("ERROR:") and sent == []
    # Nor one that borrows the gate of another tool.

    async def borrowed():
        with mcp_client.hub_gate(STDIO, "list_it", {"rule": {}}):
            return await mcp_client.call_route(entry, "shop__send_it", {})
    said, sent = gates(borrowed)
    assert said.startswith("ERROR:") and sent == []


def test_a_call_of_the_server_itself_inside_a_checked_one_has_no_gate_of_it(own_pool):
    async def own():
        with mcp_client.hub_gate(STDIO, "list_it", {"rule": {}}):
            return await own_pool.call_tool(STDIO, "send_it", {})
    said, sent = gates(own)
    assert said == "done" and sent == [None]


def test_the_arguments_judged_are_the_ones_sent(own_pool):
    """A connector adds its technical arguments after the hub's check: Rust gets, and judges, the whole."""
    seen = []
    spec = dict(STDIO, inject_args={"zone": "z"})

    async def go():
        async with FakeRust(mcp_script(seen)):
            await guarded(spec=spec)({"a": 1})
    run(go())
    assert seen[-1]["args"] == {"zone": "z", "a": 1}
    assert seen[-1]["gate"]["perm"] == "safe"


def test_the_end_of_the_rust_server_is_told_apart_from_having_none(monkeypatch):
    import asyncio
    monkeypatch.setattr(thinkos_line, "_door", None)
    monkeypatch.setattr(thinkos_line, "_had_door", False)
    assert not asyncio.run(thinkos_line.server_goes())          # Python alone: a failure is a failure
    thinkos_line.configure(1, "k")
    assert not thinkos_line.server_gone() and not asyncio.run(thinkos_line.server_goes(0.1))

    async def ends_a_moment_later():
        asyncio.get_running_loop().call_later(0.1, thinkos_line.configure, None, None)
        return await thinkos_line.server_goes()
    assert asyncio.run(ends_a_moment_later()) and thinkos_line.server_gone()


def test_a_signal_to_stop_is_known_under_uvicorn_alone(monkeypatch):
    """The handler that was there still runs, after ours."""
    import signal
    before, heard = signal.getsignal(signal.SIGTERM), []
    signal.signal(signal.SIGTERM, lambda *args: heard.append((args[0], thinkos_line.is_stopping())))
    others = {number: signal.getsignal(number) for number in (signal.SIGINT, getattr(signal, "SIGBREAK", signal.SIGINT))}
    try:
        thinkos_line.heed_signals()
        assert not thinkos_line.is_stopping()
        signal.raise_signal(signal.SIGTERM)
        assert heard == [(signal.SIGTERM, True)]
        import asyncio
        assert asyncio.run(thinkos_line.server_goes())
    finally:
        for number, handler in {**others, signal.SIGTERM: before}.items():
            signal.signal(number, handler)
        thinkos_line.configure(None, None)
