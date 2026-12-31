"""Settings read and write. A secret goes in, and never comes back out."""
import json

import pytest

FAKE_KEY = "contract-fake-key-never-real-WXYZ"


def _save(client, section, data):
    return client.post("/settings", data={"section": section, "data": json.dumps(data)})


def test_password_never_leaves_the_server(owner, account):
    response = owner.get("/settings")
    assert response.json()["auth"] == {"username": account.username, "has_password": True}
    assert "password_hash" not in response.text


def test_saved_key_comes_back_masked(owner):
    assert _save(owner, "model", {"openrouter_key": FAKE_KEY}).json() == {"ok": True}
    response = owner.get("/settings")
    model = response.json()["model"]
    assert model["openrouter_key_set"] is True
    assert model["openrouter_key"] == "\u2022\u2022\u2022\u2022WXYZ"
    assert FAKE_KEY not in response.text and "enc:" not in response.text


def test_saved_key_is_encrypted_on_disk(launched, owner):
    assert _save(owner, "model", {"openrouter_key": FAKE_KEY}).status_code == 200
    text = (launched.state_dir / "settings.json").read_text(encoding="utf-8")
    assert FAKE_KEY not in text
    assert json.loads(text)["model"]["openrouter_key"].startswith("enc:")


def test_plain_setting_round_trip(owner):
    before = owner.get("/settings").json()["locale"]["tz"]
    try:
        assert _save(owner, "locale", {"tz": "Asia/Tokyo"}).json() == {"ok": True}
        assert owner.get("/settings").json()["locale"]["tz"] == "Asia/Tokyo"
    finally:
        _save(owner, "locale", {"tz": before})


@pytest.mark.parametrize("section, data", [("locale", '{"tz": "Mars/Olympus"}'), ("locale", "not json"),
                                           ("no-such-section", "{}")])
def test_bad_settings_are_refused(owner, section, data):
    response = owner.post("/settings", data={"section": section, "data": data})
    assert response.status_code == 400
    assert response.json()["ok"] is False
