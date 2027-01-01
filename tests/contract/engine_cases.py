"""One turn of a tool loop as data: who is asked, what the provider answers, what the tools return. Nothing here knows
the server. engine_named_cases.py holds the edge cases, engine_random_cases.py makes random ones."""
from __future__ import annotations

import random
from dataclasses import dataclass, field

USER = "Anh Ba hỏi chiếc áo màu nâu"      # no word in it that makes the engine force a tool
CC = ("openai-compat", "openrouter", "gemini", "deepseek", "ollama-local")
ANTHROPIC = ("anthropic", "anthropic-compat")
MODELS = {"openai-compat": "gia-lap-1", "openrouter": "qwen/qwen3-coder", "gemini": "gemini-3-pro",
          "deepseek": "deepseek-flash", "ollama-local": "qwen3:8b", "anthropic": "claude-sonnet-4-6",
          "anthropic-compat": "claude-haiku-5"}

_STRING = {"type": "string"}
TOOLS = {
    "tra_hang": {"description": "Tra một mặt hàng", "schema": {
        "type": "object", "properties": {"ma": _STRING, "chi_tiet": {"type": "boolean"}}, "required": ["ma"]}},
    "gui_tin": {"description": "Gửi tin. " + "Mô tả rất dài. " * 120, "schema": {
        "type": "object", "properties": {"toi": _STRING, "nhan": {"type": "array"}, "a_truoc_z": {"type": "array", "items": {}}}}},
    "dem": {"description": "", "schema": None},
    "javis_read_file": {"description": "Đọc tệp", "schema": {"type": "object", "properties": {"path": _STRING}}},
    "javis_schedule": {"description": "Lịch nhắc", "schema": {"type": "object", "properties": {"op": _STRING}}},
}


@dataclass(frozen=True)
class Case:
    """`results[tool]`: what its calls return, in order, the last one again and again; see `result_text`.
    `steer[n]`: what the owner sends while the n-th tool call runs. `known`: see engine_parity.KNOWN.
    `env` and `address` may name {provider}, {tls} and others, see engine_runner._places."""
    name: str
    script: tuple
    call: str = "openai-compat"
    model: str = ""
    messages: tuple = ({"role": "system", "content": "Bạn là ThinkOS."}, {"role": "user", "content": USER})
    reasoning: str = "off"
    tools: tuple = ("tra_hang", "gui_tin", "dem")
    results: dict = field(default_factory=dict)
    steer: dict = field(default_factory=dict)
    env: dict = field(default_factory=dict)
    settings: dict = field(default_factory=dict)        # fields of settings.json, section `model`
    fast: bool = False
    owner: bool = False                 # the owner's own turn: another limit of rounds
    retry: str = ""                     # "", "plain" or "preview": wrapped in thu_lai_khi_tam_thoi, as main.py does
    refused_stream: bool = False        # this provider refused to stream earlier
    lang: str = "vi"
    address: str = ""                   # of the provider, where it is not simply the fake one
    reads_up_to: int = 0                # a longer request is answered before it is read
    stop_at: str = ""                   # the owner presses stop at the first "delta", "tool_call" or "call"
    known: str = ""

    @property
    def running_model(self) -> str:
        return self.model or MODELS[self.call]


WORDS = ("áo nâu", "đơn hàng", "Nguyễn Thị Ánh", "giá 250.000đ", "😀", "kho Hà Nội", "ok", "\n", "ổn định")


def words(count: int, seed: int = 0) -> str:
    """Exactly `count` characters of Vietnamese text with an emoji here and there."""
    rng, out, size = random.Random(seed), [], 0
    while size < count:
        word = rng.choice(WORDS) + " "
        out.append(word)
        size += len(word)
    return "".join(out)[:count]


def rows(count: int) -> list:
    return [{"ma": f"A{i:03}", "ten": f"Áo số {i}", "ton": i * 3, "gia": i * 1000.5} for i in range(count)]
