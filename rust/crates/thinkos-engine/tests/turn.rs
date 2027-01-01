//! What a turn does to its connections: words on time, one connection for many rounds, and silence after a cancel.

#![allow(clippy::unwrap_used)]

use std::sync::Arc;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Duration;

use serde_json::{Value, json};
use thinkos_types::line::{EngineJob, FromEngine, ToEngine};
use tokio::io::{AsyncReadExt, AsyncWriteExt, BufReader};
use tokio::net::{TcpListener, TcpStream};
use tokio::sync::mpsc::{Receiver, Sender, channel};
use tokio::task::JoinHandle;
use tokio::time::timeout;

const SOON: Duration = Duration::from_secs(5);
const A_WHILE: Duration = Duration::from_millis(300);
const CALL: &str = r#"{"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"id":"c","function":{"name":"t","arguments":"{}"}}]}}]}"#;

#[derive(Default)]
struct Provider {
    connections: AtomicUsize,
    requests: AtomicUsize,
    hung_up: AtomicUsize,
}

/// Answers every request with the same events. `endless` leaves the stream open after them.
async fn provider(events: &'static [&'static str], endless: bool) -> (String, Arc<Provider>) {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}/", listener.local_addr().unwrap());
    let provider = Arc::new(Provider::default());
    let counts = Arc::clone(&provider);
    tokio::spawn(async move {
        while let Ok((stream, _)) = listener.accept().await {
            counts.connections.fetch_add(1, Ordering::SeqCst);
            let counts = Arc::clone(&counts);
            tokio::spawn(async move {
                let mut stream = BufReader::new(stream);
                while read_request(&mut stream).await {
                    counts.requests.fetch_add(1, Ordering::SeqCst);
                    send_events(stream.get_mut(), events, endless).await;
                }
                counts.hung_up.fetch_add(1, Ordering::SeqCst);
            });
        }
    });
    (url, provider)
}

async fn read_request(stream: &mut BufReader<TcpStream>) -> bool {
    let mut head = Vec::new();
    while !head.ends_with(b"\r\n\r\n") {
        match stream.read_u8().await {
            Ok(byte) => head.push(byte),
            Err(_) => return false,
        }
    }
    let head = String::from_utf8(head).unwrap().to_lowercase();
    let length = head.split("content-length: ").nth(1).unwrap();
    let length = length.split("\r\n").next().unwrap().parse().unwrap();
    stream.read_exact(&mut vec![0; length]).await.is_ok()
}

async fn send_events(stream: &mut TcpStream, events: &[&str], endless: bool) {
    let mut answer =
        "HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\ntransfer-encoding: chunked\r\n\r\n"
            .to_owned();
    for event in events {
        let line = format!("data: {event}\n\n");
        answer += &format!("{:x}\r\n{line}\r\n", line.len());
    }
    if !endless {
        answer += "0\r\n\r\n";
    }
    let _ = stream.write_all(answer.as_bytes()).await;
}

fn job(url: &str) -> EngineJob {
    serde_json::from_value(json!({
        "wire": "cc", "label": "L", "provider": "L", "url": url, "headers": [["Authorization", "Bearer k"]], "net": {},
        "model": "m",
        "messages": [{"role": "user", "content": "q"}], "tools": [{"type": "function"}], "stream": true, "max_rounds": 4,
        "budget_chars": 0, "repeat_refs": true, "lang": "en",
    }))
    .unwrap()
}

struct Python {
    frames: Receiver<FromEngine>,
    answers: Sender<ToEngine>,
    turn: JoinHandle<()>,
}

fn start(url: &str) -> Python {
    let (to_python, frames) = channel(8);
    let (answers, from_python) = channel(8);
    let turn = tokio::spawn(thinkos_engine::run(job(url), to_python, from_python));
    Python {
        frames,
        answers,
        turn,
    }
}

impl Python {
    async fn next(&mut self) -> Option<FromEngine> {
        timeout(SOON, self.frames.recv()).await.unwrap()
    }

    async fn event(&mut self) -> Value {
        match self.next().await {
            Some(FromEngine::Event { event }) => event,
            other => panic!("no event but {other:?}"),
        }
    }

    async fn answer_round(&mut self) {
        let Some(FromEngine::Call { id, .. }) = self.next().await else {
            panic!("no call");
        };
        let text = "r".to_owned();
        self.answers
            .send(ToEngine::Result { id, text })
            .await
            .unwrap();
        assert_eq!(self.next().await, Some(FromEngine::Steer));
        let text = String::new();
        self.answers.send(ToEngine::Steer { text }).await.unwrap();
    }
}

async fn until(count: &AtomicUsize, wanted: usize) {
    let reached = async {
        while count.load(Ordering::SeqCst) < wanted {
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
    };
    timeout(SOON, reached).await.unwrap();
}

#[tokio::test]
async fn words_arrive_while_the_stream_is_open_and_a_dropped_turn_hangs_up() {
    let (url, provider) = provider(&[r#"{"choices":[{"delta":{"content":"Xin"}}]}"#], true).await;
    let mut python = start(&url);
    assert_eq!(
        python.event().await,
        json!({"type": "delta", "content": "Xin"})
    );
    assert_eq!(provider.hung_up.load(Ordering::SeqCst), 0);
    python.turn.abort();
    until(&provider.hung_up, 1).await;
    assert_eq!(python.next().await, None);
}

#[tokio::test]
async fn a_caller_that_leaves_ends_a_request_without_an_answer() {
    let (url, provider) = provider(&[], true).await;
    let python = start(&url);
    until(&provider.requests, 1).await;
    drop(python.frames);
    until(&provider.hung_up, 1).await;
    timeout(SOON, python.turn).await.unwrap().unwrap();
}

#[tokio::test]
async fn nothing_goes_out_once_a_turn_is_dropped_at_a_tool() {
    let (url, provider) = provider(&[CALL, "[DONE]"], false).await;
    let mut python = start(&url);
    assert!(matches!(python.next().await, Some(FromEngine::Call { .. })));
    python.turn.abort();
    assert_eq!(python.next().await, None);
    tokio::time::sleep(A_WHILE).await;
    assert_eq!(provider.requests.load(Ordering::SeqCst), 1);
}

#[tokio::test]
async fn no_more_answers_from_python_end_the_turn() {
    let (url, provider) = provider(&[CALL, "[DONE]"], false).await;
    let mut python = start(&url);
    assert!(matches!(python.next().await, Some(FromEngine::Call { .. })));
    drop(python.answers);
    timeout(SOON, python.turn).await.unwrap().unwrap();
    assert_eq!(python.frames.recv().await, None);
    assert_eq!(provider.requests.load(Ordering::SeqCst), 1);
}

#[tokio::test]
async fn the_rounds_of_a_turn_share_a_connection_and_the_end_comes_last() {
    let (url, provider) = provider(&[CALL, "[DONE]"], false).await;
    let mut python = start(&url);
    for _ in 0..4 {
        python.answer_round().await;
        // Time for the end of the last answer to be read, as with any real tool.
        tokio::time::sleep(Duration::from_millis(50)).await;
    }
    assert_eq!(python.event().await["notice"], "tool_rounds_used");
    assert_eq!(python.next().await, Some(FromEngine::End));
    assert_eq!(python.next().await, None);
    assert_eq!(provider.requests.load(Ordering::SeqCst), 4);
    assert_eq!(provider.connections.load(Ordering::SeqCst), 1);
}

/// Answers one request with `head` and then the same piece until nobody listens.
async fn endless(head: &'static str, piece: &'static str) -> (String, JoinHandle<usize>) {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}/", listener.local_addr().unwrap());
    let served = tokio::spawn(async move {
        let (stream, _) = listener.accept().await.unwrap();
        let mut stream = BufReader::new(stream);
        read_request(&mut stream).await;
        let (piece, mut sent) = (piece.repeat(1024 * 1024 / piece.len()), 0);
        stream.write_all(head.as_bytes()).await.unwrap();
        while stream.write_all(piece.as_bytes()).await.is_ok() {
            sent += 1;
        }
        // The same request does not come again.
        assert!(timeout(A_WHILE, listener.accept()).await.is_err());
        sent
    });
    (url, served)
}

#[tokio::test]
async fn an_answer_without_an_end_is_given_up() {
    const STREAM: &str =
        "HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\nconnection: close\r\n\r\n";
    const WHOLE: &str = "HTTP/1.1 200 OK\r\ncontent-type: text/html\r\nconnection: close\r\n\r\n";
    const THOUGHT: &str = concat!(
        r#"data: {"choices":[{"delta":{"reasoning":"0123456789012345678901234567890123456789"}}]}"#,
        "\n\n"
    );
    for (head, piece, most) in [(STREAM, "x", 80), (WHOLE, "x", 80), (STREAM, THOUGHT, 200)] {
        let (url, served) = endless(head, piece).await;
        let mut python = start(&url);
        let frame = timeout(SOON * 20, python.frames.recv()).await.unwrap();
        let Some(FromEngine::Event { event }) = frame else {
            panic!("no event but {frame:?}");
        };
        let content = event["content"].as_str().unwrap();
        assert_eq!(content, "L error: ResponseTooLarge(more than 64 MiB)");
        assert_eq!(event.get("tam_thoi"), None);
        assert_eq!(python.next().await, Some(FromEngine::End));
        let sent = served.await.unwrap();
        assert!((64..most).contains(&sent), "{sent} MiB were taken");
    }
}

#[tokio::test]
async fn an_address_that_cannot_work_is_an_error_event() {
    let mut python = start("host/v1");
    let event = python.event().await;
    let content = event["content"].as_str().unwrap();
    assert!(
        content.starts_with("L error: UnsupportedProtocol("),
        "{content}"
    );
    assert_eq!(event.get("tam_thoi"), None);
    assert_eq!(python.next().await, Some(FromEngine::End));
}
