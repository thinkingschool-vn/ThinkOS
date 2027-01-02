"""Opening a chat asks where it runs (GET /github/session/{sid}/execution). A chat that can have no project answers
"nothing chosen", not an error: a 409 put a red line in the browser console each time a workflow chat was opened.

    python tests/run.py execution_other_chats     (no network)
"""
from _paths import ROOT, SERVER  # noqa: F401
import asyncio
import os
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-exec-")
os.environ["BRAINS_DIR"] = tempfile.mkdtemp(prefix="javis-exec-brains-")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import cloud_runner  # noqa: E402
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


@pytest.fixture
def one_repository(monkeypatch):
    """Every partner has exactly one repository, and choosing is on."""
    class GitHub:
        def repo(self, name):
            return {"id": 33, "full_name": name, "default_branch": "main"}

        def branch_sha(self, _name, _branch):
            return "a" * 40
    monkeypatch.setenv("JAVIS_CLOUD_PICKER", "1")
    monkeypatch.setattr(main.agent_assets, "repo_names", lambda _meta: ["org/app"])
    monkeypatch.setattr(main.cloud_routes.repos, "client", GitHub)
    monkeypatch.setattr(main.cloud_routes.repos, "user_id", lambda: 7)


def send(sid, binding=None):
    """What the server says to the message: None when the usual turn takes it, else its refusal."""
    payload = {"session_id": sid, "message": "chào", "client_msg_id": "m1", "brain": "brain"}
    if binding:
        payload["execution"] = binding
    row, said = cloud_runner.execution_row(STORE, sid, bool(binding), HERE), []
    if row is None:
        return None

    async def reply(frame):
        said.append(frame.get("execution_error"))
    mcfg = main.cfgmod.read_settings().get("model", {})
    took = asyncio.run(cloud_runner.intercept(STORE, payload, HERE, main._chat_provider_for_session(mcfg, row), mcfg, [],
                                              main._brain_root("brain"), None, reply, False))
    return said[0] if took else None


def put(sid, binding):
    m = main.cfgmod.read_settings().get("model", {})
    route = main._chat_provider_for_session(m, STORE.get_session(sid))
    return API.put(f"/github/session/{sid}/execution", json={
        "brain": "brain", "revision": 0, "provider": route[0], "model_id": route[3] or "", "account_ref": "main",
        "full_name": "org/app", "base_ref": "main", "target_preference": "local", "effective_target": "local", **binding})


def test_an_older_partner_chat_is_offered_nothing_it_cannot_keep(one_repository):
    sid = STORE.create_session(brain="brain", channel="agent:minh")
    assert ask(sid).json()["binding"] == {}
    assert send(sid) is None, "the message goes the usual way"
    # Chosen by hand it is still refused, and the chat is as free as before.
    assert put(sid, {}).status_code == 409
    assert ask(sid).json()["binding"] == {} and send(sid) is None


def test_a_chat_saved_under_the_full_name_is_offered_it_and_keeps_it(one_repository):
    sid = STORE.create_session(brain=HERE, channel="agent:minh")
    offered = ask(sid).json()["binding"]
    assert offered["full_name"] == "org/app"
    r = put(sid, {"target_preference": "local"})
    assert r.status_code == 200, r.text


def test_an_older_chat_of_a_project_can_still_send(one_repository):
    sid, project = STORE.create_session(brain="brain"), STORE.create_project("P", brain=HERE)
    STORE.set_project_repos(project, ["org/app"])
    STORE.set_project(sid, project)
    assert ask(sid).json()["binding"] == {} and send(sid) is None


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
