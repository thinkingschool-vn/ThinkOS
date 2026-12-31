"""Chats and notes with hard cases, for the tests that compare two servers (test_read_parity.py).

    python tests/contract/parity_data.py <root>

Runs in a process of its own, like golden/generate.py: it imports server modules, so that the chats are written by the
real store. <root> is the folder of a ServerProcess that holds the golden data and has no server running. The ids,
times and texts are fixed, so a difference between two runs is never the data.
"""
from __future__ import annotations

import json
import os
import random
import sqlite3
import sys
import unicodedata
from pathlib import Path
from unittest import mock

import golden_data
import harness

OTHER_BRAIN, BIG_BRAIN, LINKED_BRAIN = "Khách hàng", "Kho lớn", "Brain nối"
START = 1_790_100_000.0
CHATS = 150
# Tidy ids: POST /batch only takes [0-9a-z]{8,64}.
LONG, TOOLS, BAD_NUMBER, BAD_TEXT, REACTIONS, ODD_TIMES = (f"special{n:08d}" for n in range(6))
AGENT_CHANNEL = "agent:viet-email"
CHANNELS = ("web", "web", "web", "telegram", "zalo", AGENT_CHANNEL, "agent:javis-core", "workflow:cham-khach",
            "bot:cham-soc", "coding:kho", "team:nhom", "teammate:nhom:a", "inbox@viet-email", "member-agent:x",
            "telegram@viet-email", "AGENT:Hoa", "agents", "Web", "kênh lạ", "bot;x")
NOTES_IN_BIG_BRAIN = 2060      # the graph draws 2000: which ones stay off is a rule of its own
WORDS = ("đơn hàng", "doanh thu", "tháng", "khách", "tồn kho", "báo cáo", "tiếng Việt", "TIẾNG VIỆT", "tieng viet",
         "hoa_sen", "50%", "a-b", "kế hoạch", "İstanbul", "Straße", "🙂", "<thẻ>", '"nháy"', "x\\y", "đường", "100")
LINE_SEPARATORS = "a\u2028b\u2029c\x0b\x0c\x85d\te\r\nf\rg\nh\x00i\x1fj\x7fk"
# What json.loads and json.dumps of Python do to each of these is the contract.
TRICKY_JSON = ('[{"name":"a","input":{"one":1.0,"exp":1E5,"big":1e16,"small":1e-7,"neg":-0,"negf":-0.0,"int":'
               '123456789012345678901234567890,"twice":1,"keep":2,"twice":3,"nul":"\\u0000","sep":"\\u2028",'
               '"pair":"\\ud83d\\ude42","slash":"\\/","tiny":5e-324,"max":1.7976931348623157e308,"third":0.1}}]')


def chat_id(number: int) -> str:
    return f"c{number:031x}"


class _Clock:
    """time.time() of the store. It moves when told to, so that several chats share one moment."""

    def __init__(self):
        self.now = START

    def __call__(self) -> float:
        return self.now


def _text(rng: random.Random) -> str:
    text = " ".join(rng.choice(WORDS) for _ in range(rng.randint(1, 60)))
    return unicodedata.normalize("NFD", text) if rng.random() < 0.15 else text


def _write_chats(store, clock: _Clock, brains: Path) -> None:
    rng = random.Random(3)
    default, other = str(brains / golden_data.DEFAULT_BRAIN), str(brains / OTHER_BRAIN)
    spellings = ("brain", "brain", default, default.replace("\\", "/"), other, str(brains / "đã xoá"), "")
    projects = [store.create_project(name, brain=default) for name in ("Dự án A", "Dự án B")]
    for number in range(CHATS):
        clock.now += rng.choice((0, 0, 0.25, 1, 60.125))
        chat = store.create_session(brain=spellings[number % len(spellings)], engine="cli", session_id=chat_id(number),
                                    channel=CHANNELS[rng.randrange(len(CHANNELS))],
                                    title=None if number % 11 == 0 else f"Chat {number} {rng.choice(WORDS)}")
        for turn in range(rng.randint(0, 5)):
            clock.now += rng.choice((0, 0.001))
            store.append_message(chat, "user" if turn % 2 == 0 else "assistant", _text(rng))
        if number % 9 == 0:
            store.set_pinned(chat, True)
        if number % 7 == 0:
            store.archive(chat, True)
        if number % 5 == 0:
            store.set_project(chat, projects[number % 2])
        if number % 3 == 0:
            store.mark_read(chat)
    store.set_pin_order([chat_id(27), chat_id(9), "no-such-chat", chat_id(72)])


def _write_special_chats(store, clock: _Clock) -> None:
    for chat, channel in ((LONG, "web"), (TOOLS, "web"), (BAD_NUMBER, "web"), (BAD_TEXT, "web"),
                          (REACTIONS, AGENT_CHANNEL), (ODD_TIMES, "web")):
        clock.now += 1
        store.create_session(brain="brain", engine="cli", session_id=chat, channel=channel, title=f"Special {chat}")
    for number in range(230):     # more than one page, and runs of messages at the same moment
        clock.now += number % 3
        store.append_message(LONG, "assistant" if number % 2 else "user", f"tin {number} đơn hàng " + "dài " * (number % 40),
                             tool_calls=[{"name": "Read", "input": {"path": "a.md"}}] if number % 7 == 1 else None,
                             visual_content=f"<b>{number}</b>" if number % 10 == 1 else None)
    for text in (LINE_SEPARATORS, "", None, "x" * 70_000 + " đuôi"):
        store.append_message(TOOLS, "assistant", text, tool_calls=[{"name": "Bash"}])
        store.append_message(BAD_NUMBER, "assistant", text)
        store.append_message(BAD_TEXT, "assistant", text)
    asked = [store.append_message(REACTIONS, "user", f"hỏi {n}") for n in range(3)]
    answers = [store.append_message(REACTIONS, "assistant", f"đáp {n}") for n in range(4)]
    done = {"agent_key": "viet-email", "effect_state": "done"}     # already handled: a server start leaves it alone
    store.set_dm_reaction(REACTIONS, answers[0], value="love", reasons=["on_point", "too_long"], comment="Tốt <b>",
                          nonce="n1", seen_sha="khac", **done)
    store.set_dm_reaction(REACTIONS, answers[1], value=None, reasons=["missing"], axis="should_silent", nonce="n2", **done)
    store.set_dm_reaction(REACTIONS, answers[2], value="haha", nonce="n3", **done)
    store.set_dm_reaction(REACTIONS, answers[2], value=None, nonce="n4", **done)
    store.set_dm_reaction(REACTIONS, asked[0], value="wow", nonce="n5", reactor="agent:viet-email", source_kind="member",
                          effect_state="done")
    for message in (answers[3], answers[1]):
        store.set_message_pinned(REACTIONS, message, True)


def _bend_rows(path: Path) -> None:
    """What the store does not write today but reads: older rows, broken JSON, a column of a later version."""
    db = sqlite3.connect(path)
    with db:
        db.execute("ALTER TABLE sessions ADD COLUMN later_version TEXT")
        db.execute("UPDATE sessions SET later_version = 'có' WHERE rowid % 2 = 0")
        set_tools = "UPDATE messages SET tool_calls_json = ? WHERE id = (SELECT MIN(id) + ? FROM messages WHERE session_id = ?)"
        db.execute(set_tools, (TRICKY_JSON, 0, TOOLS))
        db.execute(set_tools, ("{broken", 1, TOOLS))
        db.execute(set_tools, ("null", 2, TOOLS))
        db.execute(set_tools, ('[{"n": NaN}]', 0, BAD_NUMBER))
        db.execute(set_tools, ('["\\ud83d"]', 0, BAD_TEXT))
        db.executemany("INSERT INTO messages (session_id, role, content, ts) VALUES (?, ?, ?, ?)", [
            (ODD_TIMES, role, f"{role} {ts}", ts) for role in ("user", "assistant", "system", "")
            for ts in (0.0, 1.0, 1e16, 1.5e-7, 123456789.123456789, -1.0, 1e22)])
        db.execute("UPDATE sessions SET updated_at = 1e16, created_at = 0.0001, msg_count = -1 WHERE id = ?", (ODD_TIMES,))
        db.execute("INSERT INTO voice_receipts (session_id, utterance_id, message_id, response_policy, answer_requested) "
                   "SELECT session_id, 'câu \"1\"', MIN(id), 'ack_only', 1 FROM messages WHERE session_id = ?", (LONG,))
        db.execute("INSERT INTO cloud_bindings (sid, binding_id, owner, brain, revision, locked_at, effective_target) "
                   "VALUES (?, 'b1', 'owner', 'brain', 1, 1.0, 'cloud')", (TOOLS,))
    db.close()


def _write_store(root: Path) -> None:
    os.environ.update(harness.build_env(root, port=0))
    sys.path.insert(0, str(harness.SERVER_DIR))
    import chatbot_store
    import sessions

    clock = _Clock()
    brains = root / "brains"
    with mock.patch("time.time", clock):
        store = sessions.SessionStore(root / "state" / "conversations.db")
        _write_chats(store, clock, brains)
        _write_special_chats(store, clock)
        store.close()
        for name, brain in (("Chăm sóc", str(brains / golden_data.DEFAULT_BRAIN)), ("Bot khác", str(brains / OTHER_BRAIN))):
            made, why = chatbot_store.create_bot({"name": name, "agent_slug": "viet-email", "brain": brain})   # stays off
            assert made, why
    _bend_rows(root / "state" / "conversations.db")


# Contents that a careless port reads differently. Every one is looked for by test_read_parity.CONTENT_QUERIES.
HARD_NOTES = {
    "01 - Dự án/CRLF.md": "Đầu\r\nKhách mua hàng\r\n[[Khách hàng]]\r\nkim đáy bể\r\n",
    "01 - Dự án/CR.md": "một\rhai\rkim đáy bể\r[[crlf]]",
    "01 - Dự án/BOM.md": "\ufeffkim đáy bể [[CRLF]] [[Phễu bán hàng#Mục|tên]]",
    "02. Ghi chép/Gấp chữ.md": "İİİİ ẞẞ ŒΣς kim đáy bể sau chữ đổi độ dài [[İstanbul]] [[istanbul]]",
    "02. Ghi chép/İstanbul.md": "[[Gấp chữ]] [[Straße]]",
    "02. Ghi chép/Straße.md": "[[STRASSE]] [[straße]] [[İSTANBUL]]",
    "02. Ghi chép/" + unicodedata.normalize("NFD", "Dựng tổ hợp") + ".md": unicodedata.normalize("NFD", "kim đáy bể [[Đường]]"),
    "02. Ghi chép/Đường.md": "[[Dựng tổ hợp]] [[" + unicodedata.normalize("NFD", "Dựng tổ hợp") + "]] [[đường]]",
    "03_Khối mã/Mã.md": "```\n[[CRLF]]\n```\n~~~\n[[BOM]]\n~~~\n`[[CR]]` [[Đường]]\n``` chưa đóng [[Straße]]",
    "03_Khối mã/Nhiều dòng.md": "[[Đường\n]] [[a/b/Mã]] [[Mã|]] [[Mã#]] [[|Mã]] [[#Mã]] [[ ]] [[Mã]] ![[Mã]] [[[Mã]]] [[Mã]",
    "03_Khối mã/Mã.txt": "không phải ghi chú, kim đáy bể",
    "Trùng/Mã.md": "tên trùng, bản sau bị bỏ [[CRLF]]",
    "Trùng/mã con/MÃ.md": "trùng khi viết thường [[BOM]]",
    "kim đáy bể.md": "tên khớp, nội dung không",
    "kim đáy bể 2.md": "kim đáy bể khớp cả hai",
    "Bảng giá/bang-gia-dich-vu.md": "không dấu trong tên",
    "Bảng giá/Dịch vụ & giá 'mới' 100%.md": "đầu dòng" + " x" * 60 + " kim đáy bể " + "y " * 90,
    "Bảng giá/chữ hoa.MD": "kim đáy bể trong đuôi viết hoa",
    "Bảng giá/số liệu.csv": "a,b\nkim đáy bể,1\n",
    "Bảng giá/ảnh.png": "kim đáy bể trong tệp không phải chữ",
    "Bảng giá/a.b.c.json": '{"kim đáy bể": 1}',
    "Bảng giá/.env": "kim đáy bể=1",
    "Bảng giá/không đuôi": "kim đáy bể",
    "Bảng giá/tab\u00a0cứng.txt": "kim\u00a0đáy bể và kim đáy bể",
    ".ẩn.md": "kim đáy bể [[CRLF]]",
    ".obsidian/kim đáy bể.md": "x",
    "node_modules/kim đáy bể.md": "[[CRLF]]",
    "__pycache__/kim đáy bể.md": "x",
    "🙂/🙂 cười.md": "🙂🙂 kim đáy bể 🙂 [[Đường]]",
    "Rỗng.md": "",
    "Tách dòng.md": "a\u2028b\x0b\x0c\x85kim đáy bể\u2029[[CR]]",
    "Tự nối.md": "[[Tự nối]] [[Tự nối]]",
    "Sâu/a/b/c/d/e/f/g/Đáy.md": "[[Mã]] kim đáy bể",
}
RAW_NOTES = {
    "Byte lạ/Không phải UTF-8.md": b"\xff\xfe kim \x80 \xc4\x91\xc3\xa1y b\xe1\xbb\x83 kim \xc4\x91\xc3\xa1y b\xe1\xbb\x83 [[CR\xffLF]] [[CRLF]]",
    "Byte lạ/Có số 0.md": b"a\x00b kim \xc4\x91\xc3\xa1y b\xe1\xbb\x83 [[CR]]\x00",
    "Byte lạ/Vừa đủ.txt": "kim đáy bể ".encode() + b"z" * (1_000_000 - len("kim đáy bể ".encode())),
    "Byte lạ/Quá cỡ.txt": "kim đáy bể ".encode() + b"z" * 1_000_000,
    "Byte lạ/Quá cỡ.md": b"[[CRLF]] " + b"z" * 1_000_000,
}

# Names Windows refuses. A backslash in a name comes out as "/".
if os.name != "nt":
    RAW_NOTES |= {"Tên lạ/<b>\"kim đáy bể\"?.md": b"[[CRLF]]", "Tên lạ/a\\kim đáy bể.md": b"[[CR]]",
                  "Tên lạ/xuống\ndòng: kim đáy bể.md": b""}


def _write_note(path: Path, content: bytes, number: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    # The graph shows and sorts by the older of birth and change: ties, the first second of 1970, and the future.
    moment = 4_102_444_800 if number % 50 == 7 else 1 if number % 50 == 8 else 1_700_000_000 + number % 40
    os.utime(path, ns=(moment * 10**9 + 123_456_700, moment * 10**9 + 123_456_700))


def _write_brains(root: Path) -> None:
    rng = random.Random(4)
    default = root / "brains" / golden_data.DEFAULT_BRAIN
    hard = {name: text.encode("utf-8") for name, text in HARD_NOTES.items()} | RAW_NOTES
    for number, (name, content) in enumerate(hard.items()):
        _write_note(default / name, content, number)
    for number in range(160):
        links = "\n".join(f"- [[Ghi chú {rng.randrange(200)}]]" for _ in range(rng.randrange(4)))
        text = f"# Ghi chú {number}\n{_text(rng)}\n{links}\n"
        _write_note(default / f"{number % 12:02d} - Nhóm {number % 12}" / f"Ghi chú {number}.md", text.encode(), number)
    (default / "Trống" / "rỗng kim đáy bể").mkdir(parents=True)
    other = root / "brains" / OTHER_BRAIN
    for name in ("Một", "Hai", "kim đáy bể"):
        _write_note(other / "Nhóm" / f"{name}.md", "Không nối với ai, kim đáy bể".encode(), 1)
    # Only the default brain has a Javis folder: half a minute after its start the server would write an index into the
    # others, in the middle of the comparison.
    (default / "Javis" / "brain.json").write_text(json.dumps({"name": "Nhãn <riêng>"}), encoding="utf-8")
    for number in range(NOTES_IN_BIG_BRAIN):
        links = "".join(f"[[n{rng.randrange(NOTES_IN_BIG_BRAIN)}]]" for _ in range(rng.randrange(3)))
        _write_note(root / "brains" / BIG_BRAIN / f"g{number % 7}" / f"n{number}.md", links.encode(), number)
    for name, text in (("Mã.md", "[[Kho]] [[CRLF]]"), ("Kho.md", "[[Mã]] kim đáy bể"), ("con/Đường.md", "")):
        _write_note(root / "vault" / name, text.encode(), 2)
        _write_note(root / "outside" / name, text.encode(), 2)
    link_folder(default / "Liên kết ra ngoài", root / "outside")
    if os.name != "nt":   # os.walk goes through a junction, though not through a symbolic link: a loop has no end there
        link_folder(default / "Trùng" / "vòng", default)
    link_folder(root / "brains" / LINKED_BRAIN, root / "outside")


def link_folder(link: Path, target: Path) -> None:
    """A folder link. On Windows a junction, which needs no right that a normal account lacks."""
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    _write_brains(folder)
    _write_store(folder)
