"""Opening a chat asks where it runs (GET /github/session/{sid}/execution). A chat that can have no project answers
"nothing chosen", not an error: a 409 put a red line in the browser console each time a workflow chat was opened.

    python tests/run.py execution_other_chats     (no network)
"""
from _paths import ROOT, SERVER  # noqa: F401
import os
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-exec-")
os.environ["BRAINS_DIR"] = tempfile.mkdtemp(prefix="javis-exec-brains-")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402

API = TestClient(main.app, base_url="http://127.0.0.1")
STORE = main.get_store()
HERE = main._brain_key("brain")
NOTHING = {"ok": True, "partner": False, "binding": {}, "run": {}, "stop": False, "events": []}


def ask(sid, brain="brain"):
    return API.get(f"/github/session/{sid}/execution", params={"brain": brain})


@pytest.mark.parametrize("channel", ["workflow:bao-cao", "coding:repo", "team:t1", "telegram:1"])
def test_a_chat_that_can_have_no_project_has_none(channel):
    r = ask(STORE.create_session(brain=HERE, channel=channel))
    assert r.status_code == 200, r.text
    assert {k: r.json()[k] for k in NOTHING} == NOTHING


def test_choosing_one_for_it_is_still_refused():
    sid = STORE.create_session(brain=HERE, channel="workflow:bao-cao")
    r = API.put(f"/github/session/{sid}/execution", json={"brain": "brain", "revision": 0, "full_name": "org/app"})
    assert r.status_code == 409 and r.json()["code"] == "scope"


def test_a_partner_chat_saved_under_the_short_name_of_the_brain():
    r = ask(STORE.create_session(brain="brain", channel="agent:minh"))
    assert r.status_code == 200 and r.json()["partner"] is True, r.text


def test_what_matters_is_still_an_error():
    other = tempfile.mkdtemp(prefix="other-brain-")
    assert ask("no-such-chat").status_code == 409
    for channel in ("workflow:bao-cao", "agent:minh"):
        assert ask(STORE.create_session(brain=other, channel=channel)).status_code == 409
        assert ask(STORE.create_session(brain=HERE, channel=channel, user_id="lan")).status_code == 409


def test_a_job_handed_over_opens_the_chat_under_the_full_name():
    folder = Path(main._brain_root("brain")) / "agents"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "hoa.md").write_text("---\nname: Hoa\n---\nx", encoding="utf-8")
    r = API.post("/agents/hoa/jobs", params={"brain": "brain"}, json={"text": "Soạn email", "nonce": "n1"})
    assert r.status_code == 200, r.text
    assert STORE.get_session(r.json()["session_id"])["brain"] == HERE


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
