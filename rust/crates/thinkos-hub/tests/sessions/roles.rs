//! What this binary does when it is started again with a role.

use std::{
    io::{BufRead, Write, stdin, stdout},
    process::{Command, Stdio},
    time::Duration,
};

use serde_json::{Value, json};

pub fn play(args: &[String]) -> i32 {
    match args[0].as_str() {
        "role-mcp" => serve(),
        "role-mcp-slow" => {
            std::thread::sleep(Duration::from_millis(700));
            serve();
        }
        "role-mcp-silent" => {
            say(&format!("noise before {}", start_child()));
            std::thread::sleep(Duration::from_secs(120));
        }
        "role-mcp-crash" => {
            eprintln!(
                "Traceback (most recent call last):\n  File x\n\nModuleNotFoundError: no module"
            );
            return 3;
        }
        "role-mcp-refuse" => {
            let id = next_message().unwrap()["id"].clone();
            say(&json!({"id": id, "error": {"code": -1, "message": "old version"}}).to_string());
            serve();
        }
        "role-sleep" => std::thread::sleep(Duration::from_secs(120)),
        #[cfg(unix)]
        "role-guard" => {
            let args: Vec<_> = args[1..].iter().map(Into::into).collect();
            let runtime = tokio::runtime::Runtime::new().unwrap();
            return runtime
                .block_on(thinkos_process::guard::run(&args))
                .unwrap();
        }
        other => panic!("no such role: {other}"),
    }
    0
}

fn say(line: &str) {
    let mut out = stdout().lock();
    writeln!(out, "{line}").unwrap();
    out.flush().unwrap();
}

/// The next message, written down in the file `SEEN` as it came.
fn next_message() -> Option<Value> {
    let mut line = String::new();
    if stdin().lock().read_line(&mut line).unwrap() == 0 {
        return None;
    }
    let mut seen = std::fs::OpenOptions::new()
        .append(true)
        .create(true)
        .open(std::env::var_os("SEEN").unwrap())
        .unwrap();
    seen.write_all(line.as_bytes()).unwrap();
    Some(serde_json::from_str(&line).unwrap())
}

fn serve() {
    // The calls of the tool `hold`.
    let mut held = Vec::new();
    while let Some(message) = next_message() {
        let id = &message["id"];
        match message["method"].as_str().unwrap() {
            "initialize" => say(
                &json!({"jsonrpc": "2.0", "id": id, "result": {"serverInfo": {"name": "fake"}}})
                    .to_string(),
            ),
            "tools/list" => {
                say(&json!({"id": id, "result": {"tools": [{"name": "echo"}]}}).to_string())
            }
            "tools/call" if message["params"]["name"] == "hold" => held.push(id.clone()),
            "tools/call" => {
                call(id, &message["params"]);
                for id in held.drain(..) {
                    say(&json!({"id": id, "result": "held"}).to_string());
                }
            }
            _ => {}
        }
    }
}

fn call(id: &Value, params: &Value) {
    let args = &params["arguments"];
    let answer = |result: Value| say(&json!({"id": id, "result": result}).to_string());
    let changed = || say(r#"{"jsonrpc":"2.0","method":"notifications/tools/list_changed"}"#);
    match params["name"].as_str().unwrap() {
        "echo" => answer(args.clone()),
        "raw" => say(&args["line"]
            .as_str()
            .unwrap()
            .replace("ID", &id.to_string())),
        "ask_back" => {
            say(&json!({"id": id, "method": "ping", "params": {}}).to_string());
            say("npm notice: this is no message");
            say("[1]\n\n{broken");
            say(r#"{"id":1,"result":"too old"}"#);
            answer(json!("mine"));
        }
        "changes" => {
            changed();
            answer(json!({}));
        }
        "changes_later" => {
            answer(json!({}));
            std::thread::sleep(Duration::from_millis(100));
            changed();
        }
        "chatter" => {
            answer(json!({}));
            let noise = "x".repeat(1000);
            (0..5000).for_each(|_| say(&noise));
            std::fs::write(args["file"].as_str().unwrap(), "done").unwrap();
        }
        "long" => {
            say(&"y".repeat(17 * 1024 * 1024));
            answer(json!("after the long line"));
        }
        "slow" => {
            std::thread::sleep(Duration::from_millis(700));
            answer(json!("late"));
        }
        "child" => answer(json!(start_child())),
        "hang" => std::thread::sleep(Duration::from_secs(120)),
        "fail" => say(&json!({"id": id, "error": args}).to_string()),
        "die_later" => {
            answer(json!({}));
            std::thread::sleep(Duration::from_millis(100));
            eprintln!("no more work");
            std::process::exit(0);
        }
        "last_word" => {
            print!("{}", json!({"id": id, "result": "bye"}));
            stdout().flush().unwrap();
            std::process::exit(0);
        }
        "die" => {
            eprintln!("out of memory");
            std::process::exit(9);
        }
        other => panic!("no such tool: {other}"),
    }
}

/// Starts a process in a session of its own and gives its id.
fn start_child() -> u32 {
    let mut command = Command::new(std::env::current_exe().unwrap());
    command
        .arg("role-sleep")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    command.spawn().unwrap().id()
}
