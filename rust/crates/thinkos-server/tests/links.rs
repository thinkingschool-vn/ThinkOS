//! What callers who leave do to the connections between this server and Python.
#![allow(clippy::unwrap_used, reason = "tests")]

mod common;

use std::time::Duration;

use common::{HANDSHAKE, QUIET, Rig};
use tokio::time::{Instant, sleep};

const GET: &str = "GET /x HTTP/1.1\r\nHost: a\r\n\r\n";
/// As many connections without a caller are held here before new ones wait.
const MOST_HELD: usize = 20;

#[tokio::test]
async fn callers_who_leave_break_no_connection_that_python_has_not_taken() {
    let rig = Rig::new().await;
    for request in [GET, HANDSHAKE] {
        rig.python_takes_connections(false);
        let mut callers = Vec::new();
        for _ in 0..30 {
            callers.push(rig.call(request).await);
        }
        sleep(QUIET).await;
        drop(callers);
        // Much longer than the server waits for an answer to one look.
        sleep(Duration::from_secs(3)).await;
        rig.python_takes_connections(true);
        // Python reads what has come as soon as it has taken a connection, and learns then that nobody waits.
        let mut taken = Vec::new();
        for _ in 0..30 {
            let mut python = rig.accept().await;
            python.read_head().await;
            taken.push(python);
        }
        for mut python in taken {
            assert_eq!(python.read_to_end().await, b"");
        }
        assert_eq!(rig.broken_connections(), 0);
    }
}

#[tokio::test]
async fn many_callers_who_leave_at_once_are_noticed_soon_and_stall_nobody() {
    let rig = Rig::new().await;
    for _ in 0..5 {
        let mut callers = Vec::new();
        for _ in 0..60 {
            callers.push(rig.call(GET).await);
        }
        let left = Instant::now();
        drop(callers);
        let mut next = rig.call("GET /next HTTP/1.1\r\nHost: a\r\n\r\n").await;
        loop {
            let mut python = rig.accept().await;
            // Of a connection that has ended, nothing may be left to read.
            if python.next_path().await.as_deref() == Some("/next") {
                python.answer("ok").await;
                break;
            }
            python.read_to_end().await;
        }
        assert_eq!(next.read_head().await.status(), 200);
        assert!(left.elapsed() < Duration::from_secs(1));
        assert_eq!(rig.broken_connections(), 0);
    }
}

/// Makes so many callers leave while Python takes nothing that no new connection is opened.
async fn crowd(rig: &Rig) {
    let mut callers = Vec::new();
    let mut taken = Vec::new();
    for _ in 0..MOST_HELD {
        callers.push(rig.call(GET).await);
        taken.push(rig.accept().await);
    }
    rig.python_takes_connections(false);
    drop(callers);
    sleep(QUIET).await;
    // Python has not noticed: its ends stay open.
    std::mem::forget(taken);
}

#[tokio::test]
async fn nobody_waits_for_held_connections_without_end() {
    let rig = Rig::holding_at_most(MOST_HELD).await;
    crowd(&rig).await;
    let start = Instant::now();
    let mut caller = rig.call(GET).await;
    assert_eq!(caller.read_head().await.status(), 503);
    assert!(start.elapsed() > Duration::from_secs(4));
}

#[tokio::test]
async fn a_request_that_waits_for_a_python_that_has_ended_is_refused_at_once() {
    let rig = Rig::holding_at_most(MOST_HELD).await;
    crowd(&rig).await;
    let mut caller = rig.call(GET).await;
    caller.expect_silence().await;
    let start = Instant::now();
    rig.upstream.send_replace(None).unwrap().retire();
    let head = caller.read_head().await;
    assert!(start.elapsed() < Duration::from_secs(1));
    assert_eq!((head.status(), head.one("retry-after")), (503, "1".into()));
    // Whoever listens there now gets nothing of it.
    rig.python_takes_connections(true);
    rig.expect_no_connection().await;
}

#[tokio::test]
async fn a_visitor_who_leaves_keeps_its_places_until_python_has_taken_them() {
    let rig = Rig::limited("no-such-folder", |limits| limits.requests_of_one = 4).await;
    let from =
        |address: &str| format!("GET /x HTTP/1.1\r\nHost: a\r\nX-Forwarded-For: {address}\r\n\r\n");
    let mut callers = Vec::new();
    let mut taken = Vec::new();
    for _ in 0..4 {
        callers.push(rig.call(from("203.0.113.7")).await);
        taken.push(rig.accept().await);
    }
    rig.python_takes_connections(false);
    drop(callers);
    sleep(QUIET).await;
    assert_eq!(rig.status_of(&from("203.0.113.7")).await, 503);
    // Others have theirs.
    let mut other = rig.call(from("203.0.113.8")).await;
    other.expect_silence().await;
    rig.python_takes_connections(true);
    let mut python = rig.accept().await;
    python.read_head().await;
    python.answer("ok").await;
    assert_eq!(other.read_head().await.status(), 200);
    // Once Python has taken them, the places are free.
    sleep(Duration::from_secs(3)).await;
    let _caller = rig.call(from("203.0.113.7")).await;
    python.read_head().await;
}
