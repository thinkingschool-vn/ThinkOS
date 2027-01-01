"""Which brains of BRAINS_DIR have loops that an owner switched on, for every server that shares them.

Each server keeps its own list (`loop_config.json` in its state folder). A server that takes over from another one reads
this file to find the loops of that one. It stands beside the brains, not inside one, so a folder that is put there brings
no loops into motion by itself.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

NAME = ".thinkos-loops.json"


def _read(file: Path) -> list:
    try:
        names = json.loads(file.read_text("utf-8")).get("brains")
    except (OSError, ValueError, AttributeError):
        return []
    return [name for name in names if isinstance(name, str)] if isinstance(names, list) else []


def read(brains_dir) -> list:
    """The folders that are named and there."""
    base = Path(brains_dir)
    return [str(base / name) for name in _read(base / NAME) if Path(name).name == name and (base / name).is_dir()]


def add(brains_dir, roots, write) -> None:
    """Name these brains too. Folders outside BRAINS_DIR stay with the server that knows them."""
    base = Path(brains_dir)
    known = _read(base / NAME)
    new = sorted({Path(root).name for root in roots if Path(root).parent == base.resolve()} - set(known))
    if not new:
        return
    try:
        write(base / NAME, json.dumps({"brains": known + new}, ensure_ascii=False))
    except OSError as exc:      # a read-only folder: this server still knows its own
        print(f"[loops] {NAME}: {type(exc).__name__}: {exc}", file=sys.stderr)
