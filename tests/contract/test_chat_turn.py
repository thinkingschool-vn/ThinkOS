"""Chat turns from outside: a page on /ws, a brain and connections that are fakes (docs/dev/rust/dot-4-dac-ta.md, section 8,
gate 4). The same tests run against Python alone and against THINKOS_CONTRACT_SERVER_CMD."""
from __future__ import annotations

import os
import threading
import time
import uuid

import pytest

from chat_world import FULL, NOTES, ODD, OWN_FRAMES, PROVIDER, WATCH, World, kinds, new_chat, tool_results, until
from fake_provider import SCRIPT_OVER, Call, Say, cc_message, error
from fake_stdio_mcp import KEEP_DANGER, KEEP_READ, KEEP_WRITE, ODD_TOOL, READS, WRITES

pytestmark = pytest.mark.skipif(bool(os.environ.get("THINKOS_CONTRACT_BASE_URL", "").strip()),
                                reason="starts a server of its own: use THINKOS_CONTRACT_SERVER_CMD")
RUST = bool(os.environ.get("THINKOS_CONTRACT_SERVER_CMD", "").strip())
# The parts that THINKOS_RUST_ENGINE leaves to Rust, as thinkos-config reads it.
PARTS = {part.strip() for part in (os.environ.get("THINKOS_RUST_ENGINE", "").strip().lower() or "api,mcp").split(",")}
ASK = "Anh Ba hỏi chiếc áo màu nâu"
# What the dashboard puts in front of a message that starts with /plan.
PLAN = "[CHẾ ĐỘ KẾ HOẠCH: chỉ đọc và đề xuất.\nChưa được làm gì ra bên ngoài.]\n\n"
QUIET_S = 1.5       # long enough for a further request or tool call to show


@pytest.fixture(scope="module")
def world():
    with World() as made:
        yield made


@pytest.fixture
def page(world):
    with world.page() as opened:
        yield opened


def _tool(connection: str, name: str) -> str:
    return f"{connection}__{name}"


def _look(**arguments) -> Call:
    return Call(_tool(FULL, "xem_ton_kho"), arguments or {"hang": "áo nâu"})


def _gate(mcp, tool: str) -> threading.Event:
    """From now on answers of this tool wait for the event."""
    mcp.started[tool].clear()
    mcp.gates[tool] = threading.Event()
    return mcp.gates[tool]


# ---- a turn from end to end

def test_a_turn_with_tools_from_end_to_end(world, page):
    before = len(world.full.calls)
    look, note = _look(hang="áo nâu ế"), Call(_tool(FULL, "create_phieu_nhap"), {"hang": "áo", "so_luong": 2}, "c2")
    script, mark = world.script(Say(("Để em ", "xem. "), (look, note)), Say(("Còn ", "5 cái ", "ạ.")))
    chat = new_chat()
    sent = page.say(chat, f"{ASK} {mark}")
    done = page.wait_for("turn_done", chat)

    frames = page.turn(chat)
    order = [kind for kind in kinds(frames) if kind != "push"]
    assert order == ["chat_ack", "route", "status", "stream", "tool_call", "stream", "response", "turn_saved", "turn_done"]
    assert done["turn_status"] == "completed"
    assert next(f for f in frames if f["type"] == "chat_ack") == {
        "type": "chat_ack", "session_id": chat, "client_msg_id": sent, "dup": False}
    calls = [(f["tool"], f["detail"]) for f in frames if f["type"] == "tool_call"]
    assert [tool for tool, _ in calls] == [look.name, note.name]
    streamed = [f for f in frames if f["type"] == "stream"]
    assert "".join(f["content"] for f in streamed) == "Để em xem. \n\nCòn 5 cái ạ."
    assert all(f["tts"] is False for f in streamed) and len(streamed) >= 3
    response = next(f for f in frames if f["type"] == "response")
    assert (response["content"], response["engine"], response["model"]) == ("Còn 5 cái ạ.", "openai-compat", "gia-lap-1")
    assert response["ctx_in"] == 20     # both rounds

    assert world.full.calls[before:] == [("xem_ton_kho", look.args), ("create_phieu_nhap", note.args)]
    assert len(script.requests) == 2
    assert tool_results(script) == ['xem_ton_kho: {"hang": "áo nâu ế"}', 'create_phieu_nhap: {"hang": "áo", "so_luong": 2}']
    assert script.requests[0].headers["authorization"] == "Bearer khoa-gia"
    assert world.stored(chat) == [("user", f"{ASK} {mark}"), ("assistant", "Còn 5 cái ạ.")]


def _in_rust(part: str):
    return pytest.mark.skipif(not RUST or part not in PARTS, reason=f"the part `{part}` runs in Python")


@pytest.mark.parametrize("part", [pytest.param(part, marks=_in_rust(part)) for part in ("api", "mcp")])
def test_rust_takes_part(world, page, part):
    """All other tests would pass just as well if the server quietly left the work to Python."""
    before = len(world.full.requests)
    script, mark = world.script(Say("", (_look(),)), Say("Xong."))
    chat = new_chat()
    page.say(chat, f"{ASK} {mark}")
    page.wait_for("turn_done", chat)
    if part == "api":
        callers = [request.headers.get("user-agent", "") for request in script.requests]
        assert len(callers) == 2
    else:
        callers = [request["headers"].get("user-agent", "") for request in world.full.requests[before:]]
        assert callers
    assert not [caller for caller in callers if "python" in caller.lower()], set(callers)


@pytest.mark.skipif(not RUST, reason="Python alone keeps them all")
def test_who_keeps_the_programs(world, page):
    _, mark = world.script(Say("", (Call(_tool(NOTES, KEEP_READ), {"query": "áo"}),)), Say("Xong."))
    chat = new_chat()
    page.say(chat, f"{ASK} {mark}")
    page.wait_for("turn_done", chat)
    through_python = [command for command in world.above_notes() if "thinkos_bridge" in command]
    assert bool(through_python) is ("mcp" not in PARTS)


def test_the_last_check_is_the_one_in_rust(world, page):
    """The hub of Python lets this call pass, and would send it: it takes the level of this connection for full."""
    before = len(world.odd_calls())
    script, mark = world.script(Say("", (Call(_tool(ODD, ODD_TOOL), {"hang": "áo"}),)), Say("Xong."))
    chat = new_chat()
    page.say(chat, f"{ASK} {mark}")
    page.wait_for("turn_done", chat)
    (said,), calls = tool_results(script), world.odd_calls()[before:]
    if RUST and "mcp" in PARTS:
        assert calls == [] and "không xác định được quyền" in said
    else:
        assert calls == [[ODD_TOOL, {"hang": "áo"}]] and said.startswith(ODD_TOOL)


def test_a_turn_with_tools_on_the_anthropic_wire(world, page):
    before = len(world.full.calls), len(world.noted())
    look, note = _look(hang="áo nâu"), Call(_tool(NOTES, KEEP_WRITE), {"title": "áo", "text": "còn 5"}, "c2")
    script, mark = world.script(Say(("Để em ", "xem. "), (look, note)), Say(("Còn ", "5 cái.")))
    chat = new_chat()
    world.think_with("anthropic-compat")
    try:
        page.say(chat, f"{ASK} {mark}")
        assert page.wait_for("turn_done", chat)["turn_status"] == "completed"
    finally:
        world.think_with(PROVIDER)
    assert [request.path for request in script.requests] == ["/v1/messages"] * 2
    if RUST:
        from_python = ["python" in request.headers.get("user-agent", "").lower() for request in script.requests]
        assert from_python == ["api" not in PARTS] * 2
    assert world.full.calls[before[0]:] == [("xem_ton_kho", look.args)]
    assert world.noted()[before[1]:] == [[KEEP_WRITE, note.args]]
    results = [part for part in script.requests[1].body["messages"][-1]["content"] if part["type"] == "tool_result"]
    assert [part["tool_use_id"] for part in results] == ["c1", "c2"]
    assert page.wait_for("response", chat)["content"] == "Còn 5 cái."
    assert world.stored(chat) == [("user", f"{ASK} {mark}"), ("assistant", "Còn 5 cái.")]


def test_a_second_message_sees_the_first(world, page):
    chat = new_chat()
    _, first = world.script(Say("Dạ có áo nâu."))
    page.say(chat, f"{ASK} {first}")
    page.wait_for("turn_done", chat)
    script, second = world.script(Say("Năm cái."))
    page.say(chat, f"Còn mấy cái {second}")
    until(lambda: len([f for f in page.turn(chat) if f["type"] == "turn_done"]) == 2)
    # As a message of its own or inside the prepared context: that is for the preparation of the turn to choose.
    assert "Dạ có áo nâu." in str(script.requests[0].body["messages"])


# ---- what a model must not reach, whatever it asks for

def _every_way(connection: str, tool: str, number: int) -> list:
    """The ways a model may ask for a tool: by its full name, by its short name, and through javis_run_tool."""
    name, arguments = _tool(connection, tool), {"hang": "x", "so": number}
    as_text = '{"hang": "x", "so": %d}' % number
    asks = [(name, arguments), (tool, arguments), ("javis_run_tool", {"name": name, "args": arguments}),
            ("javis_run_tool", {"name": name, "args_json": as_text}), ("javis_run_tool", {"name": tool, "args": arguments}),
            (name.upper(), arguments), ("javis_run_tool", {"name": "javis_run_tool", "args": {"name": name, "args": arguments}})]
    return [Call(asked, args, f"c{number}-{at}") for at, (asked, args) in enumerate(asks)]


def _ask_for_everything(world, page, prefix: str = "") -> dict:
    """{connection: names of the tools that were reached}. One answer of the model asks for all of them, every way."""
    wanted = [*((FULL, tool) for tool in (*READS, *WRITES)), *((WATCH, tool) for tool in (*READS, *WRITES)),
              *((NOTES, tool) for tool in (KEEP_READ, KEEP_WRITE, KEEP_DANGER))]
    calls = [call for number, (connection, tool) in enumerate(wanted) for call in _every_way(connection, tool, number)]
    script, mark = world.script(Say("", tuple(calls)), Say("Xong."))
    starts = len(world.full.calls), len(world.watch.calls), len(world.noted())
    chat = new_chat()
    page.say(chat, f"{prefix}{ASK} {mark}")
    assert page.wait_for("turn_done", chat)["turn_status"] == "completed"
    assert len(tool_results(script)) == len(calls)
    return {FULL: {name for name, _ in world.full.calls[starts[0]:]}, WATCH: {name for name, _ in world.watch.calls[starts[1]:]},
            NOTES: {name for name, _ in world.noted()[starts[2]:]}}


def test_each_connection_keeps_to_its_level(world, page):
    assert _ask_for_everything(world, page) == {
        FULL: {*READS, *WRITES},            # the proof that the names and ways above do reach a tool
        WATCH: set(READS),                  # read only
        NOTES: {KEEP_READ, KEEP_WRITE},     # drafts: nothing the catalog calls dangerous
    }


def test_a_plan_turn_only_reads(world, page):
    assert _ask_for_everything(world, page, PLAN) == {FULL: set(READS), WATCH: set(READS), NOTES: {KEEP_READ}}


# ---- pages that come and go

def test_closing_the_page_does_not_end_the_turn(world):
    gate, before = _gate(world.full, "bao_cao_ngay"), len(world.full.calls)
    script, mark = world.script(Say("Để em xem. ", (Call(_tool(FULL, "bao_cao_ngay"), {"ngay": "nay"}),)), Say("Bán được 5."))
    chat = new_chat()
    with world.page() as gone:
        gone.say(chat, f"{ASK} {mark}")
        assert world.full.started["bao_cao_ngay"].wait(20)
    with world.page() as back:
        running = [job for job in back.hello["running"] if job["session_id"] == chat]
        assert [job["text"] for job in running] == ["Để em xem. "]
        gate.set()
        assert back.wait_for("turn_done", chat)["turn_status"] == "completed"
        assert back.wait_for("response", chat)["content"] == "Bán được 5."
    assert world.stored(chat) == [("user", f"{ASK} {mark}"), ("assistant", "Bán được 5.")]
    assert (len(script.requests), len(world.full.calls) - before) == (2, 1)
    with world.page() as later:
        assert chat not in [job["session_id"] for job in later.hello["running"]]


def test_closing_the_page_while_the_answer_comes_in(world):
    gate = threading.Event()

    def slow(request):
        whole = Say(("Một ", "hai ", "ba.")).reply(request.path, {"stream": True})
        return type(whole)((*whole.parts[:3], gate, *whole.parts[3:]), kind=whole.kind)

    script, mark = world.script(slow)
    chat = new_chat()
    with world.page() as gone:
        gone.say(chat, f"{ASK} {mark}")
        gone.wait(lambda f: f["type"] == "stream" and f.get("session_id") == chat and "hai" in f["content"])
    time.sleep(QUIET_S)
    with world.page() as back:
        assert chat in [job["session_id"] for job in back.hello["running"]]
        gate.set()
        assert back.wait_for("turn_done", chat)["turn_status"] == "completed"
    assert len(script.requests) == 1 and not script.requests[0].hung_up
    assert world.stored(chat) == [("user", f"{ASK} {mark}"), ("assistant", "Một hai ba.")]


def test_a_message_sent_again_is_one_message(world, page):
    script, mark = world.script(Say("Dạ."))
    chat, sent = new_chat(), uuid.uuid4().hex
    for _ in range(2):
        page.send(message=f"{ASK} {mark}", session_id=chat, brain="brain", client_msg_id=sent)
    page.wait(lambda f: f["type"] == "chat_ack" and f.get("dup") and f["client_msg_id"] == sent)
    page.wait_for("turn_done", chat)
    time.sleep(QUIET_S)
    assert len(script.requests) == 1
    assert world.stored(chat) == [("user", f"{ASK} {mark}"), ("assistant", "Dạ.")]


def test_two_pages_see_the_same_turn(world, page):
    _, mark = world.script(Say(("Để ", "em xem."), (_look(),)), Say(tuple(f"{i} " for i in range(30))))
    chat = new_chat()
    with world.page() as other:
        page.say(chat, f"{ASK} {mark}")
        for each in (page, other):
            each.wait_for("turn_done", chat)
        mine, theirs = page.turn(chat), other.turn(chat)
    assert [f for f in mine if f["type"] not in OWN_FRAMES] == theirs


# ---- stop, steer, trouble

def test_stop_while_the_answer_comes_in(world, page):
    gate = threading.Event()

    def slow(request):
        whole = Say(("Một ", "hai "), (_look(),)).reply(request.path, {"stream": True})
        return type(whole)((*whole.parts[:3], gate, *(item for part in whole.parts[3:] for item in (part, 0.05))), kind=whole.kind)

    script, mark = world.script(slow, Say("Không được tới đây."))
    chat, before = new_chat(), len(world.full.calls)
    page.say(chat, f"{ASK} {mark}")
    page.wait(lambda f: f["type"] == "stream" and f.get("session_id") == chat and "hai" in f["content"])
    page.send(action="stop", session_id=chat)
    assert page.wait_for("turn_done", chat)["turn_status"] == "cancelled"
    gate.set()
    time.sleep(QUIET_S)
    assert script.requests[0].hung_up, "the provider goes on writing, and the owner goes on paying"
    assert (len(script.requests), len(world.full.calls) - before) == (1, 0)
    assert world.stored(chat) == [("user", f"{ASK} {mark}")]


def test_stop_while_a_tool_runs(world, page):
    gate, before = _gate(world.full, "send_tin_nhan"), len(world.full.calls)
    calls = Call(_tool(FULL, "send_tin_nhan"), {"toi": "chị Hà"}), Call(_tool(FULL, "create_phieu_nhap"), {"hang": "áo"}, "c2")
    script, mark = world.script(Say("", calls), Say("Không được tới đây."))
    chat = new_chat()
    page.say(chat, f"{ASK} {mark}")
    assert world.full.started["send_tin_nhan"].wait(20)
    page.send(action="stop", session_id=chat)
    assert page.wait_for("turn_done", chat)["turn_status"] == "cancelled"
    gate.set()
    time.sleep(QUIET_S)
    assert world.full.calls[before:] == [("send_tin_nhan", {"toi": "chị Hà"})], "one call, not sent again, and no other"
    assert len(script.requests) == 1
    del world.full.gates["send_tin_nhan"]


def test_stop_of_two_turns_on_one_program(world, page):
    """The first turn is stopped during a slow call of a stdio server, the second one during its own call on the same
    server. The second call must not wait for the first, and nothing may reach the server after the second stop."""
    slow_s = 5
    before = len(world.noted())
    titles = [f"{name}-{new_chat()[:6]}" for name in ("mot", "hai", "ba")]

    def note(title: str, number: str) -> Call:
        return Call(_tool(NOTES, KEEP_WRITE), {"title": title, "text": "x", "wait_s": slow_s}, number)

    def noted() -> list:
        return [arguments["title"] for _, arguments in world.noted()[before:]]

    first, first_mark = world.script(Say("", (note(titles[0], "c1"),)), Say("Không được tới đây."))
    second, second_mark = world.script(Say("", (note(titles[1], "c1"), note(titles[2], "c2"))), Say("Không được tới đây."))
    for mark, so_far in ((first_mark, titles[:1]), (second_mark, titles[:2])):
        chat, asked = new_chat(), time.monotonic()
        page.say(chat, f"{ASK} {mark}")
        until(lambda: noted() == so_far, slow_s - 1, "the call did not go out at once")
        page.send(action="stop", session_id=chat)
        assert page.wait_for("turn_done", chat)["turn_status"] == "cancelled"
        assert time.monotonic() - asked < slow_s
    time.sleep(slow_s + 2 * QUIET_S)        # both calls are over by then
    assert noted() == titles[:2]
    assert (len(first.requests), len(second.requests)) == (1, 1)


def test_what_the_owner_says_meanwhile_reaches_the_model(world, page):
    gate = _gate(world.full, "bao_cao_ngay")
    script, mark = world.script(Say("", (Call(_tool(FULL, "bao_cao_ngay"), {"ngay": "nay"}),)), Say("Đã đổi."))
    chat = new_chat()
    page.say(chat, f"{ASK} {mark}")
    assert world.full.started["bao_cao_ngay"].wait(20)
    page.send(action="steer", session_id=chat, message="à, đổi sang màu xanh", client_id="s1")
    ack = page.wait_for("steer_ack", chat)
    assert (ack["client_id"], ack["mode"]) == ("s1", "live")
    gate.set()
    page.wait_for("turn_done", chat)
    assert page.wait_for("steer_read", chat)["ids"] == [ack["steer_id"]]
    assert len(script.requests) == 2 and "à, đổi sang màu xanh" in tool_results(script)[-1]
    assert [text for role, text in world.stored(chat) if role == "user"] == [f"{ASK} {mark}", "à, đổi sang màu xanh"]


def test_a_provider_that_breaks_off_is_told_and_not_asked_again(world, page):
    def broken(request):
        return Say(("Đang ", "viết ")).reply(request.path, {"stream": True}).cut_after(3)

    script, mark = world.script(Say("", (_look(),)), broken, Say("Không được tới đây."))
    chat = new_chat()
    page.say(chat, f"{ASK} {mark}")
    page.wait_for("turn_done", chat)
    assert "OpenAI Compatible" in page.wait_for("error", chat)["content"]
    assert len(script.requests) == 2
    assert SCRIPT_OVER not in str(page.turn(chat))
    # The chat is not stuck.
    _, again = world.script(Say("Dạ."))
    page.say(chat, f"{ASK} {again}")
    assert until(lambda: [f for f in page.turn(chat) if f["type"] == "response" and f["content"] == "Dạ."])


def test_a_provider_that_is_busy_is_asked_again_before_any_tool_ran(world, page):
    script, mark = world.script(error(503, {"error": {"message": "temporarily unavailable"}}, retry_after="0.2"), Say("Dạ."))
    chat = new_chat()
    page.say(chat, f"{ASK} {mark}")
    page.wait_for("turn_done", chat)
    assert len(script.requests) == 2 and world.stored(chat)[-1] == ("assistant", "Dạ.")


def test_an_answer_that_is_not_streamed(world, page):
    def whole(say: Say):
        return lambda request: error(200, cc_message(say, request.body))

    script, mark = world.script(whole(Say("", (_look(),))), whole(Say("Dạ còn.")))
    chat = new_chat()
    page.say(chat, f"{ASK} {mark}")
    page.wait_for("turn_done", chat)
    assert len(script.requests) == 2 and page.wait_for("response", chat)["content"] == "Dạ còn."
    assert "".join(f["content"] for f in page.turn(chat) if f["type"] == "stream") == "Dạ còn."


def test_a_server_that_dies_in_the_middle(world):
    """Last in this file: it restarts the server. A turn that did nothing outside is answered again, once. One that sent
    something is not."""
    waiting, mark = world.script(_never, Say("Dạ còn."))
    _gate(world.full, "send_tin_nhan")
    acted, acted_mark = world.script(Say("", (Call(_tool(FULL, "send_tin_nhan"), {"toi": "anh Ba"}),)), Say("Lần hai."))
    chat, acted_chat, before = new_chat(), new_chat(), len(world.full.calls)
    with world.page() as page:
        page.say(chat, f"{ASK} {mark}")
        page.say(acted_chat, f"{ASK} {acted_mark}")
        until(lambda: waiting.requests)
        assert world.full.started["send_tin_nhan"].wait(20)
        world.kill()
    world.full.gates.pop("send_tin_nhan").set()
    world.start()
    with world.page() as page:
        assert page.wait_for("turn_done", chat)["turn_status"] == "completed"
        page.wait_for("system", acted_chat)
        time.sleep(QUIET_S)
    assert world.stored(chat) == [("user", f"{ASK} {mark}"), ("assistant", "Dạ còn.")]
    assert [text for role, text in world.stored(acted_chat) if role == "user"] == [f"{ASK} {acted_mark}"]
    assert (len(waiting.requests), len(acted.requests), len(world.full.calls) - before) == (2, 1, 1)


def _never(_request):
    time.sleep(8)
    return Say("quá muộn")
