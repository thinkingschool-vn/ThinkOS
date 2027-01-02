"""The owner answers a sync that waits before it deletes very many files: the route, the page's data and the bell."""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

STATE = Path(tempfile.mkdtemp(prefix="deletions-"))
BRAINS = STATE / "brains"
BRAINS.mkdir()
os.environ.update(JAVIS_STATE_DIR=str(STATE), BRAINS_DIR=str(BRAINS), JAVIS_INSTALL_PING_URL="")

import pytest
from fastapi.testclient import TestClient

import backup_alert
import git_brain
import main

ORIGIN = {"origin": "http://127.0.0.1:7777"}


class Bell:
    def __init__(self):
        self.added, self.read = [], []

    def add(self, text, **more):
        self.added.append((more["dedup"], text))
        return {}

    def read_by_dedup(self, key):
        self.read.append(key)


@pytest.fixture
def client(monkeypatch, tmp_path):
    subprocess.run(["git", "init", "--bare", "-q", "-b", "main", str(tmp_path / "remote.git")], check=True)
    cfg = main.cfgmod.read_settings()
    cfg["backup"] = {"enabled": True, "repo_url": (tmp_path / "remote.git").as_uri(), "token": "x", "branch": "main"}
    main.cfgmod.write_settings(cfg)
    monkeypatch.setattr(main, "BRAINS_DIR", str(tmp_path / "brains"))
    monkeypatch.setattr(main, "_sync_mirror", lambda: tmp_path / "mirror")
    bell = Bell()
    ask = backup_alert.ask
    monkeypatch.setattr(backup_alert, "ask", lambda cfg, res: ask(cfg, res, inbox=bell))
    for n in range(30):
        at = tmp_path / "brains/Shop" / f"{n}.md"
        at.parent.mkdir(parents=True, exist_ok=True)
        at.write_text(f"note {n}", "utf-8")
    (tmp_path / "brains/Main").mkdir()
    (tmp_path / "brains/Main/a.md").write_text("a", "utf-8")
    client = TestClient(main.app, base_url="http://127.0.0.1:7777", client=("127.0.0.1", 5000))
    client.bell, client.shop = bell, tmp_path / "brains/Shop"
    assert client.post("/backup/now", headers=ORIGIN).json()["ok"]
    shutil.rmtree(client.shop)
    return client


def test_the_question_the_page_and_the_bell(client):
    for _ in range(3):                                  # the scheduler, which never answers
        assert main._do_backup()["ok"]
    question, = client.get("/backup/status").json()["waiting"]
    assert (question["brain"], question["label"], question["here"], question["total"]) == ("Shop", "Shop", 30, 30)
    (key, text), = client.bell.added                    # rung once, not at every sync
    assert "30" in text and "Shop" in text and not client.bell.read
    assert client.post("/backup/now", headers=ORIGIN).json()["waiting"]
    done = client.post("/backup/deletions", headers=ORIGIN, data={"brain": "Shop", "id": question["id"]}).json()
    assert done["ok"] and not done["waiting"] and len(list(client.shop.glob("*.md"))) == 30
    assert client.get("/backup/status").json()["waiting"] == [] and client.bell.read == [key]


def test_a_sync_that_fails_does_not_forget_the_question(client, tmp_path):
    main._do_backup()
    (tmp_path / "remote.git").rename(tmp_path / "away")
    assert not main._do_backup()["ok"]
    assert client.get("/backup/status").json()["waiting"] and not client.bell.read


def test_delete_is_only_said_with_the_button(client):
    main._do_backup()
    question, = client.get("/backup/status").json()["waiting"]
    data = {"brain": "Shop", "id": question["id"], "delete": "1"}
    assert client.post("/backup/deletions", data=data).status_code == 403               # curl, a script, a tool
    assert client.post("/backup/deletions", data=data, headers={"origin": "https://evil.example"}).status_code == 403
    assert main._do_backup()["waiting"]
    done = client.post("/backup/deletions", headers=ORIGIN, data={**data, "id": "0" * 32}).json()
    assert done["waiting"][0]["id"] == question["id"]                                   # not what was shown
    assert not client.post("/backup/deletions", headers=ORIGIN, data=data).json()["waiting"]
    assert not client.shop.exists()


def test_signed_in_installs_want_a_browser_session(client, monkeypatch):
    main._do_backup()
    monkeypatch.setattr(main.cfgmod, "gate_active", lambda: True)
    monkeypatch.setattr(main, "_token_ok", lambda request, path: main.identity.put(
        request, main.identity.owner("token")) or True)
    data = {"brain": "Shop", "id": "x", "delete": "1"}
    got = client.post("/backup/deletions", headers={**ORIGIN, "authorization": "Bearer t"}, data=data)
    assert got.status_code == 403
    assert main.access.request_class(main.app, "POST", "/backup/deletions") == "owner"


def test_nobody_else_answers():
    """Background syncs, tools and the AI go through _do_backup without an answer."""
    users = [line.strip() for path in SERVER.rglob("*.py") for line in path.read_text("utf-8").splitlines()
             if "to_thread(_do_backup" in line]
    assert len([line for line in users if "delete" in line]) == 1 and len(users) > 2, users
    for folder in (ROOT / "system", ROOT / "server"):
        assert not [path for path in folder.rglob("*.py") if "/backup/deletions" in path.read_text("utf-8", "replace")
                    and path.name not in ("main.py", "sync_brake.py")]


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
