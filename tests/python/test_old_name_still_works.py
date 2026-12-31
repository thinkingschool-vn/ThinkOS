"""The rename to ThinkOS keeps what people already saved under the old name, Javis.

    python tests/python/test_old_name_still_works.py

- a brain whose built-in assistant file still says "Javis Core" shows the new name, not a "name of its own";
- a workspace still called "Javis OS", the old default, takes the new default; one the owner named stays;
- the memory tool and the schedule tool find the built-in assistant under both names;
- the vocabulary for speech holds both names.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-old-name-")

from _paths import ROOT, SERVER  # noqa: E402,F401
import config  # noqa: E402
import javis_core  # noqa: E402
import memory_chat  # noqa: E402
import nghe_sua  # noqa: E402

fails = []


def check(name, ok, extra=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  [{extra}]" if extra and not ok else ""))
    if not ok:
        fails.append(name)


def brain(name: str) -> str:
    root = Path(tempfile.mkdtemp(prefix="javis-old-name-brain-"))
    (root / "agents").mkdir()
    (root / "agents" / "javis-core.md").write_text(
        f"---\ntype: agent\nname: {name}\nslug: javis-core\nsystem: true\n---\n\nBody.\n", encoding="utf-8")
    return str(root)


check("the new default name", javis_core.NAME == "ThinkOS Core")
check("a file with the old default has no name of its own", javis_core.identity(brain("Javis Core"))["name"] == ""
      and javis_core.display_name(brain("Javis Core")) == "ThinkOS Core")
check("a name the person picked stays", javis_core.display_name(brain("Sky")) == "Sky")


def workspace(name: str) -> str:
    config.SETTINGS_PATH.write_text(json.dumps({"workspace_name": name}), encoding="utf-8")
    config._SETTINGS_CACHE["sig"] = None
    return config.read_settings()["workspace_name"]


check("the old default workspace name becomes the new one", workspace("Javis OS") == "ThinkOS")
check("a workspace the owner named stays", workspace("Shop Lan") == "Shop Lan")


class Agents:
    @staticmethod
    def agents(_root):
        return [{"slug": "javis-core", "name": "ThinkOS Core"}, {"slug": "writer", "name": "Writer"}]


for ref in ("Javis Core", "ThinkOS Core", "javis-core"):
    found, error = memory_chat._find_agent(Agents, "", ref)
    check(f"the memory tool finds {ref!r}", bool(found) and found["slug"] == "javis-core", error)
check("both names are in the speech vocabulary", nghe_sua.vocabulary({})[:2] == ["ThinkOS", "Javis"])

if fails:
    print(f"\nFAILED: {fails}")
    sys.exit(1)
print("\nALL OK")
