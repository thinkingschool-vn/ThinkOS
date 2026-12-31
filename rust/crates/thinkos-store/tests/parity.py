"""Parity of thinkos-store with the Python server, byte for byte.

Builds chat databases with the real SessionStore, answers the same calls twice (the real route handlers of
server/main.py served by FastAPI, and the `store_parity` example of this crate) and compares the bodies.

    cargo build -p thinkos-store --example store_parity
    python rust/crates/thinkos-store/tests/parity.py [path of the example binary] [--seed N]

Works in a temporary folder; touches no server and no real data.
"""
import ast
import json
import os
import random
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
ARGS = sys.argv[1:]
SEED = int(ARGS.pop(ARGS.index("--seed") + 1)) if "--seed" in ARGS else 7
if "--seed" in ARGS:
    ARGS.remove("--seed")
BINARY = Path(ARGS[0]) if ARGS else Path(os.environ.get("CARGO_TARGET_DIR", REPO / "rust" / "target")) \
    / "debug" / "examples" / ("store_parity.exe" if os.name == "nt" else "store_parity")

TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["JAVIS_STATE_DIR"] = TMP.name
os.environ.pop("JAVIS_SESSIONS_DB", None)
sys.path.insert(0, str(REPO / "server"))

import sessions  # noqa: E402
import reaction_values  # noqa: E402
import thinkos_plans  # noqa: E402
from fastapi import FastAPI, Query, Request  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

RNG = random.Random(SEED)
CTX = {}
HANDLERS = ("sessions_list", "sessions_search", "sessions_get", "_gan_reaction", "_dm_agent_reactions_view",
            "_dm_chat_agent_name", "_dm_planned_agent_name")


class _Stub:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def real_app():
    """The handlers of server/main.py, taken from its source; only what they ask of the rest of the server is faked."""
    source = (REPO / "server" / "main.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in HANDLERS]
    assert len(body) == len(HANDLERS), "a handler was renamed"
    app = FastAPI()
    space = {
        "app": app, "Query": Query, "Request": Request, "thinkos_plans": thinkos_plans, "JSONResponse": JSONResponse, "sys": sys, "reaction_values": reaction_values,
        "get_store": lambda: CTX["store"],
        "_brain_keys": lambda brain: CTX["brain"],
        "_agent_history_channels": lambda brain, channel: CTX["also"],
        "_brain_ui_value": lambda brain: CTX["brain_ui"],
        "_brain_root": lambda brain: brain,
        "brain_label": _Stub(display=lambda root: CTX["brain_name"]),
        "workflow_chat": _Stub(persona_cua_phien=lambda s: ("agent", "x") if CTX["agent_name"] else None),
        "_dm_agent_name": lambda brain, slug: CTX["agent_name"],
    }
    exec(compile(ast.Module(body=body, type_ignores=[]), "main.py", "exec"), space)
    return TestClient(app, raise_server_exceptions=False)


# Entered once: otherwise every request makes an event loop of its own, which can hang on Windows.
CLIENT = real_app().__enter__()

# ── made-up data ──
WORDS = ("đơn hàng doanh thu tháng khách tồn kho báo cáo tiếng Việt học viên lớp kế hoạch quảng cáo chi phí "
         "lịch hẹn note plan sales review team export foo-bar a_b 100% C:\\temp \"quoted\" emoji 🙂 NEAR OR AND").split()
BRAINS = ["brain", "D:/brains/core", "d:\\brains\\core", "other"]
CHANNELS = ["web", "web", "web", "dashboard", "telegram", "zalo@sale", "agent:sale", "agent:kiểm-chứng", "workflow:w1",
            "coding:r", "bot:shop", "Bot:Upper", "bot;x", "team:t1", "teammate:t1:a", "inbox@shop",
            "member-agent:u1:sale", "cli", "agenda", "zzz"]


def text(n=None):
    words = " ".join(RNG.choice(WORDS) for _ in range(n or RNG.randint(1, 40)))
    return unicodedata.normalize("NFD", words) if RNG.random() < 0.15 else words


ODD_TOOL_CALLS = [
    "", "{broken", "[1,]", "null", "0", "false", "[]", "{}", '"text"', '{"b":1,"a":2,"b":3}',
    '[{"big":123456789012345678901234567890,"neg":-98765432109876543210,"i64":9223372036854775807}]',
    '[1.0, 1e16, 1E-7, 0.0001, -0.0, -0, 100.50, 1.7976931348623157e308, 5e-324, 123456789.12345678]',
    ' \t\n[ { "a" : [ ] , "b" : { } } ] \r\n', r'["\ud83d\ude00", "\u0000", "\u001f\u007f", "\/", "\u2028"]',
    r'["\ud800"]', r'{"k\udc00": 1}', '[NaN]', '[Infinity]', '[-Infinity]', '[1e999]', '01', '1.', '"\x01"',
    '\ufeff[1]', '[1] x', '{"_sa_instance": 1, "x": {"_sa": 2, "_s": 3}}', "[" * 150 + "]" * 150,
    "1" * 5000, '"tiếng Việt ' + unicodedata.normalize("NFD", "tiếng Việt") + '"',
]
ODD_CONTENT = ["", "a\x00b doanh thu", "\x01\x1f\x7f\t\r\n\"\\/", "   ", "x" * 5000, "🙂" * 90, None,
               unicodedata.normalize("NFD", "tiếng Việt doanh thu " * 8), "100% a_b c:\\temp foo-bar (x) ^y {z} [w]"]


def fill(store, chats):
    ids, projects = [], []
    for i in range(4):
        projects.append(store.create_project(f"P{i}", brain=RNG.choice(BRAINS)))
    for i in range(chats):
        sid = store.create_session(
            RNG.choice(BRAINS), engine=RNG.choice([None, "cli", "codex"]), model=RNG.choice([None, "m"]),
            title=RNG.choice([None, "", text(3)]), channel=RNG.choice(CHANNELS),
            session_id=f"s{i:04d}", user_id="member1" if i % 17 == 0 else None)
        ids.append(sid)
        mids = []
        for k in range(RNG.choice([0, 1, 2, 3, 6, 12])):
            role = "user" if k % 2 == 0 else RNG.choice(["assistant", "assistant", "system"])
            calls = [{"name": "Read", "input": {"path": text(2), "n": RNG.random() * 10 ** RNG.randint(-9, 20)}}] \
                if RNG.random() < 0.2 else None
            mids.append((store.append_message(
                sid, role, text(), tool_calls=calls,
                visual_content=RNG.choice([None, None, "", "<svg/>"])), role))
        if RNG.random() < 0.3:
            store.set_project(sid, RNG.choice(projects))
        if RNG.random() < 0.2:
            store.set_pinned(sid, True)
        if RNG.random() < 0.2:
            store.archive(sid)
        if RNG.random() < 0.3:
            store.mark_read(sid)
        if RNG.random() < 0.1:
            store.mark_unread(sid)
        if RNG.random() < 0.1:
            store.set_pinned_model(sid, "openai", RNG.choice(["gpt", None]))
        if RNG.random() < 0.1:
            store.set_pinned_reasoning(sid, "high")
        react(store, sid, mids)
    pinned = [r["id"] for r in store.list_sessions(limit=-1, channel="*") if r["pinned"]]
    RNG.shuffle(pinned)
    store.set_pin_order(pinned[: len(pinned) // 2])
    return ids, projects


def react(store, sid, mids):
    for mid, role in mids:
        if role == "assistant" and RNG.random() < 0.25:
            store.set_dm_reaction(
                sid, mid, value=RNG.choice(["like", "love", None]), reasons=RNG.choice([[], ["on_point", "missing"]]),
                axis=RNG.choice(["", "should_speak"]), comment=RNG.choice(["", "ghi chú"]),
                nonce=f"n{sid}{mid}", seen_sha=RNG.choice([None, "stale"]))
        if role == "user" and RNG.random() < 0.2:
            store.set_dm_reaction(sid, mid, value=RNG.choice(["haha", "wow"]), nonce=f"a{sid}{mid}",
                                  reactor=f"agent:{RNG.choice(['sale', 'kiểm'])}", source_kind="member",
                                  effect_state="done")
        if RNG.random() < 0.1:
            store.set_message_pinned(sid, mid, True)


def raw(store, sql, params=()):
    store._write(lambda c: c.execute(sql, params))


def odd(store, ids):
    """What the store's own methods never write, but a database can hold."""
    for sid in RNG.sample(ids, len(ids) // 4):
        raw(store, "INSERT OR IGNORE INTO cloud_bindings(sid,binding_id,owner,brain,revision,locked_at,effective_target)"
                   " VALUES(?,?,?,?,1,?,?)",
            (sid, "b" + sid, "o", "brain", RNG.choice([None, 0, 1700000000, 1700000000.5]),
             RNG.choice([None, "cloud", "local"])))
    for sid in RNG.sample(ids, len(ids) // 5):
        raw(store, "INSERT OR REPLACE INTO subscription_request_context VALUES(?,?,?)",
            (sid, RNG.choice(["", "codex"]), RNG.choice([0, 5, 2 ** 62])))
    for sid in RNG.sample(ids, len(ids) // 6):
        raw(store, "UPDATE sessions SET updated_at=?, created_at=?, compact_summary=?, project_id=COALESCE(project_id,?) "
                   "WHERE id=?", (RNG.choice([1700000000.0, 1e16, 1700000000.1234567, 0.00001]),
                                  RNG.choice([0.0, 1.5]), RNG.choice(ODD_CONTENT), RNG.choice([None, ""]), sid))
    ties = RNG.sample(ids, len(ids) // 5)
    for sid in ties:
        raw(store, "UPDATE sessions SET updated_at=1750000000.0 WHERE id=?", (sid,))
    return odd_values(store) + [odd_extras(store)]


def odd_values(store):
    """One chat per odd value, so an expected failure hides nothing else."""
    specials = []
    for n, calls in enumerate(ODD_TOOL_CALLS):
        sid = store.create_session("brain", session_id=f"odd{n:02d}")
        store.append_message(sid, "user", "doanh thu odd")
        mid = store.append_message(sid, "assistant", "x")
        raw(store, "UPDATE messages SET tool_calls_json=? WHERE id=?", (calls, mid))
        specials.append(sid)
    for n, content in enumerate(ODD_CONTENT):
        sid = store.create_session("brain", session_id=f"text{n:02d}", title=content)
        store.append_message(sid, "user", content)
        store.append_message(sid, "assistant", content, visual_content=content)
        specials.append(sid)
    for n, (column, value) in enumerate([("reasons_json", "{broken"), ("reasons_json", ""), ("reasons_json", "{}"),
                                         ("value", None), ("stale", 7), ("status", ""), ("revision", 0),
                                         ("axis", ""), ("source_kind", "")]):
        for reactor, role in (("owner", "assistant"), ("agent:x", "user")):
            sid = store.create_session("brain", session_id=f"re{n}{role}")
            mid = store.append_message(sid, role, "hi")
            store.set_dm_reaction(sid, mid, value="like", nonce=f"re{n}{role}", reactor=reactor)
            raw(store, f"UPDATE dm_reactions SET {column}=? WHERE session_id=?", (value, sid))
            specials.append(sid)
    # Many doubles of every size, for the way they are written.
    for n in range(20):
        sid = store.create_session("brain", session_id=f"tenum{n:02d}")
        mid = store.append_message(sid, "assistant", "numbers")
        doubles = [struct.unpack("d", RNG.randbytes(8))[0] for _ in range(1500)]
        doubles = [d for d in doubles if d - d == 0]
        doubles += [RNG.randrange(2 ** 50, 2 ** 53) / 4 for _ in range(500)]
        doubles += [RNG.randrange(1, 10 ** 6) / 10 ** RNG.randint(0, 12) for _ in range(500)]
        raw(store, "UPDATE messages SET tool_calls_json=? WHERE id=?", (json.dumps(doubles), mid))
        specials.append(sid)
    return specials


def odd_extras(store):
    voice = store.create_session("brain", session_id="voice")
    mid = store.append_message(voice, "user", "nói")
    raw(store, "INSERT INTO voice_receipts(session_id,utterance_id,message_id,response_policy,answer_requested,state) "
               "VALUES(?,?,?,?,?,?)", (voice, "u\"1\nệ", mid, "auto", 1, "committed"))
    # Equal texts, so equal rank and equal time in a search.
    for n in range(12):
        sid = store.create_session(RNG.choice(BRAINS), session_id=f"same{n:02d}")
        mid = store.append_message(sid, "user", "giống nhau hoàn toàn zebra")
        raw(store, "UPDATE messages SET ts=1700000000 WHERE id=?", (mid,))
        if n % 3 == 0:
            store.set_pinned(sid, True)
    return voice


OLD_SCHEMA = """
CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT, brain TEXT NOT NULL DEFAULT 'brain', engine TEXT, model TEXT,
    cli_session_id TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL, msg_count INTEGER NOT NULL DEFAULT 0,
    parent_session_id TEXT, archived INTEGER NOT NULL DEFAULT 0);
CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE, role TEXT NOT NULL, content TEXT,
    ts REAL NOT NULL, tool_calls_json TEXT);
INSERT INTO sessions VALUES ('old1','cũ','brain','cli',NULL,'x',1600000000,1600000000.25,1,NULL,0);
INSERT INTO messages VALUES (1,'old1','user','doanh thu cũ',1600000000,NULL);
"""


def build(name, chats, old=False):
    path = Path(TMP.name) / name
    if old:
        c = sqlite3.connect(path)
        c.executescript(OLD_SCHEMA)
        c.close()
    store = sessions.SessionStore(path)
    ids, projects = fill(store, chats)
    specials = odd(store, ids)
    return {"path": str(path), "store": store, "ids": ids + specials + (["old1"] if old else []), "projects": projects}


# ── the calls ──
def some_brain():
    return RNG.choice([None, ["brain"], ["brain", "D:/brains/core", "d:\\brains\\core"], ["other"], ["nobody"],
                       ["brain", "brain", ""], []])


def some_channel():
    return RNG.choice([None, None, "*", "owner"] + CHANNELS)


def some_also():
    return RNG.choice([[], [], ["bot:shop"], ["web", "web@sale", ""], ["agent:sale", "bot:shop", "bot:shop"]])


def list_call(db):
    CTX.update(brain=some_brain(), also=some_also())
    plan = {"kind": "sessions.list", "db": db["path"], "limit": RNG.choice([-1, 0, 1, 2, 5, 20, 50, 500]),
            "brain": CTX["brain"], "project": RNG.choice([None, None, None, "none", "absent"] + db["projects"]),
            "channel": some_channel(), "also_channels": CTX["also"], "archived_only": RNG.random() < 0.2,
            "unread_first": RNG.random() < 0.5}
    params = {"limit": plan["limit"], "project": plan["project"] or "", "channel": plan["channel"] or "",
              "bots": 1, "archived": int(plan["archived_only"]), "unread_first": int(plan["unread_first"])}
    return plan, ("/sessions", params)


def search_call(db):
    CTX.update(brain=some_brain(), also=some_also())
    query = RNG.choice([
        text(1), text(2), "doanh thu", "đơn", "foo-bar", "a_b", "100%", "c:\\temp", "\"quoted\"", "\"odd", "(x) ^y",
        "NEAR", "AND", "OR x", "doanh*", "*", "()", "\"\"", "  ", "zebra", "giống", "tiếng",
        unicodedata.normalize("NFD", "tiếng"), "🙂", "a\x00b", "x:y", "-", "'", "%", "_", "\\", "\x1c doanh \x1f",
        "doanh OR thu", "không có đâu"])
    plan = {"kind": "sessions.search", "db": db["path"], "query": query,
            "limit": RNG.choice([-1, 0, 1, 5, 30, 500]), "brain": CTX["brain"],
            "channel": RNG.choice([None, None] + CHANNELS), "also_channels": CTX["also"]}
    params = {"q": query, "limit": plan["limit"], "channel": plan["channel"] or "", "bots": 1}
    return plan, ("/sessions/search", params)


def get_call(db, sid=None):
    sid = sid or RNG.choice(db["ids"] + ["absent"])
    agent = RNG.choice(["", "Trợ lý A"])
    row = db["store"].get_session(sid)
    named = bool(row and row.get("brain"))
    CTX.update(agent_name=agent, brain_ui="brain", brain_name="Não chính")
    plan = {"kind": "sessions.get", "db": db["path"], "session_id": sid,
            "limit": RNG.choice([0, 0, -3, 1, 2, 5, 30, 1000]), "tools": RNG.random() < 0.5,
            "brain_ui": "brain" if named else None, "brain_name": "Não chính" if named else None,
            "agent_name": agent}
    return plan, (f"/sessions/{sid}", {"limit": plan["limit"], "tools": int(plan["tools"])})


def python_answer(request):
    response = CLIENT.get(request[0], params=request[1])
    if response.status_code == 404:
        return b"NONE"
    return response.content if response.status_code == 200 else b"ERR"


def rust_answers(plans):
    data = "".join(json.dumps(p) + "\n" for p in plans).encode()
    done = subprocess.run([str(BINARY)], input=data, capture_output=True, check=True, timeout=600)
    lines = done.stdout.split(b"\n")[:-1]
    assert len(lines) == len(plans), f"{len(lines)} answers for {len(plans)} calls"
    return lines


def compare(db, calls, counts, failures):
    CTX["store"] = db["store"]
    plans, expected = [], []
    for make in calls:
        plan, request = make(db)
        plans.append(plan)
        expected.append(python_answer(request))
    for plan, want, got in zip(plans, expected, rust_answers(plans)):
        kind = plan["kind"]
        counts[kind] = counts.get(kind, 0) + 1
        if want == b"ERR" and got.startswith(b"ERR "):
            counts["both refuse"] = counts.get("both refuse", 0) + 1
            counts.setdefault("why", set()).add((kind, plan.get("session_id"), got.decode()))
        elif got.startswith(b"ERR ") and b"left to Python" in got:
            counts["left to Python"] = counts.get("left to Python", 0) + 1
            counts.setdefault("why", set()).add((kind, plan.get("session_id"), got.decode()))
        elif got != want:
            failures.append((plan, want, got))


def concurrent(db, failures):
    """Python writes while Rust reads: every answer is whole and agrees with itself."""
    store = db["store"]
    sid = store.create_session("brain", session_id="busy")
    stop = threading.Event()
    wrote = [0]

    def write():
        while not stop.is_set():
            store.append_message(sid, "user" if wrote[0] % 2 else "assistant", "đang ghi " * 20)
            wrote[0] += 1
            if wrote[0] % 50 == 0:
                with store._lock:  # move the WAL back under the reader's feet
                    store._conn.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchall()
            time.sleep(0.001)

    writer = threading.Thread(target=write)
    writer.start()
    plan = {"kind": "sessions.get", "db": db["path"], "session_id": sid, "limit": 100000, "tools": True,
            "brain_ui": None, "brain_name": None, "agent_name": ""}
    listing = {"kind": "sessions.list", "db": db["path"], "limit": 20, "brain": None, "project": None,
               "channel": None, "also_channels": [], "archived_only": False, "unread_first": True}
    process = subprocess.Popen([str(BINARY)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    answers, errors, sizes = 0, 0, set()
    try:
        end = time.time() + 8
        while time.time() < end:
            for call in (plan, listing):
                process.stdin.write((json.dumps(call) + "\n").encode())
                process.stdin.flush()
                line = process.stdout.readline()
                answers += 1
                if line.startswith(b"ERR"):
                    errors += 1
                    failures.append((call, b"an answer", line))
                elif call is plan:
                    body = json.loads(line)
                    sizes.add(body["total"])
                    if not body["msg_count"] == body["total"] == len(body["messages"]):
                        failures.append((call, b"a whole state", line[:200]))
    finally:
        stop.set()
        writer.join()
        process.stdin.close()
        process.wait(timeout=30)
    print(f"concurrent: {answers} answers while {wrote[0]} messages were written, {errors} errors, "
          f"{len(sizes)} different lengths seen")


def main():
    databases = [build("fresh.db", 260), build("upgraded.db", 160, old=True)]
    columns = [[r[1] for r in d["store"]._conn.execute("PRAGMA table_info(sessions)")] for d in databases]
    assert columns[0] != columns[1], "the upgraded database must have another column order"
    counts, failures = {}, []
    for db in databases:
        calls = [list_call] * 700 + [search_call] * 700 + [get_call] * 500
        calls += [lambda d, s=s: get_call(d, s) for s in db["ids"]]
        calls += [lambda d, s=s: get_call(d, s) for s in db["ids"] if s[:2] in ("od", "te", "re", "vo")]
        compare(db, calls, counts, failures)
    concurrent(databases[0], failures)
    # Python closed: the file is checkpointed and has no -wal any more.
    for db in databases:
        db["store"].close()
        db["store"] = sessions.SessionStore(Path(db["path"]))
        compare(db, [list_call] * 50 + [search_call] * 50 + [get_call] * 50, counts, failures)
        db["store"].close()
    why = counts.pop("why", set())
    print("calls:", json.dumps(counts, sort_keys=True))
    for item in sorted(why, key=str):
        print("not answered:", *item)
    for plan, want, got in failures[:8]:
        print("DIFF", json.dumps(plan, ensure_ascii=True))
        at = next((i for i, (a, b) in enumerate(zip(want, got)) if a != b), min(len(want), len(got)))
        print("  python", len(want), want[max(0, at - 80):at + 80])
        print("  rust  ", len(got), got[max(0, at - 80):at + 80])
    print(f"{len(failures)} differences")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
