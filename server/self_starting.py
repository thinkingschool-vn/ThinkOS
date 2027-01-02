"""What in the folder of a brain would start by itself: a loop that is on, a reminder that waits, an open job of its
board, an open task or habit of "Mine". Read from the files alone, for the GitHub sync, which also looks at a copy that is
not in its place yet."""
from __future__ import annotations

import json
import re
from pathlib import Path

import fastyaml
import git_brain
import my_tasks

_HEAD = re.compile(r"^\s*---\s*\n(.*?)\n---", re.DOTALL)
_OVER = ("done", "cancelled", "archived")
_SAYS = ("id", "text", "title", "intent", "route", "mode", "script", "muc_quyen")     # not when it runs next, which changes here too


def items(brain) -> set:
    """One entry for each, by what it does. A file that cannot be understood is one entry with all its content."""
    files = Path(brain) / "Javis"
    found = set().union(*(_loop(path) for path in (files / "loops").glob("*.md")
                          if git_brain.CONFLICT_MARK not in path.name))
    for name, entries in (("reminders.json", "reminders"), ("kanban.json", "tasks"), (my_tasks.STORE, "tasks")):
        found |= _open_entries(files / name, entries)
    return found


def _text(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8-sig", "replace").replace("\r\n", "\n")
    except FileNotFoundError:
        return ""
    except OSError as exc:
        return f"cannot be read: {type(exc).__name__}"


def _loop(path: Path) -> set:
    text = _text(path)
    try:
        head = _HEAD.match(text)
        is_on = bool(head and (fastyaml.safe_load(head.group(1)) or {}).get("enabled"))
    except Exception:  # noqa: BLE001 - YAML has errors of its own
        is_on = True
    return {(path.name, text)} if is_on else set()


def _open_entries(path: Path, entries: str) -> set:
    text = _text(path)
    if not text:
        return set()
    try:
        return {(path.name, json.dumps([entry.get(key) for key in _SAYS]))
                for entry in json.loads(text).get(entries) or []
                if (entry.get("status") == "pending" if entries == "reminders" else entry.get("status") not in _OVER)}
    except (ValueError, AttributeError, TypeError):
        return {(path.name, text)}
