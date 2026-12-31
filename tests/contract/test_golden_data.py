"""Data written by the Python server, read back: first from the files alone, then by a server that starts on them."""
import hashlib
import json
import sqlite3

import pytest
from cryptography.fernet import Fernet, InvalidToken

import golden_data


@pytest.fixture(scope="module")
def expected() -> dict:
    return golden_data.load_expected()


@pytest.fixture(scope="module")
def key() -> Fernet:
    return Fernet((golden_data.STATE_DIR / "secret_key.txt").read_bytes().strip())


def _open(key: Fernet, stored: str) -> str:
    """The rule for a stored secret, written out again from the outside: the reference for another language."""
    if stored.startswith("plain:"):
        return stored[len("plain:"):]
    if stored.startswith("enc:"):
        try:
            return key.decrypt(stored[len("enc:"):].encode("ascii")).decode("utf-8")
        except InvalidToken:
            return ""
    return stored


def test_encryption_samples(expected, key):
    for sample in expected["encryption"]:
        assert _open(key, sample["stored"]) == sample["opens_to"], sample


def test_settings_file_holds_only_encrypted_secrets(expected, key):
    text = (golden_data.STATE_DIR / "settings.golden.json").read_text(encoding="utf-8")
    settings = json.loads(text)
    for path, secret in expected["secrets"].items():
        section, name = path.split(".", 1)
        node = settings[section]
        if name.startswith("tokens."):
            node, name = node["tokens"], name[len("tokens."):]
        assert node[name].startswith("enc:"), path
        assert _open(key, node[name]) == secret, path
        assert secret not in text


def test_password_hash_rule(expected):
    auth = json.loads((golden_data.STATE_DIR / "settings.golden.json").read_text(encoding="utf-8"))["auth"]
    computed = hashlib.pbkdf2_hmac("sha256", expected["login"]["password"].encode(), auth["salt"].encode(), 120_000).hex()
    assert auth["password_hash"] == computed


def test_brain_files_are_untouched(expected):
    actual = {name: hashlib.sha256((golden_data.BRAIN_DIR / name).read_bytes()).hexdigest()
              for name in golden_data.brain_files()}
    assert actual == expected["brain_sha256"]


def test_chat_store_opens_alone(expected):
    path = (golden_data.STATE_DIR / "conversations.golden.db").as_uri() + "?mode=ro&immutable=1"
    connection = sqlite3.connect(path, uri=True)
    try:
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        found = connection.execute("SELECT m.session_id FROM messages_fts JOIN messages m ON m.id = messages_fts.rowid "
                                   "WHERE messages_fts MATCH ? ORDER BY m.id", ("tiếng Việt",)).fetchall()
    finally:
        connection.close()
    wanted = next(s["results"] for s in expected["observed"]["search"] if s["query"] == "tiếng Việt")
    assert sorted(row[0] for row in found) == sorted(r["session_id"] for r in wanted)


@pytest.fixture(scope="module")
def observed(golden_client) -> dict:
    return golden_data.observe(golden_client)


@pytest.mark.parametrize("part", sorted(golden_data.load_expected()["observed"]))
def test_server_reads_the_golden_data(expected, observed, part):
    assert observed[part] == expected["observed"][part]


def test_server_never_shows_the_golden_secrets(expected, golden_client):
    response = golden_client.get("/settings")
    body, text = response.json(), response.text
    assert body["workspace_name"] == "Trường Tư Duy"
    assert "enc:" not in text and "password_hash" not in text
    stored = json.loads((golden_data.STATE_DIR / "settings.golden.json").read_text(encoding="utf-8"))["auth"]
    assert stored["password_hash"] not in text and stored["salt"] not in text
    for path, secret in expected["secrets"].items():
        assert secret not in text, path
    # Set and readable by the server: the last four characters are the proof that it opened them.
    assert body["model"]["openrouter_key"].endswith("1111")
    assert body["telegram"]["token"].endswith("3333")
    assert body["backup"]["token"].endswith("4444")
    assert body["voice"]["elevenlabs_key"].endswith("5555")
