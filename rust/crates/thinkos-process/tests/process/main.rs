//! Real programs, real trees. This binary plays every part itself: started with a role it is the program under test, one
//! of its children, the guard, or a server that is about to die.

#![allow(clippy::unwrap_used, reason = "tests")]

mod common;
mod roles;

use std::{future::Future, time::Duration};

use common::{Process, alive, gone_within, kill, survivors};
use libtest_mimic::{Arguments, Failed, Trial};
use thinkos_process::{Leftovers, TreeChild, guard_is_set, serve, set_guard};
use thinkos_types::line::{FromProcess, ProcessJob, ToProcess};
use tokio::{sync::mpsc, task::JoinHandle, time::timeout};

/// Far more than anything here needs, so that a hang fails instead of blocking for ever.
const PATIENCE: Duration = Duration::from_secs(30);
const GONE: Duration = Duration::from_secs(10);

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let exe = std::env::current_exe().unwrap();
    assert!(!guard_is_set());
    assert!(set_guard(vec![exe.into(), "role-guard".into()]));
    if args.first().is_some_and(|first| first.starts_with("role-")) {
        std::process::exit(roles::play(&args));
    }
    let trials = vec![
        trial("echo_goes_through_and_the_exit_comes_last", echo),
        trial(
            "the_program_gets_the_environment_of_the_job_only",
            environment,
        ),
        trial("a_cut_character_is_put_together", cut_character),
        trial("background_work_lives_on_after_a_normal_end", normal_end),
        trial("kill_ends_the_whole_tree", kill_ends),
        trial("a_dropped_run_ends_the_whole_tree", dropped_run),
        trial("a_closed_line_ends_the_whole_tree", closed_line),
        trial("a_line_that_nobody_reads_ends_the_whole_tree", unread_line),
        trial(
            "the_sudden_death_of_the_server_ends_the_whole_tree",
            sudden_death,
        ),
        trial(
            "a_slow_reader_gets_everything_and_holds_the_program",
            slow_reader,
        ),
        trial("kill_is_heard_while_the_program_does_not_read", stuck_input),
        trial(
            "open_pipes_of_background_work_do_not_hold_the_end",
            held_pipes,
        ),
        trial("the_exit_is_told_before_the_output_is_over", early_exit),
        trial("a_program_that_is_not_there_says_so", missing_program),
        trial("a_hub_child_takes_what_it_left_behind_with_it", hub_child),
        #[cfg(unix)]
        trial("a_program_ended_by_a_signal_has_no_code", ended_by_signal),
        #[cfg(unix)]
        trial("a_killed_program_may_finish_what_it_writes", last_words),
    ];
    libtest_mimic::run(&Arguments::from_args(), trials).exit();
}

fn trial<F: Future<Output = ()> + 'static>(name: &'static str, test: fn() -> F) -> Trial {
    Trial::test(name, move || {
        let runtime = tokio::runtime::Runtime::new()?;
        runtime
            .block_on(async { timeout(PATIENCE, test()).await })
            .map_err(|_| Failed::from("took too long"))
    })
}

fn job(args: &[&str]) -> ProcessJob {
    ProcessJob {
        program: std::env::current_exe()
            .unwrap()
            .to_string_lossy()
            .into_owned(),
        args: args.iter().map(|&arg| arg.to_owned()).collect(),
        env: std::env::vars().collect(),
        cwd: None,
    }
}

struct Run {
    input: mpsc::Sender<ToProcess>,
    output: mpsc::Receiver<FromProcess>,
    task: JoinHandle<()>,
}

impl Run {
    async fn start(args: &[&str]) -> Self {
        let mut run = Self::start_job(job(args));
        assert!(matches!(run.next().await, FromProcess::Started { pid } if pid > 0));
        run
    }

    fn start_job(job: ProcessJob) -> Self {
        let (input, from_python) = mpsc::channel(4);
        let (to_python, output) = mpsc::channel(4);
        Self {
            input,
            output,
            task: tokio::spawn(serve(job, from_python, to_python)),
        }
    }

    async fn next(&mut self) -> FromProcess {
        self.output
            .recv()
            .await
            .expect("the run ended without an exit")
    }

    async fn send(&self, message: ToProcess) {
        self.input.send(message).await.unwrap();
    }

    /// Everything until the exit, which must be the last frame.
    async fn finish(&mut self) -> (String, String, Option<i32>) {
        let (mut out, mut err, mut left) = (String::new(), String::new(), None);
        let code = loop {
            match self.next().await {
                FromProcess::Stdout { text } => out += &text,
                FromProcess::Stderr { text } => err += &text,
                FromProcess::Exited { code } => break code,
                FromProcess::Left { code } => left = Some(code),
                FromProcess::Started { .. } => panic!("started twice"),
            }
        };
        // Nothing but a program that left by itself says so early, and then with the same code.
        assert!(left.is_none_or(|left| left == code));
        assert_eq!(self.output.recv().await, None);
        (out, err, code)
    }

    /// The pids that the `tree` role prints: itself, its child and its grandchild, all proven to run.
    async fn tree(&mut self) -> Vec<Process> {
        let mut text = String::new();
        while !text.contains('\n') {
            match self.next().await {
                FromProcess::Stdout { text: more } => text += &more,
                other => panic!("{other:?}"),
            }
        }
        proven(&text)
    }
}

fn proven(line: &str) -> Vec<Process> {
    let pids: Vec<u32> = line
        .split_whitespace()
        .map(|pid| pid.parse().unwrap())
        .collect();
    let tree = alive(&pids);
    assert_eq!(tree.len(), 3, "the tree was not alive: {line}");
    tree
}

async fn echo() {
    let mut run = Run::start(&["role-echo", "7"]).await;
    for text in ["một\n", "hai 🙂\n"] {
        run.send(ToProcess::Stdin { text: text.into() }).await;
    }
    run.send(ToProcess::CloseStdin).await;
    let (out, err, code) = run.finish().await;
    assert_eq!(
        (out.as_str(), err.as_str(), code),
        ("một\nhai 🙂\n", "bye\n", Some(7))
    );
}

async fn environment() {
    let mut wanted = job(&["role-env"]);
    wanted
        .env
        .retain(|(name, _)| !name.eq_ignore_ascii_case("CARGO"));
    wanted.env.push(("ONLY_HERE".into(), "x".into()));
    assert!(std::env::var_os("CARGO").is_some());
    let mut run = Run::start_job(wanted);
    run.next().await;
    assert_eq!(run.finish().await.0, "CARGO=None ONLY_HERE=Some(\"x\")\n");
}

async fn cut_character() {
    let mut run = Run::start(&["role-bytes"]).await;
    assert_eq!(run.finish().await.0, "a🙂b\u{fffd}c\u{fffd}");
}

async fn normal_end() {
    let mut run = Run::start(&["role-tree"]).await;
    let tree = run.tree().await;
    run.send(ToProcess::CloseStdin).await;
    let (_, _, code) = run.finish().await;
    run.task.await.unwrap();
    tokio::time::sleep(Duration::from_millis(600)).await;
    let left = survivors(&tree);
    kill(&tree);
    assert_eq!(code, Some(5));
    assert_eq!(
        left,
        tree[1..],
        "the child and the grandchild should have lived on"
    );
}

async fn kill_ends() {
    let mut run = Run::start(&["role-tree"]).await;
    let tree = run.tree().await;
    run.send(ToProcess::Kill).await;
    assert_eq!(run.finish().await.2, None);
    assert_eq!(survivors(&tree), [], "after the exit was announced");
}

/// Several times: the program sees its input close and leaves by itself at the same moment.
async fn dropped_run() {
    for _ in 0..5 {
        let mut run = Run::start(&["role-tree"]).await;
        let tree = run.tree().await;
        // Until it waits for its input.
        tokio::time::sleep(Duration::from_millis(400)).await;
        run.task.abort();
        assert_eq!(gone_within(&tree, GONE), []);
    }
}

async fn closed_line() {
    let mut run = Run::start(&["role-tree"]).await;
    let tree = run.tree().await;
    drop(run.input);
    run.task.await.unwrap();
    assert_eq!(survivors(&tree), []);
}

async fn unread_line() {
    let mut run = Run::start(&["role-tree"]).await;
    let tree = run.tree().await;
    drop(run.output);
    run.task.await.unwrap();
    assert_eq!(survivors(&tree), []);
}

/// Several times, as in `dropped_run`.
async fn sudden_death() {
    for _ in 0..5 {
        server_dies().await;
    }
}

async fn server_dies() {
    use tokio::io::{AsyncBufReadExt, BufReader};
    let mut server = tokio::process::Command::new(std::env::current_exe().unwrap())
        .arg("role-server")
        .stdout(std::process::Stdio::piped())
        .spawn()
        .unwrap();
    let mut line = String::new();
    let mut out = BufReader::new(server.stdout.take().unwrap());
    out.read_line(&mut line).await.unwrap();
    let tree = proven(&line);
    tokio::time::sleep(Duration::from_millis(400)).await;
    server.kill().await.unwrap();
    assert_eq!(gone_within(&tree, GONE), []);
}

async fn slow_reader() {
    const LINES: usize = 300_000;
    let mut run = Run::start(&["role-flood", &LINES.to_string()]).await;
    tokio::time::sleep(Duration::from_secs(1)).await;
    assert!(
        !run.task.is_finished(),
        "the program should be waiting for its reader"
    );
    assert!(run.output.len() <= 4);
    let (out, _, code) = run.finish().await;
    assert_eq!(code, Some(0));
    assert!(
        out.lines()
            .enumerate()
            .all(|(at, line)| line.starts_with(&format!("{at} ")))
    );
    assert_eq!(out.lines().count(), LINES);
}

async fn stuck_input() {
    let mut run = Run::start(&["role-tree"]).await;
    let tree = run.tree().await;
    for _ in 0..20 {
        run.send(ToProcess::Stdin {
            text: "x".repeat(1 << 20),
        })
        .await;
    }
    run.send(ToProcess::Kill).await;
    run.finish().await;
    assert_eq!(survivors(&tree), []);
}

async fn held_pipes() {
    let mut run = Run::start(&["role-tree", "hold"]).await;
    let tree = run.tree().await;
    run.send(ToProcess::CloseStdin).await;
    let ended = timeout(Duration::from_secs(8), run.finish()).await;
    let left = survivors(&tree);
    kill(&tree);
    assert_eq!(ended.expect("waited for background work").2, Some(5));
    assert_eq!(left, tree[1..]);
}

/// Background work holds the pipes open, and what it writes still comes. A stop in that time finds nothing to end.
async fn early_exit() {
    let mut run = Run::start(&["role-tree", "hold"]).await;
    let tree = run.tree().await;
    run.send(ToProcess::CloseStdin).await;
    let left = timeout(Duration::from_secs(1), run.next()).await;
    run.send(ToProcess::Kill).await;
    let (_, _, code) = run.finish().await;
    run.task.await.unwrap();
    let alive = survivors(&tree);
    kill(&tree);
    assert_eq!(
        left.expect("waited for the output"),
        FromProcess::Left { code: Some(5) }
    );
    assert_eq!(code, Some(5));
    assert_eq!(alive, tree[1..]);
}

async fn missing_program() {
    let mut wanted = job(&[]);
    wanted.program = "no-such-program-here".into();
    let mut run = Run::start_job(wanted);
    let (out, err, code) = run.finish().await;
    assert_eq!((out.as_str(), code), ("", None));
    assert!(!err.trim().is_empty());
}

async fn hub_child() {
    use tokio::io::{AsyncBufReadExt, BufReader};
    let mut child = TreeChild::spawn(&job(&["role-tree"]), Leftovers::End).unwrap();
    let mut line = String::new();
    let mut out = BufReader::new(child.stdout.take().unwrap());
    out.read_line(&mut line).await.unwrap();
    let tree = proven(&line);
    assert!(!child.has_exited());
    child.stdin = None;
    assert_eq!(child.wait().await.unwrap(), Some(5));
    assert!(child.has_exited());
    assert!(child.end().await);
    assert_eq!(survivors(&tree), []);
}

#[cfg(unix)]
async fn last_words() {
    let mut run = Run::start(&["role-last-words"]).await;
    let ready = FromProcess::Stdout {
        text: "ready\n".into(),
    };
    assert_eq!(run.next().await, ready);
    run.send(ToProcess::Kill).await;
    assert_eq!(run.finish().await.0, "saved\n");
}

#[cfg(unix)]
async fn ended_by_signal() {
    let mut run = Run::start(&["role-abort"]).await;
    assert_eq!(run.finish().await.2, None);
}
