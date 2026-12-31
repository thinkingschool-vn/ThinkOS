"""Two-factor sign-in, seen from outside, on a server of its own.

No test waits for the clock. A code is accepted one 30-second step early or late and must be newer than the last one
used, so turning 2FA on uses the code of the current step and the sign-in uses the next one.
"""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from dataclasses import dataclass, field

import pytest

from bridge_forgery import forged_headers, stored_auth, verdict
from conftest import SESSION_COOKIE, own_server

STEP_S = 30
DIGITS = 6


def _step() -> int:
    return int(time.time() // STEP_S)


def _code(secret: str, step: int) -> str:
    """RFC 6238 with the defaults of every authenticator app."""
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10 ** DIGITS).zfill(DIGITS)


def _wrong_code(secret: str) -> str:
    near = {_code(secret, _step() + delta) for delta in range(-3, 4)}
    return next(code for code in (f"{n:0{DIGITS}d}" for n in range(10)) if code not in near)


def test_the_codes_of_this_file_follow_the_rfc():
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert [_code(secret, at // STEP_S) for at in (59, 1111111109, 2000000000)] == ["287082", "081804", "279037"]


@dataclass
class Protected:
    """A server with 2FA on, its owner's signed-in client, and the codes that are left."""
    server: object
    username: str
    password: str
    owner: object
    secret: str = ""
    used_step: int = 0
    recovery: list = field(default_factory=list)

    def turn_on(self):
        secret = self.owner.post("/auth/2fa/start").json()["secret"]
        step = _step()
        answer = self.owner.post("/auth/2fa/enable", data={"code": _code(secret, step)})
        assert answer.status_code == 200, answer.text
        self.secret, self.used_step, self.recovery = secret, step, answer.json()["recovery"]

    def sign_in(self, code=None, client=None, headers=None, password=None):
        data = {"username": self.username, "password": password or self.password}
        if code is not None:
            data["code"] = code
        if client is not None:
            return client.post("/auth/login", data=data, headers=headers)
        with self.server.client() as fresh:
            return fresh.post("/auth/login", data=data, headers=headers)


@pytest.fixture(scope="module")
def protected():
    with own_server() as (server, account), server.client() as owner:
        data = {"username": account.username, "password": account.password}
        assert owner.post("/auth/login", data=data).status_code == 200
        state = Protected(server, account.username, account.password, owner)
        # A wrong code does not turn it on.
        secret = owner.post("/auth/2fa/start").json()["secret"]
        assert owner.post("/auth/2fa/enable", data={"code": _wrong_code(secret)}).status_code == 400
        assert owner.get("/auth/status").json()["totp_enabled"] is False
        state.turn_on()
        yield state


def _assert_wants_code(answer):
    assert answer.status_code == 401
    assert (answer.json()["ok"], answer.json()["needs_2fa"]) == (False, True)
    assert "set-cookie" not in answer.headers


def _assert_signed_in(answer):
    assert (answer.status_code, answer.json()) == (200, {"ok": True})
    assert SESSION_COOKIE in answer.headers["set-cookie"]


def test_turning_it_on_gives_recovery_codes_once(protected):
    status = protected.owner.get("/auth/status").json()
    assert status["totp_enabled"] is True
    assert len(set(protected.recovery)) == len(protected.recovery) > 0
    assert protected.secret not in protected.owner.get("/settings").text


def test_the_password_alone_asks_for_a_code(protected):
    _assert_wants_code(protected.sign_in())
    _assert_wants_code(protected.sign_in(code=""))


def test_a_wrong_password_does_not_tell_that_there_is_a_second_step(protected):
    answer = protected.sign_in(password="wrong-password")
    assert answer.status_code == 401
    assert "needs_2fa" not in answer.json()


def test_a_code_works_once(protected):
    # The step used to turn 2FA on is spent. The next one may come up to 30 s early.
    spent = _code(protected.secret, protected.used_step)
    protected.used_step = max(protected.used_step + 1, _step())
    fresh = _code(protected.secret, protected.used_step)
    _assert_wants_code(protected.sign_in(code=spent))
    _assert_signed_in(protected.sign_in(code=fresh))
    _assert_wants_code(protected.sign_in(code=fresh))


def test_a_wrong_code_is_refused(protected):
    _assert_wants_code(protected.sign_in(code=_wrong_code(protected.secret)))
    _assert_wants_code(protected.sign_in(code="not-a-code"))


def test_a_recovery_code_works_once_however_it_is_typed(protected):
    left = protected.owner.get("/auth/status").json()["totp_recovery_left"]
    code = protected.recovery.pop()
    _assert_signed_in(protected.sign_in(code=code.lower().replace("-", " ")))
    assert protected.owner.get("/auth/status").json()["totp_recovery_left"] == left - 1
    _assert_wants_code(protected.sign_in(code=code))


def test_a_forged_verdict_does_not_replace_the_code(protected):
    auth = stored_auth(protected.server.state_dir)
    wrong = _wrong_code(protected.secret)
    claims = ({"totp_step": _step() + 1}, {"recovery": auth["totp"]["recovery"][0]["hash"]})
    for claim in claims:
        for code in ("", wrong):
            says_right = verdict(auth, protected.password, code, totp_secret=protected.secret, **claim)
            _assert_wants_code(protected.sign_in(code=code, headers=forged_headers(says_right)))
    # Nothing was spent on the way.
    assert stored_auth(protected.server.state_dir)["totp"] == auth["totp"]


def test_changing_the_password_ends_the_other_sessions(protected):
    with protected.server.client() as other:
        _assert_signed_in(protected.sign_in(code=protected.recovery.pop(), client=other))
        assert other.get("/settings").status_code == 200
        new_password = secrets.token_urlsafe(16)
        refused = protected.owner.post("/auth/password", data={"current_password": "wrong", "password": new_password})
        assert refused.status_code == 401
        assert other.get("/settings").status_code == 200
        changed = protected.owner.post("/auth/password", data={"current_password": protected.password,
                                                               "password": new_password})
        assert changed.status_code == 200
        old_password, protected.password = protected.password, new_password
        assert other.get("/settings").status_code == 401
        assert protected.owner.get("/settings").status_code == 200
    # The old password is dead, the new one works, and the second step is still on.
    assert "needs_2fa" not in protected.sign_in(password=old_password).json()
    _assert_wants_code(protected.sign_in())
    _assert_signed_in(protected.sign_in(code=protected.recovery.pop()))


def test_turning_it_off_takes_the_password_and_a_code(protected):
    def turn_off(**data):
        return protected.owner.post("/auth/2fa/disable", data=data)

    assert turn_off(password="wrong-password", code=protected.recovery[-1]).status_code == 401
    assert turn_off(password=protected.password).status_code == 401
    assert turn_off(password=protected.password, code=_wrong_code(protected.secret)).status_code == 401
    assert protected.owner.get("/auth/status").json()["totp_enabled"] is True
    assert turn_off(password=protected.password, code=protected.recovery.pop()).status_code == 200
    assert protected.owner.get("/auth/status").json()["totp_enabled"] is False
    _assert_signed_in(protected.sign_in())
    protected.turn_on()   # for whichever test runs next
    _assert_wants_code(protected.sign_in())
