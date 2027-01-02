"""Plays one Case against an engine and writes down everything that can be seen from outside.

Runs in a process of its own with the environment of harness.build_env, because it loads modules of server/."""
from __future__ import annotations

import asyncio
import functools
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass, field

import standstill
from engine_cases import TOOLS, Case, words
from fake_provider import FakeProvider
from tls_front import TlsFront
from harness import SERVER_DIR

sys.path.insert(0, str(SERVER_DIR))

import engine  # noqa: E402
import fast_mode  # noqa: E402
import limit_learner  # noqa: E402
import localefmt  # noqa: E402
import steer_inbox  # noqa: E402
import tool_result_reuse  # noqa: E402
from httpx._transports import default as httpx_transport  # noqa: E402

# engine.py opens a client for each request, and reading the certificates of the machine takes longer than the request.
# Nothing here speaks TLS, so one reading is enough.
httpx_transport.create_ssl_context = functools.cache(httpx_transport.create_ssl_context)

CASE_TIMEOUT_S = 60
AFTER_STOP_S = 1.2      # long enough for a further request or tool call to show
CHAT = "parity-chat"
# Set by the HTTP client of each side, and about the connection, not about the request.
IGNORED_HEADERS = {"host", "user-agent", "accept", "accept-encoding", "connection", "content-length", "transfer-encoding"}
CALLS = {"openai-compat": "openai_compat", "openrouter": "openrouter", "gemini": "gemini", "deepseek": "deepseek",
         "ollama-local": "ollama_local", "anthropic": "anthropic", "anthropic-compat": "anthropic_compat"}


@dataclass
class Outcome:
    """`wire`: requests and tool calls in the order they happened. `told`: events and tool calls in theirs.
    `waits`: (number of requests so far, seconds) for each pause before a request is sent again."""
    events: list = field(default_factory=list)
    requests: list = field(default_factory=list)
    calls: list = field(default_factory=list)
    wire: list = field(default_factory=list)
    told: list = field(default_factory=list)
    remembered: dict = field(default_factory=dict)
    usage_reports: list = field(default_factory=list)
    savings: list = field(default_factory=list)     # for the Usage page
    waits: list = field(default_factory=list)
    gaps: list = field(default_factory=list)
    hung_up: list = field(default_factory=list)     # after a stop: did the provider notice?


class _Asyncio:
    """asyncio as engine.py sees it, with pauses that only get written down."""

    def __init__(self, waits: list):
        self._waits = waits

    def __getattr__(self, name):
        return getattr(asyncio, name)

    async def sleep(self, seconds):
        self._waits(seconds)
        await asyncio.sleep(0)


def point_engine_at(url: str) -> None:
    engine.OPENROUTER_URL = url + "/openrouter/v1/chat/completions"
    engine.GEMINI_URL = url + "/gemini/chat/completions"
    engine.DEEPSEEK_URL = url + "/deepseek/chat/completions"
    engine.ANTHROPIC_URL = url + "/v1/messages"
    engine.openai_compat_url = lambda: url + "/compat/v1/chat/completions"
    engine.anthropic_compat_url = lambda: url + "/compat/v1/messages"
    engine.ollama_local_url = lambda: url + "/ollama/v1/chat/completions"


def _forget() -> None:
    """What one turn leaves behind for the next in this process."""
    engine._KHONG_STREAM_VONG.clear()
    engine._THINKING_BINDING_OFF.clear()
    limit_learner._learned.clear()
    fast_mode._states.clear()
    tool_result_reuse._switch_cache["ts"] = 0.0


def _remembered() -> dict:
    return {
        "no stream": sorted(engine._KHONG_STREAM_VONG),
        "no thinking binding": sorted(engine._THINKING_BINDING_OFF),
        "limits": [[*key, fact.kind, fact.limit, fact.requested, fact.used, fact.retry_after, fact.remedy]
                   for key, (fact, _at) in sorted(limit_learner._learned.items())],
        "fast": fast_mode.states(),
    }


_fronts = {}        # of the provider that plays now, by kind: making certificates takes longer than a turn
_FRONT = re.compile(r"\{(?:tls|tls_host|ca|folder)(?:__(\w+))?\}")


def _places(case: Case, provider: FakeProvider) -> dict:
    """What {name} stands for in the address and the environment of a case."""
    wanted = case.address + "".join(case.env.values())
    if "{" not in wanted:
        return {}
    places = {"provider": provider.url, "provider_host": provider.url.split("://")[1]}
    if _fronts.get("of") is not provider:
        _fronts.clear()
        _fronts["of"] = provider
    for kind in {found or "usual" for found in _FRONT.findall(wanted)}:
        front = _fronts.get(kind) or _fronts.setdefault(kind, TlsFront(provider.url, kind))
        end = "" if kind == "usual" else f"__{kind}"
        places.update({f"tls{end}": f"https://127.0.0.1:{front.port}", f"tls_host{end}": f"127.0.0.1:{front.port}",
                       f"ca{end}": front.ca, f"folder{end}": front.folder})
    return places


@contextmanager
def _surroundings(case: Case, outcome: Outcome, provider: FakeProvider):
    """Environment, language and settings of one case, all put back at the end."""
    before = {name: os.environ.get(name) for name in case.env}
    kept = engine.asyncio, engine.ollama_local_reasoning, tool_result_reuse.note_saving
    places = _places(case, provider)
    os.environ.update({name: value.format_map(places) for name, value in case.env.items()})
    if case.address:
        point_engine_at(case.address.format_map(places))
    httpx_transport.create_ssl_context.cache_clear() if set(case.env) & {"SSL_CERT_FILE", "SSL_CERT_DIR"} else None
    provider.reads_up_to = case.reads_up_to
    tool_result_reuse.note_saving = lambda *saving: outcome.savings.append(list(saving))
    engine.asyncio = _Asyncio(lambda seconds: outcome.waits.append((len(provider.requests), seconds)))
    level = case.settings.get("ollama_local_reasoning", "off")
    engine.ollama_local_reasoning = lambda: level
    tokens = (localefmt._UI_YEU_CAU, localefmt._UI_YEU_CAU.set(case.lang)), (fast_mode.CURRENT, fast_mode.use(case.fast))
    label = {"openai-compat": "OpenAI Compatible", "openrouter": "OpenRouter", "gemini": "Gemini", "deepseek": "DeepSeek",
             "ollama-local": "Ollama (Local)"}.get(case.call, case.call)
    if case.refused_stream:
        engine._KHONG_STREAM_VONG.add(label)
    try:
        yield
    finally:
        engine.asyncio, engine.ollama_local_reasoning, tool_result_reuse.note_saving = kept
        provider.reads_up_to = 0
        if case.address:
            point_engine_at(provider.url)
        for variable, token in tokens:
            variable.reset(token)
        for name, value in before.items():
            os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value)
        httpx_transport.create_ssl_context.cache_clear() if set(case.env) & {"SSL_CERT_FILE", "SSL_CERT_DIR"} else None


def result_text(spec) -> str:
    """("text", t), ("words", count, seed), ("json", value) as a server would print it, or ("raise", why)."""
    kind, value, *more = spec
    if kind == "raise":
        raise RuntimeError(value)
    if kind == "json":
        return json.dumps(value, ensure_ascii=False, indent=2)
    return words(value, *more) if kind == "words" else value


def _route(case: Case, outcome: Outcome) -> dict:
    """The tools, as the hub hands them to an engine."""
    used = {}

    def tool(name: str):
        async def call(args):
            outcome.calls.append([name, args])
            outcome.wire.append(f"call {name}")
            outcome.told.append(f"call {name}")
            said = case.steer.get(len(outcome.calls))
            if said:
                steer_inbox.INBOX.put(CHAT, said)
            if case.stop_at == "call":
                asyncio.current_task().cancel()
            await asyncio.sleep(0)
            returns = case.results.get(name) or [("text", f"kết quả của {name}")]
            at = used[name] = used.get(name, -1) + 1
            return result_text(returns[min(at, len(returns) - 1)])
        return {"call": call}

    return {name: tool(name) for name in case.tools}


def _stream(case: Case, route: dict):
    tools = [{"fn": name, "server": "javis", "name": name, **TOOLS[name]} for name in case.tools]
    chat = getattr(engine, CALLS[case.call] + "_chat_with_mcp")

    def turn():
        return chat("khoa-gia", case.running_model, [dict(m) for m in case.messages], case.reasoning, tools, route)

    def whole():
        if not case.retry:
            return turn()
        return engine.thu_lai_khi_tam_thoi(turn, nhan="parity", preview=case.retry == "preview")

    return engine.chay_trong_phien_coding(whole) if case.owner else whole()


async def _turn(case: Case, outcome: Outcome) -> None:
    standstill.step(case.name)
    engine.TEAM_REQUEST_OBSERVER.set(outcome.usage_reports.append)
    token = steer_inbox.INBOX.open(CHAT)
    try:
        async for event in _stream(case, _route(case, outcome)):
            outcome.events.append(event)
            outcome.told.append(event["type"])
            if event["type"] == case.stop_at:
                asyncio.current_task().cancel()
                await asyncio.sleep(0)
    except asyncio.CancelledError:
        if not case.stop_at:
            raise
        outcome.events.append({"type": "stopped"})
    except Exception as problem:  # noqa: BLE001 - what escapes is part of what is compared
        outcome.events.append({"type": "raised", "what": type(problem).__name__})
    finally:
        left = steer_inbox.INBOX.close(CHAT, token=token)
        outcome.events += [{"type": "not read by the turn", "content": item["text"]} for item in left]


class _Noted:
    """A script whose answers are also written into `wire` when they are asked for."""

    def __init__(self, script: tuple, wire: list):
        self._script, self._wire = script, wire

    def __iter__(self):
        for answer in self._script:
            yield lambda _request, answer=answer: self._note(answer)

    def _note(self, answer):
        self._wire.append("request")
        return answer


def play(case: Case, provider: FakeProvider) -> Outcome:
    standstill.step(case.name)
    outcome = Outcome()
    provider.clear()
    provider.play(*_Noted(case.script, outcome.wire))
    _forget()
    with _surroundings(case, outcome, provider):
        try:
            asyncio.run(asyncio.wait_for(_turn(case, outcome), CASE_TIMEOUT_S))
        except TimeoutError:
            outcome.events.append({"type": "raised", "what": f"no end within {CASE_TIMEOUT_S} s"})
    if case.stop_at:
        time.sleep(AFTER_STOP_S)
        outcome.hung_up = [request.hung_up for request in provider.requests]
    outcome.requests = [[request.path, {k: v for k, v in request.headers.items() if k not in IGNORED_HEADERS}, request.body]
                        for request in provider.requests]
    outcome.gaps = [b.at - a.at for a, b in zip(provider.requests, provider.requests[1:])]
    outcome.remembered = _remembered()
    return outcome
