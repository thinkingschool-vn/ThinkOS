"""The .env of this install, for an updater that a person starts in a terminal.

main.py takes JAVIS_STATE_DIR from .env only when state_folder.py allows it: its settings are read before .env is."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def load(root: Path) -> None:
    """Variables that are set already win. Started with a Python that has none of ThinkOS's libraries, go on in the one
    that does."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        python = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if python.is_file() and os.environ.get("THINKOS_UPDATE_ENV") != "1":
            sys.exit(subprocess.call([str(python), *sys.argv], env={**os.environ, "THINKOS_UPDATE_ENV": "1"}))
        if (root / ".env").is_file():
            print("[update] python-dotenv is missing, .env is not read.", file=sys.stderr, flush=True)
        return
    try:
        import state_folder
        state_folder.settle(quiet=True)
    except ImportError:
        pass
    settled = "JAVIS_STATE_DIR" in os.environ
    load_dotenv(root / ".env")
    if not settled:
        os.environ.pop("JAVIS_STATE_DIR", None)
