"""Writes the answers of server/engine.py that the Rust engine has to match: `python tests/make_fixtures.py`.

`pure.json` holds single functions, `loops.json` whole turns against a scripted provider on real sockets. Both come from
a fixed seed. Nothing here talks to a real service."""
import asyncio
import contextvars
import json
import os
import random
import re
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[3] / "server"), str(HERE)]

import httpx  # noqa: E402

import engine  # noqa: E402
import limit_learner  # noqa: E402
import localefmt  # noqa: E402
import tool_result_reuse  # noqa: E402

LANG = contextvars.ContextVar("fixture_lang", default="vi")
localefmt.ngon_ngu_giao_dien = LANG.get
LONE = re.compile("[\ud800-\udfff]")


def mended(value):
    """Rust strings cannot hold a lone surrogate: it reads one as U+FFFD."""
    if isinstance(value, str):
        return LONE.sub("\ufffd", value)
    if isinstance(value, list):
        return [mended(item) for item in value]
    if isinstance(value, dict):
        return {mended(key): mended(item) for key, item in value.items()}
    return value


RUN = re.compile(r"([^\\\"⟦⟧*]{1,9}?)\1{30,}")


def packed(text):
    """Long runs as `⟦unit*times⟧`; the Rust tests unpack them before they parse."""
    return RUN.sub(lambda run: f"⟦{run[1]}*{len(run[0]) // len(run[1])}⟧", text)


def write(name, data):
    lines = ",\n".join(f"{json.dumps(key)}: [\n" + ",\n".join(
        packed(json.dumps(mended(case), ensure_ascii=False, separators=(",", ":"))) for case in cases) + "\n]"
        for key, cases in data.items())
    path = HERE / "fixtures" / name
    path.write_text("{\n" + lines + "\n}\n", encoding="utf-8", newline="\n")
    print(name, path.stat().st_size, {key: len(cases) for key, cases in data.items()})


# ---------------------------------------------------------------- words that matter to the functions
WORDS = ["rate limit reached", "Rate limit", "on tokens per minute (TPM): Limit 12000, Used 8812, Requested 4701",
         "on requests per day (RPD): Limit 14400, Requested 1", "on TOKENS per minute: Limit 5, Requested 9",
         "on tokens per hour: limit 100, used 100, requested 3", "on tokens per day (TPD): Limit 0, Requested 3",
         "maximum context length is 8192 tokens, however you requested 9000 tokens",
         "prompt is too long: 210000 tokens > 200000 maximum", "input token count (12345) exceeds the maximum (8192)",
         "Limit 30000, Requested 31000", "try again in 7.5s", "try again in 200ms", "Try Again In 9m", "try again in 2m30s",
         "try again in 3 seconds", "overloaded", "Overloaded_error", "too many requests", "temporarily unavailable",
         "high demand", "server error", "stream", "stream_options", "thinking", "reasoning_content", "service_tier",
         "speed", "tool_use_failed", "Failed to call a function", "block_binding", "invalid `signature` in thinking",
         "bound to a different conversation", "reduce your message size", "context_length_exceeded", "at capacity",
         "please retry after", "đơn hàng", "lỗi 😀", ".", ",", "\n", "please", "429", "internal error"]
STATUSES = [200, 400, 401, 403, 404, 408, 413, 415, 422, 429, 500, 501, 502, 503, 504, 529]


def words(rng, most=6):
    return " ".join(rng.choice(WORDS) for _ in range(rng.randint(0, most)))


def error_body(rng):
    text = words(rng)
    err = {"message": text}
    if rng.random() < .5:
        err["type"] = rng.choice(["rate_limit_error", "", None, 5, " ", "overloaded_error", "invalid_request_error"])
    if rng.random() < .4:
        err["status"] = rng.choice(["UNAVAILABLE", 3])
    if rng.random() < .4:
        err["code"] = rng.choice([503, "429", None, "x", 200, 413.0, True, " 404 ", "invalid_api_key"])
    shape = rng.randrange(10)
    if shape == 0:
        return text
    if shape == 1:
        return json.dumps([{"error": err}], ensure_ascii=False)
    if shape == 2:
        return json.dumps({"error": text})
    if shape == 3:
        return json.dumps({"message": text})
    if shape == 4:
        return json.dumps({"error": err})[:-1]
    if shape == 5:
        return rng.choice(["", "  ", "[]", "{}", "[1]", '{"error": null}', '{"error": {"message": "  "}}', "<html>502</html>"])
    return "  " * rng.randint(0, 1) + json.dumps({"error": err}, ensure_ascii=rng.random() < .5)


def json_value(rng, depth=3):
    kind = rng.randrange(8 if depth else 6)
    if kind == 0:
        return rng.choice([None, True, False])
    if kind == 1:
        return rng.randint(-10**rng.randint(1, 15), 10**rng.randint(1, 15))
    if kind in (2, 3):
        return rng.choice([rng.uniform(-10, 10), rng.uniform(0, 1) * 10.0**rng.randint(-20, 30), 1e16, 1e15, 1e-4, 1e-5, 0.0,
                           float(rng.randint(0, 10**9))])
    if kind in (4, 5):
        return rng.choice(["", "đ\t\"\\/\n", "\x01\x1f\x7f", "😀", "a b"])
    if kind == 6:
        return [json_value(rng, depth - 1) for _ in range(rng.randint(0, 3))]
    return {rng.choice("abcdeđ") + str(i): json_value(rng, depth - 1) for i in range(rng.randint(0, 3))}


# ---------------------------------------------------------------- single functions
def fact_of(body):
    fact = limit_learner.parse_limit_error(400, body)
    if fact is None:
        return None
    return {"kind": fact.kind, "limit": fact.limit, "requested": fact.requested, "source": fact.source,
            "used": fact.used, "retry_after": fact.retry_after, "raw": fact.raw, "window_full": fact.window_full,
            "remedy": fact.remedy, "shrink": limit_learner.shrink_target(fact)}


def limit_cases(rng):
    return [[body, fact_of(body)] for body in ([words(rng) for _ in range(300)] + [error_body(rng) for _ in range(200)])]


def http_error_cases(rng):
    out = []
    for _ in range(400):
        status, body = rng.choice(STATUSES), error_body(rng) + " đ" * rng.choice([0, 0, 400])
        headers = httpx.Headers({"retry-after": rng.choice(["5", "0.5", "x", "900", "-3", "nan", "", " 7 "])}
                                if rng.random() < .5 else {})
        fact = limit_learner.parse_limit_error(status, body)
        out.append([status, body, dict(headers), engine.ev_loi_http("Nhà", status, body, headers, fact)])
    return out


NOW = datetime(2026, 8, 9, 9, 50, 0, tzinfo=timezone.utc)


def retry_after_cases(rng):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW
    engine.datetime = Clock
    out = []
    moments = ["2026-08-09T09:52:31Z", "2026-08-09T09:52:31.25Z", "2026-08-09T16:51:00+07:00", "2026-08-09T09:49:00Z",
               "2026-08-09T04:50:30-05:00", "2026-08-10", "2026-08-09 09:55", "2026-02-30T00:00:00Z", "soon", "",
               "2026-08-09T25:00:00Z", "2026-08-09T10:00:00", "2026-08-09T09:50:00.000001Z", "2026-8-9T10:00:00Z",
               "2024-02-29T00:00:00Z", "2026-08-09T09:50:59.123456789Z", "9999-12-31T23:59:59Z"]
    for _ in range(300):
        headers = {name: rng.choice(moments) for name in engine._ANTHROPIC_RESET_HEADERS if rng.random() < .5}
        if rng.random() < .3:
            headers["retry-after"] = rng.choice(["12", "1e3", "Wed, 21 Oct 2026 07:28:00 GMT", "inf", "-1", " 3.5"])
        out.append([headers, engine._parse_retry_after(httpx.Headers(headers))])
    engine.datetime = datetime
    return out


def stream_error_cases(rng):
    out = []
    for _ in range(300):
        err = rng.choice([words(rng, 2), None, "", 5, {}, {"message": words(rng, 2), "code": rng.choice(["server_error", None, 7])},
                          {"type": rng.choice(["overloaded_error", "server_error", "x"]), "message": None}])
        lang = rng.choice(["vi", "en"])
        LANG.set(lang)
        out.append([lang, err, engine.ev_stream_error("ChatGPT", err)])
    return out


def failure_cases(rng):
    kinds = ["ConnectError", "ReadError", "WriteError", "RemoteProtocolError", "ReadTimeout", "ConnectTimeout", "ProxyError",
             "UnsupportedProtocol", "LocalProtocolError"]
    out = []
    for _ in range(300):
        kind, detail = rng.choice(kinds), rng.choice(["", "gãy\nnữa ", "đ" * 140, "đ" * 141, "All connection attempts failed"])
        sent, lang = rng.choice([0, 0, 1, 3]), rng.choice(["vi", "en"])
        exc = getattr(httpx, kind)(detail)
        if sent:
            exc._javis_da_thu = sent
        LANG.set(lang)
        out.append([lang, kind, detail, sent, engine.ev_loi_exc("Nhà lỗi", exc)])
    return out


def status_cases(rng):
    import fast_mode
    out = []
    for _ in range(400):
        status, body = rng.choice(STATUSES), error_body(rng)
        err = json_value(rng) if rng.random() < .2 else {
            "code": rng.choice([503, "429", None, "x", 200, 413.0, " 404 ", 600, "503.0", -1]),
            "type": rng.choice(["overloaded_error", "rate_limit_error", "request_too_large", "x", None, "not_found_error"])}
        out.append([status, body, err, {
            "stream": engine._stream_bi_tu_choi(status, body), "fast": fast_mode.refused(status, body, "service_tier"),
            "speed": fast_mode.refused(status, body, "speed"), "thinking": engine._thinking_rejected(status, body),
            "syntax": engine._is_tool_syntax_failure(body), "binding": engine._binding_refused(status, body),
            "elsewhere": engine._thinking_bound_elsewhere(status, body), "status": engine._ma_loi_stream(err)}])
    return out


def thinking_cases(rng):
    out = []
    for _ in range(300):
        def block():
            kind = rng.choice(["text", "thinking", "redacted_thinking", "tool_use", "tool_result"])
            return rng.choice([{"type": kind, "text": "đ"}, {"type": kind}])
        conv = [{"role": rng.choice(["user", "assistant"]),
                 "content": rng.choice(["", "chữ", [], [block() for _ in range(rng.randint(1, 4))]])}
                for _ in range(rng.randint(1, 4))]
        before = json.loads(json.dumps(conv))
        marked = engine._anthropic_mark_last(conv)[-1]
        model = rng.choice(["claude-opus-5-1", "claude-sonnet-4-6", "Claude-Haiku-5", "x", ""])
        payload = {"model": model, "stream": False}
        if rng.random() < .6:
            payload["thinking"] = rng.choice([{"type": "adaptive", "display": "summarized"}, {"type": "enabled"}, None, "x"])
        asked = dict(payload)
        beta = engine._anthropic_thinking_binding(payload, model, False)
        headers = rng.choice([{"a": "b"}, {"anthropic-beta": "fast"}, {"anthropic-beta": ""}])
        removed = engine._strip_thinking(conv)
        out.append([before, marked, conv, removed, model, asked, payload, headers, engine._with_beta(headers, beta)])
    return out


def shape(text):
    """A long text by its length and ends: enough to see a wrong cut."""
    return [len(text), text[:30], text[-330:]]


def trim_cases(rng):
    out = []
    for _ in range(300):
        conv, spec = [], []
        for _i in range(rng.randint(1, 14)):
            unit = rng.choice(["đơn hàng ", "x", "javis_stored_result ", "😀", engine._GON_DAU_HIEU])
            times = rng.choice([1, 50, 300, 1200, 2400, 4000]) // len(unit) + 1
            kind = rng.choice(["tool", "user", "text", "assistant"])
            spec.append([kind, unit, times])
            text = unit * times
            conv.append({"role": "user", "content": [{"type": "text", "text": "a"}, {"type": "tool_result", "content": text}]}
                        if kind == "user" else {"role": {"text": "user"}.get(kind, kind), "content": text})
        budget = rng.choice([0, 1000, 5000, 9000, 20000])
        cut = engine._gon_ket_qua_cu(conv, budget)
        texts = [m["content"] if isinstance(m["content"], str) else m["content"][1]["content"] for m in conv]
        out.append([spec, budget, cut, [shape(text) for text in texts]])
    return out


def repeat_cases(rng):
    """Calls, trims and notes in random order, as the loop does them."""
    out = []
    tool_result_reuse.note_saving = lambda *_a: None
    for _ in range(300):
        reuse, conv, ops = tool_result_reuse.RepeatResults(rng.random() < .95), [], []
        for _i in range(rng.randint(2, 12)):
            if conv and rng.random() < .3:
                at, cut = rng.randrange(len(conv)), rng.choice([10, 700])
                conv[at]["content"] = conv[at]["content"][:cut]
                ops.append(["cut", at, cut, reuse.after_trim()])
                continue
            tool, args = rng.choice(["a", "b"]), rng.choice([{"x": 1, "y": [2]}, {"y": [2], "x": 1}, {}, []])
            unit, times, note = rng.choice("đx"), rng.choice([799, 800, 900]), rng.choice(["", "", " nhắc"])
            text = reuse.text_for(tool, args, unit * times)
            conv.append({"role": "tool", "content": text})
            reuse.remember(tool, args, conv[-1], "content")
            conv[-1]["content"] += note
            ops.append(["call", tool, args, unit, times, note])
        out.append([reuse.enabled, ops, [shape(cell["content"]) for cell in conv]])
    return out


def guard_cases(rng):
    out = []
    for _ in range(300):
        guard, rounds = engine._LapGuard(), []
        period, polling = rng.randint(1, 4), rng.random() < .3
        for i in range(rng.choice([6, 14, 34])):
            base = i % period if rng.random() < .97 else 9
            calls = [[rng.choice(["a", "b"]) if rng.random() < .02 else "abcdefghij"[base], str(base)], ["z", "{}"]][:rng.choice([1, 1, 1, 2]) if rng.random() < .05 else 1]
            results = [f"{base}" + (str(i) if polling else "")] * len(calls)
            guard.ghi(calls, results)
            rounds.append([calls, results, guard.loi_nhac(), guard.describe() if guard.ket() else None])
        out.append(rounds)
    return out


# What the JSON module of Python reads and others refuse or change, and the other way round.
HARD_NUMBERS = ["NaN", "Infinity", "-Infinity", "1e400", "-1e400", "1E+400", "1e-400", "-0", "-0.0", "-0e5", "1E5", "1e22", "0.1e1",
                "9223372036854775807", "9223372036854775808", "18446744073709551615", "18446744073709551616",
                "-9223372036854775808", "-9223372036854775809", "123456789012345678901234567890", "0.1234567890123456789012",
                "12345678901234567890.5", "9" * 4300, "9" * 4301, "-" + "9" * 4300, "-NaN", "nan", "inf", "+1", "01", "-01", "1.", ".5",
                "1.e999", "1e", "- 1", "0x1", "1_0", "NaN1", "1NaN"]
HARD_TEXTS = ['{"NaN": "NaN", "-0": "-0 18446744073709551616"}', "{NaN: 1}", '{"a": 1, "b": NaN, "a": 3}', "[1,]", "[NaN", "[NaN,,1]",
              *(f'{{"a": {"[" * n}NaN, "]\\"[", -0{"]" * n}}}' for n in (88, 89, 90, 91, 128, 200, 1000)),
              *('{"a":' * n + "1e400" + "}" * n for n in (90, 200, 1000)), "[" * 200 + "x" + "]" * 200, "[" * 200 + "]" * 199]


def read_and_written(text):
    try:
        return json.dumps(json.loads(text), ensure_ascii=False)
    except ValueError:
        return None


def text_cases(rng):
    out = []
    for _ in range(300):
        value = json_value(rng)
        out.append([json.dumps(value, ensure_ascii=rng.random() < .5), json.dumps(value, ensure_ascii=False)])
    hard = [*HARD_NUMBERS, *(f'{{"a":[{number}]}}' for number in HARD_NUMBERS), *HARD_TEXTS]
    out += [[text, read_and_written(text)] for text in hard]
    return out


def words_cases(_rng):
    out = []
    for lang in ("vi", "en"):
        LANG.set(lang)
        for owner, rounds in ((True, 500), (True, 7), (False, 30), (False, 120)):
            os.environ["JAVIS_MAX_TOOL_ROUNDS_CODING" if owner else "JAVIS_MAX_TOOL_ROUNDS"] = str(rounds)
            token = engine._PHIEN_CODING.set(owner)
            out.append([lang, owner, rounds, engine.notice_event(engine.NOTICE_ROUNDS_USED, engine._het_vong_msg()),
                        [engine._nhac_sap_het(i, rounds) for i in range(rounds)].index(engine._nhac_sap_het(rounds - 11, rounds))
                        if rounds > 20 else -1])
            engine._PHIEN_CODING.reset(token)
    return out


def usage_cases(rng):
    out = []
    for _ in range(300):
        keys = ["input_tokens", "prompt_tokens", "output_tokens", "completion_tokens", "cost", "cache_read_input_tokens",
                "cache_creation_input_tokens"]
        data = {"id": "x", "usage": {key: rng.choice([0, 5, 70, None]) for key in keys if rng.random() < .5}}
        if rng.random() < .5:
            data["content"] = []
        out.append([data, engine._request_usage(data, "e")])
    return out


def pure():
    made = {"limits": limit_cases, "http_error": http_error_cases, "retry_after": retry_after_cases,
            "stream_error": stream_error_cases, "failure": failure_cases, "refusals": status_cases, "thinking": thinking_cases,
            "trim": trim_cases, "repeat": repeat_cases, "guard": guard_cases, "json": text_cases, "words": words_cases,
            "usage": usage_cases}
    write("pure.json", {name: make(random.Random(name)) for name, make in made.items()})


if __name__ == "__main__":
    import loop_fixtures
    pure()
    write("loops.json", asyncio.run(loop_fixtures.loops()))
