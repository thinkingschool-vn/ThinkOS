//! What the static files module answers itself, and what it leaves to Python (`None`).
#![allow(clippy::unwrap_used)] // The helpers here are test code too, which clippy cannot see.

use std::{
    fs::{self, File},
    io::Read,
    path::Path,
    time::{Duration, UNIX_EPOCH},
};

use http_body_util::BodyExt;
use hyper::{HeaderMap, Method, Request, Response, StatusCode, Uri};
use tempfile::TempDir;
use thinkos_server::{body::ResponseBody, static_files::StaticFiles};

const MODIFIED: u64 = 1_767_139_200;
const MODIFIED_TEXT: &str = "Wed, 31 Dec 2025 00:00:00 GMT";
/// md5 of "1767139200.0-2000", the way Starlette makes it.
const DATA_ETAG: &str = "\"1f6e0e2701eea522d15be80d2f594a5e\"";
const FOREVER: &str = "public, max-age=31536000, immutable";
const ROBOTS: &str = "noindex, nofollow, noarchive, nosnippet, noimageindex, noai, noimageai";

struct App {
    root: TempDir,
    files: StaticFiles,
}

struct Answer {
    status: StatusCode,
    headers: HeaderMap,
    body: Vec<u8>,
}

impl Answer {
    fn header(&self, name: &str) -> Option<&str> {
        self.headers.get(name).map(|value| value.to_str().unwrap())
    }

    fn names(&self) -> Vec<&str> {
        let mut names: Vec<_> = self.headers.keys().map(|name| name.as_str()).collect();
        names.sort_unstable();
        names
    }
}

fn write(root: &Path, relative: &str, body: &[u8]) {
    let path = root.join("dashboard").join(relative);
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(&path, body).unwrap();
    File::options()
        .write(true)
        .open(&path)
        .unwrap()
        .set_modified(UNIX_EPOCH + Duration::from_secs(MODIFIED))
        .unwrap();
}

fn app() -> App {
    let root = TempDir::new().unwrap();
    write(root.path(), "logos/data.json", &[b'a'; 2000]);
    write(root.path(), "logos/small.svg", &[b's'; 30]);
    write(root.path(), "logos/empty.svg", b"");
    write(root.path(), "logos/big.png", &[b'p'; 3000]);
    write(root.path(), "page.html", b"<p>hello</p>");
    write(root.path(), "i18n/vi.json", b"{}");
    fs::write(root.path().join("secret.json"), b"secret").unwrap();
    let files = StaticFiles::new(root.path());
    App { root, files }
}

impl App {
    async fn response(
        &self,
        method: Method,
        target: &str,
        headers: &[(&str, &str)],
        password_set: bool,
    ) -> Option<Response<ResponseBody>> {
        let mut request = Request::builder().method(method).uri(target);
        if !headers.iter().any(|(name, _)| *name == "host") {
            request = request.header("host", "127.0.0.1:8123");
        }
        for (name, value) in headers {
            request = request.header(*name, *value);
        }
        let (parts, ()) = request.body(()).unwrap().into_parts();
        self.files.answer(&parts, move || password_set).await
    }

    async fn get(&self, target: &str, headers: &[(&str, &str)]) -> Option<Answer> {
        read(self.response(Method::GET, target, headers, false).await?).await
    }

    async fn head(&self, target: &str, headers: &[(&str, &str)]) -> Option<Answer> {
        read(self.response(Method::HEAD, target, headers, false).await?).await
    }
}

async fn read(response: Response<ResponseBody>) -> Option<Answer> {
    let (parts, body) = response.into_parts();
    Some(Answer {
        status: parts.status,
        headers: parts.headers,
        body: body.collect().await.unwrap().to_bytes().to_vec(),
    })
}

fn gunzip(data: &[u8]) -> Vec<u8> {
    let mut plain = Vec::new();
    flate2::read::GzDecoder::new(data)
        .read_to_end(&mut plain)
        .unwrap();
    plain
}

#[tokio::test]
async fn a_file_is_answered_with_the_headers_of_python() {
    let answer = app().get("/static/logos/data.json", &[]).await.unwrap();
    assert_eq!(answer.status, StatusCode::OK);
    assert_eq!(answer.body, [b'a'; 2000]);
    assert_eq!(answer.header("content-type"), Some("application/json"));
    assert_eq!(answer.header("content-length"), Some("2000"));
    assert_eq!(answer.header("accept-ranges"), Some("bytes"));
    assert_eq!(answer.header("last-modified"), Some(MODIFIED_TEXT));
    assert_eq!(answer.header("etag"), Some(DATA_ETAG));
    assert_eq!(answer.header("x-robots-tag"), Some(ROBOTS));
    assert_eq!(answer.header("vary"), Some("Accept-Encoding"));
    assert_eq!(answer.header("cache-control"), None);
}

#[tokio::test]
async fn text_files_name_their_charset() {
    let answer = app().get("/static/page.html", &[]).await.unwrap();
    assert_eq!(
        answer.header("content-type"),
        Some("text/html; charset=utf-8")
    );
}

#[tokio::test]
async fn gzip_covers_every_size_but_not_packed_pictures() {
    let app = app();
    let gzip = [("accept-encoding", "br, gzip")];
    for (path, size, vary, encoding) in [
        ("logos/data.json", 2000, true, true),
        ("logos/small.svg", 30, true, true),
        ("logos/empty.svg", 0, false, false),
        ("logos/big.png", 3000, false, false),
    ] {
        // Twice: the second answer comes from the cache.
        for _ in 0..2 {
            let answer = app.get(&format!("/static/{path}"), &gzip).await.unwrap();
            assert_eq!(answer.header("vary").is_some(), vary, "{path}");
            assert_eq!(
                answer.header("content-encoding"),
                encoding.then_some("gzip"),
                "{path}"
            );
            assert_eq!(
                answer.header("content-length"),
                Some(answer.body.len().to_string().as_str())
            );
            let body = if encoding {
                gunzip(&answer.body)
            } else {
                answer.body
            };
            assert_eq!(body.len(), size, "{path}");
        }
    }
}

#[tokio::test]
async fn gzip_is_the_plain_substring_test_of_python() {
    let app = app();
    for (value, encoded) in [("gzip;q=0", true), ("GZIP", false), ("identity", false)] {
        let answer = app
            .get("/static/logos/data.json", &[("accept-encoding", value)])
            .await
            .unwrap();
        assert_eq!(
            answer.header("content-encoding").is_some(),
            encoded,
            "{value}"
        );
    }
}

#[tokio::test]
async fn a_changed_file_is_compressed_again() {
    let app = app();
    let gzip = [("accept-encoding", "gzip")];
    app.get("/static/logos/data.json", &gzip).await.unwrap();
    write(app.root.path(), "logos/data.json", &[b'b'; 2001]);
    let answer = app.get("/static/logos/data.json", &gzip).await.unwrap();
    assert_eq!(gunzip(&answer.body), [b'b'; 2001]);
}

#[tokio::test]
async fn head_has_the_size_but_neither_body_nor_compression() {
    let answer = app()
        .head("/static/logos/data.json", &[("accept-encoding", "gzip")])
        .await
        .unwrap();
    assert_eq!(answer.status, StatusCode::OK);
    assert!(answer.body.is_empty());
    assert_eq!(answer.header("content-length"), Some("2000"));
    assert_eq!(answer.header("content-encoding"), None);
    assert_eq!(answer.header("vary"), None);
}

#[tokio::test]
async fn a_304_keeps_only_the_headers_python_keeps() {
    let app = app();
    let weak = format!("\"x\", W/{DATA_ETAG}");
    for (name, value) in [
        ("if-none-match", DATA_ETAG),
        ("if-none-match", weak.as_str()),
        ("if-modified-since", MODIFIED_TEXT),
        ("if-modified-since", "Thu, 01 Jan 2026 00:00:00 GMT"),
    ] {
        let headers = [(name, value), ("accept-encoding", "gzip")];
        let answer = app
            .get("/static/logos/data.json?v=1", &headers)
            .await
            .unwrap();
        assert_eq!(answer.status, StatusCode::NOT_MODIFIED, "{value}");
        assert!(answer.body.is_empty());
        assert_eq!(answer.names(), ["cache-control", "etag", "x-robots-tag"]);
    }
}

#[tokio::test]
async fn other_validators_get_the_file() {
    let app = app();
    for headers in [
        vec![("if-none-match", "\"other\"")],
        vec![("if-none-match", "*")],
        // The ETag has the last word when both are sent.
        vec![
            ("if-none-match", "\"other\""),
            ("if-modified-since", MODIFIED_TEXT),
        ],
        vec![("if-modified-since", "Tue, 30 Dec 2025 23:59:59 GMT")],
    ] {
        let answer = app.get("/static/logos/data.json", &headers).await.unwrap();
        assert_eq!(answer.status, StatusCode::OK, "{headers:?}");
    }
    // Python reads dates more loosely than this module does.
    let odd = [("if-modified-since", "31 Dec 2025 00:00:00")];
    assert!(app.get("/static/logos/data.json", &odd).await.is_none());
}

#[tokio::test]
async fn cache_control_follows_the_version_in_the_address() {
    let app = app();
    for (target, expected) in [
        ("/static/page.html", None),
        ("/static/page.html?v=1", Some(FOREVER)),
        ("/static/page.html?a=2&v=1b2c", Some(FOREVER)),
        ("/static/page.html?v=", None),
        ("/static/page.html?v", None),
        ("/static/page.html?v=1&v=", None),
        ("/static/page.html?w=1", None),
        ("/static/i18n/vi.json", Some("no-cache")),
        ("/static/i18n/vi.json?v=1", Some("no-cache")),
    ] {
        let answer = app.get(target, &[]).await.unwrap();
        assert_eq!(answer.header("cache-control"), expected, "{target}");
    }
    assert!(app.get("/static/page.html?%76=1", &[]).await.is_none());
}

#[tokio::test]
async fn unsafe_or_unusual_paths_are_left_to_python() {
    let app = app();
    write(app.root.path(), ".hidden.json", b"{}");
    write(app.root.path(), ".git/config.json", b"{}");
    for target in [
        "/",
        "/static",
        "/static/",
        "/static/logos",
        "/static/logos/",
        "/static/missing.json",
        "/static//page.html",
        "/static/logos//data.json",
        "/static/./page.html",
        "/static/logos/../page.html",
        "/static/../secret.json",
        "/static/..%2fsecret.json",
        "/static/%2e%2e/secret.json",
        "/static/page%2ehtml",
        "/static/page.html%00",
        "/static/page.html:stream.html",
        "/static/page.html::$DATA",
        "/static/C:/secret.json",
        "/static/page.html.",
        "/static/page.html/",
        "/static/logos./data.json",
        "/static/PAGE.html",
        "/static/Logos/data.json",
        "/static/NUL.json",
        "/static/logos/com1.json",
        "/static/aux/data.json",
        "/static/.hidden.json",
        "/static/.git/config.json",
        "/staticx/page.html",
        "http://127.0.0.1/static/page.html",
    ] {
        assert!(app.get(target, &[]).await.is_none(), "{target}");
    }
    for target in ["/static/logos\\data.json", "/static/..\\secret.json"] {
        if target.parse::<Uri>().is_ok() {
            assert!(app.get(target, &[]).await.is_none(), "{target}");
        }
    }
}

#[tokio::test]
async fn files_python_changes_or_names_by_system_are_left_to_python() {
    let app = app();
    for name in [
        "app.js",
        "style.css",
        "vendor/lib.min.js",
        "_bundle/1.js",
        "manifest.json",
        "logo.svg",
        "tab-icon.png",
        "icon-192.png",
        "icon-maskable-512.png",
        "fonts/a.woff2",
        "voices/a.mp3",
        "unknown.xyz",
        "noextension",
        "upper.PNG",
    ] {
        write(app.root.path(), name, b"content");
        let target = format!("/static/{name}");
        assert!(app.get(&target, &[]).await.is_none(), "{name}");
    }
    // The same name in a folder is an ordinary file.
    write(app.root.path(), "logos/logo.svg", b"<svg/>");
    assert!(app.get("/static/logos/logo.svg", &[]).await.is_some());
}

#[tokio::test]
async fn links_are_left_to_python() {
    let app = app();
    let outside = app.root.path().join("outside");
    fs::create_dir(&outside).unwrap();
    fs::write(outside.join("data.json"), b"secret").unwrap();
    let link = app.root.path().join("dashboard").join("linked");
    link_folder(&outside, &link);
    assert!(link.join("data.json").is_file());
    assert!(app.get("/static/linked/data.json", &[]).await.is_none());
}

#[cfg(unix)]
fn link_folder(target: &Path, link: &Path) {
    std::os::unix::fs::symlink(target, link).unwrap();
}

/// A junction: unlike a symlink it needs no special right on Windows.
#[cfg(windows)]
fn link_folder(target: &Path, link: &Path) {
    let done = std::process::Command::new("cmd")
        .args(["/c", "mklink", "/J"])
        .args([link, target])
        .output()
        .unwrap();
    assert!(done.status.success());
}

#[tokio::test]
async fn requests_with_special_headers_are_left_to_python() {
    let app = app();
    for header in [
        ("range", "bytes=0-1"),
        ("if-range", DATA_ETAG),
        ("origin", "http://127.0.0.1:8123"),
        ("upgrade", "websocket"),
        ("transfer-encoding", "chunked"),
        ("content-length", "5"),
        ("signature-agent", "\"https://chatgpt.com\""),
        ("user-agent", "Mozilla/5.0 (compatible; GPTBot/1.2)"),
        ("user-agent", "expanse, a Palo Alto networks company"),
        ("host", "evil.example"),
        ("host", ""),
        ("host", "127.0.0.1/static"),
        ("host", "user@127.0.0.1"),
        ("host", "127.0.0.1:port"),
        ("host", "127.0.0.1:"),
        ("host", "[::1"),
    ] {
        let answer = app.get("/static/page.html", &[header]).await;
        assert!(answer.is_none(), "{header:?}");
    }
    let two_hosts = [("host", "127.0.0.1"), ("host", "localhost")];
    assert!(app.get("/static/page.html", &two_hosts).await.is_none());
    let post = app.response(Method::POST, "/static/page.html", &[], true);
    assert!(post.await.is_none());
}

#[tokio::test]
async fn a_name_as_host_needs_a_password() {
    let app = app();
    for host in ["localhost", "LOCALHOST:1", "192.0.2.7:80", "[::1]:8123"] {
        let answer = app.get("/static/page.html", &[("host", host)]).await;
        assert!(answer.is_some(), "{host}");
    }
    let named = [("host", "think.example:443")];
    let open = app.response(Method::GET, "/static/page.html", &named, false);
    assert!(open.await.is_none());
    let locked = app.response(Method::GET, "/static/page.html", &named, true);
    assert!(locked.await.is_some());
    let bad = [("host", "think.example/x")];
    let locked = app.response(Method::GET, "/static/page.html", &bad, true);
    assert!(locked.await.is_none());
}

/// However many are slow to take a file, it is in memory once.
#[tokio::test]
async fn everybody_who_gets_a_file_shares_its_bytes() {
    let app = app();
    for encoding in ["identity", "gzip"] {
        let mut places = Vec::new();
        let mut bodies = Vec::new();
        for _ in 0..2 {
            let headers = [("accept-encoding", encoding)];
            let get = app.response(Method::GET, "/static/logos/data.json", &headers, false);
            let body = get.await.unwrap().into_body().collect().await.unwrap();
            let bytes = body.to_bytes();
            places.push(bytes.as_ptr());
            bodies.push(bytes);
        }
        assert_eq!(places[0], places[1], "{encoding}");
    }
}
