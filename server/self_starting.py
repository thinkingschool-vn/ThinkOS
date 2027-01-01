"""What in the folder of a brain would start by itself: a loop that is on, a reminder that waits, an open job of its
board, an open task or habit of "Mine". Read from the files alone, for the GitHub sync, which also looks at a copy that is
not in its place yet."""
from __future__ import annotations

import json
import re
from pathlib import Path

import fastyaml
import my_tasks

_HEAD = re.compile(r"^\s*---\s*\n(.*?)\n---", re.DOTALL)
_OVER = ("done", "cancelled", "archived")


def is_in(brain, unsure: bool) -> bool:
    """`unsure`: the answer for a file that cannot be read."""
    files = Path(brain) / "Javis"
    return any(_is_on(path, unsure) for path in sorted((files / "loops").glob("*.md"))) or any(
        _has_open(files / name, entries, unsure)
        for name, entries in (("reminders.json", "reminders"), ("kanban.json", "tasks"), (my_tasks.STORE, "tasks")))


def _is_on(path: Path, unsure: bool) -> bool:
    try:
        head = _HEAD.match(path.read_text(encoding="utf-8-sig"))
        return bool(head and (fastyaml.safe_load(head.group(1)) or {}).get("enabled"))
    except Exception:  # noqa: BLE001 - YAML has errors of its own
        return unsure


def _has_open(path: Path, entries: str, unsure: bool) -> bool:
    try:
        found = json.loads(path.read_text(encoding="utf-8-sig")).get(entries) or []
        return any(entry.get("status") == "pending" if entries == "reminders" else entry.get("status") not in _OVER
                   for entry in found)
    except FileNotFoundError:
        return False
    except (OSError, ValueError, AttributeError, TypeError):
        return unsure
