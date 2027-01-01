"""Engines that are wrong on purpose. Each is engine.py with one line changed, and each must be noticed: a comparison
that lets one of them pass would let the same mistake pass in Rust."""
from __future__ import annotations

import inspect
from contextlib import contextmanager
from dataclasses import dataclass


@dataclass(frozen=True)
class Variant:
    """`target`: the function or class of engine.py that gets `new` for `old`. `cases`: words in the names of the cases
    that must notice."""
    target: str
    old: str
    new: str
    cases: str


VARIANTS = {
    "sends again after text was shown": Variant("_vong_stream", "if da_nha or lan", "if lan", "cut inside the text"),
    "gives up after one broken connection": Variant(
        "_vong_stream", "lan >= _LAN_GUI_VONG", "lan >= 1", "does not answer at once"),
    "reads a stream error as an HTTP 200": Variant("_ma_loi_stream", '"overloaded_error": 529', '"overloaded_error": 500',
                                                   "error inside the stream|busy inside the stream"),
    "drops unknown fields of a call": Variant("_GomCC", "e[k] = v   #", "pass   #", "what Gemini adds"),
    "drops unknown fields of a function": Variant("_GomCC", 'e["function"][fk] = fv', "pass", "what Gemini adds"),
    "takes a call without an index as a new one": Variant(
        "_GomCC", "idx = self.order[-1]", "idx = len(self.order)", "spelled no_index_pieces"),
    "reads every choice": Variant("_GomCC", '(ch.get("index") or 0) != 0', "False", "full of noise"),
    "never cuts old results": Variant("_cc_tool_loop", "_gon_ket_qua_cu(msgs)", "pass", "old results are shortened"),
    "counts bytes, not characters": Variant(
        "_gon_ket_qua_cu", "tong = sum(len(d[k])", "tong = sum(len(d[k].encode())", "budget met exactly"),
    "keeps nine results whole": Variant("_gon_ket_qua_cu", "giu >= GON_GIU_MOI", "giu >= 9", "many small results"),
    "leaves a reference to a shortened text": Variant(
        "_cc_tool_loop", "reuse.after_trim()", "pass", "gets the text back"),
    "always sends repeats in full": Variant(
        "_cc_tool_loop", "tool_result_reuse.RepeatResults()", "tool_result_reuse.RepeatResults(False)",
        "repeated result becomes"),
    "counts the tokens of the last round only": Variant(
        "_cc_tool_loop", 'usage_in += u.get("prompt_tokens"', 'usage_in = u.get("prompt_tokens"', "usage adds up"),
    "announces a call after it ran": Variant(
        "_cc_tool_loop",
        'yield {"type": "tool_call", "name": fn, "input": args}\n                    result = await _call_tool_for_model(mcp_route, fn, args)',
        'result = await _call_tool_for_model(mcp_route, fn, args)\n                    yield {"type": "tool_call", "name": fn, "input": args}',
        "one tool"),
    "runs a call twice": Variant(
        "_cc_tool_loop", "result = await _call_tool_for_model(mcp_route, fn, args)",
        "result = await _call_tool_for_model(mcp_route, fn, args); await _call_tool_for_model(mcp_route, fn, args)",
        "one tool"),
    "forgets what the owner said": Variant(
        "_cc_tool_loop", "steer_inbox.INBOX.take_note_current()", '""', "owner says something"),
    "stops a stuck model one round late": Variant("_LapGuard", "DUNG = 5", "DUNG = 6", "again and again"),
    "does not warn a stuck model": Variant("_LapGuard", "self.lap != self.NHAC", "True", "again and again"),
    "polls without an end": Variant("_LapGuard", "DUNG_THAM_DO = 30", "DUNG_THAM_DO = 99", "changing answers may go on"),
    "misses a cycle": Variant("_LapGuard", "for chu_ky in (2, 3)", "for chu_ky in (2,)", "cycle of three"),
    "warns a round late": Variant(
        "_nhac_sap_het", "!= NHAC_KHI_CON", "!= NHAC_KHI_CON - 1", "warning ten rounds"),
    "keeps thinking that was switched off": Variant(
        "_cc_tool_loop", 'if thinking_on and msg.get("reasoning_content")', 'if msg.get("reasoning_content")',
        "not kept when it is off"),
    "loses thinking next to a call": Variant(
        "_cc_tool_loop", '_asst["reasoning_content"] = msg["reasoning_content"]', "pass", "thinking is kept"),
    "waits for the minute again and again": Variant(
        "_cc_tool_loop", "and not waited_for_window", "", "minute is full twice"),
    "forgets that a provider cannot stream": Variant(
        "_cc_tool_loop", "_KHONG_STREAM_VONG.add(label)", "pass", "openai-compat: stream refused"),
    "says text was streamed when it was not": Variant(
        "_cc_tool_loop", "bool(vong_hien) and vong_hien == content", "True", "JSON although"),
    "shows the text of a forced round": Variant(
        "_cc_tool_loop", "stream_vong_bat(label) and not requirement_pending", "stream_vong_bat(label)", "is ignored once"),
    "no blank line between two rounds": Variant(
        "_cc_tool_loop", 'yield {"type": "delta", "content": "\\n\\n"}', "pass", "usage adds up"),
    "asks again when Ollama only thought": Variant(
        "_cc_tool_loop", 'and not msg.get("reasoning") and not msg.get("reasoning_content")', "", "nothing but thinking"),
    "runs the calls of an answer that was cut short": Variant(
        "anthropic_chat_with_mcp", 'if tool_uses and data.get("stop_reason") == "tool_use"', "if tool_uses", "cut short"),
    "sends thinking without its signature": Variant(
        "_vong_stream", 'b["signature"] = (b.get("signature") or "") + (d.get("signature") or "")', "pass",
        "goes back with its signature"),
    "keeps thinking that no longer fits": Variant("_strip_thinking", "if kept and len", "if False and len", "no longer fits"),
    "no cache mark on the last message": Variant(
        "anthropic_chat_with_mcp", "_anthropic_mark_last(conv)", "conv", "anthropic: one tool"),
    "leaves the cache out of the count": Variant(
        "anthropic_chat_with_mcp", '(_u.get("cache_read_input_tokens") or 0)', "0", "from the cache count"),
    "mixes the owner's words into a result": Variant(
        "anthropic_chat_with_mcp", 'results.append({"type": "text", "text": _bs})', 'results[-1]["content"] += _bs',
        "anthropic: the owner says something"),
    "offers a retry after the last one": Variant("ev_loi_exc", "return ev\n    if isinstance", "pass\n    if isinstance",
                                                 "never answers"),
    "does not report a request": Variant(
        "_vong_stream", "_observe_team_request(_request_usage(data, event_id))\n                    yield",
        "yield", "every usage is reported"),
}


@contextmanager
def applied(engine, name: str):
    variant = VARIANTS[name]
    original = getattr(engine, variant.target)
    source = inspect.getsource(original)
    assert variant.old in source, f"engine.{variant.target} no longer holds {variant.old!r}: write the variant anew"
    exec(compile(source.replace(variant.old, variant.new), f"<{name}>", "exec"), vars(engine))  # noqa: S102
    try:
        yield
    finally:
        setattr(engine, variant.target, original)
