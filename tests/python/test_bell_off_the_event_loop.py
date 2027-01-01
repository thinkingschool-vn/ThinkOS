"""Writing the bell may wait a second for a program that reads its file (replace_file.py). Chats and pages go on."""
import asyncio
import os
import tempfile
import time

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="thinkos-bell-")

import pytest

from _paths import SERVER  # noqa: F401

import inbox
import main

BUSY_S = 0.6


@pytest.mark.parametrize("what", ["report", "read", "delete", "react"])
def test_a_bell_whose_file_is_in_use_stops_nothing_else(monkeypatch, tmp_path, what):
    monkeypatch.setattr(inbox, "STORE", tmp_path / "inbox.json")
    item = inbox.add("Báo cáo", kind="report")
    real = inbox.replace_file.replace
    monkeypatch.setattr(inbox.replace_file, "replace", lambda *files: (time.sleep(BUSY_S), real(*files)))
    monkeypatch.setattr(main, "_account_of", lambda _request: main.identity.OWNER_ID)
    calls = {"report": lambda: main._bo_vao_hom_thu("", "Báo cáo mới", kind="report"),
             "read": lambda: main.inbox_read(None, {"all": True}),
             "delete": lambda: main.inbox_delete(None, {"id": item["id"]}),
             "react": lambda: main.inbox_react(None, {"id": item["id"], "axis": "needed"})}

    async def longest_stop():
        work, longest, last = asyncio.ensure_future(calls[what]()), 0.0, time.monotonic()
        while not work.done():
            await asyncio.sleep(0.01)
            now = time.monotonic()
            longest, last = max(longest, now - last), now
        work.result()
        return longest
    assert asyncio.run(longest_stop()) < BUSY_S / 2


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
