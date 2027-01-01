"""One alias table for voice commands and the page finder: dashboard/page-aliases.json.

    python tests/run.py page_aliases      (no network)

server/ui_targets.py reads the file, dashboard/go-to.js fetches the same one. Also: the menu's visible section names
open their voice group, and a missing or broken file leaves the server running with page ids only.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import ui_targets  # noqa: E402

_fails = []


def check(name: str, cond: bool) -> None:
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


alias_file = ROOT / "dashboard" / "page-aliases.json"
check("the alias file is the one table",
      alias_file.is_file() and getattr(ui_targets, "ALIASES", None) == json.loads(alias_file.read_text("utf-8")))
check("every alias leads to a real page", all(v in ui_targets.PAGES for v in ui_targets.ALIASES.values()))
check("old spoken names still resolve",
      ui_targets.resolve_page("ứng dụng") == "mcp" and ui_targets.resolve_page("trợ lý") == "workspace"
      and ui_targets.resolve_page("mạng nơ-ron") == "home")

# The installer and the image carry the file: it is tracked and neither ignore list drops it.
ignored = subprocess.run(["git", "check-ignore", "-q", str(alias_file)], cwd=ROOT).returncode == 0
check("the file is not ignored by git", not ignored)
docker_ignore = [line.strip() for line in (ROOT / ".dockerignore").read_text("utf-8").splitlines()]
check("the Docker image keeps it (COPY . .)", not any(line.startswith("dashboard") or line in ("*.json", "**/*.json")
                                                     for line in docker_ignore))

# The names on the menu open their group, typed with or without accents.
for said, group in (("Đội AI", "nang_luc"), ("doi ai", "nang_luc"), ("Tri thức", "bo_nao"), ("tri thuc", "bo_nao"),
                    ("Cài đặt", "he_thong"), ("cai dat", "he_thong"), ("mở mục Cài đặt", "he_thong")):
    check(f"resolve_group: {said!r} -> {group}", ui_targets.resolve_group(said) == group)

load = getattr(ui_targets, "load_aliases", None)
with tempfile.TemporaryDirectory() as tmp:
    broken = Path(tmp) / "broken.json"
    broken.write_text('{"viec": ', "utf-8")
    listed = Path(tmp) / "list.json"
    listed.write_text('["viec"]', "utf-8")
    mixed = Path(tmp) / "mixed.json"
    mixed.write_text('{"viec": "tasks", "la": "nowhere", "so": 3, "mang": ["x"]}', "utf-8")
    check("a missing file gives an empty table", bool(load) and load(Path(tmp) / "none.json") == {})
    check("a broken file gives an empty table", bool(load) and load(broken) == {})
    check("a file that is not a table gives an empty table", bool(load) and load(listed) == {})
    check("an entry that leads nowhere is left out", bool(load) and load(mixed) == {"viec": "tasks"})

if _fails:
    print("\nFAIL:", len(_fails), _fails)
    raise SystemExit(1)
print("\nOK - one alias table")
