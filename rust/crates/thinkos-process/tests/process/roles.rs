//! What this binary does when it is started again with a role.

use std::{
    io::{BufRead, BufReader, Read, Write, stdin, stdout},
    process::{Command, Stdio},
    time::Duration,
};

use thinkos_process::serve;
use thinkos_types::line::{FromProcess, ProcessJob};
use tokio::sync::mpsc;

pub fn play(args: &[String]) -> i32 {
    let rest = &args[1..];
    match args[0].as_str() {
        "role-echo" => echo(rest),
        "role-env" => {
            println!(
                "CARGO={:?} ONLY_HERE={:?}",
                std::env::var("CARGO").ok(),
                std::env::var("ONLY_HERE").ok()
            );
            0
        }
        "role-bytes" => bytes(),
        "role-tree" => tree(rest),
        "role-child" => child(rest),
        "role-sleep" => {
            std::thread::sleep(Duration::from_secs(120));
            0
        }
        "role-flood" => flood(rest),
        "role-abort" => std::process::abort(),
        "role-server" => server(),
        #[cfg(unix)]
        "role-last-words" => last_words(),
        #[cfg(unix)]
        "role-guard" => {
            let args: Vec<_> = rest.iter().map(Into::into).collect();
            let runtime = tokio::runtime::Runtime::new().unwrap();
            runtime
                .block_on(thinkos_process::guard::run(&args))
                .unwrap()
        }
        other => panic!("no such role: {other}"),
    }
}

fn echo(rest: &[String]) -> i32 {
    for line in stdin().lines() {
        println!("{}", line.unwrap());
    }
    eprintln!("bye");
    rest[0].parse().unwrap()
}

fn bytes() -> i32 {
    let pieces: [&[u8]; 4] = [b"a\xf0\x9f", b"\x99\x82b", b"\xff", b"c\xe1\xba"];
    for piece in pieces {
        stdout().write_all(piece).unwrap();
        stdout().flush().unwrap();
        std::thread::sleep(Duration::from_millis(100));
    }
    0
}

/// Starts a child away from itself, prints the pids of everybody and waits for the end of its input, of which it reads
/// nothing before. With `hold` the child keeps the pipes of this process.
#[allow(
    clippy::zombie_processes,
    reason = "the child is meant to outlive this one"
)]
fn tree(rest: &[String]) -> i32 {
    let hold = rest.first().is_some_and(|word| word == "hold");
    let mut command = myself("role-child");
    command.stdin(Stdio::null()).stdout(Stdio::piped());
    if hold {
        command.arg("hold");
    } else {
        command.stderr(Stdio::null());
    }
    let mut child = command.spawn().unwrap();
    let mut grandchild = String::new();
    let mut out = BufReader::new(child.stdout.take().unwrap());
    out.read_line(&mut grandchild).unwrap();
    println!(
        "{} {} {}",
        std::process::id(),
        child.id(),
        grandchild.trim()
    );
    // Something else would stop at the first byte of a stuck input.
    std::thread::sleep(Duration::from_millis(300));
    let mut byte = [0];
    while stdin().lock().read(&mut byte).unwrap() > 0 {
        std::thread::sleep(Duration::from_secs(60));
    }
    5
}

fn child(rest: &[String]) -> i32 {
    // As `claude` does with its shell commands: out of the process group of its parent.
    #[cfg(unix)]
    rustix::process::setsid().unwrap();
    let mut command = myself("role-sleep");
    command.stdin(Stdio::null()).stdout(Stdio::null());
    if rest.is_empty() {
        command.stderr(Stdio::null());
    }
    println!("{}", command.spawn().unwrap().id());
    std::thread::sleep(Duration::from_secs(120));
    0
}

fn myself(role: &str) -> Command {
    let mut command = Command::new(std::env::current_exe().unwrap());
    command.arg(role);
    command
}

fn flood(rest: &[String]) -> i32 {
    let mut out = std::io::BufWriter::new(stdout().lock());
    let filler = "x".repeat(90);
    for line in 0..rest[0].parse::<usize>().unwrap() {
        writeln!(out, "{line} {filler}").unwrap();
    }
    out.flush().unwrap();
    0
}

/// Takes a moment to put things in order when it is asked to end.
#[cfg(unix)]
fn last_words() -> i32 {
    use tokio::signal::unix::{SignalKind, signal};
    tokio::runtime::Runtime::new().unwrap().block_on(async {
        let mut asked = signal(SignalKind::terminate()).unwrap();
        println!("ready");
        asked.recv().await;
        tokio::time::sleep(Duration::from_millis(300)).await;
        println!("saved");
    });
    0
}

/// Runs a tree as the server does and waits to be killed.
fn server() -> i32 {
    let job = ProcessJob {
        program: std::env::current_exe()
            .unwrap()
            .to_string_lossy()
            .into_owned(),
        args: vec!["role-tree".into()],
        env: std::env::vars().collect(),
        cwd: None,
    };
    tokio::runtime::Runtime::new().unwrap().block_on(async {
        let (_input, from_python) = mpsc::channel(4);
        let (to_python, mut output) = mpsc::channel(4);
        tokio::spawn(serve(job, from_python, to_python));
        while let Some(frame) = output.recv().await {
            if let FromProcess::Stdout { text } = frame {
                print!("{text}");
                stdout().flush().unwrap();
            }
        }
    });
    0
}
