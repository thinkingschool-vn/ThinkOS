"""Work handed to the Rust server instead of being done here.

Contract: docs/dev/rust/dot-3-dac-ta.md, section 3, and rust/crates/thinkos-types/src/plan.rs.

The Rust server says with a request which kind of work it can do. A route that has checked the caller and worked out its
parameters may then answer with a plan: what to read, and how. Every other answer goes out as it always did, so a route
that is not sure (an odd value, a store nobody else may read) simply gets None here and does the work itself.

Only thinkos_bridge.py fills in the scope, after it has checked the key. A request that came any other way (`python
main.py`, a read inside POST /batch, a call from Python code) never gets a plan.
"""
from __future__ import annotations

import json
import os
from pathlib import PurePath
from typing import Optional

from starlette.responses import Response

SCOPE_KEY = "thinkos.can"
PLAN_HEADER = "x-thinkos-plan"
CONTENT_TYPE = "application/x-thinkos-plan"   # not a type nen_phan_hoi compresses

SESSIONS_LIST = "sessions.list"
SESSIONS_SEARCH = "sessions.search"
SESSIONS_GET = "sessions.get"
FILES_SEARCH = "files.search"
GRAPH = "graph"
KINDS = frozenset({SESSIONS_LIST, SESSIONS_SEARCH, SESSIONS_GET, FILES_SEARCH, GRAPH})

FEW_MESSAGES = 50   # measured with tests/contract/bench_reads.py
_I64 = 2 ** 63   # a query can hold a larger number; Rust cannot


def parse(raw: bytes) -> Optional[str]:
    """The header as one of KINDS, None when it is anything else."""
    kind = raw.decode("latin-1")
    return kind if kind in KINDS else None


def asked(request, kind: str) -> bool:
    """Whether the Rust server offered to do exactly this kind of work. `request` is None for a call from Python code."""
    return request is not None and request.scope.get(SCOPE_KEY) == kind


def answer(request, kind: str, headers: Optional[dict] = None, **work) -> Optional[Response]:
    """The plan as a response, None when nobody asked for it or it cannot be written down."""
    if not asked(request, kind):
        return None
    if any(isinstance(value, int) and not -_I64 <= value < _I64 for value in work.values()):
        return None
    try:
        body = json.dumps({"kind": kind, **work}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except UnicodeEncodeError:   # a file name on Linux that is not UTF-8
        return None
    return Response(body, media_type=CONTENT_TYPE, headers={**(headers or {}), PLAN_HEADER: kind})


def from_store(request, kind: str, store, **work) -> Optional[Response]:
    """A plan that reads the chat store, None when only Python can read it (SessionStore.shared_path)."""
    db = store.shared_path() if asked(request, kind) else None
    return answer(request, kind, db=db, **work) if db else None


def graph(request, roots, orphans: bool, max_files: int, max_nodes: int) -> Optional[Response]:
    """The plan of GET /graph. An empty root is skipped, as graph_builder does."""
    roots = [str(root) for root in roots if root]
    if not all(map(_plain_folder, roots)):
        return None
    # As the full answer has it. The ETag is the Rust server's own: it depends on what it finds.
    return answer(request, GRAPH, {"Cache-Control": "no-cache"}, roots=roots, orphans=orphans, max_files=max_files,
                  max_nodes=max_nodes)


def worth_handing_over(limit: int) -> bool:
    """Whether reading a chat is work enough: for its last few messages the plan costs more than the reading."""
    return limit <= 0 or limit > FEW_MESSAGES


def _plain_folder(root: str) -> bool:
    """An absolute path whose last part is a name. A relative one depends on the working folder, and the graph writes
    the last part into its answer, which Python and Rust do not read the same way for `..` or a whole drive."""
    path = PurePath(root)
    return os.path.isabs(root) and bool(path.name) and ".." not in path.parts
