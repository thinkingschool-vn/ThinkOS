"""No path takes a caller out of the brain, and the static folder shows nothing of the server's own files."""
from pathlib import Path
from urllib.parse import quote

import pytest

from harness import raw_request
from known_issues import known_issue

CANARY = "canary-outside-the-brain"
READS = ("read", "raw", "download", "view", "list", "zip", "resolve")
UP = ("../canary.md", "..\\canary.md", "../../canary.md", "wiki/../../canary.md", ".//../canary.md", "wiki/..\\..\\canary.md")


@pytest.fixture(scope="module")
def canary(server):
    """A file right beside the brains, where every "../" above points. Without the state folder only the refusals count."""
    if server.launched:
        for folder in (server.brains_dir, server.brains_dir.parent):
            (folder / "canary.md").write_text(CANARY, encoding="utf-8")


@pytest.mark.parametrize("path", UP)
@pytest.mark.parametrize("route", READS)
def test_read_outside_the_brain_is_refused(owner, brain, canary, route, path):
    response = owner.get(f"/files/{route}", params={"brain": brain.path, "path": path})
    assert response.status_code == 400
    assert CANARY not in response.text


@pytest.mark.parametrize("path", ["/etc/passwd", "C:/Windows/win.ini", "%2e%2e/canary.md", "....//canary.md"])
def test_absolute_or_disguised_path_shows_nothing(owner, brain, canary, path):
    for route in ("read", "raw", "download"):
        response = owner.get(f"/files/{route}", params={"brain": brain.path, "path": path})
        assert response.status_code in (400, 404)


@pytest.mark.parametrize("route, extra", [("write", {"content": "x"}), ("delete", {}), ("rename", {"newname": "x.md"}),
                                          ("mkdir", {"name": "x"})])
def test_write_outside_the_brain_is_refused(owner, brain, canary, server, route, extra):
    response = owner.post(f"/files/{route}", data={"brain": brain.path, "path": "../canary.md", **extra})
    assert response.status_code == 400
    if server.launched:
        assert (server.brains_dir / "canary.md").read_text(encoding="utf-8") == CANARY


def test_brain_root_cannot_be_deleted(owner, brain):
    assert owner.post("/files/delete", data={"brain": brain.path, "path": "."}).status_code == 400
    assert owner.get("/files/list", params={"brain": brain.path}).status_code == 200


@pytest.mark.parametrize("tail", ["../canary.md", "..%2fcanary.md", "%2e%2e/canary.md", "..%5ccanary.md"])
def test_old_brain_links_stay_inside_the_brain(server, owner_cookie, brain, canary, tail):
    response = raw_request(server, "GET", f"/brains/{quote(brain.name)}/{tail}", headers=owner_cookie)
    assert response.status == 400


@pytest.mark.parametrize("name", ["%2e%2e", "..%5c..", "."])
def test_old_brain_links_take_no_path_as_a_name(server, owner_cookie, canary, name):
    response = raw_request(server, "GET", f"/brains/{name}/canary.md", headers=owner_cookie)
    assert response.status in (400, 404)
    assert CANARY not in response.text


@pytest.mark.parametrize("path", ["/static/../VERSION", "/static/..%2fVERSION", "/static/%2e%2e/VERSION",
                                  "/static/..%5cVERSION", "/static/../server/config.py", "/static//etc/passwd",
                                  "/static/"])
def test_static_folder_has_no_way_out(server, path):
    assert raw_request(server, "GET", path).status == 404


OUTSIDE = ("the `brain` parameter takes any folder of the machine, and the file area is then that folder. "
           "JAVIS_FILES_ROOT=brain (the default on a public address) does not hold it")


@known_issue(OUTSIDE + ". The owner's session reads settings.json with the password hash, and could read .secret_key")
def test_brain_parameter_does_not_open_the_state_folder(owner, launched):
    response = owner.get("/files/read", params={"brain": str(launched.state_dir), "path": "settings.json"})
    assert "password_hash" not in response.text


@known_issue(OUTSIDE + ". Writing works too")
def test_brain_parameter_does_not_allow_writes_elsewhere(owner, launched):
    outside = Path(launched.state_dir).parent / "not-a-brain"
    outside.mkdir(exist_ok=True)
    owner.post("/files/write", data={"brain": str(outside), "path": "planted.md", "content": "x"})
    assert not (outside / "planted.md").exists()
