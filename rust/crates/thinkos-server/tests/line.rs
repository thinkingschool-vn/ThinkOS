//! The line to Python, with a raw socket in the part of Python and a work that only tells what happens to it.
#![allow(clippy::unwrap_used, reason = "tests")]

use std::{
    sync::{Arc, Mutex},
    time::{Duration, Instant},
};

use serde_json::{Value, json};
use thinkos_jobs::Ledger;
use thinkos_server::{
    RustEngine,
    line::{Door, Line, Running, Work},
};
use thinkos_types::line::{
    ClockJob, EngineJob, FromClock, FromEngine, FromProcess, McpAnswer, McpAsk, McpFrame, McpJob,
    McpOutcome, ProcessJob, ToClock, ToEngine, ToProcess,
};
use tokio::{
    io::{AsyncBufReadExt, AsyncReadExt, AsyncWriteExt, BufReader},
    net::TcpStream,
    sync::{
        mpsc::{Receiver, Sender},
        watch,
    },
    time::timeout,
};

const KEY: &str = "abababababababababababababababababababababababababababababababab";
const PATIENCE: Duration = Duration::from_secs(10);
/// What a fake session needs to put itself in order.
const CLOSING: Duration = Duration::from_millis(400);

#[derive(Clone, Default)]
struct Seen(Arc<Mutex<Vec<&'static str>>>);

impl Seen {
    fn note(&self, what: &'static str) {
        self.0.lock().unwrap().push(what);
    }

    async fn wait_for(&self, what: &str) {
        let start = Instant::now();
        while !self.0.lock().unwrap().contains(&what) {
            assert!(start.elapsed() < PATIENCE, "never {what}");
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
    }
}

/// Notes when the future that holds it is dropped.
struct Guard(Seen);

impl Drop for Guard {
    fn drop(&mut self) {
        self.0.note("dropped");
    }
}

/// An engine that plays what the model name says.
struct Fake(Seen);

impl Work for Fake {
    fn engine(
        &self,
        job: EngineJob,
        to: Sender<FromEngine>,
        mut from: Receiver<ToEngine>,
    ) -> Running {
        let guard = Guard(self.0.clone());
        Box::pin(async move {
            guard.0.note("engine");
            match job.model.as_str() {
                "echo" => {
                    let _ = to.send(FromEngine::Steer).await;
                    if let Some(ToEngine::Steer { text }) = from.recv().await {
                        let event = json!({"type": "text", "content": text});
                        let _ = to.send(FromEngine::Event { event }).await;
                    }
                    let _ = to.send(FromEngine::End).await;
                }
                "flood" => {
                    let event = json!("x".repeat(100_000));
                    while to
                        .send(FromEngine::Event {
                            event: event.clone(),
                        })
                        .await
                        .is_ok()
                    {}
                }
                _ => std::future::pending().await,
            }
        })
    }

    fn mcp(&self, _: McpJob, mut requests: Receiver<McpFrame>, to: Sender<McpAnswer>) -> Running {
        let seen = self.0.clone();
        Box::pin(async move {
            while let Some(frame) = requests.recv().await {
                let request = match frame {
                    McpFrame::Ask(request) => request,
                    McpFrame::Unfit(answer) => {
                        let _ = to.send(answer).await;
                        continue;
                    }
                    McpFrame::Cancel { .. } => continue,
                };
                let gated = matches!(request.ask, McpAsk::CallTool { gate: Some(_), .. });
                let outcome = McpOutcome::Ok {
                    result: json!({"gated": gated}),
                };
                let _ = to
                    .send(McpAnswer {
                        id: request.id,
                        tools_changed: false,
                        outcome,
                    })
                    .await;
            }
            tokio::time::sleep(CLOSING).await;
            seen.note("closed");
        })
    }

    fn process(&self, _: ProcessJob, _: Receiver<ToProcess>, _: Sender<FromProcess>) -> Running {
        Box::pin(async {})
    }

    fn clock(&self, _: ClockJob, _: Ledger, _: Receiver<ToClock>, _: Sender<FromClock>) -> Running {
        Box::pin(async {})
    }
}

struct Rig {
    door: Door,
    seen: Seen,
    stop: watch::Sender<bool>,
    serving: tokio::task::JoinHandle<()>,
}

async fn rig() -> Rig {
    let seen = Seen::default();
    let line = Line::bind(RustEngine::default(), Fake(seen.clone()))
        .await
        .unwrap();
    let door = line.door();
    door.open(KEY);
    let (stop, stopping) = watch::channel(false);
    let serving = tokio::spawn(line.serve(stopping));
    Rig {
        door,
        seen,
        stop,
        serving,
    }
}

struct Python(BufReader<TcpStream>);

impl Python {
    async fn connect(rig: &Rig) -> Self {
        let stream = TcpStream::connect(("127.0.0.1", rig.door.port))
            .await
            .unwrap();
        Self(BufReader::new(stream))
    }

    async fn open(rig: &Rig, opening: Value) -> (Self, Option<Value>) {
        let mut python = Self::connect(rig).await;
        python.say(&opening).await;
        let answer = python.hear().await;
        (python, answer)
    }

    async fn engine(rig: &Rig, model: &str) -> Self {
        let (python, answer) = Self::open(rig, engine(KEY, model)).await;
        assert_eq!(answer, Some(json!({"type": "ready"})));
        python
    }

    async fn say(&mut self, frame: &Value) {
        let line = frame.to_string() + "\n";
        self.0.get_mut().write_all(line.as_bytes()).await.unwrap();
    }

    /// The next frame, `None` when the line was closed.
    async fn hear(&mut self) -> Option<Value> {
        let mut line = String::new();
        let read = timeout(PATIENCE, self.0.read_line(&mut line))
            .await
            .unwrap();
        (read.ok()? > 0).then(|| serde_json::from_str(&line).unwrap())
    }
}

fn engine(key: &str, model: &str) -> Value {
    json!({"v": 1, "key": key, "open": "engine", "job": {
        "wire": "cc", "label": "L", "provider": "L", "url": "http://127.0.0.1:9", "headers": [["Authorization", "k"]], "net": {},
        "model": model, "messages": [], "tools": [], "stream": true, "max_rounds": 1, "budget_chars": 0,
        "repeat_refs": true, "lang": "vi"}})
}

fn mcp() -> Value {
    json!({"v": 1, "key": KEY, "open": "mcp", "job": {
        "transport": "http", "label": "L", "url": "http://127.0.0.1:9", "headers": []}})
}

#[tokio::test]
async fn a_turn_talks_both_ways_and_ends_with_its_last_frame() {
    let rig = rig().await;
    let mut python = Python::engine(&rig, "echo").await;
    assert_eq!(python.hear().await, Some(json!({"type": "steer"})));
    python.say(&json!({"type": "steer", "text": "dài"})).await;
    let event = json!({"type": "event", "event": {"type": "text", "content": "dài"}});
    assert_eq!(python.hear().await, Some(event));
    assert_eq!(python.hear().await, Some(json!({"type": "end"})));
    assert_eq!(python.hear().await, None);
}

#[tokio::test]
async fn a_wrong_key_gets_no_answer() {
    let rig = rig().await;
    let wrong = KEY.replace('a', "c");
    for key in [wrong.as_str(), "", &KEY[..10]] {
        assert_eq!(
            Python::open(&rig, engine(key, "echo")).await.1,
            None,
            "{key}"
        );
    }
    // The right one in another place does not help.
    let hidden = json!({"v": 1, "key": wrong, "open": KEY});
    assert_eq!(Python::open(&rig, hidden).await.1, None);
    // Without a key, a long line is not even read to its end.
    let mut python = Python::connect(&rig).await;
    python.0.get_mut().write_all(&[b'x'; 2048]).await.unwrap();
    assert_eq!(python.hear().await, None);
    assert!(rig.seen.0.lock().unwrap().is_empty());
}

#[tokio::test]
async fn nobody_waits_for_a_first_line_for_ever() {
    let rig = rig().await;
    let mut python = Python::connect(&rig).await;
    let start = Instant::now();
    assert_eq!(python.hear().await, None);
    let waited = start.elapsed();
    assert!(
        waited > Duration::from_secs(4) && waited < Duration::from_secs(8),
        "{waited:?}"
    );
}

#[tokio::test]
async fn what_cannot_be_done_is_refused() {
    let rig = rig().await;
    let process = json!({"v": 1, "key": KEY, "open": "process", "job": {"program": "p", "args": [], "env": [], "cwd": null}});
    let refused = |why: &str| Some(json!({"type": "refused", "why": why}));
    assert_eq!(Python::open(&rig, process).await.1, refused("off"));
    let mut newer = engine(KEY, "echo");
    newer["v"] = json!(2);
    assert_eq!(
        Python::open(&rig, newer).await.1,
        refused("another version of the line")
    );
    let mut broken = engine(KEY, "echo");
    broken["job"]["headers"] = json!("secret");
    assert_eq!(
        Python::open(&rig, broken).await.1,
        refused("the job is not valid")
    );
}

#[tokio::test]
async fn closing_the_connection_drops_the_work_at_once() {
    for model in ["idle", "flood"] {
        let rig = rig().await;
        let python = Python::engine(&rig, model).await;
        rig.seen.wait_for("engine").await;
        // The flood now waits for a Python that does not read.
        tokio::time::sleep(Duration::from_millis(200)).await;
        let closed = Instant::now();
        drop(python);
        rig.seen.wait_for("dropped").await;
        assert!(closed.elapsed() < Duration::from_secs(1), "{model}");
    }
}

#[tokio::test]
async fn closing_is_noticed_while_frames_wait_for_a_busy_work() {
    let rig = rig().await;
    let mut python = Python::engine(&rig, "idle").await;
    for _ in 0..200 {
        python.say(&json!({"type": "steer", "text": "x"})).await;
    }
    drop(python);
    rig.seen.wait_for("dropped").await;
}

#[tokio::test]
async fn the_end_of_a_run_of_python_ends_its_lines() {
    let rig = rig().await;
    let mut python = Python::engine(&rig, "idle").await;
    rig.door.close();
    assert_eq!(python.hear().await, None);
    rig.seen.wait_for("dropped").await;
    assert_eq!(Python::open(&rig, engine(KEY, "echo")).await.1, None);
    let next = KEY.replace('a', "c");
    rig.door.open(&next);
    assert_eq!(Python::open(&rig, engine(KEY, "echo")).await.1, None);
    let (_, answer) = Python::open(&rig, engine(&next, "echo")).await;
    assert_eq!(answer, Some(json!({"type": "ready"})));
}

#[tokio::test]
async fn a_stop_does_not_wait_for_lines() {
    let rig = rig().await;
    let _python = Python::engine(&rig, "idle").await;
    let asked = Instant::now();
    rig.stop.send_replace(true);
    timeout(PATIENCE, rig.serving).await.unwrap().unwrap();
    assert!(asked.elapsed() < Duration::from_secs(1));
    rig.seen.wait_for("dropped").await;
}

#[tokio::test]
async fn a_call_without_a_gate_fails_alone() {
    let rig = rig().await;
    let call = |id: u64| json!({"id": id, "ask": "call_tool", "tool": "t", "args": {}, "timeout_ms": 1000});
    let (mut python, _) = Python::open(&rig, mcp()).await;
    let mut outside = call(1);
    outside["gate"] = Value::Null;
    python.say(&outside).await;
    assert_eq!(
        python.hear().await,
        Some(json!({"id": 1, "outcome": "ok", "result": {"gated": false}}))
    );
    let mut gated = call(2);
    gated["gate"] = json!({"rule": {}, "perm": "safe", "mode": "full", "account": false});
    python.say(&gated).await;
    assert_eq!(
        python.hear().await,
        Some(json!({"id": 2, "outcome": "ok", "result": {"gated": true}}))
    );
    python.say(&call(3)).await;
    let refused = python.hear().await.unwrap();
    assert_eq!(
        (&refused["id"], &refused["outcome"]),
        (&json!(3), &json!("denied"))
    );
    outside["id"] = json!(4);
    python.say(&outside).await;
    assert_eq!(python.hear().await.unwrap()["outcome"], "ok");
    // What is no request at all still ends it.
    python.say(&json!({"gate": null})).await;
    assert_eq!(python.hear().await, None);
}

#[tokio::test]
async fn the_socket_closes_after_the_session_did() {
    // Python ends its side, and reads on.
    let rig = rig().await;
    let (mut python, _) = Python::open(&rig, mcp()).await;
    let asked = Instant::now();
    python.0.get_mut().shutdown().await.unwrap();
    assert_eq!(python.hear().await, None);
    assert!(asked.elapsed() >= CLOSING, "{:?}", asked.elapsed());
    assert_eq!(*rig.seen.0.lock().unwrap(), ["closed"]);
    // Python is simply gone.
    let (python, _) = Python::open(&rig, mcp()).await;
    rig.seen.0.lock().unwrap().clear();
    drop(python);
    rig.seen.wait_for("closed").await;
}

#[tokio::test]
async fn one_connection_too_many_is_closed_and_a_freed_place_is_used() {
    let rig = rig().await;
    let mut all = Vec::new();
    for _ in 0..512 {
        all.push(Python::engine(&rig, "idle").await);
    }
    assert_eq!(Python::open(&rig, engine(KEY, "idle")).await.1, None);
    drop(all);
    tokio::time::sleep(Duration::from_millis(300)).await;
    drop(Python::engine(&rig, "idle").await);
}

#[tokio::test]
async fn connections_without_the_key_do_not_keep_python_out() {
    let rig = rig().await;
    let mut silent = Vec::new();
    for _ in 0..600 {
        silent.push(Python::connect(&rig).await);
    }
    let asked = Instant::now();
    drop(Python::engine(&rig, "idle").await);
    assert!(asked.elapsed() < Duration::from_secs(2));
    // The ones that waited longest made room.
    let mut rest = Vec::new();
    let read = timeout(Duration::from_secs(2), silent[0].0.read_to_end(&mut rest)).await;
    assert!(read.is_ok() && rest.is_empty());
}
