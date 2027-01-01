use std::sync::{Arc, LazyLock, Mutex};
use std::time::Duration;

use futures_util::{StreamExt, stream};
use regex::Regex;
use serde_json::{Value, json};
use thinkos_types::line::{EngineJob, FromEngine, ToEngine};
use tokio::io::{AsyncBufReadExt, AsyncReadExt, AsyncWriteExt, BufReader};
use tokio::net::{TcpListener, TcpStream};
use tokio::sync::mpsc;

use super::cases;
use crate::text::{dumps, loads};

static NETWORK: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"(?s): (ReadError|RemoteProtocolError|ConnectError).*?( \(đã thử| \(retried|$)")
        .unwrap()
});
static CALL_ID: LazyLock<Regex> = LazyLock::new(|| Regex::new("call_[0-9a-f]{12}").unwrap());

/// More at once and a machine under load reads too late: a reset throws away what was sent before it.
const AT_ONCE: usize = 40;

type Seen = Arc<Mutex<Vec<(Option<String>, Value)>>>;

/// The provider of `tests/loop_fixtures.py`: reply after reply from the script, whatever connection asks.
async fn serve(replies: Vec<Value>, seen: Seen) -> String {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}/", listener.local_addr().unwrap());
    let replies = Arc::new(replies);
    tokio::spawn(async move {
        while let Ok((stream, _)) = listener.accept().await {
            let (replies, seen) = (Arc::clone(&replies), Arc::clone(&seen));
            tokio::spawn(async move {
                let mut stream = BufReader::new(stream);
                while let Some(request) = read_request(&mut stream).await {
                    let index = {
                        let mut seen = seen.lock().unwrap();
                        seen.push(request);
                        seen.len() - 1
                    };
                    let Some(reply) = replies.get(index) else {
                        return;
                    };
                    if !answer(stream.get_mut(), reply).await {
                        return;
                    }
                }
            });
        }
    });
    url
}

async fn read_request(stream: &mut BufReader<TcpStream>) -> Option<(Option<String>, Value)> {
    let (mut beta, mut length) = (None, 0);
    loop {
        let mut line = String::new();
        if stream.read_line(&mut line).await.ok()? == 0 {
            return None;
        }
        let line = line.trim_end();
        if line.is_empty() {
            break;
        }
        match line.split_once(": ") {
            Some(("content-length", value)) => length = value.parse().unwrap(),
            Some(("anthropic-beta", value)) => beta = Some(value.to_owned()),
            _ => {}
        }
    }
    let mut body = vec![0; length];
    stream.read_exact(&mut body).await.ok()?;
    Some((beta, serde_json::from_slice(&body).unwrap()))
}

/// False closes the connection.
async fn answer(stream: &mut TcpStream, reply: &Value) -> bool {
    let end = reply[4].as_str().unwrap();
    if end != "silent" {
        let kind = reply[1].as_str().unwrap();
        let mut head = format!(
            "HTTP/1.1 {} X\r\ncontent-type: {kind}\r\ntransfer-encoding: chunked\r\n",
            reply[0]
        );
        for (name, value) in reply[2].as_object().unwrap() {
            head += &format!("{name}: {}\r\n", value.as_str().unwrap());
        }
        let _ = stream.write_all((head + "\r\n").as_bytes()).await;
        for piece in reply[3].as_array().unwrap() {
            let piece = piece.as_str().unwrap();
            let chunk = format!("{:x}\r\n{piece}\r\n", piece.len());
            let _ = stream.write_all(chunk.as_bytes()).await;
            tokio::task::yield_now().await;
        }
    }
    if end == "ok" {
        return stream.write_all(b"0\r\n\r\n").await.is_ok();
    }
    tokio::time::sleep(Duration::from_millis(100)).await;
    if end == "reset" {
        let _ = socket2::SockRef::from(&*stream).set_linger(Some(Duration::ZERO));
    }
    false
}

/// Plays Python: runs the turn, answers calls and steers from the script, writes down everything in order.
async fn play(job: EngineJob, results: &[Value], steers: &[Value]) -> Vec<Value> {
    let (to_python, mut frames) = mpsc::channel(1);
    let (answers, from_python) = mpsc::channel(1);
    let turn = tokio::spawn(crate::run(job, to_python, from_python));
    let (mut log, mut calls, mut steered) = (Vec::new(), 0, 0);
    let text = |pool: &[Value], at: usize| pool[at % pool.len()].as_str().unwrap().to_owned();
    while let Some(frame) = frames.recv().await {
        match frame {
            FromEngine::Event { event } => log.push(json!(["event", event])),
            FromEngine::Note { what, about } => log.push(json!(["note", what, about])),
            FromEngine::Call { id, name, args } => {
                let args = loads(&args).unwrap_or_else(|_| json!({}));
                log.push(json!(["call", name, args]));
                let text = text(results, calls);
                calls += 1;
                answers.send(ToEngine::Result { id, text }).await.unwrap();
            }
            FromEngine::Steer => {
                log.push(json!(["steer"]));
                let text = text(steers, steered);
                steered += 1;
                answers.send(ToEngine::Steer { text }).await.unwrap();
            }
            FromEngine::End => log.push(json!(["end"])),
        }
    }
    turn.await.unwrap();
    log
}

/// Without what differs from run to run or from one operating system to the next.
fn plain(mut entry: Value) -> String {
    if entry[0] == "event" && entry[1]["type"] == "error" {
        let content = entry[1]["content"].as_str().unwrap();
        entry[1]["content"] = json!(NETWORK.replace(content, ": NETWORK$2"));
    }
    if entry[0] == "note" && entry[1] == "request" {
        entry[2]["event_id"] = json!("#");
    }
    dumps(&entry)
}

/// The full requests from what the script kept of them.
fn unfold(requests: &Value) -> Vec<(Option<String>, Value)> {
    let mut all: Vec<(Option<String>, Value)> = Vec::new();
    for one in requests.as_array().unwrap() {
        let last = all.last().map(|(_, body)| body.clone()).unwrap_or_default();
        let mut body = if one[1].is_null() {
            last.clone()
        } else {
            one[1].clone()
        };
        let kept = usize::try_from(one[2].as_u64().unwrap()).unwrap();
        let old = last["messages"].as_array().cloned().unwrap_or_default();
        let new = one[3].as_array().unwrap();
        body["messages"] = old[..kept].iter().chain(new).cloned().collect();
        all.push((one[0].as_str().map(str::to_owned), body));
    }
    all
}

async fn check(index: usize, case: Value) {
    let pool = case["replies"].as_array().unwrap();
    let order = case["order"].as_array().unwrap().iter();
    let replies = order.map(|at| pool[usize::try_from(at.as_u64().unwrap()).unwrap()].clone());
    let seen = Seen::default();
    let mut job = case["job"].clone();
    job["url"] = json!(serve(replies.collect(), Arc::clone(&seen)).await);
    let job = serde_json::from_value(job).unwrap();
    let texts = |key: &str| case[key].as_array().unwrap().clone();
    let log = play(job, &texts("results"), &texts("steers")).await;

    let mut python: Vec<String> = texts("log").into_iter().map(plain).collect();
    python.push(r#"["end"]"#.into());
    let ours: Vec<String> = log.into_iter().map(plain).collect();
    for (at, (ours, python)) in ours.iter().zip(&python).enumerate() {
        assert_eq!(ours, python, "case {index}, entry {at}");
    }
    assert_eq!(ours.len(), python.len(), "case {index}");

    let seen = std::mem::take(&mut *seen.lock().unwrap());
    let python = unfold(&case["requests"]);
    for (at, (ours, python)) in seen.iter().zip(&python).enumerate() {
        assert_eq!(ours.0, python.0, "beta of case {index}, request {at}");
        let ours = dumps(&ours.1);
        let ours = CALL_ID.replace_all(&ours, "call_#");
        assert_eq!(ours, dumps(&python.1), "case {index}, request {at}");
    }
    assert_eq!(seen.len(), python.len(), "requests of case {index}");
}

async fn check_all(wire: &str) {
    let all = cases("loops.json", wire);
    assert!(all.len() >= 300);
    let checks = all
        .into_iter()
        .enumerate()
        .map(|(index, case)| check(index, case));
    stream::iter(checks)
        .buffer_unordered(AT_ONCE)
        .collect::<Vec<_>>()
        .await;
}

/// One test for both: the connections of the shared client belong to the runtime that opened them, and a second test
/// could be given a port of the first.
#[tokio::test]
async fn whole_turns() {
    check_all("cc").await;
    check_all("anthropic").await;
}
