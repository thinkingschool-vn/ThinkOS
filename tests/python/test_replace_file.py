"""A file that another program reads for a moment is still replaced, and the notice in it is not lost.

    python -m pytest tests/python/test_replace_file.py
"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "server"))

import replace_file  # noqa: E402


def _busy(monkeypatch, times: int):
    real, calls = os.replace, []

    def replace(source, target):
        calls.append(target)
        if len(calls) <= times:
            raise PermissionError(13, "in use")
        real(source, target)
    monkeypatch.setattr(replace_file.os, "replace", replace)
    monkeypatch.setattr(replace_file.time, "sleep", lambda _s: None)
    return calls


def _files(tmp_path):
    new, old = tmp_path / "a.tmp", tmp_path / "a"
    new.write_text("new"), old.write_text("old")
    return new, old


def test_a_reader_that_leaves_soon_is_waited_for(tmp_path, monkeypatch):
    new, old = _files(tmp_path)
    calls = _busy(monkeypatch, 3)
    replace_file.replace(new, old)
    assert old.read_text() == "new" and len(calls) == 4


def test_a_file_that_stays_busy_is_an_error(tmp_path, monkeypatch):
    new, old = _files(tmp_path)
    _busy(monkeypatch, 10_000)
    with pytest.raises(PermissionError):
        replace_file.replace(new, old)
    assert old.read_text() == "old"


def test_a_notice_is_kept_while_the_inbox_is_read(tmp_path, monkeypatch):
    import inbox
    monkeypatch.setattr(inbox, "STORE", tmp_path / "inbox.json")
    assert inbox._save({"items": [{"id": "one"}]})
    _busy(monkeypatch, 3)
    assert inbox._save({"items": [{"id": "two"}]})
    assert "two" in (tmp_path / "inbox.json").read_text("utf-8")


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
