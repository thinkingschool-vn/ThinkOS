"""Reads that Python hands to the Rust server (dot-3-dac-ta.md, section 3): when a plan is given, and what it says.

    python tests/run.py thinkos_plans

`rust` is the app behind the bridge's key check, as thinkos_bridge.py serves it; `plain` is the app as `python main.py`
serves it. Both keep their middlewares.
"""
from _paths import ROOT  # noqa: F401

import json
import os
import re
import sys
import tempfile
from pathlib import Path

import pytest

if __name__ == "__main__":   # here: below, the folders are made and main is loaded, once per process
    sys.exit(pytest.main([__file__, "-q"]))

BASE = Path(os.path.realpath(tempfile.mkdtemp(prefix="plans-")))
os.environ.update(JAVIS_STATE_DIR=str(BASE / "state"), JAVIS_SESSIONS_DB=str(BASE / "elsewhere" / "chats.db"),
                  BRAINS_DIR=str(BASE / "brains"), OBSIDIAN_VAULT_PATH=str(BASE / "vault"), JAVIS_FILES_ROOT="brain",
                  JAVIS_ALLOWED_HOSTS="testserver")
for folder in ("state", "elsewhere", "brains", "vault", "outside"):
    (BASE / folder).mkdir()

from fastapi.testclient import TestClient  # noqa: E402

import accounts  # noqa: E402
import chatbot_store  # noqa: E402
import config as cfgmod  # noqa: E402
import graph_builder  # noqa: E402
import main  # noqa: E402
import thinkos_bridge  # noqa: E402
import thinkos_plans  # noqa: E402

KEY = "ab" * 32
PLAN_TYPE = "application/x-thinkos-plan"
CHATS = ("sessions.list", "sessions.search", "sessions.get")


class Asker:
    """Calls the app and can say which kinds of work it would do itself."""

    def __init__(self, app, private: bool):
        self.http = TestClient(app, raise_server_exceptions=False)
        self.private = {"x-thinkos-key": KEY, "x-thinkos-peer": "203.0.113.7 51234"} if private else {}

    def get(self, path, /, can=None, cookie="", headers=None, **params):
        sent = {**self.private, **({"x-thinkos-can": can} if can else {}), **(headers or {})}
        if cookie:
            sent["cookie"] = f"javis_session={cookie}"
        self.http.cookies.clear()
        return self.http.get(path, headers=sent, params={k: v for k, v in params.items() if v is not None})


@pytest.fixture(scope="module")
def data():
    """An owner, another account, a second brain with an assistant and notes, and a few chats."""
    cfg = cfgmod.read_settings()
    cfg["auth"] = {"username": "owner", **dict(zip(("password_hash", "salt"), cfgmod.hash_password("made-up-pass-1")))}
    cfgmod.write_settings(cfg)
    accounts.create("guest", "Guest", password="made-up-pass-2")
    brain = BASE / "brains" / "Bán hàng"
    (brain / "agents").mkdir(parents=True)
    (brain / "agents" / "tro-ly.md").write_text("---\nname: Trợ lý Bán\nslug: tro-ly\n---\nHi", encoding="utf-8")
    (brain / "Giá.md").write_text("Bảng giá, xem [[Khác]].", encoding="utf-8")
    (brain / "Khác.md").write_text("Khác " + "chữ " * 800, encoding="utf-8")
    store = main.get_store()
    chat = store.get_or_create(None, brain="brain", engine="t", model="t")
    store.append_message(chat, "user", "doanh thu tháng này")
    store.append_message(chat, "assistant", "một trăm " + "đồng " * 600, tool_calls=[{"name": "x"}])
    helper = store.create_session(brain=str(brain), channel="agent:tro-ly", title="Trợ lý")
    asked = store.append_message(helper, "user", "chào")
    store.append_message(helper, "assistant", "chào bạn")
    store.set_dm_reaction(helper, asked, value="like", nonce="n1", reactor="agent:k", source_kind="member",
                          effect_state="done")
    return {"owner": cfgmod.new_session(), "guest": cfgmod.new_session(user="guest"), "chat": chat, "helper": helper,
            "brain": str(brain), "default": str(main._default_brain_dir())}


@pytest.fixture(scope="module")
def rust(data):
    return Asker(thinkos_bridge.KeyGate(main.app, KEY.encode()), private=True)


@pytest.fixture(scope="module")
def plain(data):
    return Asker(main.app, private=False)


def plan_of(answer, kind) -> dict:
    assert answer.status_code == 200 and answer.headers["content-type"] == PLAN_TYPE, answer.text
    assert answer.headers["x-thinkos-plan"] == kind
    said = answer.json()
    assert said.pop("kind") == kind
    assert_shape(kind, said)
    return said


def is_plan(answer) -> bool:
    return "x-thinkos-plan" in answer.headers or PLAN_TYPE in answer.headers.get("content-type", "")


def rust_structs() -> dict:
    """{kind: {field: type}} as plan.rs has them, so that the two sides cannot drift apart unseen."""
    source = (ROOT / "rust" / "crates" / "thinkos-types" / "src" / "plan.rs").read_text(encoding="utf-8")
    kinds = dict(re.findall(r'#\[serde\(rename = "([a-z.]+)"\)\]\s+\w+\((\w+)\)', source))
    bodies = dict(re.findall(r"pub struct (\w+) \{(.*?)\n\}", source, re.S))
    return {kind: dict(re.findall(r"pub (\w+): ([^\n]+),", bodies[name])) for kind, name in kinds.items()}


def fits(value, rust_type: str) -> bool:
    if rust_type.startswith("Option<"):
        return value is None or fits(value, rust_type[7:-1])
    if rust_type.startswith("Vec<"):
        return isinstance(value, list) and all(fits(one, rust_type[4:-1]) for one in value)
    if rust_type == "SearchMode":
        return value in ("name", "content", "all")
    if rust_type == "usize":
        return type(value) is int and 0 <= value < 2 ** 64
    return type(value) is {"String": str, "i64": int, "bool": bool}[rust_type]


def assert_shape(kind, said):
    fields = rust_structs()[kind]
    assert set(said) == set(fields)
    assert not [name for name, value in said.items() if not fits(value, fields[name])], said


# ---- what the plans say ----

def test_the_kinds_are_the_ones_of_the_rust_types():
    assert set(rust_structs()) == thinkos_plans.KINDS


def test_sessions_list(rust, data):
    ask = lambda **q: plan_of(rust.get("/sessions", "sessions.list", data["owner"], **q), "sessions.list")  # noqa: E731
    db = str(BASE / "elsewhere" / "chats.db")
    assert ask() == {"db": db, "limit": 50, "brain": None, "project": None, "channel": None, "also_channels": [],
                     "archived_only": False, "unread_first": False}
    assert ask(brain="brain", limit=-1, project="none", archived=1, unread_first=1) == {
        "db": db, "limit": -1, "brain": ["brain", data["default"]], "project": "none", "channel": None,
        "also_channels": [], "archived_only": True, "unread_first": True}
    assert ask(brain=data["brain"])["brain"] == main._brain_keys(data["brain"])
    assert os.path.isabs(db) and os.path.samefile(db, main.get_store().db_path)


def test_the_bots_of_an_assistant_are_worked_out_here(rust, data, monkeypatch):
    monkeypatch.setattr(chatbot_store, "list_bots", lambda: [
        {"id": "b1", "slug": "shop", "brain": data["brain"], "agent": {"slug": "tro-ly"}},
        {"id": "b2", "slug": "other", "brain": "brain", "agent": {"slug": "tro-ly"}}])
    query = {"brain": data["brain"], "channel": "agent:tro-ly"}
    expected = [f"{c}@tro-ly" for c in main.OWNER_TURN_CHANNELS] + ["bot:shop"]
    for path, kind, extra in (("/sessions", "sessions.list", {}), ("/sessions/search", "sessions.search", {"q": "a"})):
        with_bots = plan_of(rust.get(path, kind, data["owner"], bots=1, **query, **extra), kind)
        assert (with_bots["channel"], with_bots["also_channels"]) == ("agent:tro-ly", expected)
        assert plan_of(rust.get(path, kind, data["owner"], **query, **extra), kind)["also_channels"] == []


def test_sessions_search(rust, data):
    got = plan_of(rust.get("/sessions/search", "sessions.search", data["owner"], q="  doanh thu\u2003", brain="brain"),
                  "sessions.search")
    assert got == {"db": str(BASE / "elsewhere" / "chats.db"), "query": "doanh thu", "limit": 30,
                   "brain": ["brain", data["default"]], "channel": None, "also_channels": []}


def test_sessions_get(rust, data):
    ask = lambda sid, **q: plan_of(  # noqa: E731
        rust.get(f"/sessions/{sid}", "sessions.get", data["owner"], **q), "sessions.get")
    assert ask(data["chat"]) == {
        "db": str(BASE / "elsewhere" / "chats.db"), "session_id": data["chat"], "limit": 0, "tools": True,
        "brain_ui": "brain", "brain_name": Path(data["default"]).name, "agent_name": "?"}
    helper = ask(data["helper"], limit=60, tools=0)
    assert (helper["limit"], helper["tools"], helper["agent_name"]) == (60, False, "Trợ lý Bán")
    assert (helper["brain_ui"], helper["brain_name"]) == (f"path:{data['brain']}", "Bán hàng")


def test_the_last_few_messages_are_not_worth_a_plan(rust, data):
    for limit, planned in ((1, False), (30, False), (50, False), (51, True), (0, True), (-1, True)):
        answer = rust.get(f"/sessions/{data['chat']}", "sessions.get", data["owner"], limit=limit)
        assert answer.status_code == 200
        assert (answer.headers.get("x-thinkos-plan") == "sessions.get") is planned, limit


def test_sessions_get_says_what_the_full_answer_says(rust, plain, data):
    for sid in (data["chat"], data["helper"]):
        said = plan_of(rust.get(f"/sessions/{sid}", "sessions.get", data["owner"]), "sessions.get")
        full = plain.get(f"/sessions/{sid}", cookie=data["owner"]).json()
        assert (said["brain_ui"], said["brain_name"]) == (full["brain_ui"], full["brain_name"])
        assert list(full)[-3:] == ["messages", "brain_ui", "brain_name"]
        names = {one["name"] for m in full["messages"] for one in m.get("agent_reactions", [])}
        assert names == ({said["agent_name"]} if sid == data["helper"] else set())


def test_a_chat_without_a_brain_leaves_both_names_out(rust, plain, data):
    store = main.get_store()
    sid = store.create_session(brain="brain")
    store._write(lambda conn: conn.execute("UPDATE sessions SET brain = '' WHERE id = ?", (sid,)))
    said = plan_of(rust.get(f"/sessions/{sid}", "sessions.get", data["owner"]), "sessions.get")
    assert said["brain_ui"] is None and said["brain_name"] is None
    assert not {"brain_ui", "brain_name"} & set(plain.get(f"/sessions/{sid}", cookie=data["owner"]).json())
    store.delete(sid)


def test_a_plan_makes_no_agents_folder(rust, data):
    bare = BASE / "brains" / "Bare"
    bare.mkdir()
    sid = main.get_store().create_session(brain=str(bare), channel="agent:nobody")
    assert plan_of(rust.get(f"/sessions/{sid}", "sessions.get", data["owner"]), "sessions.get")["agent_name"] == "?"
    assert not list(bare.iterdir())


def test_files_search(rust, data, monkeypatch):
    ask = lambda **q: plan_of(rust.get("/files/search", "files.search", data["owner"], **q), "files.search")  # noqa: E731
    assert ask(q=" Giá ", brain=data["brain"]) == {
        "root": data["brain"], "ceiling": data["brain"], "q": "Giá", "limit": 50, "mode": "all", "include_dirs": False,
        "only_dirs": False}
    odd = ask(q="x", limit=9999, mode=" NAME ", include_dirs="true", only_dirs="1")
    assert (odd["root"], odd["limit"], odd["mode"]) == (data["default"], 200, "name")
    assert odd["include_dirs"] is True and odd["only_dirs"] is True
    assert ask(q="x", limit=-3, mode="regex")["limit"] == 1 and ask(q="x", mode="regex")["mode"] == "all"
    monkeypatch.setenv("JAVIS_FILES_ROOT", "drive")
    assert ask(q="x", brain=data["brain"])["ceiling"] == Path(data["brain"]).anchor


def test_graph(rust, data):
    ask = lambda **q: rust.get("/graph", "graph", data["owner"], **q)  # noqa: E731
    limits = {"max_files": graph_builder.SCAN_MAX, "max_nodes": graph_builder.DRAW_MAX}
    assert plan_of(ask(), "graph") == {"roots": [data["default"], str(BASE / "vault")], "orphans": False, **limits}
    assert plan_of(ask(path=data["brain"], orphans=1), "graph") == {"roots": [data["brain"]], "orphans": True, **limits}
    assert ask().headers["cache-control"] == "no-cache" and "etag" not in ask().headers
    # What the browser already has is for the server that knows the ETag to compare.
    assert is_plan(rust.get("/graph", "graph", data["owner"], headers={"if-none-match": '"g-1"'}))


# ---- when there is no plan ----

def requests(data):
    return [("sessions.list", "/sessions", {"brain": "brain"}), ("sessions.search", "/sessions/search", {"q": "doanh"}),
            ("sessions.get", f"/sessions/{data['chat']}", {}), ("sessions.get", f"/sessions/{data['helper']}", {"limit": 60}),
            ("files.search", "/files/search", {"q": "gia", "brain": data["brain"]}),
            ("graph", "/graph", {"path": data["brain"]})]


def same(left, right):
    drop = ("server-timing", "date")
    keep = lambda answer: [(k, v) for k, v in answer.headers.multi_items() if k not in drop]  # noqa: E731
    assert (left.status_code, left.content, keep(left)) == (right.status_code, right.content, keep(right))


def test_without_the_offer_nothing_changes(rust, plain, data):
    for kind, path, query in requests(data):
        full = plain.get(path, cookie=data["owner"], **query)
        assert full.status_code == 200 and not is_plan(full) and full.json()
        same(rust.get(path, None, data["owner"], **query), full)
        for other in ("graph" if kind != "graph" else "sessions.list", "files.write", kind.upper(), f"{kind}, {kind}"):
            same(rust.get(path, other, data["owner"], **query), full)


def test_from_outside_the_header_does_nothing(plain, data):
    for kind, path, query in requests(data):
        full = plain.get(path, cookie=data["owner"], **query)
        same(plain.get(path, kind, data["owner"], **query), full)


def test_without_the_key_nobody_gets_anything(data):
    stranger = Asker(thinkos_bridge.KeyGate(main.app, KEY.encode()), private=False)
    for kind, path, query in requests(data):
        assert stranger.get(path, kind, data["owner"], **query).status_code == 403


def test_a_refusal_is_never_a_plan(rust, plain, data):
    token = lambda scope: {"authorization": "Bearer " + cfgmod.create_api_token(scope, scope)["token"]}  # noqa: E731
    chat, sync = token("chat"), token("sync")
    for kind, path, query in requests(data):
        for status, cookie, headers in ((401, "", None), (401, "wrong", None), (403, data["guest"], None),
                                        (401, "", sync), (200 if kind in CHATS else 401, "", chat)):
            got = rust.get(path, kind, cookie, headers, **query)
            assert got.status_code == status and is_plan(got) == (status == 200), (kind, status, got.text)
            if status != 200:
                same(got, plain.get(path, None, cookie, headers, **query))


def test_bad_parameters_are_answered_here(rust, plain, data):
    cases = [
        (400, "sessions.list", "/sessions", {"brain": str(BASE / "outside")}),
        (400, "sessions.search", "/sessions/search", {"q": "a", "brain": str(BASE / "outside")}),
        (400, "files.search", "/files/search", {"q": "a", "brain": str(BASE / "outside")}),
        (400, "graph", "/graph", {"path": str(BASE / "outside")}),
        (422, "sessions.list", "/sessions", {"limit": "many"}), (422, "sessions.search", "/sessions/search", {}),
        (422, "sessions.get", f"/sessions/{data['chat']}", {"limit": "x"}),
        (422, "files.search", "/files/search", {"q": "a", "only_dirs": "perhaps"}),
        (422, "graph", "/graph", {"orphans": "x"}), (404, "sessions.get", "/sessions/not-a-chat", {}),
        (200, "sessions.search", "/sessions/search", {"q": " \t"}), (200, "files.search", "/files/search", {"q": "  "}),
    ]
    for status, kind, path, query in cases:
        got = rust.get(path, kind, data["owner"], **query)
        assert got.status_code == status and not is_plan(got), (path, query, got.text)
        same(got, plain.get(path, None, data["owner"], **query))


def test_a_number_rust_cannot_hold_is_left_to_python(rust, plain, data):
    query = {"limit": 2 ** 63}
    for kind, path in (("sessions.list", "/sessions"), ("sessions.get", f"/sessions/{data['chat']}")):
        same(rust.get(path, kind, data["owner"], **query), plain.get(path, None, data["owner"], **query))
    assert plan_of(rust.get("/sessions", "sessions.list", data["owner"], limit=2 ** 63 - 1), "sessions.list")


@pytest.mark.parametrize("name, value", [("_wal", False), ("_fts_enabled", False)])
def test_a_store_only_python_can_read(rust, plain, data, monkeypatch, name, value):
    monkeypatch.setattr(main.get_store(), name, value)
    for kind, path, query in requests(data):
        got = rust.get(path, kind, data["owner"], **query)
        assert is_plan(got) == (kind not in CHATS)
        if kind in CHATS:
            same(got, plain.get(path, None, data["owner"], **query))


def test_emoji_that_cannot_be_read_leave_the_answer_to_python(rust, plain, data, monkeypatch):
    def broken(_sid):
        raise RuntimeError("made up")
    monkeypatch.setattr(main.get_store(), "has_agent_reactions", broken)
    path = f"/sessions/{data['chat']}"
    same(rust.get(path, "sessions.get", data["owner"]), plain.get(path, None, data["owner"]))


class Asked:
    scope = {thinkos_plans.SCOPE_KEY: "graph"}


@pytest.mark.parametrize("root", ["notes", "../notes", os.path.join(BASE, "..", "x"), os.path.join(BASE, ".."),
                                  BASE.anchor])
def test_an_odd_graph_folder_is_left_to_python(root):
    assert thinkos_plans.graph(Asked, [str(BASE), root], False, 1, 1) is None


def test_an_empty_graph_folder_is_skipped():
    said = json.loads(thinkos_plans.graph(Asked, ["", None, str(BASE)], False, 1, 1).body)
    assert said["roots"] == [str(BASE)]


def test_text_that_is_not_unicode_is_left_to_python():
    assert thinkos_plans.graph(Asked, [str(BASE / "a\udcff")], False, 1, 1) is None


def test_a_store_opened_by_a_relative_path_keeps_its_real_one(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    store = main.sessions.SessionStore(Path("chats.db"))
    monkeypatch.chdir(BASE)
    assert os.path.samefile(store.shared_path(), tmp_path / "chats.db")
    store.close()
    assert store.shared_path() is None


# ---- around the plan ----

def test_the_middlewares_still_add_their_headers(rust, data, monkeypatch):
    monkeypatch.setattr(cfgmod, "renew_session", lambda token: True)
    for kind, path, query in requests(data):
        got = rust.get(path, kind, data["owner"], headers={"accept-encoding": "gzip"}, **query)
        assert is_plan(got)
        assert got.headers["set-cookie"].startswith("javis_session=")
        assert "noindex" in got.headers["x-robots-tag"] and got.headers["server-timing"].startswith("app;dur=")


def test_a_plan_is_not_compressed(rust, data):
    query = {"q": "chữ " * 1000, "headers": {"accept-encoding": "gzip"}}
    got = rust.get("/files/search", "files.search", data["owner"], **query)
    assert is_plan(got) and "content-encoding" not in got.headers and "vary" not in got.headers
    assert int(got.headers["content-length"]) == len(got.content) > 1400


@pytest.mark.parametrize("kind", ["sessions.list", "sessions.get", "graph"])
def test_a_batch_never_sees_a_plan(rust, plain, data, kind):
    paths = [f"/sessions/{data['chat']}", "/sessions?brain=brain", "/graph?source=brain"]

    def events(asker, **extra):
        asker.http.cookies.clear()
        got = asker.http.post("/batch", json={"paths": paths}, headers={
            **asker.private, "cookie": f"javis_session={data['owner']}", "origin": "http://testserver", **extra})
        assert got.status_code == 200, got.text
        return sorted(line for line in got.text.split("\n\n") if line)
    offered = events(rust, **{"x-thinkos-can": kind})
    assert len(offered) == len(paths) and "x-thinkos-plan" not in "".join(offered)
    assert offered == events(plain)
