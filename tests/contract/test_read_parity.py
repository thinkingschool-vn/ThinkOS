"""The read routes that move to Rust answer what Python answers (docs/dev/rust/dot-3-dac-ta.md, section 7).

Python always runs alone first. The server THINKOS_CONTRACT_SERVER_CMD names then runs at the same absolute path on a
copy of the same state, because answers hold absolute paths. Without the variable the comparison is skipped and the
other tests run against Python.
"""
from __future__ import annotations

import collections
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path
from urllib.parse import quote

import pytest

import golden_data
import parity_data as data
import parity_requests
from harness import ServerProcess, build_env, neighbour_can_call, python_command, remove_root, temp_root
from parity import Ask, Peer, ask_all, changed, comparable, difference, differences, quiet_tree, tree

OTHER = os.environ.get("THINKOS_CONTRACT_SERVER_CMD", "").strip()
pytestmark = pytest.mark.skipif(bool(os.environ.get("THINKOS_CONTRACT_BASE_URL", "").strip()),
                                reason="starts servers on data of its own: use THINKOS_CONTRACT_SERVER_CMD")
HERE = Path(__file__).resolve().parent
WRITE_SECONDS = 3
# What the Python server writes by itself, at times that have nothing to do with a request.
OWN_CLOCK = {f"state/{name}" for name in (
    "loop_beat.json", "connect_smoke.json", "engine_down_notified.json", "inbox.json", "notify_policy.json", "learn_config.json",
    "scorecard.sqlite3", "scorecard.sqlite3-wal", "machine-resources.sqlite3", "machine-resources.sqlite3-wal", "push_policy.json")}


def _q(value) -> str:
    return quote(str(value), safe="")


# ---- the comparison itself, without a server

ANSWER = (200, (("content-type", "application/json"), ("etag", "the same")), b'{"a":1.0,"b":"\xc4\x91"}')


@pytest.mark.parametrize("ours, word", [
    ((500, *ANSWER[1:]), "status 500 instead of 200"),
    ((200, ANSWER[1][:1], ANSWER[2]), "etag"),
    ((200, (*ANSWER[1], ("set-cookie", "a=b")), ANSWER[2]), "set-cookie"),
    ((*ANSWER[:2], b'{"a":1,"b":"\xc4\x91"}'), "byte 6"),
    ((*ANSWER[:2], ANSWER[2] + b"\n"), "byte 18"),
])
def test_a_difference_is_seen_and_named(ours, word):
    assert difference(ANSWER, ANSWER) is None
    assert word in difference(ours, ANSWER)


def test_a_touched_file_is_seen(tmp_path):
    (tmp_path / "state").mkdir()
    for name in ("a", "b", "conversations.db"):
        (tmp_path / "state" / name).write_text("1")
    before = tree(tmp_path / "state")
    (tmp_path / "state" / "a").unlink()
    (tmp_path / "state" / "conversations.db").write_text("2")
    (tmp_path / "state" / "new").mkdir()
    assert changed(before, tree(tmp_path / "state")) == {"state/a", "state/conversations.db", "state/new"}


# ---- the data and the two runs

class World:
    """One folder with data that has settled: every server starts from the same state at the same place."""

    def __init__(self, root: Path):
        self.root, self._kept = root, root / "state-kept"
        self.state, self.brains = root / "state", root / "brains"
        self.brain = self.brains / golden_data.DEFAULT_BRAIN
        self.callers = {}

    def prepare(self) -> None:
        build_env(self.root, port=0)
        golden_data.install(self.state, self.brains)
        subprocess.run([sys.executable, str(HERE / "parity_data.py"), str(self.root)], check=True, timeout=120)
        process = ServerProcess(root=self.root, command=python_command)
        try:   # the first start brings the system skills into each brain and writes caches
            server = process.start()
            with server.client() as client:
                self.callers = _sign_in(client)
            quiet_tree(self.state, self.brains)
        finally:
            process.stop()
        shutil.copytree(self.state, self._kept)

    def reset_state(self) -> None:
        """Only the state: the brains are never written by the requests that are compared, and a copy of a note would
        have another birth time."""
        remove_root(self.state)
        shutil.copytree(self._kept, self.state)

    def everything(self) -> dict:
        return tree(self.state, self.brains)


def _sign_in(client) -> dict:
    assert client.post("/auth/login", data=golden_data.load_expected()["login"]).status_code == 200
    cookie = f"javis_session={client.cookies['javis_session']}"
    tokens = {scope: client.post("/auth/tokens", data={"name": scope, "scope": scope}).json()["token"]
              for scope in ("full", "chat", "sync")}
    bearers = {scope: {"Authorization": f"Bearer {token}"} for scope, token in tokens.items()}
    return {"owner": {"Cookie": cookie}, "owner in English": {"Cookie": f"{cookie}; javis_lang=en"}, "nobody": {},
            "old cookie": {"Cookie": "javis_session=" + "0" * 43}, **bearers,
            "wrong token": {"Authorization": "Bearer " + tokens["full"][:-4] + "0000"}}


class Run:
    """What a server answered to every request, and what changed on disk while it did."""

    def __init__(self, world: World, server):
        self.asks = parity_requests.every(world.root, neighbour_can_call(server))
        before = quiet_tree(world.state, world.brains)
        self.answers = ask_all(server.base_url, world.callers, self.asks)
        self.touched = changed(before, world.everything())


@pytest.fixture(scope="module")
def world():
    world = World(temp_root())
    try:
        world.prepare()
        yield world
    finally:
        remove_root(world.root)


@pytest.fixture(scope="module")
def python_run(world) -> Run:
    process = ServerProcess(root=world.root, command=python_command)
    try:
        return Run(world, process.start())
    finally:
        process.stop()


@pytest.fixture(scope="module")
def tested(world, python_run):
    """(process, server) of the server under test, started on the same data after Python alone has stopped."""
    world.reset_state()
    process = ServerProcess(root=world.root)
    try:
        yield process, process.start()
    finally:
        process.stop()


@pytest.fixture(scope="module")
def tested_run(world, tested) -> Run:
    return Run(world, tested[1])


@pytest.fixture
def peer(world, tested):
    with Peer(tested[1].base_url, world.callers) as peer:
        yield peer


# ---- 1. the same answers

def test_the_requests_reach_the_hard_cases(python_run):
    """Without this a change of the data could leave the comparison with nothing to compare."""
    statuses = collections.Counter(answer[0] for answer in python_run.answers)
    print(f"\n{len(python_run.asks)} requests, {dict(sorted(statuses.items()))}")
    assert len(python_run.asks) > 1500
    assert statuses[200] > 1000 and {304, 400, 401, 403, 404, 405, 422, 500} <= statuses.keys()
    bodies = {ask.target: json.loads(answer[2]) for ask, answer in zip(python_run.asks, python_run.answers)
              if ask.who == "owner" and ask.method == "GET" and answer[0] == 200}
    for route, field in (("/sessions/search?", "results"), ("/files/search?", "items"), ("/sessions?", "sessions")):
        assert sum(bool(body.get(field)) for target, body in bodies.items() if target.startswith(route)) > 40, route
    assert any(body["stats"]["trimmed"] and len(body["nodes"]) == 2000 for t, body in bodies.items() if t.startswith("/graph"))
    assert bodies["/sessions"]["archived_count"] and any(row["unread"] for row in bodies["/sessions"]["sessions"])
    assert [answer[0] for answer in python_run.answers[-3:]] == [200, 401, 401], "nine refused tokens, then the tenth"
    message = bodies[f"/sessions/{data.REACTIONS}"]["messages"]
    assert any(m.get("reaction") for m in message) and any(m.get("agent_reactions") for m in message)
    assert any(m.get("pinned") for m in message)


@pytest.mark.skipif(not OTHER, reason="needs THINKOS_CONTRACT_SERVER_CMD: compares that server with Python")
def test_every_answer_is_the_one_of_python(python_run, tested_run):
    found = differences(python_run.asks, tested_run.answers, python_run.answers)
    assert not found, f"{len(found)} of {len(python_run.asks)} answers differ\n" + "\n".join(found[:12])


# ---- 2. reads change nothing

def _in_state(name: str) -> bool:
    return name not in OWN_CLOCK and not name.endswith("-shm")     # -shm: the locks of the readers, no data


def test_reads_leave_no_trace(python_run, request):
    """Python writes a little of its own while it reads: who called, and a cache. Nobody writes more than that."""
    by_python = {name for name in python_run.touched if _in_state(name)}
    print(f"\ntouched by Python alone: {sorted(by_python)}")
    callers = {f"state/{name}" for name in (".api_tokens.json", ".sessions_meta.json", "auth_audit.jsonl", "brain_outside.jsonl")}
    new = {name for name in by_python if not name.startswith("state/cache/graph")} - callers
    assert not new, "a read of the Python server wrote something it did not write before"
    if OTHER:
        assert {name for name in request.getfixturevalue("tested_run").touched if _in_state(name)} <= by_python | callers


# ---- 3. a read sees the last write

def _say(peer: Peer, session: str, number: int, words: str = "") -> str:
    """One finished turn of an outside coding session: two messages in a chat, and no model runs. Returns the chat."""
    turn = {"id": f"{session}-{number}", "user": f"hỏi {number} {words} hết {number}", "assistant": f"đáp {number} {words} hết {number}"}
    body = json.dumps({"source": "codex", "session": session, "project": "thử", "turns": [turn]}).encode()
    answer = peer.post("/chat/external", body, "application/json")
    assert answer["saved"] == 1, answer
    return answer["id"]


def _listed(peer: Peer, chat: str, more: str = "") -> dict | None:
    rows = peer.json(f"/sessions?brain=brain&limit=500{more}")["sessions"]
    return next((row for row in rows if row["id"] == chat), None)


def _found(peer: Peer, text: str) -> list:
    return [row["session_id"] for row in peer.json(f"/sessions/search?limit=500&q={_q(text)}")["results"]]


def test_a_chat_is_read_as_it_was_just_written(peer):
    for number in range(8):
        chat = _say(peer, "tuoi", number, f"độcnhất{number}")
        messages = peer.json(f"/sessions/{chat}")["messages"]
        assert [m["role"] for m in messages] == ["user", "assistant"] * (number + 1)
        assert f"độcnhất{number}" in messages[-1]["content"]
        assert _listed(peer, chat)["msg_count"] == 2 * (number + 1)
        assert _found(peer, f"độcnhất{number}") == [chat, chat]
    first = peer.json("/sessions?brain=brain&limit=500")["sessions"]
    assert next(row["id"] for row in first if not row["pinned"] and row["id"] != data.ODD_TIMES) == chat
    answer = messages[-1]["id"]
    for title in ("Tên mới", "Tên mới hơn 🙂"):
        peer.post(f"/sessions/{chat}/rename", f"title={_q(title)}".encode())
        assert _listed(peer, chat)["title"] == title == peer.json(f"/sessions/{chat}")["title"]
    for pinned in (True, False):
        peer.post(f"/sessions/{chat}/messages/{answer}/pin", json.dumps({"pinned": pinned}).encode(), "application/json")
        assert peer.json(f"/sessions/{chat}?limit=1")["messages"][0]["pinned"] is pinned
    peer.post(f"/sessions/{chat}/messages/{answer}/reaction", b'{"value":"love","nonce":"moi"}', "application/json")
    assert peer.json(f"/sessions/{chat}?limit=1")["messages"][0]["reaction"]["value"] == "love"
    peer.post(f"/sessions/{chat}/pin", b"pinned=1")
    assert _listed(peer, chat)["pinned"] == 1
    archived = peer.json("/sessions?brain=brain")["archived_count"]
    peer.post(f"/sessions/{chat}/archive", b"archived=1")
    assert _listed(peer, chat) is None and _listed(peer, chat, "&archived=1")["archived"] is True
    assert peer.json("/sessions?brain=brain")["archived_count"] == archived + 1
    peer.post(f"/sessions/{chat}/delete", b"")
    assert peer.get(f"/sessions/{chat}").status == 404
    assert _found(peer, "độcnhất3") == [] and _listed(peer, chat, "&archived=1") is None


def _graph(peer: Peer) -> tuple:
    """(ETag, {id: path}, links) of the default brain. The ETag must stand for this answer and no other."""
    answer = peer.get("/graph?source=brain&orphans=1")
    again = peer.get("/graph?source=brain&orphans=1", **{"If-None-Match": answer.header("etag")})
    assert (again.status, again.body, again.header("etag")) == (304, b"", answer.header("etag"))
    body = json.loads(answer.plain)
    return (answer.header("etag"), {n["id"]: n["path"] for n in body["nodes"]},
            {(e["source"], e["target"]) for e in body["edges"]})


def _names(peer: Peer, text: str, mode: str) -> list:
    return [item["path"] for item in peer.json(f"/files/search?limit=200&mode={mode}&q={_q(text)}")["items"]]


def _write(peer: Peer, path: str, content: str) -> None:
    peer.post("/files/write", f"brain=brain&path={_q(path)}&content={_q(content)}".encode())


def test_a_note_is_read_as_it_was_just_written(peer, world):
    note, renamed = "Mới tạo/Cây xoài.md", "Đổi tên/Cây xoài.md"
    before, nodes, _ = _graph(peer)
    assert "cây xoài" not in nodes and _names(peer, "xoài", "all") == []
    _write(peer, note, "quả 0 [[CRLF]]")
    assert _names(peer, "cay xoai", "name") == [note] == _names(peer, "quả 0", "content")
    etag, nodes, links = _graph(peer)
    assert etag != before and nodes["cây xoài"].endswith(note) and ("cây xoài", "crlf") in links

    moment = (world.brain / note).stat().st_mtime_ns
    for number in range(1, 7):      # the same size, within the same second, and by a program Python knows nothing of
        target = ("Mã", "CR")[number % 2]
        content = f"quả {number} [[{target}]]" + " " * (3 - len(target.encode()))
        (world.brain / note).write_bytes(content.encode())
        os.utime(world.brain / note, ns=(moment + number * 1000, moment + number * 1000))
        last, etag = etag, _graph(peer)
        assert etag[0] != last and ("cây xoài", target.lower()) in etag[2], number
        etag = etag[0]
        assert _names(peer, f"quả {number}", "content") == [note] and _names(peer, f"quả {number - 1}", "content") == []

    peer.post("/files/rename", f"brain=brain&path={_q('Mới tạo')}&newname={_q('Đổi tên')}".encode())
    assert _names(peer, "cây xoài", "name") == [renamed]
    moved, nodes, _ = _graph(peer)
    assert moved != etag and nodes["cây xoài"].endswith(renamed)
    peer.post("/files/delete", f"brain=brain&path={_q(renamed)}".encode())
    assert _names(peer, "xoài", "all") == [] and "cây xoài" not in _graph(peer)[1]
    (world.brain / "Đổi tên").rmdir()
    assert _graph(peer)[0] == before, "the same notes again, so the same ETag"


# ---- 4. reads while Python writes

class Readers:
    """Ask for the same chat in several ways until told to stop, and keep the first thing that is wrong."""

    def __init__(self, base_url: str, callers: dict, chat: str):
        self._base_url, self._callers, self._chat = base_url, callers, chat
        self.said = 0          # turns the writer knows are saved
        self.done, self.wrong, self.reads = threading.Event(), [], collections.Counter()

    def _all(self, peer: Peer) -> int:
        messages = peer.json(f"/sessions/{self._chat}")["messages"]
        for at, message in enumerate(messages):
            number, start = at // 2, ("hỏi", "đáp")[at % 2]
            assert message["content"].rstrip().endswith(f"hết {number}") and f"{start} {number} " in message["content"], (at, message)
        return len(messages)

    def _last(self, peer: Peer) -> int:
        body = peer.json(f"/sessions/{self._chat}?limit=6&tools=0")
        numbers = [m["id"] for m in body["messages"]]
        assert numbers == sorted(numbers) and len(numbers) <= 6 <= max(6, body["total"])
        return body["total"]

    def _list(self, peer: Peer) -> int:
        rows = peer.json("/sessions?brain=brain&limit=500")["sessions"]
        assert len({row["id"] for row in rows}) == len(rows)
        return next(row["msg_count"] for row in rows if row["id"] == self._chat)

    def _search(self, peer: Peer) -> int:
        return len(_found(peer, "đồngthời"))

    def run(self, name: str) -> None:
        seen = 0
        try:
            with Peer(self._base_url, self._callers) as peer:
                while not self.done.is_set():
                    least = max(seen, 2 * self.said)
                    seen = getattr(self, name)(peer)
                    assert seen >= least, f"{seen} messages after {least} were saved"
                    self.reads[name] += 1
        except Exception as problem:  # noqa: BLE001 - told by the test, in its own thread
            self.wrong.append(f"{name}: {type(problem).__name__}: {problem}")
            self.done.set()


def test_reads_while_chats_are_written(peer, world, tested):
    chat = _say(peer, "dong-thoi", 0, "đồngthời")
    readers = Readers(tested[1].base_url, world.callers, chat)
    threads = [threading.Thread(target=readers.run, args=(name,)) for name in ("_all", "_last", "_list", "_search", "_all")]
    for thread in threads:
        thread.start()
    number, end = 1, time.monotonic() + WRITE_SECONDS
    try:
        while time.monotonic() < end and not readers.done.is_set():
            assert _say(peer, "dong-thoi", number, "đồngthời " + "dài " * (number * 97 % 1500)) == chat
            number += 1
            readers.said = number
            peer.post(f"/sessions/{chat}/rename", f"title=lần {number}".encode())
    finally:
        readers.done.set()
        for thread in threads:
            thread.join(60)
    print(f"\n{number} turns written, reads: {dict(readers.reads)}")
    assert not readers.wrong, readers.wrong
    assert number > 5 and min(readers.reads.values()) > 5 and len(readers.reads) == 4


# ---- 5. back to Python alone. The last test: it stops the server under test.

def test_python_alone_finds_everything(world, tested):
    process, server = tested
    with Peer(server.base_url, world.callers) as peer:
        chat = _say(peer, "quay-lai", 0, "trướckhitắt")
        peer.post(f"/sessions/{chat}/rename", f"title={_q('Trước khi tắt')}".encode())
        _write(peer, "Quay lại.md", "ghichúcuối [[Mã]]")
        targets = ("/sessions?limit=500", "/sessions?limit=500&archived=1", f"/sessions/{chat}", f"/sessions/{data.LONG}",
                   f"/sessions/search?limit=500&q={_q('trướckhitắt')}", f"/files/search?q={_q('ghichúcuối')}",
                   "/graph?source=brain&orphans=1")
        asks = [Ask(target) for target in targets]
        before = [comparable(ask, peer.ask(ask), peer) for ask in asks]
    assert _found_in(before[4], "results") == 2 and _found_in(before[5], "items") == 1
    process.stop()      # at once, with no time to tidy up: what counts is what was saved
    _check_database(world)
    alone = ServerProcess(root=world.root, command=python_command)
    try:
        after = ask_all(alone.start().base_url, world.callers, asks)
    finally:
        alone.stop()
    assert not differences(asks, after, before)


def _found_in(answer: tuple, field: str) -> int:
    return len(json.loads(answer[2])[field])


def _check_database(world: World) -> None:
    """On a copy: opening the real one would already put in order what Python has to find."""
    copy = world.root / "checked"
    copy.mkdir()
    for file in world.state.glob("conversations.db*"):
        shutil.copyfile(file, copy / file.name)
    db = sqlite3.connect(copy / "conversations.db")
    try:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        db.execute("INSERT INTO messages_fts(messages_fts) VALUES ('integrity-check')")
    finally:
        db.close()
