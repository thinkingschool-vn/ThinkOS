//! The clock over a real line, with its real ledger and a raw socket in the part of Python.
#![allow(clippy::unwrap_used, reason = "tests")]

use std::{
    path::Path,
    time::{Duration, Instant},
};

use serde_json::{Value, json};
use thinkos_server::{
    RustEngine,
    line::{Crates, Door, Line},
};
use tokio::{
    io::{AsyncBufReadExt, AsyncWriteExt, BufReader},
    net::TcpStream,
    sync::watch,
    time::timeout,
};

const KEY: &str = "abababababababababababababababababababababababababababababababab";
const NEXT: &str = "cdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcd";
const PATIENCE: Duration = Duration::from_secs(20);

async fn door() -> (Door, watch::Sender<bool>) {
    let line = Line::bind(RustEngine::default(), Crates).await.unwrap();
    let door = line.door();
    let (stop, stopping) = watch::channel(false);
    tokio::spawn(line.serve(stopping));
    (door, stop)
}

fn start(door: &Door, key: &str, state_dir: &Path) {
    door.open(key);
    door.ready(state_dir);
}

struct Python(BufReader<TcpStream>);

impl Python {
    async fn open(door: &Door, key: &str) -> (Self, Option<Value>) {
        Self::open_with(door, key, json!({})).await
    }

    async fn open_with(door: &Door, key: &str, job: Value) -> (Self, Option<Value>) {
        let stream = TcpStream::connect(("127.0.0.1", door.port)).await.unwrap();
        let mut python = Self(BufReader::new(stream));
        python
            .say(json!({"v": 1, "key": key, "open": "clock", "job": job}))
            .await;
        let answer = python.hear().await;
        (python, answer)
    }

    async fn clock(door: &Door, key: &str) -> Self {
        let (python, answer) = Self::open(door, key).await;
        assert_eq!(answer, Some(json!({"type": "ready"})));
        python
    }

    async fn say(&mut self, frame: Value) {
        let line = frame.to_string() + "\n";
        self.0.get_mut().write_all(line.as_bytes()).await.unwrap();
    }

    async fn hear(&mut self) -> Option<Value> {
        let mut line = String::new();
        let read = timeout(PATIENCE, self.0.read_line(&mut line)).await;
        (read.unwrap().ok()? > 0).then(|| serde_json::from_str(&line).unwrap())
    }

    /// Says that `names` are due, and returns the keys of the runs.
    async fn fired(&mut self, names: &[&str]) -> Vec<String> {
        let question = self.hear().await.unwrap();
        assert_eq!(question["type"], "ask_due");
        let item = |name: &&str| {
            json!({"kind": "reminder", "brain": "/brain", "item": name, "slot": "1.5",
                   "lane": "notify"})
        };
        let items: Vec<_> = names.iter().map(item).collect();
        self.say(json!({"type": "due", "id": question["id"], "items": items}))
            .await;
        let mut keys = Vec::new();
        for name in names {
            let fire = self.hear().await.unwrap();
            assert_eq!(
                (&fire["type"], &fire["item"]),
                (&json!("fire"), &json!(name))
            );
            keys.push(fire["key"].as_str().unwrap().to_owned());
        }
        keys
    }
}

fn refused(why: &str) -> Option<Value> {
    Some(json!({"type": "refused", "why": why}))
}

#[tokio::test]
async fn a_run_goes_through_every_frame_of_the_spec() {
    let folder = tempfile::tempdir().unwrap();
    let (door, _stop) = door().await;
    start(&door, KEY, folder.path());
    let mut python = Python::clock(&door, KEY).await;
    let key = python.fired(&["a"]).await.remove(0);
    python
        .say(json!({"type": "outcome", "key": key, "outcome": {"ok": true}}))
        .await;
    assert_eq!(
        python.hear().await,
        Some(json!({"type": "kept", "key": key}))
    );
    // Python dies before it has reported. The next one is told to, without being asked for anything.
    drop(python);
    door.close();
    start(&door, NEXT, folder.path());
    let mut python = Python::clock(&door, NEXT).await;
    let frames = [python.hear().await.unwrap(), python.hear().await.unwrap()];
    let finish = json!({"type": "finish", "key": key, "kind": "reminder", "brain": "/brain",
                        "item": "a", "slot": "1.5", "outcome": {"ok": true}});
    assert!(frames.contains(&finish), "{frames:?}");
}

#[tokio::test]
async fn what_python_said_last_is_kept_when_its_run_ends() {
    let folder = tempfile::tempdir().unwrap();
    let (door, _stop) = door().await;
    start(&door, KEY, folder.path());
    let mut python = Python::clock(&door, KEY).await;
    let keys = python.fired(&["a", "b", "c"]).await;
    for key in &keys {
        python
            .say(json!({"type": "outcome", "key": key, "outcome": key}))
            .await;
    }
    // Its keeper sees the end first, the socket closes a moment later.
    door.close();
    tokio::time::sleep(Duration::from_millis(50)).await;
    python.0.get_mut().shutdown().await.unwrap();
    while python.hear().await.is_some() {}
    start(&door, NEXT, folder.path());
    let mut python = Python::clock(&door, NEXT).await;
    let mut finished = Vec::new();
    while finished.len() < keys.len() {
        let frame = python.hear().await.unwrap();
        if frame["type"] == "finish" {
            finished.push(frame["key"].as_str().unwrap().to_owned());
        }
    }
    assert_eq!(finished, keys);
}

#[tokio::test]
async fn a_run_of_python_has_one_clock_at_a_time() {
    let folder = tempfile::tempdir().unwrap();
    let (door, _stop) = door().await;
    start(&door, KEY, folder.path());
    let mut python = Python::clock(&door, KEY).await;
    let again = refused("this run already has its clock");
    let asked = Instant::now();
    assert_eq!(Python::open(&door, KEY).await.1, again);
    assert!(asked.elapsed() < Duration::from_secs(2));
    // The first one goes on.
    python.fired(&["a"]).await;
}

#[tokio::test]
async fn a_new_clock_takes_over_what_still_runs_in_python() {
    let folder = tempfile::tempdir().unwrap();
    let (door, _stop) = door().await;
    start(&door, KEY, folder.path());
    let mut python = Python::clock(&door, KEY).await;
    let keys = python.fired(&["a", "b"]).await;
    // A frame that is none closes the line. Python goes on.
    python
        .say(json!({"type": "due", "id": 7, "items": 7}))
        .await;
    while python.hear().await.is_some() {}
    let job = json!({"running": [keys[0]]});
    let (mut python, answer) = Python::open_with(&door, KEY, job).await;
    assert_eq!(answer, Some(json!({"type": "ready"})));
    let question = python.hear().await.unwrap();
    let items = ["a", "b"].map(|name| {
        json!({"kind": "reminder", "brain": "/brain", "item": name, "slot": "1.5",
               "lane": "notify"})
    });
    python
        .say(json!({"type": "due", "id": question["id"], "items": items}))
        .await;
    // Only the one that Python does not name was cut short.
    let fire = python.hear().await.unwrap();
    assert_eq!(
        (&fire["key"], &fire["attempt"]),
        (&json!(keys[1]), &json!(2))
    );
    python
        .say(json!({"type": "outcome", "key": keys[0], "outcome": 1}))
        .await;
    let kept = json!({"type": "kept", "key": keys[0]});
    assert_eq!(python.hear().await, Some(kept));
}

#[tokio::test]
async fn a_clock_that_comes_before_the_state_folder_waits_for_it() {
    let folder = tempfile::tempdir().unwrap();
    let (door, _stop) = door().await;
    door.open(KEY);
    let opening = Python::open(&door, KEY);
    let ready = async {
        tokio::time::sleep(Duration::from_millis(200)).await;
        door.ready(folder.path());
    };
    let ((_, answer), ()) = tokio::join!(opening, ready);
    assert_eq!(answer, Some(json!({"type": "ready"})));
}

#[tokio::test]
async fn a_ledger_that_cannot_be_read_refuses_the_clock_alone() {
    let folder = tempfile::tempdir().unwrap();
    let ledger = folder.path().join("firings.sqlite3");
    std::fs::write(&ledger, "no database ".repeat(1000)).unwrap();
    let (door, _stop) = door().await;
    start(&door, KEY, folder.path());
    let no = refused("the ledger cannot be used");
    assert_eq!(Python::open(&door, KEY).await.1, no);
    // The line goes on, and the clock may be asked for again.
    std::fs::remove_file(&ledger).unwrap();
    Python::clock(&door, KEY).await;
}

#[tokio::test]
async fn a_clock_that_is_switched_off_is_refused() {
    let only_reads = RustEngine {
        jobs: false,
        ..RustEngine::default()
    };
    let line = Line::bind(only_reads, Crates).await.unwrap();
    let door = line.door();
    let (_stop, stopping) = watch::channel(false);
    tokio::spawn(line.serve(stopping));
    door.open(KEY);
    assert_eq!(Python::open(&door, KEY).await.1, refused("off"));
}
