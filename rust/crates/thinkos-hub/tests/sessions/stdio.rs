use std::{
    fs,
    time::{Duration, Instant},
};

use libtest_mimic::Trial;
use serde_json::{Value, json};
use tempfile::TempDir;
use thinkos_types::line::{McpOutcome, SESSION_ENDED};

use crate::{
    Client, call,
    common::{Process, alive, gone_within, survivors},
    failed, ok, trial,
};

const GONE: Duration = Duration::from_secs(10);

pub fn trials() -> Vec<Trial> {
    vec![
        trial("stdio_messages_are_those_of_python", messages),
        trial(
            "stdio_requests_of_the_server_and_noise_are_passed_over",
            noise,
        ),
        trial("stdio_results_are_not_changed", results),
        trial("stdio_a_refused_call_sends_nothing", refused),
        trial(
            "stdio_changed_tools_are_reported_until_the_next_list",
            changed_tools,
        ),
        trial("stdio_large_messages_go_both_ways_at_once", large),
        trial("stdio_a_line_above_the_limit_fails_one_call", too_long),
        trial("stdio_a_late_answer_is_not_taken_for_the_next_one", late),
        trial("stdio_a_dead_server_says_why_and_is_not_asked_again", dies),
        trial("stdio_a_crash_at_the_start_shows_the_last_lines", crash),
        trial(
            "stdio_a_refused_handshake_does_not_end_the_session",
            refused_handshake,
        ),
        trial("stdio_a_program_that_is_not_there", missing),
        trial("stdio_a_silent_server_is_ended_with_its_children", silent),
        trial("stdio_a_busy_writer_is_read_between_requests", chatter),
        trial("stdio_closing_ends_the_whole_tree", closing),
        trial(
            "stdio_closing_during_a_call_ends_the_whole_tree",
            closing_during_a_call,
        ),
        trial("stdio_dropping_ends_the_whole_tree", dropping),
    ]
}

/// A server of ours that writes down what it gets.
pub struct Server {
    pub client: Client,
    folder: TempDir,
}

impl Server {
    pub fn start(role: &str) -> Self {
        let folder = tempfile::tempdir().unwrap();
        let mut env: Vec<(String, String)> = std::env::vars().collect();
        env.push((
            "SEEN".into(),
            folder.path().join("seen").to_string_lossy().into(),
        ));
        let client = Client::open(json!({
            "transport": "stdio", "label": "fake", "program": std::env::current_exe().unwrap(), "args": [role],
            "env": env, "cwd": null,
        }));
        Self { client, folder }
    }

    pub async fn ready() -> Self {
        let mut server = Self::start("role-mcp");
        server.client.initialize().await;
        server
    }

    pub fn seen(&self) -> Vec<String> {
        let text = fs::read_to_string(self.folder.path().join("seen")).unwrap_or_default();
        text.lines().map(str::to_owned).collect()
    }

    /// The server with a child, both proven to run.
    async fn with_child(&mut self) -> Vec<Process> {
        let pid = ok(self.client.call("child", json!({})).await);
        proven(pid.as_u64().unwrap())
    }
}

fn proven(pid: u64) -> Vec<Process> {
    let tree = alive(&[u32::try_from(pid).unwrap()]);
    assert_eq!(tree.len(), 1, "the child was not alive");
    tree
}

async fn messages() {
    let mut server = Server::start("role-mcp");
    let hello = server.client.initialize().await;
    assert_eq!(hello, json!({"serverInfo": {"name": "fake"}}));
    assert_eq!(
        server.client.initialize().await,
        hello,
        "answered without asking again"
    );
    let list = server.client.list().await;
    assert!(!list.tools_changed);
    assert_eq!(ok(list), json!({"tools": [{"name": "echo"}]}));
    assert_eq!(
        ok(server
            .client
            .call("echo", json!({"z": "ế", "a": [1.5]}))
            .await)
        .to_string(),
        r#"{"z":"ế","a":[1.5]}"#
    );
    assert_eq!(ok(server.client.call("echo", Value::Null).await), json!({}));
    assert_eq!(
        server.seen(),
        [
            r#"{"jsonrpc":"2.0","method":"initialize","id":1,"params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"javis-os","version":"1.0"}}}"#,
            r#"{"jsonrpc":"2.0","method":"notifications/initialized"}"#,
            r#"{"jsonrpc":"2.0","method":"tools/list","id":3}"#,
            r#"{"jsonrpc":"2.0","method":"tools/call","id":4,"params":{"name":"echo","arguments":{"z":"ế","a":[1.5]}}}"#,
            r#"{"jsonrpc":"2.0","method":"tools/call","id":5,"params":{"name":"echo","arguments":{}}}"#,
        ]
    );
}

async fn noise() {
    let mut server = Server::ready().await;
    assert_eq!(ok(server.client.call("ask_back", json!({})).await), "mine");
}

async fn results() {
    let mut server = Server::ready().await;
    let error = json!({"code": -32602, "message": "no", "data": {"x": [1]}});
    let answer = server.client.call("fail", error.clone()).await;
    assert_eq!(answer.outcome, McpOutcome::RpcError { error });
    let odd =
        json!({"line": r#"{"id":ID,"error":null,"result":{"isError":true,"n":NaN,"s":"\ud83d"}}"#});
    let result = ok(server.client.call("raw", odd).await);
    assert_eq!(result, json!({"isError": true, "n": null, "s": "\u{fffd}"}));
    let empty = json!({"line": r#"{"id":ID}"#});
    assert_eq!(ok(server.client.call("raw", empty).await), json!({}));
}

async fn refused() {
    let gate = json!({"rule": {"tool_meta": {"danger": ["echo"]}}, "perm": "safe", "mode": "full", "account": false});
    let mut ask = call("echo", json!({"secret": 1}));
    ask["gate"] = gate;
    let mut server = Server::start("role-mcp");
    let answer = server.client.ask(ask.clone()).await;
    let McpOutcome::Denied { why } = answer.outcome else {
        panic!("{answer:?}");
    };
    assert!(
        why.starts_with("Tool 'echo' bị chặn: thao tác NGUY HIỂM"),
        "{why}"
    );
    assert_eq!(server.seen(), [""; 0], "not even started");

    server.client.initialize().await;
    assert!(matches!(
        server.client.ask(ask.clone()).await.outcome,
        McpOutcome::Denied { .. }
    ));
    // The next call goes through the same pipe: had the refused one been sent, it would stand before it.
    ask["gate"]["perm"] = "full".into();
    assert_eq!(ok(server.client.ask(ask).await), json!({"secret": 1}));
    assert_eq!(server.seen().len(), 3, "the greeting, its end and one call");
}

async fn changed_tools() {
    let mut server = Server::ready().await;
    assert!(!server.client.call("echo", json!({})).await.tools_changed);
    assert!(server.client.call("changes", json!({})).await.tools_changed);
    assert!(server.client.call("echo", json!({})).await.tools_changed);
    assert!(!server.client.list().await.tools_changed);
    assert!(
        !server
            .client
            .call("changes_later", json!({}))
            .await
            .tools_changed
    );
    tokio::time::sleep(Duration::from_millis(600)).await;
    assert!(server.client.call("echo", json!({})).await.tools_changed);
}

async fn large() {
    let mut server = Server::ready().await;
    let text = "ế".repeat(2_000_000);
    let args = json!({"text": text});
    assert_eq!(ok(server.client.call("echo", args.clone()).await), args);
}

async fn too_long() {
    let mut server = Server::ready().await;
    let (kind, _, sent) = failed(server.client.call("long", json!({})).await);
    assert_eq!((kind.as_str(), sent), ("ValueError", true));
    assert_eq!(
        ok(server.client.call("echo", json!({"a": 1})).await),
        json!({"a": 1})
    );
}

async fn late() {
    let mut server = Server::ready().await;
    let mut ask = call("slow", json!({}));
    ask["timeout_ms"] = 300.into();
    let (kind, message, sent) = failed(server.client.ask(ask).await);
    assert_eq!((kind.as_str(), sent), ("TimeoutError", true));
    assert_eq!(message, "tool không phản hồi sau 0.3s");
    assert_eq!(
        ok(server.client.call("echo", json!({"a": 1})).await),
        json!({"a": 1})
    );
}

async fn dies() {
    let mut server = Server::ready().await;
    let (kind, message, sent) = failed(server.client.call("die", json!({})).await);
    assert_eq!((kind.as_str(), sent), ("RuntimeError", true));
    assert_eq!(message, "process đóng stdout (out of memory)");
    assert_eq!(server.client.hear().await.id, SESSION_ENDED);
    let (kind, message, sent) = failed(server.client.call("echo", json!({})).await);
    assert_eq!((kind.as_str(), sent), ("ConnectionError", false));
    assert_eq!(message, "process chết (out of memory)");
}

async fn crash() {
    let mut server = Server::start("role-mcp-crash");
    for _ in 0..2 {
        let (kind, message, _) = failed(server.client.ask(json!({"ask": "initialize"})).await);
        assert!(
            ["RuntimeError", "ConnectionError"].contains(&kind.as_str()),
            "{kind}"
        );
        let last =
            "(Traceback (most recent call last): |   File x | ModuleNotFoundError: no module)";
        assert!(message.ends_with(last), "{message}");
    }
    let (_, _, sent) = failed(server.client.call("echo", json!({})).await);
    assert!(!sent, "the call never left: the handshake failed");
}

async fn refused_handshake() {
    let mut server = Server::start("role-mcp-refuse");
    for _ in 0..2 {
        let answer = server.client.ask(json!({"ask": "initialize"})).await;
        let error = json!({"code": -1, "message": "old version"});
        assert_eq!(answer.outcome, McpOutcome::RpcError { error });
    }
    let list = ok(server.client.list().await);
    assert_eq!(list, json!({"tools": [{"name": "echo"}]}));
    assert_eq!(server.seen().len(), 3, "one greeting, its end and the list");
}

async fn missing() {
    let mut client = Client::open(json!({
        "transport": "stdio", "label": "", "program": "no-such-program-here", "args": [], "env": [], "cwd": null,
    }));
    let (kind, _, sent) = failed(client.ask(json!({"ask": "initialize"})).await);
    assert_eq!((kind.as_str(), sent), ("FileNotFoundError", false));
}

async fn silent() {
    let mut server = Server::start("role-mcp-silent");
    let mut ask = call("echo", json!({}));
    ask["timeout_ms"] = 1500.into();
    let pending = server.client.send(ask).await;
    tokio::time::sleep(Duration::from_millis(1000)).await;
    let tree = silent_tree();
    assert!(tree.len() > 1, "the server and its child were not alive");
    let answer = server.client.answers.recv().await.unwrap();
    assert_eq!(answer.id, pending);
    let (kind, _, sent) = failed(answer);
    assert_eq!((kind.as_str(), sent), ("TimeoutError", false));
    assert_eq!(gone_within(&tree, GONE), []);
}

/// The running processes with the silent role, and their children.
fn silent_tree() -> Vec<Process> {
    use sysinfo::{ProcessRefreshKind, ProcessesToUpdate, System, UpdateKind};
    let mut system = System::new();
    let wanted = ProcessRefreshKind::nothing().with_cmd(UpdateKind::Always);
    system.refresh_processes_specifics(ProcessesToUpdate::All, true, wanted);
    let silent =
        |process: &sysinfo::Process| process.cmd().iter().any(|arg| arg == "role-mcp-silent");
    let pids: Vec<u32> = system
        .processes()
        .values()
        .filter(|process| {
            let parent = process.parent().and_then(|pid| system.process(pid));
            silent(process) || parent.is_some_and(silent)
        })
        .map(|process| process.pid().as_u32())
        .collect();
    alive(&pids)
}

async fn chatter() {
    let mut server = Server::ready().await;
    let file = server.folder.path().join("done");
    server.client.call("chatter", json!({"file": file})).await;
    let deadline = Instant::now() + GONE;
    while !file.exists() {
        assert!(Instant::now() < deadline, "the server waits for a reader");
        tokio::time::sleep(Duration::from_millis(50)).await;
    }
    assert_eq!(ok(server.client.call("echo", json!({})).await), json!({}));
}

async fn closing() {
    let mut server = Server::ready().await;
    let tree = server.with_child().await;
    drop(server.client.requests);
    server.client.task.await.unwrap();
    assert_eq!(survivors(&tree), []);
}

async fn closing_during_a_call() {
    let mut server = Server::ready().await;
    let tree = server.with_child().await;
    server.client.send(call("hang", json!({}))).await;
    tokio::time::sleep(Duration::from_millis(300)).await;
    assert_eq!(survivors(&tree), tree);
    let started = Instant::now();
    drop(server.client.requests);
    server.client.task.await.unwrap();
    assert!(started.elapsed() < Duration::from_secs(5));
    assert_eq!(survivors(&tree), []);
    assert_eq!(server.client.answers.recv().await, None);
}

async fn dropping() {
    let mut server = Server::ready().await;
    let tree = server.with_child().await;
    server.client.task.abort();
    assert_eq!(gone_within(&tree, GONE), []);
}
