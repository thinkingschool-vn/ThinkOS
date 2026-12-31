"""The dashboard's files: who may cache what, and for how long. A wrong header here shows an old app after an update."""
import re

import pytest

from known_issues import known_issue

FOREVER = "public, max-age=31536000, immutable"


def test_page_is_public_and_never_stored(stranger):
    response = stranger.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert response.headers["cache-control"] == "no-cache, no-store, must-revalidate"


def test_page_asks_for_its_files_by_version_and_they_exist(stranger):
    urls = re.findall(r'(?:src|href)="(/static/[^"]+\.(?:js|css)\?v=[^"]+)"', stranger.get("/").text)
    assert urls
    for url in urls[:10]:
        response = stranger.get(url)
        assert response.status_code == 200, url
        assert response.headers["cache-control"] == FOREVER, url


def test_versioned_file_is_kept_for_a_year(stranger):
    assert stranger.get("/static/app.js?v=1").headers["cache-control"] == FOREVER
    assert "cache-control" not in stranger.get("/static/app.js").headers


@pytest.mark.parametrize("path", ["/static/freshness.js?v=1", "/static/i18n/vi.json", "/static/i18n/en.json?v=1",
                                  "/static/icon-192.png"])
def test_files_that_must_be_asked_for_again(stranger, path):
    assert stranger.get(path).headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("path", ["/static/app.js", "/static/i18n/vi.json", "/static/icon-192.png"])
def test_unchanged_file_answers_304(stranger, path):
    etag = stranger.get(path).headers["etag"]
    again = stranger.get(path, headers={"If-None-Match": etag})
    assert (again.status_code, again.content) == (304, b"")


def test_script_is_compressed_when_the_browser_can(stranger):
    packed = stranger.get("/static/app.js", headers={"Accept-Encoding": "gzip"})
    plain = stranger.get("/static/app.js", headers={"Accept-Encoding": "identity"})
    assert packed.headers["content-encoding"] == "gzip"
    assert "content-encoding" not in plain.headers
    assert packed.content == plain.content
    assert "javascript" in plain.headers["content-type"]


def test_robots_txt_is_public_and_service_worker_is_not(stranger, owner):
    robots = stranger.get("/robots.txt")
    assert robots.status_code == 200
    assert robots.text.rstrip().endswith("User-agent: *\nDisallow: /")
    assert stranger.get("/sw.js").status_code == 401
    assert owner.get("/sw.js").headers["cache-control"] == "no-cache"


def test_missing_file_is_404(stranger):
    assert stranger.get("/static/no-such-file.js").status_code == 404


@known_issue("a missing file asked for with ?v= is answered 404 with a one-year immutable cache header, so a browser may "
             "keep the miss after the file exists")
def test_missing_versioned_file_is_not_cached(stranger):
    assert "immutable" not in stranger.get("/static/no-such-file.js?v=1").headers.get("cache-control", "")
