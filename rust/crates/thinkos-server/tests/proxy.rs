//! Plain HTTP through the server, checked byte by byte on both sides.
#![allow(clippy::unwrap_used, reason = "tests")]

mod common;

use std::{io::ErrorKind, time::Duration};

use common::{KEY, PATIENCE, QUIET, Rig};
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    time::{Instant, sleep, timeout},
};

const GET: &str = "GET /x HTTP/1.1\r\nHost: a\r\n\r\n";

// --- who is calling ---

#[tokio::test]
async fn python_gets_the_key_and_the_real_peer_and_nothing_forged() {
    let rig = Rig::new().await;
    let caller = rig
        .call(
            "GET /x HTTP/1.1\r\nHost: a\r\nX-Thinkos-Key: forged\r\nx-thinkos-key: again\r\n\
             X-THINKOS-PEER: 127.0.0.1 1\r\nx-ThinkOS-Sign-In: {}\r\nx-thinkos-other: 1\r\n\
             Connection: x-thinkos-peer, X-Thinkos-Key\r\n\r\n",
        )
        .await;
    let head = rig.accept().await.read_head().await;
    let port = caller.stream.local_addr().unwrap().port();
    assert_eq!(head.one("x-thinkos-key"), KEY);
    assert_eq!(head.one("x-thinkos-peer"), format!("127.0.0.1 {port}"));
    let reserved = head
        .headers
        .iter()
        .filter(|(name, _)| name.to_ascii_lowercase().starts_with("x-thinkos-"));
    assert_eq!(reserved.count(), 2, "{head:?}");
}

#[tokio::test]
async fn all_other_headers_arrive_as_sent_and_none_is_added() {
    let rig = Rig::new().await;
    let mut request = b"GET /x HTTP/1.1\r\nHost: a.example:8080\r\nX-Forwarded-For: 203.0.113.7\r\n\
        x-forwarded-for: 198.51.100.1, 10.0.0.1\r\nVia: 1.1 tunnel\r\nCookie: a=1\r\nCookie: b=2\r\n\
        X-Empty:\r\nX-Raw: "
        .to_vec();
    request.extend(b"caf\xc3\xa9 \xff\xfe\r\n\r\n");
    let _caller = rig.call(request).await;
    let head = rig.accept().await.read_head().await;
    let others: Vec<(&str, &[u8])> = head
        .headers
        .iter()
        .map(|(name, value)| (name.as_str(), value.as_slice()))
        .filter(|(name, _)| !name.starts_with("x-thinkos-"))
        .collect();
    let mut expected: Vec<(&str, &[u8])> = vec![
        ("Host", b"a.example:8080"),
        ("X-Forwarded-For", b"203.0.113.7"),
        ("x-forwarded-for", b"198.51.100.1, 10.0.0.1"),
        ("Via", b"1.1 tunnel"),
        ("Cookie", b"a=1"),
        ("Cookie", b"b=2"),
        ("X-Empty", b""),
        ("X-Raw", b"caf\xc3\xa9 \xff\xfe"),
    ];
    assert_eq!(others.len(), expected.len(), "{others:?}");
    // The order between headers of different names has no meaning. Within one name it does, and `all` keeps it.
    expected.retain(|header| !others.contains(header));
    assert_eq!(expected, []);
    assert_eq!(
        head.all("x-forwarded-for"),
        [b"203.0.113.7" as &[u8], b"198.51.100.1, 10.0.0.1"]
    );
    assert_eq!(head.all("cookie"), [b"a=1", b"b=2"]);
}

#[tokio::test]
async fn a_connection_header_that_hides_the_caller_is_refused() {
    let rig = Rig::new().await;
    for name in ["Host", "X-Forwarded-For", "cookie", "Sec-Fetch-Site", "Via"] {
        let mut caller = rig
            .call(format!(
                "GET /x HTTP/1.1\r\nHost: a\r\n{name}: b\r\nConnection: close, {name}\r\n\r\n"
            ))
            .await;
        assert_eq!(caller.read_head().await.status(), 400, "{name}");
    }
    rig.expect_no_connection().await;
}

// --- target and host ---

#[tokio::test]
async fn the_target_reaches_python_byte_for_byte() {
    let rig = Rig::new().await;
    let mut long = "/".to_owned();
    long.push_str(&"a".repeat(20_000));
    for target in [
        "/",
        "//x",
        "//other.example/x",
        "/a/../b",
        "/%2e%2e/%2E%2e",
        "/a%2Fb%00",
        "/a//b/./c/",
        "/x?",
        "/x?a=1&b=%20+&c",
        "/x?u=http://h/?q",
        "/\u{e9}?\u{e9}",
        "/a;b=c'()*!$,@:",
        &long,
    ] {
        let _caller = rig
            .call(format!("GET {target} HTTP/1.1\r\nHost: a\r\n\r\n"))
            .await;
        let head = rig.accept().await.read_head().await;
        assert_eq!(head.first, format!("GET {target} HTTP/1.1"));
    }
}

#[tokio::test]
async fn the_host_header_is_never_made_up_or_changed() {
    let rig = Rig::new().await;
    for (request, target, hosts) in [
        (
            "GET http://other/x?y HTTP/1.1\r\nHost: a",
            "/x?y",
            vec!["a"],
        ),
        ("GET http://other/x HTTP/1.1\r\nX: 1", "/x", vec![]),
        ("GET http://other HTTP/1.1\r\nHost: a", "/", vec!["a"]),
        ("GET /x HTTP/1.1\r\nHost:", "/x", vec![""]),
        (
            "GET /x HTTP/1.1\r\nHost: a\r\nHost: b",
            "/x",
            vec!["a", "b"],
        ),
        ("GET /x HTTP/1.1\r\nHost: a, b@c/d", "/x", vec!["a, b@c/d"]),
        ("GET /x HTTP/1.1\r\nX: 1", "/x", vec![]),
        ("GET /x HTTP/1.0\r\nX: 1", "/x", vec![]),
        ("GET /x HTTP/1.0\r\nHost: a", "/x", vec!["a"]),
    ] {
        let _caller = rig.call(format!("{request}\r\n\r\n")).await;
        let head = rig.accept().await.read_head().await;
        assert_eq!(head.first, format!("GET {target} HTTP/1.1"), "{request}");
        let hosts: Vec<_> = hosts.iter().map(|host| host.as_bytes()).collect();
        assert_eq!(head.all("host"), hosts, "{request}");
    }
}

#[tokio::test]
async fn the_server_is_no_way_to_other_hosts() {
    let rig = Rig::new().await;
    for request in [
        "CONNECT other:443 HTTP/1.1\r\nHost: other:443",
        "CONNECT http://other/x HTTP/1.1\r\nHost: other",
        "GET other:443 HTTP/1.1\r\nHost: a",
    ] {
        let mut caller = rig.call(format!("{request}\r\n\r\n")).await;
        assert_eq!(caller.read_head().await.status(), 400, "{request}");
    }
    rig.expect_no_connection().await;
}

// --- framing ---

#[tokio::test]
async fn a_declared_length_stays_a_declared_length() {
    let rig = Rig::new().await;
    for (length, body) in [(5, "hello"), (0, "")] {
        let _caller = rig
            .call(format!(
                "POST /upload HTTP/1.1\r\nHost: a\r\nContent-Length: {length}\r\n\r\n{body}"
            ))
            .await;
        let mut python = rig.accept().await;
        let head = python.read_head().await;
        assert_eq!(head.one("content-length"), length.to_string());
        assert!(!head.has("transfer-encoding"));
        assert_eq!(python.read(length).await, body.as_bytes());
        python.expect_silence().await;
    }
}

#[tokio::test]
async fn a_chunked_body_stays_chunked() {
    let rig = Rig::new().await;
    for method in ["POST", "GET"] {
        let _caller = rig
            .call(format!(
                "{method} /x HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n\
                 5\r\nhello\r\n0\r\n\r\n"
            ))
            .await;
        let mut python = rig.accept().await;
        let head = python.read_head().await;
        assert_eq!(head.one("transfer-encoding"), "chunked");
        assert!(!head.has("content-length"));
        let body = python.read_until(b"0\r\n\r\n").await;
        assert_eq!(body, b"5\r\nhello\r\n0\r\n\r\n");
    }
}

#[tokio::test]
async fn a_request_without_a_length_gets_none() {
    let rig = Rig::new().await;
    let _caller = rig.call("POST /x HTTP/1.1\r\nHost: a\r\n\r\n").await;
    let head = rig.accept().await.read_head().await;
    assert!(!head.has("content-length") && !head.has("transfer-encoding"));
}

#[tokio::test]
async fn two_framings_reach_python_as_one_and_hide_no_request() {
    let rig = Rig::new().await;
    let hidden = "GET /hidden HTTP/1.1\r\nHost: a\r\n\r\n";
    for framing in [
        "Content-Length: 5\r\nTransfer-Encoding: chunked",
        "Transfer-Encoding: chunked\r\nContent-Length: 5",
    ] {
        let mut caller = rig
            .call(format!(
                "POST /x HTTP/1.1\r\nHost: a\r\n{framing}\r\n\r\n0\r\n\r\n{hidden}"
            ))
            .await;
        let mut python = rig.accept().await;
        let head = python.read_head().await;
        assert!(!head.has("content-length"), "{head:?}");
        python.answer("one").await;
        let answer = String::from_utf8(caller.read_to_end().await).unwrap();
        assert_eq!(answer.matches("HTTP/1.1").count(), 1, "{answer}");
        // What follows an ambiguous request is thrown away with the connection.
        rig.expect_no_connection().await;
    }
}

#[tokio::test]
async fn ambiguous_framing_is_refused() {
    let rig = Rig::new().await;
    for (version, framing) in [
        ("1.1", "Content-Length: 5\r\nContent-Length: 6"),
        ("1.1", "Content-Length: 5, 6"),
        ("1.1", "Content-Length: +5"),
        ("1.1", "Content-Length: -1"),
        ("1.1", "Content-Length: 0x5"),
        ("1.1", "Transfer-Encoding: gzip"),
        ("1.1", "Transfer-Encoding: chunked, identity"),
        ("1.1", "Transfer-Encoding: xchunked\r\nContent-Length: 5"),
        ("1.0", "Transfer-Encoding: chunked"),
        ("1.1", "Transfer-Encoding : chunked"),
        ("1.1", "X: 1\r\n Transfer-Encoding: chunked"),
    ] {
        let mut caller = rig
            .call(format!(
                "POST /x HTTP/{version}\r\nHost: a\r\n{framing}\r\n\r\nhello"
            ))
            .await;
        assert_eq!(caller.read_head().await.status(), 400, "{framing}");
        caller.read_to_end().await;
    }
    rig.expect_no_connection().await;
}

#[tokio::test]
async fn a_second_request_on_the_same_connection_is_checked_as_well() {
    let rig = Rig::new().await;
    let forged = "GET /two HTTP/1.1\r\nHost: a\r\nX-Thinkos-Peer: 127.0.0.1 1\r\n\r\n";
    let mut caller = rig.call(format!("{GET}{forged}")).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python.answer("1").await;
    let second = python.read_head().await;
    assert_eq!(second.first, "GET /two HTTP/1.1");
    let port = caller.stream.local_addr().unwrap().port();
    assert_eq!(second.one("x-thinkos-peer"), format!("127.0.0.1 {port}"));
    python.answer("2").await;
    caller.read_head().await;
    assert_eq!(caller.read(1).await, b"1");
    caller.read_head().await;
    assert_eq!(caller.read(1).await, b"2");
}

#[tokio::test]
async fn an_expected_100_continue_does_not_end_the_request() {
    let rig = Rig::new().await;
    let mut caller = rig
        .call("POST /x HTTP/1.1\r\nHost: a\r\nExpect: 100-continue\r\nContent-Length: 2\r\n\r\n")
        .await;
    let mut python = rig.accept().await;
    python.read_head().await;
    assert_eq!(caller.read_head().await.status(), 100);
    python.send("HTTP/1.1 100 Continue\r\n\r\n").await;
    caller.send("ok").await;
    assert_eq!(python.read(2).await, b"ok");
    python.answer("done").await;
    assert_eq!(caller.read_head().await.status(), 200);
    assert_eq!(caller.read(4).await, b"done");
}

// --- answers ---

#[tokio::test]
async fn the_answer_arrives_as_python_sent_it() {
    let rig = Rig::new().await;
    let mut caller = rig.call(GET).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python
        .send(
            "HTTP/1.1 302 Found\r\ndate: then\r\nserver: uvicorn\r\nlocation: http://127.0.0.1:9/\r\n\
             content-encoding: gzip\r\nset-cookie: a=1\r\nset-cookie: b=2\r\nkeep-alive: timeout=5\r\n\
             connection: x-hop\r\nx-hop: 1\r\ncontent-length: 4\r\n\r\nzip!",
        )
        .await;
    let head = caller.read_head().await;
    assert_eq!(head.status(), 302);
    let mut names: Vec<_> = head.headers.iter().map(|(name, _)| name.as_str()).collect();
    names.sort_unstable();
    assert_eq!(
        names,
        [
            "content-encoding",
            "content-length",
            "date",
            "location",
            "server",
            "set-cookie",
            "set-cookie"
        ]
    );
    assert_eq!(head.one("date"), "then");
    assert_eq!(head.all("set-cookie"), [b"a=1", b"b=2"]);
    assert_eq!(caller.read(4).await, b"zip!");
}

#[tokio::test]
async fn answers_without_a_body_keep_their_length_header() {
    let rig = Rig::new().await;
    for (method, answer, length) in [
        ("HEAD", "200 OK\r\ncontent-length: 1234", Some("1234")),
        ("HEAD", "200 OK\r\ntransfer-encoding: chunked", None),
        ("HEAD", "200 OK\r\nx: 1", None),
        ("GET", "304 Not Modified\r\netag: \"e\"", None),
        ("GET", "204 No Content\r\nx: 1", None),
    ] {
        let mut caller = rig
            .call(format!("{method} /x HTTP/1.1\r\nHost: a\r\n\r\n"))
            .await;
        let mut python = rig.accept().await;
        python.read_head().await;
        python.send(format!("HTTP/1.1 {answer}\r\n\r\n")).await;
        let head = caller.read_head().await;
        assert_eq!(
            head.has("content-length")
                .then(|| head.one("content-length"))
                .as_deref(),
            length,
            "{method} {answer}"
        );
        caller.expect_silence().await;
        drop(python);
    }
}

#[tokio::test]
async fn an_http_1_0_caller_gets_a_streamed_answer_without_chunks() {
    let rig = Rig::new().await;
    let mut caller = rig.call("GET /x HTTP/1.0\r\n\r\n").await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python
        .send("HTTP/1.1 200 OK\r\ntransfer-encoding: chunked\r\n\r\n3\r\nabc\r\n0\r\n\r\n")
        .await;
    let head = caller.read_head().await;
    assert!(!head.has("transfer-encoding"));
    assert_eq!(caller.read_to_end().await, b"abc");
}

#[tokio::test]
async fn an_answer_is_streamed_chunk_by_chunk() {
    let rig = Rig::new().await;
    let mut caller = rig.call(GET).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python
        .send("HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\ntransfer-encoding: chunked\r\n\r\n")
        .await;
    // The head alone, before there is any event.
    assert_eq!(caller.read_head().await.one("transfer-encoding"), "chunked");
    for event in ["data: 1\n\n", "data: 2\n\n", "data: 3\n\n"] {
        caller.expect_silence().await;
        let chunk = format!("{:x}\r\n{event}\r\n", event.len());
        let sent = Instant::now();
        python.send(&chunk).await;
        assert_eq!(caller.read(chunk.len()).await, chunk.as_bytes());
        assert!(sent.elapsed() < QUIET, "late: {:?}", sent.elapsed());
    }
}

#[tokio::test]
async fn an_upload_is_streamed_piece_by_piece() {
    let rig = Rig::new().await;
    let mut caller = rig
        .call("POST /upload HTTP/1.1\r\nHost: a\r\nContent-Length: 6\r\n\r\nabc")
        .await;
    let mut python = rig.accept().await;
    python.read_head().await;
    assert_eq!(python.read(3).await, b"abc");
    python.expect_silence().await;
    caller.send("def").await;
    assert_eq!(python.read(3).await, b"def");
}

#[tokio::test]
async fn an_upload_that_python_refuses_early_gets_its_answer() {
    let rig = Rig::new().await;
    let mut caller = rig
        .call("POST /upload HTTP/1.1\r\nHost: a\r\nContent-Length: 1000000\r\n\r\nabc")
        .await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python.read(3).await;
    python
        .send("HTTP/1.1 413 Too Large\r\nconnection: close\r\ncontent-length: 3\r\n\r\nbig")
        .await;
    drop(python);
    assert_eq!(caller.read_head().await.status(), 413);
    assert_eq!(caller.read(3).await, b"big");
}

#[tokio::test]
async fn a_slow_reader_slows_python_down() {
    let rig = Rig::new().await;
    let _caller = rig.call(GET).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python
        .send("HTTP/1.1 200 OK\r\ncontent-length: 1000000000\r\n\r\n")
        .await;
    let block = vec![0_u8; 1 << 20];
    let mut sent = 0;
    // The sockets hold a few megabytes. Beyond that the server must not take more than the caller reads.
    while timeout(Duration::from_secs(1), python.send(&block))
        .await
        .is_ok()
    {
        sent += block.len();
        assert!(sent < 100 << 20, "the answer piles up in memory");
    }
}

#[tokio::test]
async fn an_answer_that_breaks_off_does_not_look_complete() {
    let rig = Rig::new().await;
    let mut caller = rig.call(GET).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python
        .send("HTTP/1.1 200 OK\r\ntransfer-encoding: chunked\r\n\r\n3\r\nabc\r\n")
        .await;
    caller.read_head().await;
    assert_eq!(caller.read(8).await, b"3\r\nabc\r\n");
    drop(python);
    assert_eq!(caller.read_to_end().await, b"");
}

// --- callers that hang up ---

#[tokio::test]
async fn hanging_up_while_waiting_closes_the_request_to_python() {
    let rig = Rig::new().await;
    for abrupt in [false, true] {
        for request in [
            GET,
            "POST /x HTTP/1.1\r\nHost: a\r\nContent-Length: 2\r\n\r\nok",
        ] {
            let caller = rig.call(request).await;
            let mut python = rig.accept().await;
            python.read_head().await;
            sleep(QUIET).await;
            let left = Instant::now();
            if abrupt {
                caller.reset();
            } else {
                drop(caller);
            }
            python.read_to_end().await;
            // One that changes something has the time to reach Python first.
            let soon = if request == GET { 1 } else { 4 };
            assert!(left.elapsed() < Duration::from_secs(soon), "{request}");
        }
    }
}

#[tokio::test]
async fn hanging_up_in_a_quiet_stream_closes_the_request_to_python() {
    let rig = Rig::new().await;
    for abrupt in [false, true] {
        let mut caller = rig.call(GET).await;
        let mut python = rig.accept().await;
        python.read_head().await;
        python
            .send("HTTP/1.1 200 OK\r\ntransfer-encoding: chunked\r\n\r\n3\r\nabc\r\n")
            .await;
        caller.read_head().await;
        caller.read(8).await;
        let left = Instant::now();
        if abrupt {
            caller.reset();
        } else {
            drop(caller);
        }
        assert_eq!(python.read_to_end().await, b"");
        assert!(left.elapsed() < Duration::from_secs(1));
    }
}

#[tokio::test]
async fn hanging_up_in_an_upload_closes_the_request_to_python() {
    let rig = Rig::new().await;
    let caller = rig
        .call("POST /upload HTTP/1.1\r\nHost: a\r\nContent-Length: 6\r\n\r\nabc")
        .await;
    let mut python = rig.accept().await;
    python.read_head().await;
    drop(caller);
    assert_eq!(python.read_to_end().await, b"abc");
}

// --- connections to Python ---

/// Sends one request and answers it, so that the connection to Python is kept.
async fn kept_connection(rig: &Rig) -> common::Peer {
    let mut caller = rig.call(GET).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python.answer("1").await;
    caller.read_head().await;
    caller.read(1).await;
    sleep(QUIET).await;
    python
}

#[tokio::test]
async fn a_connection_to_python_is_used_again() {
    let rig = Rig::new().await;
    let mut python = kept_connection(&rig).await;
    let mut caller = rig.call(GET).await;
    python.read_head().await;
    python.answer("2").await;
    caller.read_head().await;
    assert_eq!(caller.read(1).await, b"2");
}

/// Python closes a connection after an error of its own, a moment later and without saying so.
#[tokio::test]
async fn a_connection_is_not_used_again_after_an_error_of_python() {
    let rig = Rig::new().await;
    for body in ["", "no"] {
        let mut caller = rig.call(GET).await;
        let mut python = rig.accept().await;
        python.read_head().await;
        let length = body.len();
        python
            .send(format!(
                "HTTP/1.1 500 Internal Server Error\r\ncontent-length: {length}\r\n\r\n{body}"
            ))
            .await;
        assert_eq!(caller.read_head().await.status(), 500);
        caller.read(length).await;
        sleep(QUIET).await;
        let mut next = rig.call(GET).await;
        let mut other = rig.accept().await;
        other.read_head().await;
        other
            .send("HTTP/1.1 500 Internal Server Error\r\ncontent-length: 0\r\n\r\n")
            .await;
        assert_eq!(next.read_head().await.status(), 500);
    }
}

#[tokio::test]
async fn a_kept_connection_that_python_closed_is_not_used() {
    let rig = Rig::new().await;
    for request in [
        GET,
        "POST /x HTTP/1.1\r\nHost: a\r\nContent-Length: 2\r\n\r\nok",
    ] {
        drop(kept_connection(&rig).await);
        sleep(QUIET).await;
        let mut caller = rig.call(request).await;
        let mut python = rig.accept().await;
        python.read_head().await;
        python.answer("2").await;
        assert_eq!(caller.read_head().await.status(), 200);
    }
}

#[tokio::test]
async fn a_request_that_reached_python_is_never_sent_twice() {
    for request in [
        GET,
        "HEAD /x HTTP/1.1\r\nHost: a\r\n\r\n",
        "DELETE /x HTTP/1.1\r\nHost: a\r\n\r\n",
        "POST /x HTTP/1.1\r\nHost: a\r\nContent-Length: 2\r\n\r\nok",
    ] {
        let rig = Rig::new().await;
        let mut python = kept_connection(&rig).await;
        let mut caller = rig.call(request).await;
        // The request is out, and the connection closes without an answer.
        python.read_head().await;
        drop(python);
        assert_eq!(caller.read_head().await.status(), 502, "{request}");
        rig.expect_no_connection().await;
    }
}

#[tokio::test]
async fn as_many_headers_as_python_takes_go_through() {
    let rig = Rig::new().await;
    let many: String = (0..300).map(|n| format!("x-h{n}: {n}\r\n")).collect();
    let _caller = rig
        .call(format!("GET /x HTTP/1.1\r\nHost: a\r\n{many}\r\n"))
        .await;
    let head = rig.accept().await.read_head().await;
    assert_eq!(head.one("x-h299"), "299");
}

#[tokio::test]
async fn a_request_that_breaks_a_new_connection_is_not_repeated() {
    let rig = Rig::new().await;
    let mut caller = rig.call(GET).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    drop(python);
    assert_eq!(caller.read_head().await.status(), 502);
    rig.expect_no_connection().await;
}

#[tokio::test]
async fn an_answer_that_is_not_http_is_a_bad_gateway() {
    let rig = Rig::new().await;
    let mut caller = rig.call(GET).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python.send("nonsense\r\n\r\n").await;
    assert_eq!(caller.read_head().await.status(), 502);
}

// --- callers who misbehave ---

#[tokio::test]
async fn a_body_that_is_not_valid_is_the_fault_of_the_caller() {
    let rig = Rig::new().await;
    let mut caller = rig
        .call("POST /x HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n")
        .await;
    let mut python = rig.accept().await;
    python.read_head().await;
    caller.send("nonsense\r\n").await;
    assert_eq!(caller.read_head().await.status(), 400);
}

#[tokio::test]
async fn a_body_that_stops_arriving_is_given_up() {
    let patience = Duration::from_millis(300);
    let rig = Rig::with(
        |app| app.with_body_patience(patience).with_room_for(1, 1),
        Duration::from_secs(30),
    )
    .await;
    let mut caller = rig
        .call("POST /x HTTP/1.1\r\nHost: a\r\nContent-Length: 6\r\n\r\nabc")
        .await;
    let mut python = rig.accept().await;
    python.read_head().await;
    assert_eq!(caller.read_head().await.status(), 400);
    python.read_to_end().await;
}

#[tokio::test]
async fn a_body_that_only_trickles_is_given_up() {
    let patience = Duration::from_millis(300);
    let rig = Rig::with(
        |app| app.with_body_patience(patience).with_room_for(1, 1),
        Duration::from_secs(30),
    )
    .await;
    let mut caller = rig
        .call("POST /x HTTP/1.1\r\nHost: a\r\nContent-Length: 900\r\n\r\n")
        .await;
    let mut python = rig.accept().await;
    python.read_head().await;
    let start = Instant::now();
    // Each byte is in time, and yet it would take most of a minute.
    let trickle = async {
        while caller.stream.write_all(b"x").await.is_ok() && start.elapsed() < 10 * patience {
            sleep(patience / 5).await;
        }
    };
    tokio::join!(trickle, python.read_to_end());
    assert!(start.elapsed() < 10 * patience);
}

#[tokio::test]
async fn a_slow_but_steady_upload_arrives() {
    let patience = Duration::from_millis(300);
    let rig = Rig::with(
        |app| app.with_body_patience(patience),
        Duration::from_secs(30),
    )
    .await;
    let mut caller = rig
        .call("POST /x HTTP/1.1\r\nHost: a\r\nContent-Length: 1000\r\n\r\n")
        .await;
    let mut python = rig.accept().await;
    python.read_head().await;
    for _ in 0..10 {
        sleep(patience / 5).await;
        caller.send("x".repeat(100)).await;
    }
    assert_eq!(python.read(1000).await.len(), 1000);
    python.answer("ok").await;
    assert_eq!(caller.read_head().await.status(), 200);
}

#[tokio::test]
async fn a_full_server_still_says_that_it_is_alive() {
    let rig = Rig::with(|app| app.with_room_for(1, 1), Duration::from_secs(30)).await;
    let _first = rig.call(GET).await;
    let _busy = rig.accept().await;
    assert_eq!(rig.call(GET).await.read_head().await.status(), 503);
    let mut health = rig.call("GET /health HTTP/1.1\r\nHost: a\r\n\r\n").await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python.answer("ok").await;
    assert_eq!(health.read_head().await.status(), 200);
}

#[tokio::test]
async fn a_request_nobody_waits_for_is_reset() {
    let rig = Rig::new().await;
    for started in [false, true] {
        let mut caller = rig.call(GET).await;
        let mut python = rig.accept().await;
        python.read_head().await;
        if started {
            python
                .send("HTTP/1.1 200 OK\r\ntransfer-encoding: chunked\r\n\r\n1\r\na\r\n")
                .await;
            caller.read_head().await;
        }
        drop(caller);
        // An orderly end would leave the port of this side taken for minutes.
        let end = timeout(PATIENCE, python.stream.read(&mut [0; 8])).await;
        let reset = matches!(&end, Ok(Err(e)) if e.kind() == ErrorKind::ConnectionReset);
        assert!(reset, "answer started: {started}, {end:?}");
    }
}

#[tokio::test]
async fn a_read_keeps_its_place_until_it_is_answered() {
    let rig = Rig::with(|app| app.with_room_for(1, 1), Duration::from_secs(30)).await;
    let _first = rig.call("GET /graph HTTP/1.1\r\nHost: a\r\n\r\n").await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python
        .send("HTTP/1.1 200 OK\r\ncontent-length: 2\r\n\r\na")
        .await;
    sleep(QUIET).await;
    assert_eq!(rig.call(GET).await.read_head().await.status(), 503);
}

#[tokio::test]
async fn a_python_slower_than_the_patience_does_no_harm() {
    let patience = Duration::from_millis(100);
    let rig = Rig::with(
        |app| app.with_body_patience(patience),
        Duration::from_secs(30),
    )
    .await;
    let mut caller = rig
        .call("POST /x HTTP/1.1\r\nHost: a\r\nContent-Length: 3\r\n\r\nabc")
        .await;
    let mut python = rig.accept().await;
    python.read_head().await;
    sleep(4 * patience).await;
    python.answer("ok").await;
    assert_eq!(caller.read_head().await.status(), 200);
}

#[tokio::test]
async fn without_room_a_caller_is_told_to_come_back() {
    let rig = Rig::with(|app| app.with_room_for(2, 2), Duration::from_secs(30)).await;
    let mut first = rig.call(GET).await;
    let mut python = rig.accept().await;
    let second = rig.call(GET).await;
    let _second_python = rig.accept().await;
    let mut third = rig.call(GET).await;
    let head = third.read_head().await;
    assert_eq!((head.status(), head.one("retry-after")), (503, "1".into()));

    // The place is taken until the last byte has gone out.
    python.read_head().await;
    python
        .send("HTTP/1.1 200 OK\r\ncontent-length: 2\r\n\r\na")
        .await;
    first.read_head().await;
    first.read(1).await;
    assert_eq!(rig.call(GET).await.read_head().await.status(), 503);
    python.send("b").await;
    first.read(1).await;
    sleep(QUIET).await;
    let _fourth = rig.call(GET).await;
    python.read_head().await;
    // A caller who hangs up gives the place back.
    drop(second);
    sleep(QUIET).await;
    let _fifth = rig.call(GET).await;
    rig.accept().await.read_head().await;
}

// --- without Python ---

#[tokio::test]
async fn before_python_is_ready_callers_are_told_to_come_back() {
    let rig = Rig::new().await;
    rig.upstream.send_replace(None);
    let mut caller = rig.call(GET).await;
    let head = caller.read_head().await;
    assert_eq!((head.status(), head.one("retry-after")), (503, "1".into()));

    let mut caller = rig
        .call("GET /healthz HTTP/1.1\r\nHost: a\r\nConnection: close\r\n\r\n")
        .await;
    let answer = String::from_utf8(caller.read_to_end().await).unwrap();
    assert!(answer.starts_with("HTTP/1.1 200"), "{answer}");
    assert!(answer.contains(r#""status":"ok""#), "{answer}");
}

// --- connections of callers ---

#[tokio::test]
async fn a_head_that_never_ends_does_not_hold_a_place() {
    let rig = Rig::with(|app| app, Duration::from_millis(300)).await;
    let mut caller = rig.call("GET /x HTTP/1.1\r\nHost: a\r\nX-Slow: ").await;
    let answer = caller.read_to_end().await;
    assert!(!answer.starts_with(b"HTTP/1.1 2"));
    rig.expect_no_connection().await;
}

#[tokio::test]
async fn the_head_limit_does_not_apply_to_a_long_answer() {
    let rig = Rig::with(|app| app, Duration::from_millis(100)).await;
    let mut caller = rig.call(GET).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    sleep(Duration::from_millis(500)).await;
    python.answer("late").await;
    assert_eq!(caller.read_head().await.status(), 200);
    assert_eq!(caller.read(4).await, b"late");
}

#[tokio::test]
async fn a_stop_lets_a_running_request_finish() {
    let mut rig = Rig::new().await;
    let mut idle = rig.call("").await;
    let mut caller = rig.call(GET).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    rig.stop.take().unwrap().send(()).unwrap();
    assert_eq!(idle.read_to_end().await, b"");
    assert!(!rig.server.is_finished());
    python.answer("done").await;
    let answer = caller.read_to_end().await;
    assert!(answer.ends_with(b"done"));
    timeout(PATIENCE, &mut rig.server).await.unwrap().unwrap();
}
