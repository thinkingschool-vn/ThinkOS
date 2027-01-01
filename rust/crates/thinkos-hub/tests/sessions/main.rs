//! Whole sessions against servers that misbehave. This binary plays the stdio server, its children and the guard itself.
#![allow(clippy::unwrap_used, reason = "tests")]

#[path = "../../../thinkos-process/tests/process/common.rs"]
mod common;
mod fake_http;
mod http;
mod http_at_once;
mod roles;
mod stdio;
mod stdio_at_once;

use std::{future::Future, time::Duration};

use libtest_mimic::{Arguments, Failed, Trial};
use serde_json::{Value, json};
use thinkos_hub::serve;
use thinkos_types::{
    FromLine,
    line::{McpAnswer, McpFrame, McpJob, McpOutcome},
};
use tokio::{sync::mpsc, task::JoinHandle, time::timeout};

/// Far more than anything here needs, so that a hang fails instead of blocking for ever.
const PATIENCE: Duration = Duration::from_secs(40);

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let exe = std::env::current_exe().unwrap();
    assert!(thinkos_process::set_guard(vec![
        exe.into(),
        "role-guard".into()
    ]));
    if args.first().is_some_and(|first| first.starts_with("role-")) {
        std::process::exit(roles::play(&args));
    }
    let trials = [
        stdio::trials(),
        stdio_at_once::trials(),
        http::trials(),
        http_at_once::trials(),
    ]
    .into_iter()
    .flatten()
    .collect();
    libtest_mimic::run(&Arguments::from_args(), trials).exit();
}

pub fn trial<F: Future<Output = ()> + 'static>(name: &'static str, test: fn() -> F) -> Trial {
    Trial::test(name, move || {
        let runtime = tokio::runtime::Runtime::new()?;
        runtime
            .block_on(async { timeout(PATIENCE, test()).await })
            .map_err(|_| Failed::from("took too long"))
    })
}

/// A session as Python has one.
pub struct Client {
    pub requests: mpsc::Sender<McpFrame>,
    pub answers: mpsc::Receiver<McpAnswer>,
    pub task: JoinHandle<()>,
    next: u64,
}

impl Client {
    pub fn open(job: Value) -> Self {
        let job: McpJob = serde_json::from_value(job).unwrap();
        let (requests, receiver) = mpsc::channel(8);
        let (sender, answers) = mpsc::channel(8);
        Self {
            requests,
            answers,
            task: tokio::spawn(serve(job, receiver, sender)),
            next: 0,
        }
    }

    /// `ask` is the request as it stands on the line, without `id`; the time limit is ten seconds when it names none.
    pub async fn send(&mut self, mut ask: Value) -> u64 {
        self.next += 1;
        ask["id"] = self.next.into();
        if ask.get("timeout_ms").is_none() {
            ask["timeout_ms"] = 10_000.into();
        }
        self.frame(&ask).await;
        self.next
    }

    /// Nobody waits for this request any more.
    pub async fn cancel(&mut self, id: u64) {
        self.frame(&json!({"id": id, "ask": "cancel"})).await;
    }

    async fn frame(&mut self, frame: &Value) {
        let frame = McpFrame::from_line(frame.to_string().as_bytes()).unwrap();
        self.requests.send(frame).await.ok().unwrap();
    }

    pub async fn hear(&mut self) -> McpAnswer {
        self.answers.recv().await.expect("the session ended")
    }

    pub async fn ask(&mut self, ask: Value) -> McpAnswer {
        let id = self.send(ask).await;
        let answer = self.hear().await;
        assert_eq!(answer.id, id);
        answer
    }

    pub async fn initialize(&mut self) -> Value {
        ok(self.ask(json!({"ask": "initialize"})).await)
    }

    pub async fn list(&mut self) -> McpAnswer {
        self.ask(json!({"ask": "list_tools"})).await
    }

    pub async fn call(&mut self, tool: &str, args: Value) -> McpAnswer {
        self.ask(call(tool, args)).await
    }
}

pub fn call(tool: &str, args: Value) -> Value {
    json!({"ask": "call_tool", "tool": tool, "args": args, "gate": null})
}

pub fn ok(answer: McpAnswer) -> Value {
    match answer.outcome {
        McpOutcome::Ok { result } => result,
        other => panic!("{other:?}"),
    }
}

pub fn failed(answer: McpAnswer) -> (String, String, bool) {
    match answer.outcome {
        McpOutcome::Failed {
            kind,
            message,
            sent,
        } => (kind, message, sent),
        other => panic!("{other:?}"),
    }
}
