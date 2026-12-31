"""The Rust static files module knows the same bots and the same replaceable pictures as Python.

    python tests/run.py rust_static_lists
    python tests/python/test_rust_static_lists.py --write     (after changing a list in Python)

Rust answers /static/ by itself only when it sees no sign of a bot (server/bot_shield.py) and when no pack can stand its
own picture in for the file (server/brand_look.py). It reads both lists from text files next to its code. A bot or a
picture added in Python only would be answered by Rust as an ordinary request.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import sys

import bot_shield
import brand_look

LISTS = ROOT / "rust" / "crates" / "thinkos-server" / "src" / "static_files"


def expected() -> dict:
    tokens = [token for _kind, group in bot_shield._GROUPS for token in group]
    return {"bot_tokens.txt": tokens, "brand_names.txt": [*brand_look.PICTURES, "manifest.json"]}


def as_text(names) -> str:
    return "".join(f"{name}\n" for name in names)


def test_the_files_hold_the_lists_of_python():
    for name, names in expected().items():
        text = (LISTS / name).read_text(encoding="utf-8")
        assert text == as_text(names), f"{name} is out of date: python tests/python/test_rust_static_lists.py --write"


def test_the_lists_fit_the_format():
    """One entry per line, compared in lower case for bots: nothing may be lost on the way."""
    for names in expected().values():
        assert names
        for name in names:
            assert name and name == name.strip() and name.isascii() and "\n" not in name, name
    assert all(token == token.lower() for token in expected()["bot_tokens.txt"])


def test_the_bots_of_the_file_are_the_bots_of_python():
    for token in (LISTS / "bot_tokens.txt").read_text(encoding="utf-8").splitlines():
        assert bot_shield.classify(f"Mozilla/5.0 ({token})"), token


if __name__ == "__main__":
    if "--write" in sys.argv:
        for file_name, entries in expected().items():
            (LISTS / file_name).write_text(as_text(entries), encoding="utf-8", newline="\n")
        sys.exit(0)
    try:
        import pytest
    except ImportError:
        print("skipped: pytest is not installed")
        sys.exit(0)
    sys.exit(pytest.main([__file__, "-q"]))
