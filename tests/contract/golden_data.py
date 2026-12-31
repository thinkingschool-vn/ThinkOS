"""The golden data (golden/) as the tests and the generator both see it: install it into a server, read it back.

Expected results live in golden/expected.json. They were produced by the Python server through HTTP, so a server in any
language is compared with them over the same calls. No server module is imported here.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import httpx

GOLDEN_DIR = Path(__file__).resolve().parent / "golden"
STATE_DIR = GOLDEN_DIR / "state"
BRAIN_DIR = GOLDEN_DIR / "brain"
EXPECTED_PATH = GOLDEN_DIR / "expected.json"
DEFAULT_BRAIN = "Brain Default"

# Vietnamese as people type it: case, missing marks, "đ", decomposed letters, phrases, and text that is not valid FTS5.
SEARCH_QUERIES = (
    "tiếng Việt", "TIẾNG VIỆT", "tieng viet", "tie\u0302\u0301ng vie\u0323\u0302t", "đơn hàng", "don hang",
    '"doanh thu tháng"', "doanh thu OR tồn kho", "khách*", "lỗi (chưa đóng ngoặc", 'dấu "nháy lẻ', "50%", "hoa_sen",
    "a-b", "không-có-từ-này", "   ",
)


def load_expected() -> dict:
    return json.loads(EXPECTED_PATH.read_text(encoding="utf-8"))


def install(state_dir: Path, brains_dir: Path) -> None:
    """Copy the golden data into the empty folders of a server that has not started yet."""
    shutil.copyfile(STATE_DIR / "settings.golden.json", state_dir / "settings.json")
    shutil.copyfile(STATE_DIR / "secret_key.txt", state_dir / ".secret_key")
    shutil.copyfile(STATE_DIR / "conversations.golden.db", state_dir / "conversations.db")
    shutil.copytree(BRAIN_DIR, brains_dir / DEFAULT_BRAIN)


def brain_files() -> list:
    """Every file of the mini brain, relative to it, with forward slashes."""
    return sorted(p.relative_to(BRAIN_DIR).as_posix() for p in BRAIN_DIR.rglob("*") if p.is_file())


def _pick(row: dict, *keys) -> dict:
    return {key: row.get(key) for key in keys}


def _json(client: httpx.Client, path: str, **params):
    response = client.get(path, params=params)
    response.raise_for_status()
    return response.json()


def observe(client: httpx.Client) -> dict:
    """What a server that holds the golden data says about it. Absolute paths, times and the notes Javis itself adds to
    every brain are left out."""
    ours = set(brain_files())
    sessions = _json(client, "/sessions", brain="brain")["sessions"]
    every_chat = sessions + _json(client, "/sessions", brain="brain", archived=1)["sessions"]
    graph = _json(client, "/graph", source="brain", orphans=1)
    our_nodes = {Path(name).stem.lower() for name in ours if name.endswith(".md")}
    return {
        "sessions": [_pick(s, "id", "title", "channel", "msg_count", "pinned", "archived", "preview") for s in sessions],
        "archived_count": _json(client, "/sessions", brain="brain")["archived_count"],
        "messages": {s["id"]: [_pick(m, "id", "role", "content")
                               for m in _json(client, f"/sessions/{s['id']}")["messages"]] for s in every_chat},
        "search": [{"query": query, "results": [_pick(r, "session_id", "role", "snippet", "title", "pinned", "archived")
                                                for r in _json(client, "/sessions/search", q=query)["results"]]}
                   for query in SEARCH_QUERIES],
        "agents": [_pick(a, "slug", "name", "role", "tags", "skills", "model", "model_provider", "prompt")
                   for a in _json(client, "/agents")["agents"]],
        "skills": [_pick(s, "slug", "name", "description", "group", "enabled")
                   for s in _json(client, "/skills")["skills"] if not s.get("system")],
        "workflows": [_pick(w, "slug", "name", "status", "group", "description", "steps")
                      for w in _json(client, "/workflows")["workflows"]],
        "loops": [_pick(loop, "slug", "name", "enabled", "mode", "interval_min") for loop in _json(client, "/loops")["loops"]],
        "memories": [_pick(m, "slug", "type", "body") for m in _json(client, "/memory/items")["items"]],
        "notes": [_pick(f, "path", "name", "folder", "fm", "tags", "tasks")
                  for f in _json(client, "/files/mdindex")["files"] if f["path"] in ours],
        "graph_nodes": sorted(([n["id"], n["links"]] for n in graph["nodes"] if n["id"].lower() in our_nodes)),
    }
