"""The edge cases of the tool loops, one named turn for each. docs/dev/rust/dot-4-dac-ta.md, section 8."""
from __future__ import annotations


from dataclasses import replace

import engine_hard_cases as hard
from engine_cases import CC, USER, Case, rows, words
from fake_provider import (HANG_UP, SHAPES, Call, Reply, Say, anthropic_error, error, events, openai_error, plain)

DONE = Say(("Xong ", "rồi ", "ạ."), usage=(20, 5))
LOOK = Call("tra_hang", {"ma": "A1", "chi_tiet": True})
LOOK_SAY = Say(("Để em ", "xem."), (LOOK,))
DEEP = {"reasoning": "high", "call": "deepseek"}


def _delta(delta, finish=None, **more):
    return {"id": "g", "choices": [{"index": 0, "delta": delta, "finish_reason": finish}], **more}


def _groq_full(wait: str) -> Reply:
    return openai_error(429, "Rate limit reached for model on tokens per minute (TPM): Limit 12000, Used 11000, "
                             f"Requested 4701. Please try again in {wait}.", "tokens", "rate_limit_exceeded")


def _rounds(count: int, call=lambda i: Call("dem", {"lan": i}, f"c{i}")) -> tuple:
    return tuple(Say("", (call(i),)) for i in range(count))


def _ask(text: str) -> tuple:
    return ({"role": "system", "content": "Bạn là ThinkOS."}, {"role": "user", "content": text})


def _turn(*script, **more) -> dict:
    return {"script": tuple(script), **more}


# ---- both formats: every case runs as Chat Completions and as Anthropic Messages

BOTH = {
    "an answer without tools": _turn(DONE),
    "one tool": _turn(LOOK_SAY, DONE),
    "two rounds with text, usage adds up": _turn(LOOK_SAY, Say("Rồi.", (Call("dem", {}, "c2"),), usage=(7, 9)), DONE),
    "three tools in one answer run in order": _turn(
        Say("", (LOOK, Call("gui_tin", {"toi": "chị Hà", "nhan": ["a", "ế"]}, "c2"), Call("dem", {}, "c3"))), DONE),
    "arguments that are not JSON": _turn(Say("", (Call("tra_hang", '{"ma": "A1'),)), DONE),
    "empty arguments": _turn(Say("", (Call("dem", ""),)), DONE),
    "a tool nobody has": _turn(Say("", (Call("khong_co", {"x": 1}),)), DONE),
    "a tool that raises": _turn(LOOK_SAY, DONE, results={"tra_hang": [("raise", "đứt dây")]}),
    "a schedule call nobody asked for is blocked": _turn(
        Say("", (Call("javis_schedule", {"op": "create"}), Call("dem", {}, "c2"))), DONE, tools=("javis_schedule", "dem")),
    "no usage at all": _turn(Say("", (LOOK,), usage=(0, 0)), Say("Xong.", usage=(0, 0))),
    "an empty answer": _turn(Say("")),
    "an empty answer after a tool": _turn(LOOK_SAY, Say("")),
    "packets that cut through characters": _turn("split", DONE),
    "a long result loses its middle": _turn(
        LOOK_SAY, DONE, results={"tra_hang": [("words", 9001)]}),
    "a file may be longer": _turn(
        Say("", (Call("javis_read_file", {"path": "a.md"}),)), DONE, tools=("javis_read_file",),
        results={"javis_read_file": [("words", 61000)]}),
    "JSON is written compactly": _turn(LOOK_SAY, DONE, results={"tra_hang": [("json", rows(40))]}),
    "a repeated result becomes a reference": _turn(
        LOOK_SAY, Say("", (Call("tra_hang", {"chi_tiet": True, "ma": "A1"}, "c2"),)), DONE,
        results={"tra_hang": [("words", 900)]}),
    "no arguments and null are the same call": _turn(
        Say("", (Call("dem", {}),)), Say("", (Call("dem", "null", "c2"),)), DONE, results={"dem": [("words", 900)]}),
    "a repeat just under the size stays": _turn(
        LOOK_SAY, Say("", (LOOK,)), DONE, results={"tra_hang": [("words", 799)]}),
    "old results are shortened, counted in characters": _turn(
        *_rounds(7), DONE, results={"dem": [("words", 7000, i) for i in range(7)]},
        env={"JAVIS_TOOL_LOOP_BUDGET_CHARS": "30000"}),
    "a budget met exactly cuts nothing": _turn(
        *_rounds(4), DONE, results={"dem": [("words", 5000, i) for i in range(4)]},
        env={"JAVIS_TOOL_LOOP_BUDGET_CHARS": "20000"}),
    "many small results: eight stay whole": _turn(
        *_rounds(20), DONE, results={"dem": [("words", 2500, i) for i in range(20)]},
        env={"JAVIS_TOOL_LOOP_BUDGET_CHARS": "46000"}),
    "a stored result keeps its reference when shortened": _turn(
        *_rounds(5), DONE, results={"dem": [("text", '{"javis_stored_result": "r1"} ' + words(6000, i)) for i in range(5)]},
        env={"JAVIS_TOOL_LOOP_BUDGET_CHARS": "20000"}),
    "a reference gets the text back when the original is shortened": _turn(
        LOOK_SAY, Say("", (LOOK,)), *_rounds(5), DONE,
        results={"tra_hang": [("words", 6000)], "dem": [("words", 6000, i) for i in range(5)]},
        env={"JAVIS_TOOL_LOOP_BUDGET_CHARS": "22000"}),
    "no budget": _turn(*_rounds(4), DONE, results={"dem": [("words", 7900)]}, env={"JAVIS_TOOL_LOOP_BUDGET_CHARS": "0"}),
    "the same call again and again is stopped": _turn(*[Say("Lại.", (LOOK,))] * 7),
    "the same call with changing answers may go on": _turn(
        *[Say("", (LOOK,))] * 31, results={"tra_hang": [("text", f"{i}%") for i in range(40)]},
        env={"JAVIS_MAX_TOOL_ROUNDS": "60"}),
    "a cycle of two is stopped": _turn(*[Say("", (LOOK,)), Say("", (Call("dem", {}),))] * 5),
    "a cycle of three is stopped": _turn(
        *[Say("", (LOOK,)), Say("", (Call("dem", {}),)), Say("", (Call("gui_tin", {"toi": "x"}),))] * 5),
    "a cycle whose answers change is not": _turn(
        *[Say("", (LOOK,)), Say("", (Call("dem", {}),))] * 5, DONE,
        results={"dem": [("text", str(i)) for i in range(9)]}),
    "the rounds run out": _turn(*_rounds(4), env={"JAVIS_MAX_TOOL_ROUNDS": "3"}),
    "the rounds of the owner run out": _turn(*_rounds(3), owner=True, env={"JAVIS_MAX_TOOL_ROUNDS_CODING": "2"}),
    "a warning ten rounds before the end": _turn(*_rounds(13), DONE, env={"JAVIS_MAX_TOOL_ROUNDS": "21"}),
    "the owner says something meanwhile": _turn(
        LOOK_SAY, _rounds(1)[0], DONE, steer={1: "đổi sang <áo> xanh & \"đỏ\"", 2: "thôi"}),
    "the owner speaks during a repeated call": _turn(*[Say("", (LOOK,))] * 3, DONE, steer={3: "dừng lại"}),
    "in English": _turn(*[Say("", (LOOK,))] * 6, lang="en"),
    "the provider does not answer at once": _turn(HANG_UP, DONE),
    "the provider never answers": _turn(HANG_UP, HANG_UP, HANG_UP, DONE),
    "the provider hangs up after a tool ran": _turn(LOOK_SAY, HANG_UP, HANG_UP, DONE),
    "the connection is cut inside the text": _turn(LOOK_SAY, "cut in text", DONE),
    "the connection is cut before any text": _turn("cut before text", DONE),
    "the connection is reset inside the text": _turn("reset in text", DONE),
    "JSON although a stream was asked for": _turn("json", "json done"),
    "this provider refused to stream earlier": _turn(LOOK_SAY, DONE, refused_stream=True),
    "no stream, the provider hangs up": _turn(HANG_UP, LOOK_SAY, HANG_UP, HANG_UP, HANG_UP, refused_stream=True),
    "no stream, a text answer that is not JSON": _turn(Reply((b"<html>hi</html>",), kind="text/html"), refused_stream=True),
    "a web page instead of an answer": _turn(Reply((b"<html>hi</html>",), kind="text/html")),
    "busy, then fine, retried outside the loop": _turn("busy", DONE, retry="plain"),
    "busy three times": _turn("busy", "busy", "busy", DONE, retry="preview"),
    "busy after a tool is not retried": _turn(LOOK_SAY, "busy", DONE, retry="plain"),
    "wrong key": _turn("401"),
    "an error that is not JSON": _turn(error(500, "  Internal Server Error\n" + "x" * 400)),
    "an error with a list around it": _turn(
        error(503, [{"error": {"code": 503, "message": "High demand", "status": "UNAVAILABLE"}}])),
    "an error with a bare message": _turn(error(403, {"message": "not for you"})),
    "an error that says nothing": _turn(error(400, {"error": {"message": " "}})),
    "429 with a wait": _turn(error(429, {"error": {"message": "slow down", "type": "x"}}, retry_after="2.5")),
    "429 with a wait that is a date": _turn(error(429, {"error": "slow"}, retry_after="Wed, 21 Oct 2026 07:28:00 GMT")),
    "the prompt is too long": _turn(openai_error(400, "prompt is too long: 210000 tokens > 200000 maximum")),
    "an answer that is not text": _turn(events({"a": 1}, b"data: [1,2]\n\ndata: 5\n\ndata: {broken\n\n")),
    "half an emoji in the answer": _turn(Say(("vui \ud83d", " quá"))),
    "half an emoji next to a tool call": _turn(Say("vui \ud83d", (Call("tra_hang", {"ma": "\udc00"}),)), DONE),
    "every usage is reported": _turn(LOOK_SAY, DONE),
    "stopped while the text comes in": _turn("slow", DONE, stop_at="delta"),
    "stopped when a tool is announced": _turn(LOOK_SAY, DONE, stop_at="tool_call"),
    "stopped while a tool runs": _turn(Say("", (LOOK, Call("gui_tin", {"toi": "x"}, "c2"))), DONE, stop_at="call"),
}


def _for_wire(item, anthropic: bool):
    """The answers that are spelled differently in the two formats."""
    if not isinstance(item, str):
        return item
    path, body = ("/messages" if anthropic else "/chat/completions"), {"model": "m"}
    stream = {**body, "stream": True}
    two = Say(("Xin chào ", "anh Ba"), usage=(4, 4)).reply(path, stream)
    at = 4 if anthropic else 2      # where the first piece of text is
    if (packed := hard.packed(item, path)) is not None:
        return packed
    if item == "split":
        return Say(("Tiếng Việt có dấu: ", "ngưỡng cửa ", "😀 ổn"), (LOOK,)).reply(path, stream).split_every(7, 0.001)
    if item == "slow":
        say = Say(tuple(f"chữ {i} " for i in range(40)), (LOOK,)).reply(path, stream)
        return replace(say, parts=tuple(item for part in say.parts for item in (part, 0.02)))
    if item == "cut in text":
        return two.cut_after(at)
    if item == "reset in text":
        return two.cut_after(at, "reset")
    if item == "cut before text":
        return two.cut_after(1)
    if item == "json":
        return LOOK_SAY.reply(path, body)
    if item == "json done":
        return DONE.reply(path, body)
    if item == "busy":
        return anthropic_error(529, "Overloaded", "overloaded_error") if anthropic else openai_error(503, "overloaded")
    return anthropic_error(401, "invalid x-api-key", "authentication_error") if anthropic else openai_error(401, "no key")


# ---- Chat Completions only

CHAT = {
    **{f"a call spelled {shape}": _turn(Say("Xem.", (Call("tra_hang", {"ma": "ế", "chi_tiet": False}, "k1", shape),)), DONE)
       for shape in SHAPES},
    **{f"two calls spelled {shape}": _turn(
        Say("", (Call("tra_hang", {"ma": "1"}, "k1", shape), Call("dem", {"b": 1, "a": 2}, "k2", shape))), DONE)
       for shape in SHAPES},
    "arguments as an object, not streamed": _turn(
        plain({"choices": [{"message": {"tool_calls": [{"id": "k", "function": {"name": "dem", "arguments": {"a": 1}}}]}}]}),
        DONE, known="arguments as an object"),
    "what Gemini adds to a call comes back": _turn(
        Say("", (Call("tra_hang", {"ma": "1"}, "k1", "no_index", {"extra_content": {"google": {"thought_signature": "s=="}}},
                      {"z": 1}), Call("dem", {}, "k2", "no_index"))), DONE, call="gemini"),
    "Gemini wants every list to name its items": _turn(DONE, call="gemini"),
    "a Gemini model behind OpenRouter": _turn(DONE, call="openrouter", model="google/gemini-3-pro"),
    "Claude behind OpenRouter gets a cache mark": _turn(LOOK_SAY, DONE, call="openrouter", model="anthropic/claude-sonnet-5"),
    "thinking is kept next to a call": _turn(Say("", (LOOK,), thinking="nghĩ kỹ ế"), DONE, **DEEP),
    "thinking is not kept when it is off": _turn(Say("", (LOOK,), thinking="nghĩ"), DONE, call="deepseek"),
    "thinking refused": _turn(
        Say("", (LOOK,), thinking="nghĩ"), openai_error(400, "The reasoning_content in the thinking mode must be passed back"),
        LOOK_SAY, DONE, **DEEP),
    "thinking refused when it is off is an error": _turn(openai_error(400, "thinking is not supported"), call="deepseek"),
    "only thinking, no answer": _turn(Say("", thinking="nghĩ mãi")),
    "only thinking under the other name": _turn(Say("", thinking="nghĩ", reasoning_key="reasoning"), call="openrouter"),
    "think tags in the text": _turn(Say(("<thi", "nk>bí mật</th", "ink>Chào"))),
    "Ollama ends with nothing after a tool": _turn(LOOK_SAY, Say("", usage=(5, 0)), DONE, call="ollama-local"),
    "Ollama ends with nothing twice": _turn(Say(""), Say(""), DONE, call="ollama-local"),
    "Ollama ends with nothing but thinking": _turn(Say("", thinking="ừm"), DONE, call="ollama-local"),
    "Ollama thinks when its own setting says so": _turn(
        openai_error(400, '"m" does not support thinking'), DONE, call="ollama-local",
        settings={"ollama_local_reasoning": "low"}),
    "a refusal": _turn(events(_delta({"refusal": "No."}), _delta({}, "stop"))),
    "stream refused": _turn(openai_error(400, "stream is not supported"), LOOK_SAY, DONE),
    "stream refused with a code that says something else": _turn(openai_error(403, "stream is not supported"), DONE),
    "a stream full of noise": _turn(events(
        b": keep-alive\n\n", b"event: x\nid: 1\nretry: 5\n\n", b"data:\n\n", b"data: {bad\n\n", b'data:{"choices":null}\r\n\r\n',
        _delta({"content": None}), b'data:{"choices":[{"delta":{"content":"khong cach"}}]}\r\n\r\n',
        {"choices": [{"index": 1, "delta": {"content": "another choice"}}]}, _delta({"content": ["not", "text"]}),
        _delta({"content": " xong"}, "length"), {"choices": [], "x_groq": {"usage": {"prompt_tokens": 9, "completion_tokens": 1}}},
        done=False)),
    "nothing after [DONE] counts": _turn(events(_delta({"content": "a"}), b"data: [DONE]\n\n", _delta({"content": "b"}))),
    "a stream that says message instead of delta": _turn(
        events({"choices": [{"message": {"content": "cả câu"}, "finish_reason": "stop"}]})),
    "line separators inside the text": _turn(
        events(b'data: {"choices":[{"delta":{"content":"a\xe2\x80\xa8b"}}]}\n\n', _delta({"content": "c"})),
        known="line separators"),
    "a stream with nothing in it": _turn(events()),
    "a stream without even [DONE]": _turn(events(done=False)),
    "an answer without choices": _turn(plain({"choices": []}), DONE),
    "an error inside the stream": _turn(events({"error": {"message": "Overloaded", "type": "overloaded_error"}})),
    "an error inside the stream after text": _turn(
        events(_delta({"content": "Đang"}), {"error": {"message": "boom", "code": "503"}})),
    "an error inside the stream as text": _turn(events({"error": "boom"})),
    "an error inside the stream names a limit": _turn(events({"error": {"message": "Too many requests", "code": 429}})),
    "an error next to choices is passed over": _turn(events({**_delta({"content": "a"}), "error": {"message": "x"}})),
    "the model stumbles over the syntax once": _turn(openai_error(400, "Failed to call a function.", code="tool_use_failed"), DONE),
    "the model stumbles twice": _turn(*[openai_error(400, "x", code="tool_use_failed")] * 2, DONE),
    "the model stumbles three times": _turn(*[openai_error(400, "x", code="tool_use_failed")] * 3, DONE),
    "the minute is full: wait once": _turn(LOOK_SAY, _groq_full("1.2s"), DONE),
    "the minute is full twice": _turn(_groq_full("350ms"), _groq_full("900ms"), DONE),
    "the minute is full for too long": _turn(_groq_full("58s"), DONE),
    "the day is full": _turn(openai_error(429, "on requests per day (RPD): Limit 14400, Used 14400, Requested 1. try again in 2m")),
    "the turn is too big for the minute": _turn(openai_error(413, "on tokens per minute (TPM): Limit 12000, Requested 15000")),
    "the context is too small": _turn(openai_error(
        400, "This model's maximum context length is 8192 tokens, however you requested 9000 tokens")),
    "the context of Gemini is too small": _turn(
        error(400, [{"error": {"message": "The input token count (12345) exceeds the maximum number of tokens allowed (8192)."}}]),
        call="gemini"),
    "a limit without a number": _turn(openai_error(429, "Too many requests, rate_limit_exceeded"), call="openrouter"),
    "fast is taken": _turn(LOOK_SAY, DONE, call="openrouter", fast=True),
    "fast is refused": _turn(openai_error(400, "Unknown field service_tier"), LOOK_SAY, DONE, call="gemini", fast=True),
    "a tool is required and called": _turn(LOOK_SAY, DONE, messages=_ask("kiểm tra đơn hàng hôm nay")),
    "a required tool is ignored once": _turn(Say("Em nhớ là 5."), LOOK_SAY, DONE, messages=_ask("kiểm tra đơn hàng hôm nay")),
    "a required tool is ignored twice": _turn(Say("Năm."), Say("Vẫn năm."), DONE, messages=_ask("kiểm tra đơn hàng hôm nay")),
    "a required tool with thinking on": _turn(LOOK_SAY, DONE, messages=_ask("xem doanh thu tuần này"), **DEEP),
    "a required tool while the model stumbles": _turn(
        *[openai_error(400, "x", code="tool_use_failed")] * 2, DONE, messages=_ask("xem doanh thu tuần này")),
    "a named tool is refused, any tool is not": _turn(
        openai_error(400, "tool_choice must be a string"), Say("", (Call("javis_schedule", {"op": "create"}),)), DONE,
        messages=_ask("đặt nhắc uống thuốc lúc 8 giờ sáng mai"), tools=("javis_schedule", "dem")),
    "the schedule is read before the model is asked": _turn(
        DONE, messages=_ask("xem lịch nhắc đang chạy"), tools=("javis_schedule",),
        results={"javis_schedule": [("text", "- [r1] Uống thuốc - 8:00")]}),
    "a schedule is cancelled before the model is asked": _turn(
        DONE, messages=_ask("xoá lịch nhắc uống thuốc"), tools=("javis_schedule",),
        results={"javis_schedule": [("text", "- [r1] Uống thuốc - 8:00"), ("text", "OK")]}),
    "no tools at all": _turn(DONE, tools=()),
    "an image in the question": _turn(DONE, messages=({"role": "user", "content": [
        {"type": "text", "text": USER}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,/9j/4AAQ"}}]},)),
    "a long conversation goes out as it is": _turn(LOOK_SAY, DONE, messages=(
        {"role": "system", "content": "A"}, {"role": "user", "content": "1"}, {"role": "assistant", "content": "2"},
        {"role": "system", "content": "B"}, {"role": "user", "content": words(3000)})),
}


# ---- Anthropic Messages only

def _blocks(*blocks, stop="end_turn", usage=None) -> dict:
    return {"id": "m", "type": "message", "role": "assistant", "content": list(blocks), "stop_reason": stop,
            "usage": {"input_tokens": 3, "output_tokens": 2} if usage is None else usage}


_USE = {"type": "tool_use", "id": "t1", "name": "dem", "input": {"b": 1, "a": [1.0, "ế"]}}
_BOUND = anthropic_error(400, "messages.1.content.0: thinking block is bound to a different conversation")
_THINKS = Say("Xem.", (LOOK,), thinking="nghĩ kỹ ế", signature="EqQB+/=")

MESSAGES = {
    "thinking goes back with its signature": _turn(_THINKS, DONE, reasoning="high"),
    "hidden thinking goes back too": _turn(plain(_blocks(
        {"type": "redacted_thinking", "data": "abc="}, {"type": "text", "text": "x", "citations": None}, _USE,
        stop="tool_use")), DONE, reasoning="medium"),
    "thinking in an older model": _turn(_THINKS, DONE, model="claude-haiku-4-5", reasoning="low"),
    "thinking at the top": _turn(_THINKS, DONE, model="claude-opus-4-6", reasoning="ultra"),
    "thinking that is always on": _turn(_THINKS, DONE, model="claude-opus-5-5"),
    "thinking is refused": _turn(anthropic_error(400, "`thinking` is not supported with this model"), LOOK_SAY, DONE,
                                 reasoning="high"),
    "the thinking binding is refused": _turn(
        anthropic_error(400, "thinking.block_binding: Extra inputs are not permitted"), LOOK_SAY, DONE, reasoning="high"),
    "old thinking no longer fits": _turn(_THINKS, _BOUND, DONE, reasoning="high"),
    "old thinking no longer fits, twice": _turn(_THINKS, _BOUND, _BOUND, DONE, reasoning="high"),
    "a bad signature with no thinking to drop": _turn(anthropic_error(400, "Invalid `signature` in `thinking` block"), DONE),
    "fast is taken": _turn(LOOK_SAY, DONE, model="claude-opus-5", fast=True),
    "fast is refused for load": _turn(anthropic_error(429, "fast is busy", "rate_limit_error"), LOOK_SAY, DONE,
                                      model="claude-opus-5", fast=True),
    "fast with thinking": _turn(_THINKS, DONE, model="claude-opus-5-5", reasoning="xhigh", fast=True),
    "tool calls of an answer that was cut short do not run": _turn(Say("Để", (LOOK,), finish="max_tokens"), DONE),
    "the stop reason says tool and there is none": _turn(Say("Chào", finish="tool_use")),
    "tokens from the cache count": _turn(Say("", (LOOK,), cache=(100, 7)), DONE),
    "two texts around a tool": _turn(plain(_blocks({"type": "text", "text": "a"}, _USE, {"type": "text", "text": "b"},
                                                   stop="tool_use")), DONE),
    "a usage with holes": _turn(plain(_blocks({"type": "text", "text": "a"}, usage={"input_tokens": None}))),
    "no system text": _turn(LOOK_SAY, DONE, messages=({"role": "user", "content": USER},)),
    "two system texts and an image": _turn(DONE, messages=(
        {"role": "system", "content": "A"}, {"role": "user", "content": "1"}, {"role": "assistant", "content": "2"},
        {"role": "system", "content": "B"}, {"role": "user", "content": [
            {"type": "text", "text": USER}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo="}}]})),
    "the blocks of a stream in any order": _turn(events(
        {"type": "message_start", "message": {"id": "m", "usage": {"input_tokens": 4, "output_tokens": 1}}},
        {"type": "content_block_start", "index": 2, "content_block": {**_USE, "input": {}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": "Đầu "}},
        {"type": "content_block_delta", "index": 2, "delta": {"type": "input_json_delta", "partial_json": '{"b": 1, '}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "câu."}},
        {"type": "content_block_delta", "index": 2, "delta": {"type": "input_json_delta", "partial_json": '"a": 2}'}},
        {"type": "something_new", "x": 1}, {"type": "content_block_stop", "index": 2},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"input_tokens": None, "output_tokens": 8}},
        {"type": "message_stop"}, {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "muộn"}},
        named=True, done=False), DONE),
    "the input of a call comes whole": _turn(events(
        {"type": "message_start", "message": {"id": "m", "usage": {"input_tokens": 4}}},
        {"type": "content_block_start", "index": 0, "content_block": _USE},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 8}}, done=False), DONE),
    "busy inside the stream": _turn(events(
        {"type": "message_start", "message": {"id": "m", "usage": {"input_tokens": 4}}},
        {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}, named=True, done=False),
        DONE, retry="plain"),
    "an error without a type inside the stream": _turn(events({"type": "error"}, named=True, done=False)),
    "a limit that opens soon": _turn(anthropic_error(429, "Number of request tokens has exceeded", "rate_limit_error",
                                                     retry_after="1")),
    "a limit that opens long ago": _turn(anthropic_error(
        429, "x", "rate_limit_error", anthropic_ratelimit_tokens_reset="2020-01-01T00:00:00Z")),
    "the stream ends without a word": _turn(events(done=False)),
}


def named_cases() -> list:
    cases = []
    for group, calls in (({**BOTH, **hard.BOTH}, ("openai-compat", "anthropic")), ({**CHAT, **hard.CHAT}, ("",)),
                         ({**MESSAGES, **hard.MESSAGES}, ("anthropic",))):
        for name, turn in group.items():
            for call in calls:
                turn_call = call or turn.get("call") or "openai-compat"
                script = tuple(_for_wire(item, turn_call.startswith("anthropic")) for item in turn["script"])
                cases.append(Case(**{**turn, "script": script, "call": turn_call, "name": f"{turn_call}: {name}"}))
    # The same plain turn with every provider: address, headers and the fields of each one.
    cases += [Case(f"{call}: an ordinary turn, effort {effort}", (LOOK_SAY, DONE), call, reasoning=effort)
              for call in (*CC, "anthropic-compat") for effort in ("off", "low", "ultra")]
    assert len({case.name for case in cases}) == len(cases)
    return cases


