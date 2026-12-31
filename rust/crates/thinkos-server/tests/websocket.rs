//! WebSocket handshakes and the bytes after them.
#![allow(clippy::unwrap_used, reason = "tests")]

mod common;

use std::time::Duration;

use common::{KEY, Peer, Rig};
use tokio::{io::AsyncWriteExt, time::Instant};

const HANDSHAKE: &str = "GET /ws?a=1 HTTP/1.1\r\nHost: a\r\nConnection: keep-alive, Upgrade\r\n\
    Upgrade: websocket\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: abc\r\nCookie: c=1\r\n\
    X-Thinkos-Peer: 127.0.0.1 1\r\n\r\n";
const ACCEPTED: &str = "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n\
    Connection: Upgrade\r\nSec-WebSocket-Accept: xyz\r\n\r\n";

async fn open(rig: &Rig) -> (Peer, Peer) {
    let mut caller = rig.call(HANDSHAKE).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python.send(ACCEPTED).await;
    assert_eq!(caller.read_head().await.status(), 101);
    (caller, python)
}

#[tokio::test]
async fn the_caller_is_accepted_only_after_python_did() {
    let rig = Rig::new().await;
    let mut caller = rig.call(HANDSHAKE).await;
    let mut python = rig.accept().await;
    let head = python.read_head().await;
    assert_eq!(head.first, "GET /ws?a=1 HTTP/1.1");
    assert_eq!(head.one("connection"), "Upgrade");
    assert_eq!(head.one("upgrade"), "websocket");
    assert_eq!(head.one("sec-websocket-key"), "abc");
    assert_eq!(head.one("cookie"), "c=1");
    assert_eq!(head.one("x-thinkos-key"), KEY);
    let port = caller.stream.local_addr().unwrap().port();
    assert_eq!(head.one("x-thinkos-peer"), format!("127.0.0.1 {port}"));

    caller.expect_silence().await;
    python.send(ACCEPTED).await;
    let head = caller.read_head().await;
    assert_eq!(head.status(), 101);
    assert_eq!(head.one("connection"), "Upgrade");
    assert_eq!(head.one("upgrade"), "websocket");
    assert_eq!(head.one("sec-websocket-accept"), "xyz");
}

#[tokio::test]
async fn bytes_pass_unchanged_in_both_directions() {
    let rig = Rig::new().await;
    let (mut caller, mut python) = open(&rig).await;
    let bytes: Vec<u8> = (0..=255).cycle().take(300_000).collect();
    for _ in 0..2 {
        let (_, heard) = tokio::join!(caller.send(&bytes), python.read(bytes.len()));
        assert!(heard == bytes);
        let (_, heard) = tokio::join!(python.send(&bytes), caller.read(bytes.len()));
        assert!(heard == bytes);
    }
}

#[tokio::test]
async fn bytes_sent_right_after_the_handshake_are_not_lost() {
    let rig = Rig::new().await;
    let mut caller = rig.call(format!("{HANDSHAKE}early")).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python.send(format!("{ACCEPTED}welcome")).await;
    caller.read_head().await;
    assert_eq!(caller.read(7).await, b"welcome");
    assert_eq!(python.read(5).await, b"early");
}

#[tokio::test]
async fn the_end_of_one_side_ends_the_other() {
    let rig = Rig::new().await;
    for caller_ends in [true, false] {
        for abrupt in [true, false] {
            let (caller, python) = open(&rig).await;
            let (ends, mut stays) = if caller_ends {
                (caller, python)
            } else {
                (python, caller)
            };
            let start = Instant::now();
            if abrupt {
                ends.reset();
            } else {
                drop(ends);
            }
            assert_eq!(stays.read_to_end().await, b"");
            assert!(start.elapsed() < Duration::from_secs(1));
        }
    }
}

#[tokio::test]
async fn an_open_socket_keeps_its_place() {
    let rig = Rig::with(|app| app.with_room_for(1, 1), Duration::from_secs(30)).await;
    let (caller, python) = open(&rig).await;
    let other = "GET /x HTTP/1.1\r\nHost: a\r\n\r\n";
    assert_eq!(rig.call(other).await.read_head().await.status(), 503);
    drop((caller, python));
    tokio::time::sleep(Duration::from_millis(200)).await;
    let _next = rig.call(other).await;
    rig.accept().await.read_head().await;
}

#[tokio::test]
async fn a_half_close_still_lets_the_last_message_through() {
    let rig = Rig::new().await;
    let (mut caller, mut python) = open(&rig).await;
    caller.send("bye").await;
    caller.stream.shutdown().await.unwrap();
    assert_eq!(python.read_to_end().await, b"bye");
    python.send("goodbye").await;
    drop(python);
    assert_eq!(caller.read_to_end().await, b"goodbye");
}

#[tokio::test]
async fn hanging_up_during_the_handshake_reaches_python() {
    let rig = Rig::new().await;
    let caller = rig.call(HANDSHAKE).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    drop(caller);
    assert_eq!(python.read_to_end().await, b"");
}

#[tokio::test]
async fn a_refusal_of_python_arrives_whole() {
    let rig = Rig::new().await;
    let mut caller = rig.call(HANDSHAKE).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python
        .send("HTTP/1.1 403 Forbidden\r\nx-why: login\r\ncontent-length: 2\r\n\r\nno")
        .await;
    let head = caller.read_head().await;
    assert_eq!((head.status(), head.one("x-why")), (403, "login".into()));
    assert!(!head.has("upgrade"));
    assert_eq!(caller.read(2).await, b"no");
}

#[tokio::test]
async fn any_other_upgrade_is_an_ordinary_request() {
    let rig = Rig::new().await;
    for request in [
        "POST /x HTTP/1.1\r\nHost: a\r\nConnection: Upgrade\r\nUpgrade: websocket",
        "GET /x HTTP/1.1\r\nHost: a\r\nUpgrade: websocket",
        "GET /x HTTP/1.0\r\nHost: a\r\nConnection: Upgrade\r\nUpgrade: websocket",
        "GET /x HTTP/1.1\r\nHost: a\r\nConnection: Upgrade, HTTP2-Settings\r\nUpgrade: h2c\r\n\
         HTTP2-Settings: AAMAAABkAAQAAP__",
    ] {
        let mut caller = rig.call(format!("{request}\r\n\r\n")).await;
        let mut python = rig.accept().await;
        let head = python.read_head().await;
        for name in ["upgrade", "connection", "http2-settings"] {
            assert!(!head.has(name), "{request}");
        }
        python.answer("plain").await;
        assert_eq!(caller.read_head().await.status(), 200, "{request}");
        assert_eq!(caller.read(5).await, b"plain");
        drop(python);
    }
}

#[tokio::test]
async fn an_upgrade_nobody_asked_for_opens_no_tunnel() {
    let rig = Rig::new().await;
    let mut caller = rig.call("GET /x HTTP/1.1\r\nHost: a\r\n\r\n").await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python.send(ACCEPTED).await;
    assert_eq!(caller.read_head().await.status(), 502);
    assert_eq!(python.read_to_end().await, b"");
}

#[tokio::test]
async fn a_handshake_with_a_body_is_refused() {
    let rig = Rig::new().await;
    let request = HANDSHAKE.replace("Cookie: c=1", "Content-Length: 5");
    let mut caller = rig.call(format!("{request}hello")).await;
    assert_eq!(caller.read_head().await.status(), 400);
    rig.expect_no_connection().await;
}
