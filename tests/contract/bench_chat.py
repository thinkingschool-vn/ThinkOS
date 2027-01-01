"""How long a chat turn takes on this machine, with a provider and an MCP server that answer at once.

    python tests/contract/bench_chat.py                                             # Python alone
    THINKOS_CONTRACT_SERVER_CMD="... --port {port}" python tests/contract/bench_chat.py   # THINKOS_RUST_ENGINE chooses

Prints one line of JSON, in milliseconds: until the first words, a whole turn of 1 and of 11 rounds, the cost of one
round with a tool (the difference between the two, by 10), and turns of 400 pieces of text, one alone and 8 at once.
"""
from __future__ import annotations

import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

from chat_world import FULL, World, new_chat
from fake_provider import Call, Say

TURNS, ROUNDS, PIECES, AT_ONCE = 25, 10, 400, 8


def _turn(world: World, page, *answers) -> tuple:
    """(seconds until the first words, seconds until the end)"""
    _, mark = world.script(*answers)
    chat, begin = new_chat(), time.perf_counter()
    page.say(chat, f"Chào em {mark}")
    page.wait_for("stream", chat)
    first = time.perf_counter() - begin
    page.wait_for("turn_done", chat)
    return first, time.perf_counter() - begin


def _tools() -> list:
    look = [Say("", (Call(f"{FULL}__xem_ton_kho", {"hang": f"áo {number}"}, f"c{number}"),)) for number in range(ROUNDS)]
    return [*look, Say("Xong.")]


def _long() -> Say:
    return Say(tuple(f"chữ {number} " for number in range(PIECES)))


def _median(seconds) -> float:
    return round(statistics.median(seconds) * 1000, 1)


def _in_own_page(world: World) -> float:
    with world.page() as page:
        return _turn(world, page, _long())[1]


def main() -> None:
    with World() as world, world.page() as page:
        for _ in range(3):
            _turn(world, page, *_tools())
        plain = [_turn(world, page, Say("Chào anh.")) for _ in range(TURNS)]
        tools = [_turn(world, page, *_tools())[1] for _ in range(TURNS)]
        alone = [_turn(world, page, _long())[1] for _ in range(TURNS)]
        with ThreadPoolExecutor(AT_ONCE) as pool:
            together = list(pool.map(lambda _: _in_own_page(world), range(AT_ONCE * 4)))
    whole = [end for _, end in plain]
    print(json.dumps({
        "first_words": _median([first for first, _ in plain]), "turn": _median(whole), "turn_with_tools": _median(tools),
        "per_round": round((_median(tools) - _median(whole)) / ROUNDS, 1), "long_answer": _median(alone),
        "long_answers_at_once": _median(together)}))


if __name__ == "__main__":
    main()
