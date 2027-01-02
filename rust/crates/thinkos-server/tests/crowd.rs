//! How many callers there may be, who counts as one, and what they see when there is no room, over real sockets. The table in
//! `rust/README.md` lists the limits.
#![allow(clippy::unwrap_used, reason = "tests")]

mod common;

use std::time::Duration;

use common::{PATIENCE, QUIET, Rig};
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    time::{Instant, sleep, timeout},
};

const GET: &str = "GET /x HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n";
const SHORT: Duration = Duration::from_millis(400);
const NO_FILES: &str = "no-such-folder";

fn post(length: usize) -> String {
    format!("POST /x HTTP/1.1\r\nHost: a\r\nContent-Length: {length}\r\n\r\n")
}

// --- uploads ---

#[tokio::test]
async fn slow_uploads_leave_room_for_others() {
    let rig = Rig::limited(NO_FILES, |limits| limits.requests = 4).await;
    let mut slow = Vec::new();
    for _ in 0..2 {
        let caller = rig.call(format!("{}a", post(3))).await;
        let mut python = rig.accept().await;
        python.read_head().await;
        slow.push((caller, python));
    }
    assert_eq!(rig.status_of(&format!("{}a", post(3))).await, 503);
    let _other = rig.call(GET).await;
    let mut python = rig.accept().await;
    python.read_head().await;
}

#[tokio::test]
async fn an_upload_that_has_arrived_is_no_upload_any_more() {
    let rig = Rig::limited(NO_FILES, |limits| limits.requests = 4).await;
    let mut running = Vec::new();
    for _ in 0..4 {
        let caller = rig.call(format!("{}abc", post(3))).await;
        let mut python = rig.accept().await;
        python.read_head().await;
        assert_eq!(python.read(3).await, b"abc");
        running.push((caller, python));
    }
}

// --- connections ---

#[tokio::test]
async fn connections_are_limited_and_health_checks_still_get_one() {
    let rig = Rig::limited(NO_FILES, |limits| limits.connections = 2).await;
    let idle = [rig.call("").await, rig.call("").await];
    sleep(QUIET).await;

    let mut late = rig.call(GET).await;
    let head = late.read_head().await;
    assert_eq!((head.status(), head.one("retry-after")), (503, "1".into()));
    assert_eq!(head.one("connection"), "close");
    late.read_to_end().await;

    let mut health = rig
        .call("GET /health HTTP/1.1\r\nHost: a\r\nConnection: close\r\n\r\n")
        .await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python.answer("ok").await;
    assert_eq!(health.read_head().await.status(), 200);
    health.read_to_end().await;
    assert_eq!(
        rig.status_of("GET /healthz HTTP/1.1\r\nHost: a\r\n\r\n")
            .await,
        200
    );

    // Even those are not without end.
    let mut more = Vec::new();
    for _ in 0..16 {
        more.push(rig.call("").await);
    }
    sleep(QUIET).await;
    let mut none_left = rig.call("").await;
    assert!(none_left.read_to_end().await.starts_with(b"HTTP/1.1 503 "));

    drop((idle, more));
    sleep(QUIET).await;
    let _caller = rig.call(GET).await;
    python.read_head().await;
}

#[tokio::test]
async fn an_open_websocket_is_a_connection() {
    let rig = Rig::limited(NO_FILES, |limits| limits.connections = 1).await;
    let (_caller, _python) = rig.websocket().await;
    sleep(QUIET).await;
    assert_eq!(rig.status_of(GET).await, 503);
}

#[tokio::test]
async fn a_crowded_server_waits_less_for_those_who_say_nothing() {
    let rig = Rig::limited(NO_FILES, |limits| {
        (limits.connections, limits.head_time_when_crowded) = (4, SHORT);
    })
    .await;
    let mut early = rig.call("").await;
    let _second = rig.call("").await;
    sleep(QUIET).await;
    let start = Instant::now();
    let mut late = rig.call("").await;
    late.read_to_end().await;
    assert!(start.elapsed() < 5 * SHORT);
    early.expect_silence().await;
}

#[tokio::test]
async fn a_question_about_health_does_not_keep_its_connection() {
    let rig = Rig::new().await;
    let mut caller = rig.call("GET /healthz HTTP/1.1\r\nHost: a\r\n\r\n").await;
    let head = caller.read_head().await;
    assert_eq!(
        (head.status(), head.one("connection")),
        (200, "close".into())
    );
    caller.read_to_end().await;
}

#[tokio::test]
async fn open_websockets_leave_the_places_of_requests_free() {
    let rig = Rig::limited(NO_FILES, |limits| {
        (limits.requests, limits.requests_of_one) = (1, 1);
    })
    .await;
    let _tabs = [rig.websocket().await, rig.websocket().await];
    let _page = rig.call(GET).await;
    rig.accept().await.read_head().await;
}

#[tokio::test]
async fn an_address_near_this_machine_leaves_room_for_others() {
    let rig = Rig::limited(NO_FILES, |limits| {
        (limits.connections, limits.connections_of_near) = (4, 3);
        (limits.requests, limits.requests_of_near) = (4, 2);
    })
    .await;
    let mut running = Vec::new();
    for _ in 0..2 {
        running.push((rig.call(GET).await, rig.accept().await));
    }
    assert_eq!(rig.status_of(GET).await, 503);
    sleep(QUIET).await;
    // Visitors whom a proxy on this machine tells apart have places of their own.
    let visitor = "GET /x HTTP/1.1\r\nHost: a\r\nX-Forwarded-For: 203.0.113.7\r\n\r\n";
    running.push((rig.call(visitor).await, rig.accept().await));
    sleep(QUIET).await;
    // Three connections: the next one may only ask for the health.
    assert_eq!(rig.status_of(visitor).await, 503);
    // macOS has only one loopback address.
    if cfg!(not(target_os = "macos")) {
        let _other = rig.call_from([127, 0, 0, 2], GET).await;
        rig.accept().await.read_head().await;
    }
}

// --- visitors ---

#[tokio::test]
async fn visitors_behind_one_proxy_are_counted_one_by_one() {
    let rig = Rig::limited(NO_FILES, |limits| {
        (limits.requests, limits.requests_of_one) = (9, 1);
    })
    .await;
    let from =
        |address: &str| format!("GET /x HTTP/1.1\r\nHost: a\r\nX-Forwarded-For: {address}\r\n\r\n");
    let mut running = Vec::new();
    for request in [
        from("203.0.113.7"),
        from("203.0.113.8"),
        // The proxy wrote the last one. The first is what the visitor claims.
        from("203.0.113.7, 203.0.113.9"),
        // This machine and its neighbours can stand for many.
        GET.into(),
        GET.into(),
        from("192.168.1.4"),
        from("192.168.1.4"),
    ] {
        running.push((rig.call(request).await, rig.accept().await));
    }
    for again in ["203.0.113.7", "198.51.100.1, 203.0.113.8"] {
        assert_eq!(rig.status_of(&from(again)).await, 503, "{again}");
    }
}

#[tokio::test]
async fn the_places_for_health_checks_are_not_for_visitors() {
    let rig = Rig::limited(NO_FILES, |limits| limits.requests = 1).await;
    let _first = rig.call(GET).await;
    let _busy = rig.accept().await;
    for header in ["X-Forwarded-For", "X-Real-IP", "CF-Connecting-IP"] {
        let forwarded = format!("GET /health HTTP/1.1\r\nHost: a\r\n{header}: 203.0.113.7\r\n\r\n");
        assert_eq!(rig.status_of(&forwarded).await, 503, "{header}");
    }
    let _check = rig.call("GET /health HTTP/1.1\r\nHost: a\r\n\r\n").await;
    rig.accept().await.read_head().await;
}

// --- heads ---

#[tokio::test]
async fn a_head_may_be_long_but_not_endless() {
    let rig = Rig::new().await;
    let cookie = |size| {
        let cookie = "c".repeat(size);
        format!("GET /x HTTP/1.1\r\nHost: a\r\nCookie: {cookie}\r\n\r\n")
    };
    let _caller = rig.call(cookie(60_000)).await;
    let head = rig.accept().await.read_head().await;
    assert_eq!(head.one("cookie").len(), 60_000);

    let mut caller = rig.call("").await;
    // It may hang up before all of it is sent.
    let _ = caller.stream.write_all(cookie(100_000).as_bytes()).await;
    let mut answer = Vec::new();
    let _ = timeout(PATIENCE, caller.stream.read_to_end(&mut answer))
        .await
        .unwrap();
    assert!(answer.is_empty() || answer.starts_with(b"HTTP/1.1 431 "));
    rig.expect_no_connection().await;
}

// --- while Python starts ---

#[tokio::test]
async fn a_browser_sees_a_page_that_loads_itself_again_while_python_starts() {
    let rig = Rig::new().await;
    rig.upstream.send_replace(None);
    let accept = "Accept: text/html,application/xhtml+xml,*/*;q=0.8\r\n";
    let ask = async |more: &str| {
        let request = format!("GET /chat HTTP/1.1\r\nHost: a\r\nConnection: close\r\n{more}\r\n");
        let mut caller = rig.call(request).await;
        let head = caller.read_head().await;
        let body = String::from_utf8(caller.read_to_end().await).unwrap();
        assert_eq!((head.status(), head.one("retry-after")), (503, "1".into()));
        assert!(head.has("x-robots-tag"));
        assert_eq!(head.one("cache-control"), "no-store");
        (head.one("content-type"), body)
    };
    for more in [accept, &format!("{accept}Sec-Fetch-Dest: document\r\n")] {
        let (kind, page) = ask(more).await;
        assert_eq!(kind, "text/html; charset=utf-8");
        assert!(page.contains(r#"<meta http-equiv="refresh""#), "{page}");
    }
    for more in [
        "",
        "Accept: */*\r\n",
        &format!("{accept}Sec-Fetch-Dest: image\r\n"),
    ] {
        let answer = ask(more).await;
        let expected = ("application/json".into(), r#"{"error":"starting"}"#.into());
        assert_eq!(answer, expected, "{more}");
    }
}

#[tokio::test]
async fn a_browser_sees_that_page_too_while_there_is_no_room() {
    let rig = Rig::limited(NO_FILES, |limits| limits.requests = 1).await;
    let _first = rig.call(GET).await;
    let _busy = rig.accept().await;
    for (accept, kind) in [
        ("text/html", "text/html; charset=utf-8"),
        ("*/*", "application/json"),
    ] {
        let request = format!("GET /chat HTTP/1.1\r\nHost: a\r\nAccept: {accept}\r\n\r\n");
        let head = rig.call(request).await.read_head().await;
        assert_eq!((head.status(), head.one("retry-after")), (503, "1".into()));
        assert_eq!(head.one("content-type"), kind);
    }
}
