//! Requests that share one program, and what becomes of them when a caller or the program leaves.

use std::time::{Duration, Instant};

use libtest_mimic::Trial;
use serde_json::json;
use thinkos_types::line::SESSION_ENDED;

use crate::{call, failed, ok, stdio::Server, trial};

pub fn trials() -> Vec<Trial> {
    vec![
        trial("stdio_requests_run_side_by_side", side_by_side),
        trial("stdio_a_cancelled_request_is_never_sent", cancelled_early),
        trial("stdio_a_cancelled_call_holds_nobody_up", cancelled_late),
        trial("stdio_a_server_that_leaves_is_reported_at_once", leaves),
        trial("stdio_the_last_line_needs_no_line_break", last_word),
        trial("stdio_an_answer_that_is_too_deep_fails_at_once", too_deep),
    ]
}

async fn side_by_side() {
    let mut server = Server::ready().await;
    let held = server.client.send(call("hold", json!({}))).await;
    let quick = server.client.send(call("echo", json!({"a": 1}))).await;
    let first = server.client.hear().await;
    assert_eq!((first.id, ok(first)), (quick, json!({"a": 1})));
    let second = server.client.hear().await;
    assert_eq!((second.id, ok(second)), (held, json!("held")));
}

async fn cancelled_early() {
    let mut server = Server::start("role-mcp-slow");
    let first = server.client.send(call("echo", json!({"n": 1}))).await;
    let second = server.client.send(call("echo", json!({"n": 2}))).await;
    server.client.cancel(first).await;
    let answer = server.client.hear().await;
    assert_eq!((answer.id, ok(answer)), (second, json!({"n": 2})));
    let seen = server.seen();
    assert_eq!(seen.len(), 3, "{seen:?}");
    assert!(seen[2].contains(r#"{"n":2}"#));
}

async fn cancelled_late() {
    let mut server = Server::ready().await;
    let slow = server.client.send(call("slow", json!({}))).await;
    let held = server.client.send(call("hold", json!({}))).await;
    tokio::time::sleep(Duration::from_millis(200)).await;
    server.client.cancel(slow).await;
    server.client.cancel(held).await;
    // Neither of the two late answers is taken for this one, nor passed on.
    assert_eq!(
        ok(server.client.call("echo", json!({"a": 1})).await),
        json!({"a": 1})
    );
    assert_eq!(
        ok(server.client.call("echo", json!({"a": 2})).await),
        json!({"a": 2})
    );
}

async fn leaves() {
    let mut server = Server::ready().await;
    ok(server.client.call("die_later", json!({})).await);
    let answer = server.client.hear().await;
    assert_eq!(answer.id, SESSION_ENDED);
    let (kind, message, sent) = failed(answer);
    assert_eq!((kind.as_str(), sent), ("ConnectionError", false));
    assert_eq!(message, "process chết (no more work)");
}

async fn last_word() {
    let mut server = Server::ready().await;
    assert_eq!(
        ok(server.client.call("last_word", json!({})).await),
        json!("bye")
    );
    assert_eq!(server.client.hear().await.id, SESSION_ENDED);
}

async fn too_deep() {
    let mut server = Server::ready().await;
    let deep = "[".repeat(300) + &"]".repeat(300);
    let line = format!(r#"{{"id":ID,"result":{deep}}}"#);
    let started = Instant::now();
    let (kind, message, sent) = failed(server.client.call("raw", json!({"line": line})).await);
    assert_eq!((kind.as_str(), sent), ("ValueError", true), "{message}");
    assert!(started.elapsed() < Duration::from_secs(5));
    assert_eq!(ok(server.client.call("echo", json!({})).await), json!({}));
}
