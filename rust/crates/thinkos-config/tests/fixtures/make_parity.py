"""Writes parity.json: what the real Python code answers for throwaway accounts, for tests/parity.rs to match.

Regenerate from the repository root with a Python that has the server requirements:

    PYTHONUTF8=1 python rust/crates/thinkos-config/tests/fixtures/make_parity.py

Encrypted values differ on every run (Fernet uses a random IV), the expected answers do not.
Everything here is made up: no value comes from a real installation.
"""
import base64
import hashlib
import json
import os
import sys
import tempfile
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVER = HERE.parents[4] / "server"

# Set before the first import: config.py fixes its paths at import time.
os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="thinkos-parity-")
sys.path.insert(0, str(SERVER))

import config  # noqa: E402
import secrets_store  # noqa: E402
import totp  # noqa: E402

MACHINE_KEY = base64.urlsafe_b64encode(bytes(range(32))).decode()
OTHER_KEY = base64.urlsafe_b64encode(bytes(range(32, 64))).decode()
SALT = "00112233445566778899aabbccddeeff"
TOTP = "JBSWY3DPEHPK3PXP"
NOW = 1_800_000_015
STEP = totp.buoc_hien_tai(NOW)
RECOVERY = ["ABCD-EFGH", "JKMN-PQRS", "2345-6789"]


def use_state(folder: Path) -> None:
    config.SETTINGS_PATH = folder / "settings.json"
    secrets_store._KEY_PATH = folder / ".secret_key"
    secrets_store._fernet = None
    forget_cache()


def forget_cache() -> None:
    config._SETTINGS_CACHE.update(sig=None, cfg=None)
    config._SETTINGS_SIG.drop()


def encrypted(value: str, key: str) -> str:
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / ".secret_key").write_text(key, encoding="ascii")
        use_state(Path(folder))
        return secrets_store.encrypt_required(value)


def account(password: str, two_factor=None) -> dict:
    digest, salt = config.hash_password(password, SALT)
    auth = {"username": "owner", "password_hash": digest, "salt": salt}
    if two_factor is not None:
        auth["totp"] = two_factor
    return {"auth": auth}


def two_factor(secret: str, last_step=0, enabled=True) -> dict:
    codes = [dict(zip(("hash", "salt"), config.hash_password(code, f"{SALT}{i}")))
             for i, code in enumerate(RECOVERY)]
    return {"enabled": enabled, "secret": secret, "recovery": codes, "last_step": last_step}


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def expected(password: str, code: str, unix_seconds: int):
    forget_cache()
    cfg = config.read_settings()
    if not config.auth_enabled(cfg) or not code.isascii():
        return None
    auth = cfg["auth"]
    block = auth.get("totp") or {}
    secret = config.totp_secret(cfg)
    # The digest of section 2.4 of docs/dev/rust/dot-2-dac-ta.md.
    lines = [auth["password_hash"], auth["salt"], "1" if block.get("enabled") else "0", secret]
    lines += [f"{entry['hash']}:{entry['salt']}" for entry in block.get("recovery") or []]
    password_ok = config.verify_password(password, cfg)
    step = None
    typed = code.strip()
    if password_ok and block.get("enabled") and typed:
        step = totp.kiem(secret, typed, buoc_da_dung=config.totp_last_step(cfg), luc=unix_seconds)
    return {
        "v": 1,
        "auth": sha256("\n".join(lines)),
        "password_sha256": sha256(password),
        "code_sha256": sha256(code),
        "password_ok": password_ok,
        "totp_step": step,
    }


def case(name: str, settings: dict, attempts: list, key_file=MACHINE_KEY) -> dict:
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary)
        (folder / "settings.json").write_text(json.dumps(settings, ensure_ascii=False), encoding="utf-8")
        if key_file is not None:
            (folder / ".secret_key").write_bytes(key_file.encode("ascii"))
        use_state(folder)
        has_password = config.auth_enabled(config.read_settings())
        results = []
        for label, password, code, unix_seconds in attempts:
            if key_file is None:  # Python makes a new key when there is none
                (folder / ".secret_key").unlink(missing_ok=True)
                use_state(folder)
            results.append({"name": label, "password": password, "code": code, "unix_seconds": unix_seconds,
                            "expected": expected(password, code, unix_seconds)})
    return {"name": name, "settings": settings, "key_file": key_file, "has_password": has_password,
            "attempts": results}


def code_at(step: int, secret=TOTP) -> str:
    return totp.ma_cua_buoc(secret, step)


def damaged(token: str) -> str:
    """The same token with one character of its signature changed."""
    at = len(token) - 10
    return token[:at] + ("B" if token[at] == "A" else "A") + token[at + 1:]


def build_cases() -> list:
    good = "correct horse"
    vietnamese = "Mật khẩu của Thử Nghiệm ☀ 2024"
    spaced = "old habit "
    token = encrypted(TOTP, MACHINE_KEY)
    foreign = encrypted(TOTP, OTHER_KEY)
    now = code_at(STEP)

    def codes(label_codes):
        return [(label, good, code, NOW) for label, code in label_codes]

    basic = [("right", good), ("wrong", "correct horsf"), ("other case", "Correct horse"),
             ("trailing space", good + " "), ("unusual whitespace around", "\u00a0\x1c" + good + "\u3000\x1f\x85"),
             ("line ends", "\t" + good + "\r\n"), ("zero width space is not whitespace", good + "\u200b"),
             ("empty", ""), ("only whitespace", " \t\u2003 ")]
    lost_key = codes([("six digits", now), ("recovery still works", "abcd efgh"), ("no code", "")])
    return [
        case("password only", account(good),
             [(label, password, "", NOW) for label, password in basic] + [("code nobody asked for", good, now, NOW)]),
        case("vietnamese password", account(vietnamese),
             [("right", vietnamese, "", NOW), ("decomposed", unicodedata.normalize("NFD", vietnamese), "", NOW),
              ("ideographic space", vietnamese + "\u3000", "", NOW), ("upper", vietnamese.upper(), "", NOW)]),
        case("hash stored with a space", account(spaced),
             [("as stored", spaced, "", NOW), ("cleaned", spaced.strip(), "", NOW),
              ("two spaces", spaced + " ", "", NOW)]),
        case("two factor, previous step used", account(good, two_factor(token, last_step=STEP - 1)), codes([
            ("current", now), ("reused", code_at(STEP - 1)), ("next", code_at(STEP + 1)),
            ("too early", code_at(STEP + 2)), ("grouped", f"{now[:3]} {now[3:]}"),
            ("dashed", f" {now[:3]}-{now[3:]} "), ("five digits", now[:5]), ("seven digits", now + "1"),
            ("recovery", RECOVERY[0]), ("recovery lower", "jkmn-pqrs"), ("recovery joined", "abcdefgh"),
            ("recovery spaced", "  Ab Cd ef GH "), ("recovery of digits", "23456789"),
            ("recovery with left out letters", "ABCD-0O1IL-EFGH"), ("recovery too long", "ABCD-EFGH-J"),
            ("recovery wrong", "WXYZ-WXYZ"), ("empty", ""), ("blank", "   "), ("full width digits", "１２３４５６"),
            ("accented", now + "é"),
        ]) + [("wrong password, right code", "nope", now, NOW),
              ("wrong password, recovery", "nope", RECOVERY[0], NOW)]),
        case("two factor, never used", account(good, two_factor(token)),
             [("previous", good, code_at(STEP - 1), NOW), ("two back", good, code_at(STEP - 2), NOW),
              ("first step", good, code_at(1), 30), ("step zero is never taken", good, code_at(0), 30),
              ("start of time", good, code_at(1), 0)]),
        case("all used", account(good, two_factor(token, last_step=STEP + 1)),
             codes([("current", now), ("next", code_at(STEP + 1)), ("recovery", RECOVERY[1])])),
        case("key of another machine", account(good, two_factor(foreign)), lost_key),
        case("broken key file", account(good, two_factor(token)), lost_key, key_file="not a key"),
        case("short key file", account(good, two_factor(token)), lost_key, key_file="c2hvcnQ="),
        case("no key file", account(good, two_factor(token)), lost_key, key_file=None),
        case("key file with a line end", account(good, two_factor(token)), codes([("current", now)]),
             key_file=MACHINE_KEY + "\r\n"),
        case("damaged token", account(good, two_factor(damaged(token))), lost_key),
        case("plain prefix, typed by hand", account(good, two_factor("plain:jbsw y3dp ehpk 3pxp")),
             codes([("current", now)])),
        case("no prefix", account(good, two_factor(TOTP)), codes([("current", now)])),
        case("secret of odd length", account(good, two_factor("plain:JBSWY3DPEHPK3PXPJB")),
             codes([("current", code_at(STEP, "JBSWY3DPEHPK3PXPJB"))])),
        case("setup not confirmed", account(good, two_factor(token, enabled=False)),
             codes([("current", now), ("recovery", RECOVERY[0])])),
        case("enabled without a secret", account(good, two_factor("")),
             codes([("current", now), ("recovery", RECOVERY[0])])),
        case("totp is null", {"auth": account(good)["auth"] | {"totp": None}}, codes([("current", now)])),
        case("no password", {"auth": {"username": "", "password_hash": "", "salt": ""}}, codes([("any", "")])),
        case("empty object", {}, codes([("any", "")])),
    ]


def main() -> None:
    fixtures = {
        "spaces": [point for point in range(sys.maxunicode + 1) if chr(point).isspace()],
        "cases": build_cases(),
    }
    target = HERE / "parity.json"
    target.write_text(json.dumps(fixtures, indent=1) + "\n", encoding="utf-8", newline="\n")
    attempts = sum(len(item["attempts"]) for item in fixtures["cases"])
    print(f"{target.name}: {len(fixtures['cases'])} cases, {attempts} attempts")


if __name__ == "__main__":
    main()
