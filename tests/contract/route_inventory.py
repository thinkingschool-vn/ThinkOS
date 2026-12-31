"""Every route of the server, and what each safe GET answers to a caller that is not signed in.

    python tests/contract/route_inventory.py            # start a server, probe it, write route_inventory.json
    python tests/contract/route_inventory.py --check    # compare instead of writing

The list comes from tests/python/route_table.json (the snapshot the Python suite keeps). Only GET routes and WebSocket
handshakes are probed, always without a session: a guarded route answers before its code runs. No other method is ever
sent to a route from this list.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import harness

HERE = Path(__file__).resolve().parent
ROUTE_TABLE = harness.REPO_ROOT / "tests" / "python" / "route_table.json"
INVENTORY_PATH = HERE / "route_inventory.json"
PLACEHOLDER = "contract-probe"
WEBSOCKET = "WEBSOCKET"

SIGN_IN = "sign_in"          # 401 without a session (403 on the handshake for a WebSocket)
PUBLIC = "public"            # the route itself answered, whatever the status
NOT_PROBED = "not_probed"
# GET by name only: these start or continue a workflow with full rights.
SIDE_EFFECT_GETS = frozenset({"/workflows/run", "/workflows/resume"})


def list_routes() -> list:
    """[(method, path)] in registration order, without the wrappers that only group other routes."""
    routes = []
    for entry in json.loads(ROUTE_TABLE.read_text(encoding="utf-8")):
        path = entry["path"]
        if path is None:
            continue
        if entry["type"] == "Mount":
            routes.append(("GET", path + "/{path:path}"))
        elif "WebSocket" in entry["type"]:
            routes.append((WEBSOCKET, path))
        else:
            routes += [(method, path) for method in entry["methods"]]
    return routes


def sample_path(path: str) -> str:
    return re.sub(r"\{[^}]+\}", PLACEHOLDER, path)


def probe(server: harness.Server) -> list:
    """The inventory as this server shows it. It must already have an account: before that, a local server is open."""
    rows = []
    with server.client(follow_redirects=False) as client:
        for method, path in list_routes():
            row = {"method": method, "path": path, "auth": NOT_PROBED}
            if method == WEBSOCKET:
                status = harness.websocket_refusal(server, sample_path(path))
                row.update(auth=PUBLIC if status is None else SIGN_IN, status=status)
            elif method != "GET":
                row["reason"] = "only GET is probed"
            elif path in SIDE_EFFECT_GETS:
                row["reason"] = "this GET has side effects"
            else:
                client.cookies.clear()
                status = client.get(sample_path(path)).status_code
                row.update(auth=SIGN_IN if status == 401 else PUBLIC, status=status)
            rows.append(row)
    return rows


def load() -> list:
    return json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))["routes"]


def differences(expected: list, actual: list) -> list:
    """Readable lines, one per route whose presence or auth class differs. The status of a public route is a note in
    the file, not part of the comparison: it depends on what is set up."""
    old = {(r["method"], r["path"]): r for r in expected}
    new = {(r["method"], r["path"]): r for r in actual}
    lines = [f"missing: {m} {p}" for m, p in old if (m, p) not in new]
    lines += [f"not in the inventory: {m} {p}" for m, p in new if (m, p) not in old]
    lines += [f"{m} {p}: expected {old[m, p]['auth']}, got {row['auth']} (status {row.get('status')})"
              for (m, p), row in new.items() if (m, p) in old and old[m, p]["auth"] != row["auth"]]
    return lines


def write(rows: list) -> None:
    """One route per line, so a change shows as one line in a diff."""
    head = {"source": "tests/python/route_table.json", "generator": "tests/contract/route_inventory.py",
            "auth": {SIGN_IN: "refused without a session", PUBLIC: "answers without a session",
                     NOT_PROBED: "never requested by these tests"}}
    body = ",\n".join("  " + json.dumps(row, ensure_ascii=False) for row in rows)
    text = json.dumps(head, ensure_ascii=False, indent=1)[:-2] + f',\n "routes": [\n{body}\n ]\n}}\n'
    INVENTORY_PATH.write_text(text, encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare with route_inventory.json, write nothing")
    only_check = parser.parse_args().check
    process = harness.ServerProcess()
    try:
        server = process.start()
        with server.client() as client:
            client.post("/auth/setup", data={"username": "admin", "password": "inventory-only"}).raise_for_status()
        rows = probe(server)
    finally:
        process.stop()
    if only_check:
        lines = differences(load(), rows)
        print("\n".join(lines) or "route inventory is up to date")
        return 1 if lines else 0
    write(rows)
    print(f"{len(rows)} routes written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
