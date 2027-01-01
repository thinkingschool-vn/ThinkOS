"""The .env file of this install, for code that runs before main.py loads it. Changes nothing in the environment."""
from __future__ import annotations

from pathlib import Path

PATH = Path(__file__).parent.parent / ".env"


def read(path=None) -> dict:
    """{name: value} as load_dotenv of main.py reads it. Empty when the file cannot be read: main.py then says why."""
    try:
        from dotenv import dotenv_values
        return {name: value for name, value in dotenv_values(path or PATH).items() if value is not None}
    except (ImportError, OSError, ValueError):
        return {}
