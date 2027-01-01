"""Random turns. The same seed and number always give the same turn, so a failure is repeated by naming it."""
from __future__ import annotations

import random

from engine_cases import ANTHROPIC, CC, Case, rows, words
import engine_hard_cases as hard
from fake_provider import HANG_UP, SHAPES, Call, Say, anthropic_error, events, openai_error

_ERRORS = ((400, "bad request"), (400, "stream is not supported"), (400, "thinking: Extra inputs are not permitted"),
           (400, "tool_use_failed"), (400, "service_tier is unknown"), (401, "no key"), (429, "slow down"),
           (429, "Rate limit reached on tokens per minute (TPM): Limit 9000, Used 8000, Requested 3000. Try again in 0.4s"),
           (413, "maximum context length is 8192 tokens, however you requested 9000 tokens"), (500, "boom"),
           (503, "high demand"), (529, "Overloaded"))
_STEER = ("nhanh lên", "đổi sang màu xanh 😀", "thôi dừng", "x" * 300)


class _Maker:
    def __init__(self, seed: int, number: int):
        self.rng = random.Random(f"{seed}/{number}")
        self.call = self.rng.choice((*CC, *ANTHROPIC, "openai-compat", "anthropic"))
        self.anthropic = self.call in ANTHROPIC
        self.path = "/messages" if self.anthropic else "/chat/completions"
        self.loop = [self._calls() for _ in range(self.rng.choice((1, 1, 2, 3)))]    # what a stuck model repeats

    def text(self, most: int = 60) -> tuple:
        whole, pieces = words(self.rng.randint(0, most), self.rng.randrange(999)), []
        while whole:
            size = self.rng.randint(1, 12)
            pieces.append(whole[:size])
            whole = whole[size:]
        return tuple(pieces)

    def _args(self):
        kind = self.rng.random()
        if kind < 0.08:
            return self.rng.choice(("", "{", '{"ma": "A', "null", "  ", hard.NOT_JSON, hard.LONG_INTEGERS, hard.DEEP,
                                    '{"a": -0, "b": -0}', "[NaN", "1e999", "[" * 120))
        names = self.rng.sample(("ma", "z", "chi_tiet", "a", "ế"), self.rng.randint(0, 4))
        return {name: self.rng.choice((1, 2.5, True, None, "ổn", [1, {"b": 2, "a": 1}], 10**25, float("inf"))) for name in names}

    def _calls(self) -> tuple:
        shape, count = self.rng.choice(SHAPES), self.rng.choice((1, 1, 1, 2, 3))
        names = ("tra_hang", "gui_tin", "dem", "khong_co", "javis_read_file", "javis_schedule")
        return tuple(Call(self.rng.choice(names[:self.rng.choice((3, 6))]), self._args(), f"k{i}", shape)
                     for i in range(count))

    def _thinking(self) -> str:
        return self.rng.choice(("", "", "nghĩ kỹ ế"))

    def round(self) -> Say:
        return Say(self.text(20), self._calls(), (self.rng.randint(0, 99), self.rng.randint(0, 99)), self._thinking())

    def trouble(self):
        """Something that goes wrong instead of an answer."""
        kind = self.rng.random()
        if kind < 0.2:
            return HANG_UP
        if kind < 0.35:
            reply = Say(self.text(30) or ("a",), usage=(1, 1)).reply(self.path, {"stream": True})
            return reply.cut_after(self.rng.randint(1, len(reply.parts) - 1))
        if kind < 0.45 and not self.anthropic:
            return events({"error": {"message": "late trouble", "type": "overloaded_error"}})
        status, message = self.rng.choice(_ERRORS)
        make = anthropic_error if self.anthropic else openai_error
        return make(status, message, **({"retry_after": "1"} if self.rng.random() < 0.3 else {}))

    def spelled(self, say: Say):
        """Mostly the answer as the request wants it; now and then split anywhere, or JSON although asked to stream."""
        kind = self.rng.random()
        if kind < 0.1:
            return say.reply(self.path, {"stream": True}).split_every(self.rng.randint(1, 40))
        if kind < 0.16:
            return say.reply(self.path, {})
        if kind < 0.2:
            return hard.pack(self.rng.choice(("gzip", "deflate", "bare")), say.reply(self.path, {"stream": True}))
        return say

    def script(self) -> tuple:
        rng, out = self.rng, []
        rounds = rng.choice((0, 1, 1, 2, 2, 3, 4, 6, 9, 14))
        stuck, period = rng.random() < 0.3, len(self.loop)
        for number in range(rounds):
            if rng.random() < 0.12:
                out.append(self.trouble())
            say = Say(self.text(10), self.loop[number % period]) if stuck else self.round()
            out.append(self.spelled(say))
        if rng.random() < 0.15:
            out.append(self.trouble())
        out.append(self.spelled(Say(self.text() or ("xong",), thinking=self._thinking())))
        return tuple(out)

    def results(self) -> dict:
        def one():
            kind = self.rng.random()
            if kind < 0.35:
                return "text", self.rng.choice(("ok", "", "42%", "ERROR: hết hàng"))
            if kind < 0.75:
                return "words", self.rng.choice((790, 801, 2400, 2401, 5000, 7999, 8001, 12000)), self.rng.randrange(4)
            return ("json", rows(self.rng.choice((3, 30, 60)))) if kind < 0.93 else ("raise", "đứt dây")
        return {name: [one() for _ in range(self.rng.choice((1, 1, 4)))]
                for name in ("tra_hang", "gui_tin", "dem", "javis_read_file", "javis_schedule")}


def random_case(seed: int, number: int) -> Case:
    maker = _Maker(seed, number)
    rng = maker.rng
    script = maker.script()
    env = {"JAVIS_TOOL_LOOP_BUDGET_CHARS": rng.choice(("200000", "20000", "9000", "0")),
           "JAVIS_MAX_TOOL_ROUNDS": rng.choice(("30", "30", "21", "4"))}
    fast = rng.random() < 0.2
    model = {"openrouter": rng.choice(("", "anthropic/claude-sonnet-5", "openai/gpt-6-luna", "google/gemini-3-pro")),
             "anthropic": rng.choice(("", "claude-opus-5", "claude-haiku-4-5"))}.get(maker.call, "")
    if rng.random() < 0.15:
        env.update(HTTP_PROXY=rng.choice(("{provider}", hard.SECRET_PROXY + "{provider_host}")), NO_PROXY="")
    return Case(
        name=f"random {seed}/{number} ({maker.call})", script=script, call=maker.call, model=model,
        reasoning=rng.choice(("off", "low", "high", "ultra")),
        tools=("tra_hang", "gui_tin", "dem", "javis_read_file", "javis_schedule")[:rng.choice((3, 5))],
        results=maker.results(), steer={rng.randint(1, 4): rng.choice(_STEER)} if rng.random() < 0.3 else {},
        env=env, fast=fast, owner=rng.random() < 0.3, retry=rng.choice(("", "plain", "preview")),
        refused_stream=rng.random() < 0.1, lang=rng.choice(("vi", "vi", "en")))
