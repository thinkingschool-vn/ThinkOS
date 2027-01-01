use std::time::{Duration, Instant};

use libtest_mimic::Trial;
use serde_json::{Value, json};
use thinkos_types::line::McpOutcome;

use crate::{
    Client, call, failed,
    fake_http::{Act, Request, Server, good},
    ok, trial,
};

pub const CALL: &str = "tools/call";

pub fn trials() -> Vec<Trial> {
    vec![
        trial("http_requests_are_those_of_python", requests),
        trial(
            "http_headers_can_be_renewed_for_one_request",
            renewed_headers,
        ),
        trial("http_an_event_stream_answers_before_it_ends", event_stream),
        trial("http_an_event_stream_without_an_answer_fails", empty_stream),
        trial("http_a_lost_session_is_renewed_once", lost_session),
        trial("http_a_session_lost_twice_is_an_error", lost_twice),
        trial("http_error_codes_are_errors", error_codes),
        trial(
            "http_a_refused_handshake_is_tried_again_next_time",
            refused_handshake,
        ),
        trial("http_a_body_that_is_not_json", no_json),
        trial("http_a_call_is_never_sent_twice", never_twice),
        trial("http_nobody_there_means_nothing_sent", nobody_there),
        trial("http_a_call_that_takes_too_long_was_sent", too_long),
        trial("http_closing_gives_up_the_running_calls", closing),
        trial("http_an_answer_that_is_too_deep_fails", too_deep),
        trial("http_a_refused_call_sends_nothing", refused_call),
        trial("http_a_bad_header_is_not_repeated", bad_header),
    ]
}

pub fn open(server: &Server) -> Client {
    open_with(
        server,
        json!([["X-Key", "k1"], ["accept", "application/json"]]),
    )
}

fn open_with(server: &Server, headers: Value) -> Client {
    Client::open(
        json!({"transport": "http", "label": "fake", "url": server.url, "headers": headers}),
    )
}

pub fn code(status: u16, body: &str) -> Act {
    Act::Answer(status, "", body.to_owned())
}

async fn requests() {
    let server = Server::start(|request, _| good(request)).await;
    let mut client = open(&server);
    assert_eq!(client.initialize().await, json!({"ok": 1}));
    assert_eq!(ok(client.list().await), json!({"tools": []}));
    assert_eq!(
        ok(client.call("t", json!({"z": 1, "a": "ế"})).await).to_string(),
        r#"{"z":1,"a":"ế"}"#
    );
    let seen = server.seen();
    let bodies: Vec<String> = seen
        .iter()
        .map(|request| request.body.to_string())
        .collect();
    assert_eq!(
        bodies,
        [
            r#"{"jsonrpc":"2.0","method":"initialize","id":1,"params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"javis-os","version":"1.0"}}}"#,
            r#"{"jsonrpc":"2.0","method":"notifications/initialized"}"#,
            r#"{"jsonrpc":"2.0","method":"tools/list","id":3}"#,
            r#"{"jsonrpc":"2.0","method":"tools/call","id":4,"params":{"name":"t","arguments":{"z":1,"a":"ế"}}}"#,
        ]
    );
    let header =
        |request: &Request, name: &str| request.headers.get(name).cloned().unwrap_or_default();
    for (place, request) in seen.iter().enumerate() {
        assert_eq!(header(request, "content-type"), "application/json");
        assert_eq!(header(request, "x-key"), "k1");
        assert_eq!(
            header(request, "accept"),
            "application/json",
            "the connection decides"
        );
        let (session, version) = if place == 0 {
            ("", "")
        } else {
            ("s1", "2025-06-18")
        };
        assert_eq!(header(request, "mcp-session-id"), session);
        assert_eq!(header(request, "mcp-protocol-version"), version);
    }
}

async fn renewed_headers() {
    let server = Server::start(|request, _| good(request)).await;
    let mut client = open(&server);
    client.initialize().await;
    let mut ask = call("t", json!({}));
    ask["headers"] = json!([["x-KEY", "k2"]]);
    client.ask(ask).await;
    client.list().await;
    let keys: Vec<String> = server
        .seen()
        .iter()
        .map(|request| request.headers["x-key"].clone())
        .collect();
    assert_eq!(keys, ["k1", "k1", "k2", "k1"]);
}

fn stream(body: &str) -> Act {
    let head = "HTTP/1.1 200 OK\r\nContent-Type: text/event-stream; charset=utf-8\r\n\r\n";
    Act::Stream(format!("{head}{body}"))
}

async fn event_stream() {
    let server = Server::start(|request, _| {
        if request.method() != CALL {
            return good(request);
        }
        let id = &request.body["id"];
        stream(&format!(
            "event: message\ndata: {{\"method\":\"notifications/progress\"}}\n\ndata: {{\"id\":{id},\"result\":{{\"a\":1}}}}\n\n"
        ))
    })
    .await;
    let mut client = open(&server);
    let started = Instant::now();
    assert_eq!(ok(client.call("t", json!({})).await), json!({"a": 1}));
    assert!(started.elapsed() < Duration::from_secs(5));
}

async fn empty_stream() {
    let server = Server::start(|request, _| match request.method() {
        "tools/list" => Act::Answer(
            200,
            "Content-Type: text/event-stream\r\n",
            ": nothing\n\n".into(),
        ),
        _ => good(request),
    })
    .await;
    let (kind, _, _) = failed(open(&server).list().await);
    assert_eq!(kind, "RemoteProtocolError");
}

async fn lost_session() {
    for (status, body) in [
        (404, "{}"),
        (
            400,
            r#"{"error":{"message":"Bad Request: No valid session ID provided"}}"#,
        ),
    ] {
        let server = Server::start(move |request, place| match place {
            2 => code(status, body),
            _ => good(request),
        })
        .await;
        let mut client = open(&server);
        client.initialize().await;
        assert_eq!(ok(client.call("t", json!({"a": 1})).await), json!({"a": 1}));
        let hello = ["initialize", "notifications/initialized", CALL];
        assert_eq!(server.methods(), [hello, hello].concat());
        assert!(!server.seen()[3].headers.contains_key("mcp-session-id"));
    }
}

async fn lost_twice() {
    let server = Server::start(|request, _| match request.method() {
        "tools/list" => code(404, r#"{"error":{"message":"Session not found"}}"#),
        _ => good(request),
    })
    .await;
    let (kind, message, _) = failed(open(&server).list().await);
    assert_eq!(
        (kind.as_str(), message.as_str()),
        ("McpHttpError", "HTTP 404: Session not found")
    );
    assert_eq!(
        server
            .methods()
            .iter()
            .filter(|method| *method == "tools/list")
            .count(),
        2
    );
}

async fn error_codes() {
    for (status, body, expected) in [
        (401, "", "HTTP 401: "),
        (
            400,
            r#"{"result":{"isError":true,"content":[{"text":"API key not valid"}]}}"#,
            "HTTP 400: API key not valid",
        ),
        (503, "<h1>down</h1>", "HTTP 503: <h1>down</h1>"),
    ] {
        let server = Server::start(move |request, _| match request.method() {
            CALL => code(status, body),
            _ => good(request),
        })
        .await;
        let answer = failed(open(&server).call("t", json!({})).await);
        assert_eq!(
            answer,
            ("McpHttpError".to_owned(), expected.to_owned(), true)
        );
        assert_eq!(server.seen().len(), 3, "one call and nothing after it");
    }
    // Without a session, 404 is a wrong address and no reason to shake hands again.
    let server = Server::start(|_, _| code(404, "no such page")).await;
    let (_, message, sent) = failed(open(&server).call("t", json!({})).await);
    assert_eq!((message.as_str(), sent), ("HTTP 404: no such page", false));
    assert_eq!(server.methods(), ["initialize"]);
}

async fn refused_handshake() {
    let server = Server::start(|request, place| match place {
        0 => code(200, r#"{"error":{"code":-32000,"message":"bad key"}}"#),
        _ => good(request),
    })
    .await;
    let mut client = open(&server);
    let (kind, message, _) = failed(client.ask(json!({"ask": "initialize"})).await);
    assert_eq!(kind, "McpHttpError");
    assert_eq!(
        message,
        r#"initialize lỗi: {"code": -32000, "message": "bad key"}"#
    );
    assert_eq!(ok(client.list().await), json!({"tools": []}));
}

async fn no_json() {
    let server = Server::start(|request, _| match request.method() {
        CALL => Act::Answer(302, "Location: /login\r\n", "moved".into()),
        _ => good(request),
    })
    .await;
    let answer = open(&server).call("t", json!({})).await;
    assert_eq!(
        answer.outcome,
        McpOutcome::RpcError {
            error: json!({"code": 302, "message": "moved"})
        }
    );
    assert_eq!(server.seen().len(), 3, "the redirect was not followed");
}

async fn never_twice() {
    let server = Server::start(|request, _| match request.method() {
        CALL => Act::Close,
        _ => good(request),
    })
    .await;
    let mut client = open(&server);
    client.initialize().await;
    let (kind, message, sent) = failed(client.call("t", json!({})).await);
    assert!(sent);
    assert!(
        !["ConnectError", "ConnectTimeout", "ConnectionError"].contains(&kind.as_str()),
        "{kind}"
    );
    assert!(!message.contains("hunter2"), "{message}");
    assert_eq!(
        server
            .methods()
            .iter()
            .filter(|method| *method == CALL)
            .count(),
        1
    );
}

async fn nobody_there() {
    let server = Server::start(|request, _| good(request)).await;
    let mut ready = open(&server);
    ready.initialize().await;
    let mut fresh = open(&server);
    let _kept_empty = server.leave().await;
    // Time for the open connection to notice.
    tokio::time::sleep(Duration::from_millis(200)).await;
    for client in [&mut ready, &mut fresh] {
        let (kind, message, sent) = failed(client.call("t", json!({})).await);
        assert_eq!((kind.as_str(), sent), ("ConnectError", false), "{message}");
        assert!(!message.contains("hunter2"), "{message}");
    }
}

async fn too_long() {
    let server = Server::start(|request, _| match request.method() {
        CALL => Act::Hang,
        _ => good(request),
    })
    .await;
    let mut ask = call("t", json!({}));
    ask["timeout_ms"] = 500.into();
    let (kind, _, sent) = failed(open(&server).ask(ask).await);
    assert_eq!((kind.as_str(), sent), ("ReadTimeout", true));
}

async fn closing() {
    let server = Server::start(|request, _| match request.method() {
        CALL => Act::Hang,
        _ => good(request),
    })
    .await;
    let mut client = open(&server);
    client.initialize().await;
    client.send(call("t", json!({}))).await;
    client.send(call("t", json!({}))).await;
    tokio::time::sleep(Duration::from_millis(200)).await;
    let started = Instant::now();
    drop(client.requests);
    client.task.await.unwrap();
    assert!(started.elapsed() < Duration::from_secs(2));
    assert_eq!(client.answers.recv().await, None);
    assert_eq!(server.seen().len(), 4, "both ran side by side");
}

async fn too_deep() {
    let server = Server::start(|request, _| match request.method() {
        CALL => {
            let (id, deep) = (&request.body["id"], "[".repeat(300) + &"]".repeat(300));
            code(200, &format!(r#"{{"id":{id},"result":{deep}}}"#))
        }
        _ => good(request),
    })
    .await;
    let (kind, _, sent) = failed(open(&server).call("t", json!({})).await);
    assert_eq!((kind.as_str(), sent), ("ValueError", true));
}

async fn refused_call() {
    let server = Server::start(|request, _| good(request)).await;
    let mut ask = call("send_message", json!({}));
    ask["gate"] = json!({"rule": {}, "perm": "full", "mode": "suggest", "account": false});
    let answer = open(&server).ask(ask).await;
    assert!(matches!(answer.outcome, McpOutcome::Denied { .. }));
    assert!(server.seen().is_empty());
}

async fn bad_header() {
    let server = Server::start(|request, _| good(request)).await;
    let mut client = open_with(&server, json!([["Authorization", "hunter2\n"]]));
    let (kind, message, sent) = failed(client.list().await);
    assert_eq!((kind.as_str(), sent), ("LocalProtocolError", false));
    assert!(!message.contains("hunter2"));
}
