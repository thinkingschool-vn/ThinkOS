"""Chats, brains and files: create, read, change, delete. Vietnamese names everywhere, because users have them."""
import pytest

CHANNEL = "coding:contract"
NOTE = "ghi chú/tệp đầu tiên.md"
TEXT = "# Xin chào\n\nDòng có dấu, emoji 🙂 và <thẻ>.\n"


@pytest.fixture
def chat(owner):
    response = owner.post("/sessions/new", data={"channel": CHANNEL})
    assert response.status_code == 200, response.text
    session_id = response.json()["id"]
    yield session_id
    owner.post(f"/sessions/{session_id}/delete")


def test_chat_life(owner, chat):
    body = owner.get(f"/sessions/{chat}").json()
    assert (body["id"], body["channel"], body["msg_count"], body["messages"]) == (chat, CHANNEL, 0, [])
    assert owner.post(f"/sessions/{chat}/rename", data={"title": "Kế hoạch tháng Mười"}).json() == {"ok": True}
    listed = owner.get("/sessions", params={"channel": CHANNEL}).json()["sessions"]
    assert [s["title"] for s in listed if s["id"] == chat] == ["Kế hoạch tháng Mười"]
    assert owner.post(f"/sessions/{chat}/delete").json()["ok"] is True
    assert owner.get(f"/sessions/{chat}").status_code == 404


def test_partner_chats_stay_out_of_the_main_list(owner, chat):
    assert chat not in [s["id"] for s in owner.get("/sessions").json()["sessions"]]


@pytest.mark.parametrize("channel, status", [("web", 400), ("agent:a/b", 400), ("agent:khong-co", 404)])
def test_chat_with_a_bad_channel_is_refused(owner, channel, status):
    assert owner.post("/sessions/new", data={"channel": channel}).status_code == status


def test_new_brain_is_listed_and_seeded(owner, brain):
    rows = [b for b in owner.get("/brains").json()["brains"] if b["name"] == brain.name]
    assert len(rows) == 1
    assert (rows[0]["path"], rows[0]["is_default"], rows[0]["parent"]) == (brain.path, False, "")
    listed = owner.get("/files/list", params={"brain": brain.path}).json()["items"]
    folders = {item["name"] for item in listed if item["type"] == "dir"}
    assert {"agents", "memory", "skills", "wiki", "workflows"} <= folders


def test_brain_names(owner, brain):
    assert owner.post("/brains/new", data={"name": brain.name}).status_code == 400   # already there
    assert owner.post("/brains/new", data={"name": ".."}).status_code == 400


def test_brain_delete_wants_the_name_twice(owner, brain):
    assert owner.post("/brains/delete", data={"name": brain.name, "confirm": "other"}).status_code == 400
    default = next(b["name"] for b in owner.get("/brains").json()["brains"] if b["is_default"])
    assert owner.post("/brains/delete", data={"name": default, "confirm": default}).status_code == 400


def _write(owner, brain, path, content, **extra):
    return owner.post("/files/write", data={"brain": brain.path, "path": path, "content": content, **extra})


def test_file_life(owner, brain):
    assert _write(owner, brain, NOTE, TEXT).json() == {"ok": True}
    where = {"brain": brain.path, "path": NOTE}
    body = owner.get("/files/read", params=where).json()
    assert (body["name"], body["content"], body["ext"], body["editable"]) == ("tệp đầu tiên.md", TEXT, ".md", True)
    assert owner.get("/files/raw", params=where).content == TEXT.encode("utf-8")
    assert owner.post("/files/rename", data={**where, "newname": "tên mới.md"}).json() == {"ok": True}
    assert owner.get("/files/read", params=where).status_code == 404
    items = owner.get("/files/list", params={"brain": brain.path, "path": "ghi chú"}).json()["items"]
    assert [(i["name"], i["type"], i["size"]) for i in items] == [("tên mới.md", "file", len(TEXT.encode("utf-8")))]
    assert owner.post("/files/delete", data={"brain": brain.path, "path": "ghi chú"}).json() == {"ok": True}
    assert owner.get("/files/read", params={"brain": brain.path, "path": "ghi chú/tên mới.md"}).status_code == 404


def test_new_file_and_rename_never_replace_another_file(owner, brain):
    _write(owner, brain, "một.md", "một")
    _write(owner, brain, "hai.md", "hai")
    taken = _write(owner, brain, "một.md", "đè lên", create="1")
    assert (taken.status_code, taken.json()["code"]) == (409, "exists")
    renamed = owner.post("/files/rename", data={"brain": brain.path, "path": "hai.md", "newname": "một.md"})
    assert (renamed.status_code, renamed.json()["code"]) == (409, "exists")
    assert owner.get("/files/read", params={"brain": brain.path, "path": "một.md"}).json()["content"] == "một"


def test_binary_file_is_not_shown_as_text(owner, brain):
    upload = owner.post("/files/upload", data={"brain": brain.path, "path": ""},
                        files={"file": ("dữ liệu.bin", b"\x00\xff\xfe\x80", "application/octet-stream")})
    assert upload.status_code == 200, upload.text
    assert owner.get("/files/read", params={"brain": brain.path, "path": "dữ liệu.bin"}).status_code == 415


@pytest.mark.parametrize("name", ["trang.html", "hình.svg"])
def test_active_content_is_served_in_a_sandbox(owner, brain, name):
    """A file in the brain can come from anywhere. Opened on the dashboard's own address it must not act as the owner."""
    _write(owner, brain, name, "<script>1</script>")
    headers = owner.get("/files/raw", params={"brain": brain.path, "path": name}).headers
    assert headers["content-security-policy"].startswith("sandbox")
    assert "allow-same-origin" not in headers["content-security-policy"]
    assert headers["x-content-type-options"] == "nosniff"


def test_download_is_an_attachment(owner, brain):
    _write(owner, brain, "tải về.txt", "x")
    for path, extra in (("/files/download", {}), ("/files/raw", {"dl": 1})):
        response = owner.get(path, params={"brain": brain.path, "path": "tải về.txt", **extra})
        assert response.headers["content-disposition"].startswith("attachment")
