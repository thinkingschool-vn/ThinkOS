"""The stand-ins for a provider and for MCP servers do what the other tests rely on."""
from __future__ import annotations

import json
import subprocess
import sys

import httpx
import pytest

import fake_stdio_mcp
from fake_mcp import FakeMcp
from fake_provider import HANG_UP, SHAPES, Call, FakeProvider, Say, call_deltas, error

HEADERS = {"Accept": "application/json, text/event-stream"}


def _post(url: str, body: dict, **headers) -> httpx.Response:
    return httpx.post(url, json=body, headers={**HEADERS, **headers}, trust_env=False, timeout=10)


def _rpc(method: str, number=1, **params) -> dict:
    return {"jsonrpc": "2.0", "id": number, "method": method, "params": params}


def test_the_latest_script_that_takes_a_request_answers_it():
    with FakeProvider() as provider:
        general = provider.play(Say("one"))
        special = provider.play(Say("two"), marker="[x]")
        url = provider.url + "/v1/chat/completions"
        said = [_post(url, {"q": q}).json()["choices"][0]["message"]["content"] for q in ("[x]", "y", "[x]")]
    assert said == ["two", "one", "(the script is over)"]
    assert (len(general.requests), len(special.requests), len(provider.requests)) == (1, 2, 3)


@pytest.mark.parametrize("path, sign", [("/v1/chat/completions", b"data: [DONE]"), ("/v1/messages", b"event: message_stop")])
def test_an_answer_takes_the_form_that_was_asked_for(path, sign):
    with FakeProvider() as provider:
        provider.play(Say("ế"), Say("ế"))
        streamed = _post(provider.url + path, {"stream": True})
        plain = _post(provider.url + path, {})
    assert sign in streamed.content and streamed.headers["content-type"].startswith("text/event-stream")
    assert "ế" in plain.text and plain.json()


@pytest.mark.parametrize("how, problem", [
    (HANG_UP, httpx.RemoteProtocolError),
    (error(500, "half").cut_after(1), httpx.RemoteProtocolError),
    (error(500, "half").cut_after(1, "reset"), (httpx.ReadError, httpx.RemoteProtocolError)),
])
def test_a_connection_can_be_cut(how, problem):
    with FakeProvider() as provider:
        provider.play(how)
        with pytest.raises(problem):
            _post(provider.url + "/v1/messages", {})


@pytest.mark.parametrize("shape", SHAPES)
def test_every_spelling_of_a_call_carries_all_of_it(shape):
    call = Call("tra_hang", {"ma": "ế"}, shape=shape)
    parts = [part.get("function") or {} for part in call_deltas(call, 0)]
    arguments = [part["arguments"] for part in parts if "arguments" in part]
    assert arguments == [{"ma": "ế"}] if shape == "dict_args" else "".join(arguments) == '{"ma": "ế"}'
    assert parts[-1].get("name", call.name) == call.name or shape == "name_parts"


@pytest.mark.parametrize("sse", [False, True])
def test_the_mcp_server_wants_its_session(sse):
    with FakeMcp(sse=sse) as mcp:
        session = {"Mcp-Session-Id": _post(mcp.url, _rpc("initialize")).headers["mcp-session-id"]}
        assert _post(mcp.url, _rpc("tools/list")).status_code == 404
        call = _rpc("tools/call", name="xem_ton_kho", arguments={"hang": "áo"})
        assert "xem_ton_kho" in _post(mcp.url, call, **session).text
        mcp.forget_session()
        assert _post(mcp.url, call, **session).status_code == 404
    assert mcp.calls == [("xem_ton_kho", {"hang": "áo"})]


def test_the_stdio_server_answers_and_notes_its_calls(tmp_path):
    log = tmp_path / "calls.jsonl"
    asked = [_rpc("initialize"), {"jsonrpc": "2.0", "method": "notifications/initialized"}, _rpc("tools/list", 2),
             _rpc("tools/call", 3, name="find", arguments={"query": "ế"})]
    done = subprocess.run([sys.executable, fake_stdio_mcp.__file__, str(log), "--keep"], capture_output=True, timeout=30,
                          input="".join(json.dumps(item) + "\n" for item in asked).encode())
    answers = [json.loads(line) for line in done.stdout.splitlines()]
    assert [answer["id"] for answer in answers] == [1, 2, 3]
    assert json.loads(log.read_text("utf-8")) == ["find", {"query": "ế"}]
