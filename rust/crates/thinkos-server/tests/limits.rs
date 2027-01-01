//! How long a caller may keep what it uses, over real sockets. The table in `rust/README.md` lists the limits.
#![allow(clippy::unwrap_used, reason = "tests")]

mod common;

use std::{fs, time::Duration};

use common::{ACCEPTED, HANDSHAKE, PATIENCE, Peer, QUIET, Rig};
use tokio::{
    io::AsyncWriteExt,
    time::{Instant, sleep, timeout},
};

const GET: &str = "GET /x HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n";
const PICTURE: &str = "GET /static/big.png HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n";
const SHORT: Duration = Duration::from_millis(400);
const NO_FILES: &str = "no-such-folder";

fn post(length: usize) -> String {
    format!("POST /x HTTP/1.1\r\nHost: a\r\nContent-Length: {length}\r\n\r\n")
}

/// Waits until the only place is free again.
async fn expect_room(rig: &Rig) {
    let start = Instant::now();
    loop {
        let mut caller = rig.call(GET).await;
        let answer = async {
            let mut python = rig.accept().await;
            python.read_head().await;
            python
        };
        tokio::select! {
            head = caller.read_head() => assert_eq!(head.status(), 503),
            _python = answer => return,
        }
        assert!(start.elapsed() < PATIENCE, "the place was not given back");
        sleep(SHORT / 4).await;
    }
}

// --- callers that left ---

#[tokio::test]
async fn a_caller_that_sent_more_than_one_request_and_left_is_noticed() {
    for (extra, abrupt) in [(10, false), (300_000, false), (10, true)] {
        let rig = Rig::limited(NO_FILES, |limits| {
            (limits.requests, limits.look_after) = (1, SHORT / 4);
        })
        .await;
        let mut caller = rig.call(GET).await;
        let mut python = rig.accept().await;
        python.read_head().await;
        // More than fits: the rest stays in the socket.
        let _ = timeout(QUIET, caller.stream.write_all(&vec![b'x'; extra])).await;
        sleep(QUIET).await;
        if abrupt {
            caller.reset();
        } else {
            drop(caller);
        }
        assert_eq!(python.read_to_end().await, b"", "{extra}");
        expect_room(&rig).await;
    }
}

#[tokio::test]
async fn a_caller_that_sent_two_requests_and_waits_gets_both_answers() {
    let rig = Rig::limited(NO_FILES, |limits| limits.look_after = SHORT / 8).await;
    let mut caller = rig.call(format!("{GET}{}ok", post(2))).await;
    let mut python = rig.accept().await;
    for (method, body) in [("GET", ""), ("POST", "ok")] {
        assert!(python.read_head().await.first.starts_with(method));
        python.read(body.len()).await;
        // Meanwhile somebody looks whether the caller is there, and may not lose a byte.
        sleep(SHORT).await;
        python.answer(method).await;
        assert_eq!(caller.read_head().await.status(), 200);
        caller.read(method.len()).await;
    }
}

#[tokio::test]
async fn bytes_of_a_websocket_that_come_early_survive_a_slow_start() {
    let rig = Rig::limited(NO_FILES, |limits| limits.look_after = SHORT / 8).await;
    let mut caller = rig.call(format!("{HANDSHAKE}one")).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    sleep(SHORT / 2).await;
    caller.send("two").await;
    sleep(SHORT / 2).await;
    python.send(ACCEPTED).await;
    assert_eq!(python.read(6).await, b"onetwo");
}

// --- a request that was sent before its caller left ---

#[tokio::test]
async fn a_complete_request_reaches_python_although_its_caller_has_left() {
    let rig = Rig::limited(NO_FILES, |limits| limits.delivery = SHORT).await;
    let chunked = "POST /x HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n\
                   2\r\nok\r\n0\r\n\r\n";
    for (request, body) in [
        (format!("{}ok", post(2)), "ok"),
        ("POST /x HTTP/1.1\r\nHost: a\r\n\r\n".into(), ""),
        ("DELETE /x HTTP/1.1\r\nHost: a\r\n\r\n".into(), ""),
        (chunked.into(), "2\r\nok\r\n0\r\n\r\n"),
    ] {
        drop(rig.call(&request).await);
        let mut python = rig.accept().await;
        python.read_head().await;
        assert_eq!(python.read(body.len()).await, body.as_bytes());
        // And Python learns that nobody waits for the answer.
        let start = Instant::now();
        python.read_to_end().await;
        assert!(start.elapsed() < 5 * SHORT);
    }
}

#[tokio::test]
async fn a_large_request_arrives_whole_although_its_caller_has_left() {
    let rig = Rig::limited(NO_FILES, |limits| limits.look_after = SHORT / 8).await;
    let body = vec![b'b'; 3 << 20];
    let mut caller = rig.call(post(body.len())).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    let sending = tokio::spawn(async move {
        caller.stream.write_all(&body).await.unwrap();
        caller.stream.shutdown().await.unwrap();
    });
    // Python takes its time.
    sleep(SHORT).await;
    assert_eq!(python.read(3 << 20).await.len(), 3 << 20);
    sending.await.unwrap();
}

// --- callers that take nothing ---

/// Sends until it is cut off. Fails when that takes too long.
async fn send_until_cut_off(python: &mut Peer) {
    let block = vec![b'z'; 1 << 20];
    let sending = async { while python.stream.write_all(&block).await.is_ok() {} };
    timeout(PATIENCE, sending).await.expect("nobody gave up");
}

#[tokio::test]
async fn a_caller_that_takes_nothing_is_given_up() {
    let rig = Rig::limited(NO_FILES, |limits| {
        (limits.requests, limits.answer_pause) = (1, SHORT);
    })
    .await;
    let caller = rig.call(GET).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python
        .send("HTTP/1.1 200 OK\r\ncontent-length: 1000000000\r\n\r\n")
        .await;
    send_until_cut_off(&mut python).await;
    expect_room(&rig).await;
    drop(caller);
}

#[tokio::test]
async fn a_websocket_caller_that_takes_nothing_is_given_up() {
    let rig = Rig::limited(NO_FILES, |limits| {
        (limits.websockets, limits.answer_pause) = (1, SHORT);
    })
    .await;
    let (mut caller, mut python) = rig.websocket().await;
    // Quiet for much longer than a caller may pause: that is no reason to end it.
    sleep(4 * SHORT).await;
    python.send("hello").await;
    assert_eq!(caller.read(5).await, b"hello");
    send_until_cut_off(&mut python).await;
}

#[tokio::test]
async fn with_room_for_others_a_caller_may_pause() {
    let rig = Rig::limited(NO_FILES, |limits| {
        (limits.answer_pause, limits.upload_pause) = (SHORT, SHORT);
    })
    .await;
    let mut up = rig.call(format!("{}a", post(3))).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    let mut down = rig.call(GET).await;
    let mut other = rig.accept().await;
    other.read_head().await;
    let size = 40 << 20;
    let sending = tokio::spawn(async move {
        let head = format!("HTTP/1.1 200 OK\r\ncontent-length: {size}\r\n\r\n");
        other.send(head).await;
        other.send(vec![b'z'; size]).await;
        other
    });
    sleep(6 * SHORT).await;
    up.send("bc").await;
    assert_eq!(python.read(3).await, b"abc");
    python.answer("ok").await;
    assert_eq!(up.read_head().await.status(), 200);
    down.read_head().await;
    assert_eq!(down.read(size).await.len(), size);
    sending.await.unwrap();
}

/// A request of a visitor behind a proxy, which comes from this machine.
fn of_visitor(request: &str, address: &str) -> String {
    request.replacen("\r\n", &format!("\r\nX-Forwarded-For: {address}\r\n"), 1)
}

#[tokio::test]
async fn one_visitor_who_takes_nothing_does_not_keep_others_at_its_address_out() {
    let rig = Rig::limited(NO_FILES, |limits| {
        (limits.requests_of_one, limits.answer_pause) = (4, SHORT);
    })
    .await;
    let mut stalled = Vec::new();
    for address in ["203.0.113.7"; 4].into_iter().chain(["203.0.113.8"]) {
        let caller = rig.call(of_visitor(GET, address)).await;
        let mut python = rig.accept().await;
        python.read_head().await;
        let sending = tokio::spawn(async move {
            python
                .send("HTTP/1.1 200 OK\r\ncontent-length: 1000000000\r\n\r\n")
                .await;
            let block = vec![b'z'; 1 << 20];
            while python.stream.write_all(&block).await.is_ok() {}
        });
        stalled.push((caller, sending));
    }
    let gone = || stalled.iter().filter(|(_, sending)| sending.is_finished());
    let start = Instant::now();
    while gone().count() < 3 {
        assert!(start.elapsed() < PATIENCE, "{}", gone().count());
        sleep(SHORT / 4).await;
    }
    // No more than have to: one may stay, and so may whoever is alone at another address.
    sleep(5 * SHORT).await;
    assert_eq!(gone().count(), 3);
    assert!(!stalled[4].1.is_finished());
    let _colleague = rig.call(of_visitor(GET, "203.0.113.7")).await;
    rig.accept().await.read_head().await;
}

#[tokio::test]
async fn one_visitor_who_sends_nothing_does_not_keep_others_at_its_address_out() {
    let rig = Rig::limited(NO_FILES, |limits| {
        (limits.requests_of_one, limits.upload_pause) = (8, SHORT);
    })
    .await;
    let mut stalled = Vec::new();
    for address in ["203.0.113.7"; 4].into_iter().chain(["203.0.113.8"]) {
        let mut caller = rig.call(of_visitor(&post(3), address)).await;
        caller.send("a").await;
        let mut python = rig.accept().await;
        python.read_head().await;
        stalled.push((
            caller,
            tokio::spawn(async move { python.read_to_end().await }),
        ));
    }
    let gone = || stalled.iter().filter(|(_, reading)| reading.is_finished());
    sleep(8 * SHORT).await;
    assert_eq!(gone().count(), 3);
    assert!(!stalled[4].1.is_finished());
    let _colleague = rig.call(of_visitor(&post(3), "203.0.113.7")).await;
    rig.accept().await.read_head().await;
}

#[tokio::test]
async fn a_slow_answer_is_no_slow_caller() {
    let rig = Rig::limited(NO_FILES, |limits| limits.answer_pause = SHORT).await;
    let mut caller = rig.call(GET).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    python
        .send("HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\ntransfer-encoding: chunked\r\n\r\n")
        .await;
    caller.read_head().await;
    for _ in 0..3 {
        sleep(2 * SHORT).await;
        python.send("1\r\na\r\n").await;
        assert_eq!(caller.read(6).await, b"1\r\na\r\n");
    }
}

#[tokio::test]
async fn a_slow_but_steady_reader_gets_everything() {
    let rig = Rig::limited(NO_FILES, |limits| limits.answer_pause = 2 * SHORT).await;
    let size = 12 << 20;
    let mut caller = rig.call(GET).await;
    let mut python = rig.accept().await;
    python.read_head().await;
    let sending = tokio::spawn(async move {
        python
            .send(format!("HTTP/1.1 200 OK\r\ncontent-length: {size}\r\n\r\n"))
            .await;
        python.send(vec![b'z'; size]).await;
        python
    });
    caller.read_head().await;
    let start = Instant::now();
    for _ in 0..24 {
        sleep(SHORT / 4).await;
        caller.read(size / 24).await;
    }
    assert!(start.elapsed() > 4 * SHORT);
    sending.await.unwrap();
}

#[tokio::test]
async fn static_files_take_places_and_slow_readers_of_them_are_given_up() {
    let root = tempfile::tempdir().unwrap();
    fs::create_dir(root.path().join("dashboard")).unwrap();
    fs::write(root.path().join("dashboard/big.png"), vec![b'p'; 7 << 20]).unwrap();
    let rig = Rig::limited(root.path(), |limits| {
        (limits.requests, limits.answer_pause) = (1, 2 * SHORT);
    })
    .await;
    let mut slow = rig.call(PICTURE).await;
    slow.read_head().await;
    assert_eq!(rig.status_of(PICTURE).await, 503);
    assert_eq!(rig.status_of(GET).await, 503);
    expect_room(&rig).await;
    // What was under way stays cut off.
    assert!(slow.read_to_end().await.len() < 7 << 20);

    let mut steady = rig.call(PICTURE).await;
    while steady.read_head().await.status() == 503 {
        sleep(QUIET).await;
        steady = rig.call(PICTURE).await;
    }
    assert_eq!(steady.read(7 << 20).await.len(), 7 << 20);
}
