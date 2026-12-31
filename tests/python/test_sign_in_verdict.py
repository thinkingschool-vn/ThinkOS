"""A sign-in checked by the Rust server counts only when it matches what Python reads itself (dot-2-dac-ta.md, 2.4).

    python tests/run.py sign_in_verdict      (no network)
"""
from _paths import ROOT, SERVER  # noqa: F401

import hashlib
import json
import os
import sys
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="thinkos-verdict-test-")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import pytest  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import config as cfgmod  # noqa: E402
import main  # noqa: E402
import secrets_store  # noqa: E402
import sign_in_verdict as siv  # noqa: E402
import totp  # noqa: E402

PASSWORD = "matkhau 123 é"
SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
RECOVERY = ["ABCD-EFGH", "JKMN-PQRS"]


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@pytest.fixture(autouse=True)
def account():
    main._LOGIN_FAILS.clear()
    cfg = cfgmod.read_settings()
    password_hash, salt = cfgmod.hash_password(PASSWORD)
    cfg["auth"] = {"username": "admin", "password_hash": password_hash, "salt": salt}
    cfgmod.write_settings(cfg)


def two_factor(last_step=0):
    cfgmod.totp_set(secret=SECRET, enabled=True, recovery=RECOVERY, last_step=last_step)


def line(code="", password=PASSWORD, **changes):
    """The header the Rust server would send now, with `changes` on top."""
    said = {"v": 1, "auth": siv.auth_digest(cfgmod.read_settings()), "password_sha256": sha(password),
            "code_sha256": sha(code), "password_ok": True, "totp_step": None}
    return json.dumps({**said, **changes}).encode()


def sign_in(monkeypatch, header, code="", password=PASSWORD, username="admin"):
    """POST /auth/login as the bridge hands it over. Returns the answer and how often Python hashed a password."""
    runs = []
    real = cfgmod.hash_password
    monkeypatch.setattr(cfgmod, "hash_password", lambda *a, **k: runs.append(1) or real(*a, **k))

    async def app(scope, receive, send):
        if scope["type"] == "http" and header is not None:
            scope[siv.SCOPE_KEY] = siv.parse(header)
        await main.app(scope, receive, send)

    answer = TestClient(app).post("/auth/login", data={"username": username, "password": password, "code": code})
    monkeypatch.setattr(cfgmod, "hash_password", real)
    return answer, len(runs)


def machine_key(text):
    """What secrets_store holds for a key file: False when there is none it can use."""
    try:
        return Fernet(text or "")
    except ValueError:
        return False


def test_python_takes_what_the_rust_check_says(monkeypatch):
    """parity.json holds, for each made-up account, the verdict that the Rust crate is tested to give. Python must accept
    every yes among them against settings it reads itself, and nothing else: otherwise the Rust check is never used."""
    path = ROOT / "rust/crates/thinkos-config/tests/fixtures/parity.json"
    used = 0
    for case in json.loads(path.read_text(encoding="utf-8"))["cases"]:
        monkeypatch.setattr(secrets_store, "_fernet", machine_key(case["key_file"]))
        cfg = cfgmod._transform_secret_fields(json.loads(json.dumps(case["settings"])), secrets_store.decrypt)
        for attempt in case["attempts"]:
            said = attempt["expected"]
            if said is None:
                continue
            took = siv.confirmed(siv.parse(json.dumps(said).encode()), cfg, attempt["password"], attempt["code"])
            assert (took is not None) == said["password_ok"], (case["name"], attempt["name"])
            used += took is not None
    assert used > 20


def test_the_digests_do_not_show_in_debug_output():
    assert sha(PASSWORD) not in repr(siv.parse(line()))


def test_the_digest_is_the_one_the_specification_describes():
    auth = {"password_hash": "h", "salt": "s"}
    assert siv.auth_digest({"auth": auth}) == sha("h\ns\n0\n")
    second = {"enabled": True, "secret": "K", "recovery": [{"hash": "a", "salt": "b"}, {"hash": "c", "salt": "d"}]}
    assert siv.auth_digest({"auth": {**auth, "totp": second}}) == sha("h\ns\n1\nK\na:b\nc:d")
    # A key that cannot be decrypted reads as empty, and 2FA still counts as on.
    assert siv.auth_digest({"auth": {**auth, "totp": {"enabled": True, "secret": ""}}}) == sha("h\ns\n1\n")


@pytest.mark.parametrize("cfg", [
    {}, {"auth": None}, {"auth": {"password_hash": "h"}}, {"auth": {"password_hash": "", "salt": "s"}},
    {"auth": {"password_hash": 5, "salt": "s"}}, {"auth": {"password_hash": "h", "salt": "s", "totp": []}},
    {"auth": {"password_hash": "h", "salt": "s", "totp": {"recovery": "x"}}},
    {"auth": {"password_hash": "h", "salt": "s", "totp": {"recovery": ["x"]}}},
    {"auth": {"password_hash": "h", "salt": "s", "totp": {"recovery": [{"hash": "a"}]}}},
])
def test_odd_settings_have_no_digest(cfg):
    assert siv.auth_digest(cfg) is None


@pytest.mark.parametrize("changes", [
    {"v": 2}, {"v": True}, {"auth": ""}, {"auth": "A" * 64}, {"password_sha256": None}, {"code_sha256": 1},
    {"password_ok": 1}, {"password_ok": "true"}, {"totp_step": "5"}, {"totp_step": True}, {"totp_step": 5.0},
    {"totp_step": -1},
])
def test_a_verdict_of_another_shape_is_dropped(changes):
    assert siv.parse(line()) is not None
    assert siv.parse(line(**changes)) is None


@pytest.mark.parametrize("raw", [b"", b"{", b"[]", b"null", b"\xff", b"{}", b"[" * 5000, b" " * 5000 + b"{}"])
def test_garbage_is_dropped(raw):
    assert siv.parse(raw) is None


def test_a_matching_verdict_saves_the_password_check(monkeypatch):
    answer, runs = sign_in(monkeypatch, line())
    assert (answer.status_code, answer.json(), runs) == (200, {"ok": True}, 0)
    assert "javis_session" in answer.cookies


def test_without_a_verdict_python_checks_by_itself(monkeypatch):
    answer, runs = sign_in(monkeypatch, None)
    assert answer.status_code == 200 and runs > 0


@pytest.mark.parametrize("field", ["auth", "password_sha256", "code_sha256"])
def test_one_wrong_digest_and_python_checks_by_itself(monkeypatch, field):
    right, runs = sign_in(monkeypatch, line(**{field: sha("other")}))
    assert right.status_code == 200 and runs > 0
    header = line(password="wrong", **({field: sha("other")}))
    assert sign_in(monkeypatch, header, password="wrong")[0].status_code == 401


def test_a_verdict_for_another_password_opens_nothing(monkeypatch):
    assert sign_in(monkeypatch, line(), password="wrong")[0].status_code == 401


def test_a_blank_password_opens_nothing(monkeypatch):
    assert sign_in(monkeypatch, line(password="  "), password="  ")[0].status_code == 401


def test_a_verdict_made_before_the_password_changed_opens_nothing(monkeypatch):
    header = line()
    cfg = cfgmod.read_settings()
    cfg["auth"].update(zip(("password_hash", "salt"), cfgmod.hash_password("a new one")))
    cfgmod.write_settings(cfg)
    assert sign_in(monkeypatch, header)[0].status_code == 401


def test_python_repeats_a_check_that_failed(monkeypatch):
    # The owner's name must not answer faster than an unknown one, so a refusal costs what it always did.
    answer, runs = sign_in(monkeypatch, line(password="wrong", password_ok=False), password="wrong")
    assert answer.status_code == 401 and runs == 2
    assert sign_in(monkeypatch, line(password_ok=False))[0].status_code == 200


def test_the_username_is_still_python_s_to_check(monkeypatch):
    assert sign_in(monkeypatch, line(), username="someone")[0].status_code == 401


def test_the_code_is_still_asked_for(monkeypatch):
    two_factor()
    answer, _ = sign_in(monkeypatch, line())
    assert answer.status_code == 401 and answer.json()["needs_2fa"]


def test_a_time_step_is_spent_by_python(monkeypatch):
    two_factor()
    step = totp.buoc_hien_tai()
    header = line(code="123456", totp_step=step)
    monkeypatch.setattr(totp, "kiem", lambda *a, **k: None)   # so only the verdict can let this through
    assert sign_in(monkeypatch, header, code="123456")[0].status_code == 200
    assert cfgmod.totp_last_step() == step
    assert sign_in(monkeypatch, header, code="123456")[0].status_code == 401   # the same code again


@pytest.mark.parametrize("away", [-10, 10, 10 ** 9])
def test_a_time_step_far_from_now_is_not_used(monkeypatch, away):
    two_factor()
    header = line(code="123456", totp_step=totp.buoc_hien_tai() + away)
    monkeypatch.setattr(totp, "kiem", lambda *a, **k: None)
    assert sign_in(monkeypatch, header, code="123456")[0].status_code == 401
    assert cfgmod.totp_last_step() == 0


def test_a_step_counts_only_with_a_right_password(monkeypatch):
    two_factor()
    header = line(code="123456", password_ok=False, totp_step=totp.buoc_hien_tai())
    monkeypatch.setattr(totp, "kiem", lambda *a, **k: None)
    assert sign_in(monkeypatch, header, code="123456")[0].status_code == 401


def test_a_recovery_code_is_always_checked_by_python(monkeypatch):
    two_factor()
    stored = cfgmod.read_settings()["auth"]["totp"]["recovery"]
    claim = line(code="ZZZZ-ZZZZ", recovery=stored[0]["hash"])   # not part of the format: ignored
    assert sign_in(monkeypatch, claim, code="ZZZZ-ZZZZ")[0].status_code == 401
    assert cfgmod.totp_recovery_left() == 2
    assert sign_in(monkeypatch, line(code=RECOVERY[1]), code=RECOVERY[1])[0].status_code == 200
    assert cfgmod.read_settings()["auth"]["totp"]["recovery"] == [stored[0]]


def test_the_real_code_still_works_with_a_verdict_that_found_none(monkeypatch):
    two_factor()
    code = totp.ma_cua_buoc(SECRET, totp.buoc_hien_tai())
    assert sign_in(monkeypatch, line(code=code), code=code)[0].status_code == 200


def test_a_caller_cannot_send_a_verdict(monkeypatch):
    # Without the bridge the header is only a header: nothing reads it.
    header = {"x-thinkos-sign-in": line(password="wrong").decode()}
    answer = TestClient(main.app).post("/auth/login", data={"username": "admin", "password": "wrong"}, headers=header)
    assert answer.status_code == 401


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
