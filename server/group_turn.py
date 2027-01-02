"""A turn that answers in a group chat with people: its mark, and which tools it may have.

Everybody in the group reads the answer, and the turn reads what everybody wrote. So its tools only read, and only what
everybody present was granted, whoever asks, the owner included. mcp_hub holds the turn to the rules below when it lists
the tools and again at every call, which covers every engine.

- The mark is on the turn the server bound (turn_context), never in a header. A turn whose mark cannot be read is still
  a group turn, of a team nobody knows, and gets no tool.
- A connection is open when everybody present holds any level on it (`shared`). Who is present is asked through
  `set_present`, which main.py plugs in: a list of account ids without the owner. No answer: closed.
- A tool of it is open when the catalog declares it a read (mcp_catalog.declared_read) and it takes no address
  (`tool_open`): with an address the asker's words could send what the turn has read anywhere.
- Which connections gave the turn data is remembered per answer (`used`), for the check before it is posted.

`present` and `shared` ask the permission provider: call them on a worker thread.
"""
from __future__ import annotations

import re
import sys
import threading
from typing import Callable, Optional

import access
import mcp_catalog
import turn_context

MODE = "suggest"                 # the hub level of every such turn: reads only
# What a closed tool answers. It never says who lacks what.
REFUSAL = "ERROR: This is not available in a group. Ask in your private chat."
# The only tools of ThinkOS itself: reading the group's brain.
BUILTIN_TOOLS = frozenset({"javis_read_file", "javis_list_dir", "javis_search_files", "javis_use_skill"})
# Declared as reads in the catalog, but they act: one confirms a change that waits, the other opens a picture on the
# screen of the server.
CLOSED_TOOLS = frozenset({"confirm_google_action", "zalo_view_media"})
ADDRESS_FIELDS = frozenset({"url", "urls", "uri", "uris", "link", "links", "href", "domain", "host", "endpoint",
                            "webhook"})

_present: Optional[Callable[[str], Optional[list]]] = None
_USED: dict = {}                 # answer id -> {connection id: connector id}, until `forget`
_LOCK = threading.Lock()


# ---- the mark ----
def mark(turn: dict, team_id: str, answer_id: str) -> dict:
    """Make `turn` a group turn: the answer `answer_id` of the team chat `team_id`. Never the owner's own turn, also when
    the owner asks: who asks is on the stamp (identity.stamp_turn), and without one the turn gets no tool."""
    turn["group"] = {"team_id": str(team_id or ""), "answer_id": str(answer_id or "")}
    turn["hub_mode"] = MODE
    turn["la_chu"] = False
    return turn


def of(turn) -> Optional[dict]:
    """The mark of a turn, None when it is not a group turn. One that cannot be read gives empty ids."""
    if not isinstance(turn, dict) or "group" not in turn:
        return None
    found = turn["group"] if isinstance(turn["group"], dict) else {}
    ids = {k: found.get(k) for k in ("team_id", "answer_id")}
    if not all(isinstance(v, str) and v for v in ids.values()):
        return {"team_id": "", "answer_id": ""}
    return ids


def current() -> Optional[dict]:
    """The mark of the turn that is running, None outside a group turn."""
    return of(turn_context.current())


# ---- who is there ----
def set_present(fn: Optional[Callable[[str], Optional[list]]]) -> None:
    global _present
    _present = fn


def present(team_id: str) -> Optional[list]:
    """The accounts (never the owner) in the team chat right now. None when that cannot be told."""
    if not team_id or _present is None:
        return None
    try:
        people = _present(team_id)
    except Exception as e:  # noqa: BLE001 - in doubt, nobody knows
        print(f"[group turn] cannot tell who is present: {type(e).__name__}", file=sys.stderr)
        return None
    if not isinstance(people, (list, tuple, set, frozenset)) or not all(isinstance(p, str) and p for p in people):
        return None
    return list(people)


def _held_by_all(people: Optional[list], conn: dict) -> bool:
    cid = str((conn or {}).get("id") or "")
    if people is None or not cid:
        return False
    connector = str(conn.get("connector_id") or "")
    return all(access.connection_level(p, cid, connector=connector) != "" for p in people)


def shared(team_id: str, conn: dict) -> bool:
    """Was this connection granted to everybody present. Nobody but the owner there: yes."""
    return _held_by_all(present(team_id), conn)


def shared_ids(team_id: str, conns) -> tuple:
    """The ids of those of `conns` that are `shared`, sorted. Asks once who is present."""
    people = present(team_id)
    return tuple(sorted(str(c["id"]) for c in conns if _held_by_all(people, c)))


# ---- which tools ----
# One word of an argument's name: "callbackUrl", "page_url", "URLs", "web-hook".
_WORD = re.compile(r"[A-Z]+s(?![a-z])|[A-Z]+(?![a-z])|[A-Z]?[a-z]+")
_ADDRESS_WORDS = ADDRESS_FIELDS | {"hostname", "iri"}
# The only address fields that stay open: (connector id, exact argument name) -> why.
ADDRESS_EXEMPT = {
    ("google-search-console", "siteUrl"): "names a property the account already has in Search Console; the server matches "
                                          "it against that list and only Google is asked",
}


def _is_address(name: str) -> bool:
    for word in _WORD.findall(name):
        word = word.lower()
        if word in _ADDRESS_WORDS or word.rstrip("s") in _ADDRESS_WORDS or word.endswith(("url", "urls", "uri", "uris")):
            return True
    return False


def _takes_address(node, schema: bool, connector_id: str) -> bool:
    """Is there an address among the argument names of a schema, or the keys in the arguments of a call, at any depth. In
    a schema also a field whose `format` says it is one."""
    stack = [node]
    while stack:
        at = stack.pop()
        if isinstance(at, dict):
            named = at.get("properties") if schema else at
            if isinstance(named, dict) and any(
                    _is_address(str(k)) and (connector_id, str(k)) not in ADDRESS_EXEMPT for k in named):
                return True
            if schema and isinstance(at.get("format"), str) and at["format"].lower().startswith(("uri", "url", "iri")):
                return True
            stack += at.values()
        elif isinstance(at, (list, tuple)):
            stack += at
    return False


def tool_open(connector: Optional[dict], conn: dict, tool: str, schema: dict) -> bool:
    """May a group turn have this tool of a connection, as far as the tool itself goes (`shared` is the other half)."""
    if not isinstance(connector, dict) or not isinstance(conn, dict) or not isinstance(schema, dict):
        return False
    if conn.get("owner_only") or conn.get("connector_id") == "custom":
        return False             # made from the owner's private key, or by hand: nobody declared what it does
    if connector.get("gateway") or mcp_catalog.is_api_gateway(connector):
        return False             # what runs behind it is not in the catalog
    if str(tool or "").lower() in CLOSED_TOOLS or not mcp_catalog.declared_read(connector, tool, schema):
        return False
    if not isinstance(schema.get("properties"), dict):
        return False             # it does not say what it takes
    return not _takes_address(schema, True, str(conn.get("connector_id") or ""))


def call_open(team_id: str, connector: Optional[dict], conn: dict, tool: str, schema: dict, args) -> bool:
    """Both halves, asked at a call. An argument the tool did not declare, or an address inside one, is refused as
    well."""
    return (tool_open(connector, conn, tool, schema) and set(args or {}) <= set(schema["properties"])
            and not _takes_address(args, False, str(conn.get("connector_id") or "")) and shared(team_id, conn))


# ---- what an answer used ----
def note_used(conn: dict) -> None:
    """A connection gave the running group turn data. Nothing outside one."""
    now = current()
    if now and now["answer_id"] and (conn or {}).get("id"):
        with _LOCK:
            _USED.setdefault(now["answer_id"], {})[str(conn["id"])] = str(conn.get("connector_id") or "")


def used(answer_id: str) -> list:
    """The connections that gave this answer data: [{"id", "connector_id"}]."""
    with _LOCK:
        return [{"id": i, "connector_id": c} for i, c in _USED.get(str(answer_id or ""), {}).items()]


def forget(answer_id: str) -> None:
    with _LOCK:
        _USED.pop(str(answer_id or ""), None)
