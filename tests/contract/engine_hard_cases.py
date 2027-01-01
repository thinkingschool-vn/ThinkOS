"""Named turns about what lies under the loops: JSON that only Python reads, the way to the provider, packed answers,
long requests. engine_named_cases.py adds them to its own. docs/dev/rust/dot-4-dac-ta.md, sections 3, 4 and 8."""
from __future__ import annotations

import gzip
import os
import zlib

from fake_provider import Call, Reply, Say, error, events

DONE = Say(("Xong ", "rồi ", "ạ."), usage=(20, 5))
NOT_JSON = '{"ma": "A1", "a": NaN, "b": -Infinity, "c": 1e400, "d": [Infinity]}'
LONG_INTEGERS = ('{"ma": 123456789012345678901234567890, "a": -9223372036854775809, "b": 18446744073709551615, '
                 '"c": 18446744073709551616, "d": -0, "e": -0.0, "f": 1E5, "g": 1e22, "h": 0.1234567890123456789}')
DEEP = '{"ma": ' + "[" * 200 + '{"x": "]", "y": NaN}' + "]" * 200 + "}"
TOO_LONG_INTEGER = '{"ma": ' + "9" * 4301 + "}"

AWAY = "http://ai.invalid"      # only a proxy finds it
SECRET_PROXY = "http://an:b%3A%E1%BA%BF@"


def _look(args) -> Say:
    return Say("", (Call("tra_hang", args),))


def _turn(*script, **more) -> dict:
    return {"script": tuple(script), **more}


def _through(proxy: str, **env) -> dict:
    """{provider} and {tls} are put in when the case runs. An empty NO_PROXY: the one of the test run says 127.0.0.1."""
    names = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")
    return {"env": {**dict.fromkeys(names, ""), "NO_PROXY": "", "ALL_PROXY": proxy, **env}}


BOTH = {
    "arguments that only Python reads": _turn(_look(NOT_JSON), DONE),
    "arguments with integers beyond 64 bits": _turn(_look(LONG_INTEGERS), DONE),
    "arguments two hundred levels deep": _turn(_look(DEEP), DONE),
    "a job with integers beyond 64 bits": _turn(DONE, messages=(
        {"role": "user", "content": [{"type": "text", "text": "Anh Ba hỏi", "x": [10**30, -2**63 - 1, 2**64, 1e22]}]},)),
    "an integer too long for Python": _turn(_look(TOO_LONG_INTEGER), DONE),
    "the same hard arguments twice are a repeat": _turn(
        _look(LONG_INTEGERS), _look(LONG_INTEGERS), DONE, results={"tra_hang": [("words", 900)]}),
    "a proxy gets the whole address": _turn(_look("{}"), DONE, address=AWAY, **_through("{provider}")),
    "a proxy with a password": _turn(DONE, address=AWAY, **_through(SECRET_PROXY + "{provider_host}")),
    "the proxy for http only": _turn(DONE, address=AWAY, **_through("", HTTP_PROXY="{provider}")),
    "a proxy that hangs up": _turn(DONE, **_through("http://{tls_host}")),
    "an exception goes around the proxy": _turn(DONE, **_through("http://127.0.0.1:9", NO_PROXY="127.0.0.1")),
    "an exception for another address does not": _turn(DONE, **_through("http://{tls_host}", NO_PROXY=".invalid,10.0.0.1")),
    "no proxy for anything": _turn(DONE, **_through("http://127.0.0.1:9", NO_PROXY="*")),
    "a trusted certificate": _turn(_look("{}"), DONE, address="{tls}", env={"SSL_CERT_FILE": "{ca}"}),
    "a certificate nobody trusts": _turn(DONE, address="{tls}"),
    "a certificate file that is not there": _turn(DONE, address="{tls}", env={"SSL_CERT_FILE": "{ca}.old"}),
    "the trusted certificate itself": _turn(DONE, address="{tls__alone}", env={"SSL_CERT_FILE": "{ca__alone}"}),
    "the trusted certificate itself, made for clients": _turn(
        DONE, address="{tls__client}", env={"SSL_CERT_FILE": "{ca__client}"}),
    "a trusted certificate that is too old": _turn(DONE, address="{tls__expired}", env={"SSL_CERT_FILE": "{ca__expired}"}),
    "a certificate between, trusted without its root": _turn(
        DONE, address="{tls__middle}", env={"SSL_CERT_FILE": "{ca__middle}"}),
    "a certificate between that only the trusted list holds": _turn(
        DONE, address="{tls__chain}", env={"SSL_CERT_FILE": "{ca__chain}"}),
    "a folder of certificates with an entry that cannot be read": _turn(
        DONE, address="{tls}", env={"SSL_CERT_DIR": "{folder}"}),
    "a tunnel through a proxy": _turn(
        DONE, address="https://ai.invalid", **_through("http://an:b@{tls_host}", SSL_CERT_FILE="{ca}")),
    "a packed stream": _turn("gzip", "deflate", DONE),
    "a packed answer that is not streamed": _turn("gzip json", "bare json", refused_stream=True),
    "a packed error": _turn("gzip 401"),
    "the answer comes before the request is out": _turn(
        error(413, {"error": {"message": "Request too large for model", "type": "x"}}), DONE, reads_up_to=4_000_000,
        messages=({"role": "user", "content": "Anh Ba hỏi " + "x" * 8_000_000},), known="" if os.name == "nt" else "early answer"),
}


def pack(encoding: str, reply: Reply) -> Reply:
    whole = b"".join(reply.parts)
    if encoding == "gzip":
        name, data = "gzip", gzip.compress(whole)
    else:
        packer = zlib.compressobj(wbits=-zlib.MAX_WBITS if encoding == "bare" else zlib.MAX_WBITS)
        name, data = "deflate", packer.compress(whole) + packer.flush()
    size = len(data) // 3 + 1
    parts = tuple(data[i:i + size] for i in range(0, len(data), size))
    return Reply(parts, reply.status, reply.kind, (("Content-Encoding", name),))


def packed(item: str, path: str):
    """The answer that a word such as "gzip json" stands for, or None."""
    encoding, _, what = item.partition(" ")
    if encoding not in ("gzip", "deflate", "bare"):
        return None
    if what == "401":
        return pack(encoding, error(401, {"error": {"message": "khoá sai", "type": "authentication_error"}}))
    say = Say("Để em xem.", (Call("dem", {"lan": encoding}),)) if encoding in ("gzip", "deflate") else DONE
    return pack(encoding, say.reply(path, {"model": "m", "stream": not what}))


def _chunk(text: str) -> bytes:
    return b"data: " + text.encode("utf-8") + b"\n\n"


_HARD = '{"n": NaN, "i": 123456789012345678901234567890, "deep": ' + "[" * 150 + "]" * 150 + "}"

CHAT = {
    "a piece of a stream that only Python reads": _turn(events(
        _chunk('{"id":"g","choices":[{"index":0,"delta":{"content":"Chào "},"logprobs":NaN}]}'),
        _chunk('{"choices":[{"index":0,"delta":{"content":"anh"},"x":' + "[" * 300 + "]" * 300 + "}]}"),
        _chunk('{"choices":[{"index":0,"delta":{"content":" Ba"},"finish_reason":"stop","x":1e999}]}'))),
    "arguments as an object that only Python reads": _turn(
        Say("", (Call("tra_hang", {"ma": float("nan"), "a": 10**30, "b": [float("inf"), -0.0, 1e22]}, shape="dict_args"),)), DONE),
    "what a provider adds to a call and only Python reads": _turn(events(
        _chunk('{"id":"g","choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"id":"c","type":"function","extra_content":'
               + _HARD + ',"function":{"name":"dem","arguments":"{}"}}]}}]}')), DONE),
    "an answer that is not streamed and only Python reads": _turn(Reply((
        ('{"id":"g","x":NaN,"choices":[{"message":{"content":"a","tool_calls":[{"id":"c","type":"function","extra_content":'
         + _HARD + ',"function":{"name":"dem","arguments":"{}"}}]}}]}').encode(),)), DONE, refused_stream=True),
    "twenty thousand calls": _turn(events(*(
        {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": i, "id": f"c{i % 15000}"}]}}]} for i in range(20000)),
        {"error": {"message": "enough", "code": 400}})),
}

_START = {"type": "message_start", "message": {"id": "m", "usage": {"input_tokens": 4}}}
_STOP = {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 8}}

MESSAGES = {
    "an input that comes whole and only Python reads": _turn(events(
        _START, _chunk('{"type":"content_block_start","index":0,"content_block":{"type":"tool_use","id":"t","name":"dem","input":'
                       + _HARD + "}}"), _STOP, done=False), DONE),
    "a message that is not streamed and only Python reads": _turn(Reply((
        ('{"id":"m","type":"message","role":"assistant","stop_reason":"tool_use","usage":{"input_tokens":1},"content":'
         '[{"type":"tool_use","id":"t","name":"dem","input":' + _HARD + "}]}").encode(),)), DONE, refused_stream=True),
    "twenty thousand blocks": _turn(events(
        _START, *({"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}} for i in range(20000)),
        {"type": "content_block_delta", "index": 7, "delta": {"type": "text_delta", "text": "đủ"}}, {"type": "message_stop"},
        done=False)),
    "indexes that are equal in Python": _turn(events(
        _START, {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": "a"}},
        {"type": "content_block_delta", "index": 1.0, "delta": {"type": "text_delta", "text": "b"}}, {"type": "message_stop"},
        done=False)),
}
