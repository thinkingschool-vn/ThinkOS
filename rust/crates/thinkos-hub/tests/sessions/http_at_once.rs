//! Requests that share one HTTP session, and how long each may take.

use std::time::{Duration, Instant};

use libtest_mimic::Trial;
use serde_json::json;

use crate::{
    call, failed,
    fake_http::{Act, Request, Server, answer, good},
    http::{CALL, code, open},
    ok, trial,
};

pub fn trials() -> Vec<Trial> {
    vec![
        trial("http_requests_share_one_session", one_session),
        trial("http_a_lost_session_is_renewed_once_for_all", renewed_once),
        trial("http_a_server_that_goes_on_talking_has_time", talking),
        trial("http_a_cancelled_call_is_hung_up", cancelled),
    ]
}

async fn one_session() {
    let server = Server::start(|request, _| match request.body["params"]["name"].as_str() {
        Some("hang") => Act::Hang,
        _ => good(request),
    })
    .await;
    let mut client = open(&server);
    client.send(call("hang", json!({}))).await;
    let mut quick = Vec::new();
    for n in 0..5 {
        quick.push(client.send(call("t", json!({"n": n}))).await);
    }
    for _ in 0..5 {
        let answer = client.hear().await;
        let place = quick.iter().position(|id| *id == answer.id).unwrap();
        assert_eq!(ok(answer), json!({"n": place}));
    }
    // The one that hangs was sent first, but may arrive last.
    while server.seen().len() < 8 {
        tokio::time::sleep(Duration::from_millis(5)).await;
    }
    let seen = server.seen();
    let calls = seen.iter().filter(|request| request.method() == CALL);
    let sessions: Vec<_> = calls.map(|call| &call.headers["mcp-session-id"]).collect();
    assert_eq!(sessions, ["s1"; 6]);
    assert_eq!(seen.len(), 8, "one handshake for all");
}

async fn renewed_once() {
    let server = Server::start(|request, place| {
        let old = request.headers.get("mcp-session-id").map(String::as_str) == Some("s1");
        match request.method() {
            "initialize" if place > 0 => {
                answer("Mcp-Session-Id: s2\r\n", request, json!({"ok": 2}))
            }
            CALL if old => code(404, "{}"),
            _ => good(request),
        }
    })
    .await;
    let mut client = open(&server);
    client.initialize().await;
    for n in 0..5 {
        client.send(call("t", json!({"n": n}))).await;
    }
    for _ in 0..5 {
        ok(client.hear().await);
    }
    let count = |method: &str| server.methods().iter().filter(|m| *m == method).count();
    assert_eq!(count("initialize"), 2);
}

async fn talking() {
    let pings = |request: &Request, count: usize| {
        let head = "HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n\r\n".to_owned();
        let pings = vec![": ping\n\n".to_owned(); count];
        let id = &request.body["id"];
        let end = format!("data: {{\"id\":{id},\"result\":{{}}}}\n\n");
        [vec![head], pings, vec![end]].concat()
    };
    let server = Server::start(move |request, _| match request.method() {
        CALL if request.body["params"]["name"] == "quiet" => {
            Act::Drip(Duration::from_millis(1500), pings(request, 1))
        }
        CALL => Act::Drip(Duration::from_millis(200), pings(request, 10)),
        _ => good(request),
    })
    .await;
    let mut client = open(&server);
    let mut ask = call("t", json!({}));
    ask["timeout_ms"] = 1000.into();
    let started = Instant::now();
    assert_eq!(ok(client.ask(ask.clone()).await), json!({}));
    assert!(
        started.elapsed() > Duration::from_secs(2),
        "the test itself"
    );
    ask["tool"] = "quiet".into();
    let (kind, message, sent) = failed(client.ask(ask).await);
    assert_eq!((kind.as_str(), sent), ("ReadTimeout", true));
    assert_eq!(message, "tool không phản hồi sau 1s");
}

async fn cancelled() {
    let server = Server::start(|request, _| match request.body["params"]["name"].as_str() {
        Some("hang") => Act::Hang,
        _ => good(request),
    })
    .await;
    let mut client = open(&server);
    client.initialize().await;
    let hanging = client.send(call("hang", json!({}))).await;
    tokio::time::sleep(Duration::from_millis(200)).await;
    assert_eq!((server.seen().len(), server.left()), (3, 0));
    client.cancel(hanging).await;
    assert_eq!(ok(client.call("t", json!({"a": 1})).await), json!({"a": 1}));
    tokio::time::sleep(Duration::from_millis(200)).await;
    assert_eq!(server.left(), 1);
    // One whose end comes with it is not sent at all, or is given up before an answer.
    let sent = client.send(call("t", json!({"late": 1}))).await;
    client.cancel(sent).await;
    assert_eq!(ok(client.call("t", json!({"a": 2})).await), json!({"a": 2}));
}
