"""Build the golden data in this folder from the Python server. Run it only when the data format changes on purpose.

    python tests/contract/golden/generate.py            # write state/, brain/ and expected.json
    python tests/contract/golden/generate.py --check    # build again elsewhere and compare, write nothing

This is the one file here that imports server modules (config, sessions): the point is to capture what THEY write.
Keys, salts and times are fixed, but two builds are not the same byte for byte: every encryption uses a new random
vector, and the bytes of an SQLite file depend on the SQLite version. So --check opens the encrypted values first and
compares conversations.golden.db row by row.

Every secret below is made up. The encryption key is thrown away: it opens nothing but this test data.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import itertools
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from cryptography.fernet import Fernet, InvalidToken  # noqa: E402

import golden_data  # noqa: E402
import harness  # noqa: E402

FIXED_TIME = 1_790_000_000.0
TEST_KEY = base64.urlsafe_b64encode(hashlib.sha256(b"thinkos contract tests: throwaway key").digest())
USERNAME = "quản-trị"
PASSWORD = "golden-contract-mật-khẩu"
SALT = "00112233445566778899aabbccddeeff"
# path in settings.json -> made-up value. `backup` and `telegram` stay switched off, so nothing uses them.
SECRETS = {
    "model.openrouter_key": "contract-fake-openrouter-1111",
    "model.claude_oauth_token": "contract-fake-claude-token-2222",
    "telegram.token": "contract-fake-telegram-3333",
    "backup.token": "contract-fake-backup-khoá-4444",
    "voice.elevenlabs_key": "contract-fake-elevenlabs-5555",
    "packs.tokens.kho.example": "contract-fake-store-6666",
}
SESSIONS = (
    # (id, title, channel, flags, messages)
    ("golden-0001", "Báo cáo doanh thu tháng 9", "web", ("pin",), (
        ("user", "Cho anh xem doanh thu tháng 9 so với tháng 8 bằng tiếng Việt nhé"),
        ("assistant", "Doanh thu tháng 9 đạt 120 triệu, tăng 50% so với tháng 8.\n\n- Đơn hàng: 340\n- Tồn kho: 25"))),
    ("golden-0002", "Đổi trả đơn hàng", "web", (), (
        ("user", "Khách hỏi đổi đơn hàng A-B vì sai màu, trả lời sao?"),
        ("assistant", "Khách được đổi trong 7 ngày. Mã hoa_sen còn hàng, lỗi do kho thì miễn phí vận chuyển."))),
    ("golden-0003", "Decomposed letters", "web", (), (
        ("user", "Tie\u0302\u0301ng Vie\u0323\u0302t go\u0303 kie\u0302\u0309u ro\u031b\u0300i"),
        ("assistant", "Dấu \"nháy\" và <thẻ> & ký tự 🙂 giữ nguyên."))),
    ("golden-0004", "Chat đã cất", "web", ("archive",), (("user", "Ghi chú cũ về đơn hàng năm ngoái"),)),
    ("golden-0005", "Viết email cho khách", "agent:viet-email", (), (("user", "Soạn email tiếng Việt gửi khách"),)),
)
BRAIN = {
    "memory/MEMORY.md": "# Bộ nhớ - Index\n\n- [Xưng hô](facts/xung-ho.md): gọi chủ là anh\n",
    "memory/facts/xung-ho.md": "---\ntype: preference\ncreated: 2026-09-01\nupdated: 2026-09-02\n---\n"
                               "Gọi chủ là anh, xưng em.\n\n**Vì sao:** chủ dặn.\n",
    "agents/viet-email.md": "---\ntype: agent\nname: Viết email\nslug: viet-email\nrole: Soạn email cho khách\n"
                            "tags: [Marketing, Viết nội dung]\nskills: [tom-tat-hop]\nmodel: gpt-6-luna\n"
                            "model_provider: openai\nupdated: 2026-09-01\n---\nViết ngắn, lịch sự, tiếng Việt có dấu.\n",
    "skills/tom-tat-hop/SKILL.md": "---\nname: Tóm tắt họp\ndescription: \"Tóm tắt biên bản: thành danh sách việc\"\n"
                                   "group: Năng suất\n---\n## Quy trình\n\n1. Đọc biên bản.\n2. Liệt kê việc.\n",
    "workflows/cham-khach.md": "---\ntype: workflow\nname: Chăm khách\nslug: cham-khach\nstatus: off\n"
                               "group: Bán hàng\ndescription: Soạn rồi soát email\nsteps:\n- agent: viet-email\n"
                               "  task: \"Viết cho {{input}}\"\nupdated: 2026-09-01\n---\nSoạn rồi soát email\n",
    "Javis/loops/quet-don.md": "---\ntype: loop\nname: Quét đơn\nslug: quet-don\nenabled: false\nmode: suggest\n"
                               "goal: custom\ninterval_min: 120\nupdated: 2026-09-01\n---\nTìm đơn hàng chưa giao.\n",
    "wiki/Phễu bán hàng.md": "---\ntype: wiki\ntags: [bán-hàng]\n---\n# Phễu bán hàng\n\nXem [[Khách hàng]] và "
                             "[[Đơn hàng|đơn]]. #phễu\n\n- [ ] Gọi lại khách 📅 2026-10-01 ⏫\n- [x] Gửi báo giá\n",
    "wiki/Khách hàng.md": "# Khách hàng\n\nQuay lại [[Phễu bán hàng]].\n",
    "wiki/Đơn hàng.md": "# Đơn hàng\r\n\r\nFile này xuống dòng kiểu Windows.\r\n",
    "ghi chú/không dấu cách cuối.txt": "Không có dòng mới ở cuối",
}


def _set_path(tree: dict, path: str, value) -> None:
    head, *middle = path.split(".", 2)   # a host name may hold dots: at most two splits
    node = tree.setdefault(head, {})
    for part in middle[:-1]:
        node = node.setdefault(part, {})
    node[middle[-1]] = value


class _Clock:
    """time.time() that moves one second per call."""

    def __init__(self):
        self._steps = itertools.count()

    def __call__(self) -> float:
        return FIXED_TIME + next(self._steps)


def _build_state(work: Path, out: Path) -> dict:
    """Write settings.json, the key and the chat store through the server's own code. Returns the encryption samples."""
    os.environ.update(harness.build_env(work, port=0))
    state = work / "state"
    (state / ".secret_key").write_bytes(TEST_KEY)
    sys.path.insert(0, str(harness.SERVER_DIR))
    import config
    import secrets_store
    import sessions

    with mock.patch("time.time", _Clock()):
        settings = config.read_settings()
        password_hash, salt = config.hash_password(PASSWORD, SALT)
        settings.update(workspace_name="Trường Tư Duy", setup_done=True,
                        auth={"username": USERNAME, "password_hash": password_hash, "salt": salt})
        settings["locale"].update(ui_lang="vi", ui_lang_nguon="chon")
        for path, value in SECRETS.items():
            _set_path(settings, path, value)
        config.write_settings(settings)

        encrypted = secrets_store.encrypt("khoá bí mật có dấu 🙂")
        samples = [encrypted, "plain:khoá chưa mã hoá", "giá trị cũ không có tiền tố", "", "enc:khong-phai-fernet",
                   encrypted[:-6] + "AAAA=="]
        samples = [{"stored": s, "opens_to": secrets_store.decrypt(s)} for s in samples]

        store = sessions.SessionStore(state / "conversations.db")
        for session_id, title, channel, flags, messages in SESSIONS:
            store.create_session(brain="brain", engine="cli", title=title, session_id=session_id, channel=channel)
            for role, content in messages:
                store.append_message(session_id, role, content)
            if "pin" in flags:
                store.set_pinned(session_id, True)
            if "archive" in flags:
                store.archive(session_id, True)
        store.close()

    out.mkdir(parents=True)
    shutil.copyfile(state / "settings.json", out / "settings.golden.json")
    (out / "secret_key.txt").write_bytes(TEST_KEY + b"\n")
    source = sqlite3.connect(state / "conversations.db")
    try:   # one self-contained file: no -wal beside it
        source.execute("VACUUM INTO ?", (str(out / "conversations.golden.db"),))
    finally:
        source.close()
    return {"samples": samples}


def _build_brain(out: Path) -> None:
    for name, text in BRAIN.items():
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))


def _database_rows(path: Path) -> dict:
    """Every table's rows, without the shadow tables of the search index (the index is checked through queries)."""
    connection = sqlite3.connect(path)
    try:
        tables = [r[0] for r in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'messages_fts_%' ORDER BY name")]
        return {table: connection.execute(f'SELECT * FROM "{table}"').fetchall() for table in tables}
    finally:
        connection.close()


def _files(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file() and p.suffix != ".db"}


def _opened(node):
    """The JSON value with every encrypted text replaced by what it opens to."""
    if isinstance(node, dict):
        return {key: _opened(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_opened(value) for value in node]
    if isinstance(node, str) and node.startswith("enc:"):
        try:
            return "enc of " + Fernet(TEST_KEY).decrypt(node[len("enc:"):].encode()).decode("utf-8")
        except InvalidToken:
            return "enc of nothing"
    return node


def _opened_json(path: Path):
    return _opened(json.loads(path.read_text(encoding="utf-8")))


def build(target: Path) -> None:
    """The whole golden folder (state/, brain/, expected.json) into `target`."""
    with tempfile.TemporaryDirectory(prefix="thinkos-golden-", ignore_cleanup_errors=True) as work:
        encryption = _build_state(Path(work), target / "state")
    _build_brain(target / "brain")
    with mock.patch.multiple(golden_data, STATE_DIR=target / "state", BRAIN_DIR=target / "brain"):
        process = harness.ServerProcess(prepare=golden_data.install)
        try:
            server = process.start()
            with server.client() as client:
                client.post("/auth/login", data={"username": USERNAME, "password": PASSWORD}).raise_for_status()
                observed = golden_data.observe(client)
        finally:
            process.stop()
    expected = {
        "login": {"username": USERNAME, "password": PASSWORD},
        "secrets": SECRETS, "encryption": encryption["samples"],
        "brain_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(_files(target / "brain").items())},
        "observed": observed,
    }
    (target / "expected.json").write_text(json.dumps(expected, ensure_ascii=False, indent=1) + "\n", encoding="utf-8",
                                          newline="\n")


def check(built: Path) -> list:
    """What differs between a fresh build and the committed golden folder."""
    problems = []
    for part in ("state", "brain"):
        new, old = _files(built / part), _files(HERE / part)
        problems += [f"{part}/{name}" for name in sorted(new.keys() | old.keys())
                     if new.get(name) != old.get(name) and name != "settings.golden.json"]
    problems += [name for name in ("state/settings.golden.json", "expected.json")
                 if _opened_json(built / name) != _opened_json(HERE / name)]
    if _database_rows(built / "state/conversations.golden.db") != _database_rows(HERE / "state/conversations.golden.db"):
        problems.append("state/conversations.golden.db")
    return problems


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare with the committed data, write nothing")
    only_check = parser.parse_args().check
    with tempfile.TemporaryDirectory(prefix="thinkos-golden-out-", ignore_cleanup_errors=True) as folder:
        built = Path(folder) / "golden"
        build(built)
        if only_check:
            problems = check(built)
            print("differs: " + ", ".join(problems) if problems else "golden data is up to date")
            return 1 if problems else 0
        for part in ("state", "brain"):
            shutil.rmtree(HERE / part, ignore_errors=True)
            shutil.copytree(built / part, HERE / part)
        shutil.copyfile(built / "expected.json", HERE / "expected.json")
    print("golden data written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
