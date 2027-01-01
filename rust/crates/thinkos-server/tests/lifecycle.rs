//! The Python side as a process: start, crash, restart, stop. This program plays that side itself when it is started with
//! the path of the bridge script, which is why it has its own `main`.
#![allow(clippy::unwrap_used, reason = "tests")]

use std::{
    env,
    io::{self, BufRead, BufReader, Read, Write},
    net::{TcpListener, TcpStream},
    path::PathBuf,
    process::{Child, Command, ExitCode, Stdio},
    sync::Arc,
    thread,
    time::{Duration, Instant},
};

use libtest_mimic::{Arguments, Failed, Trial};
use thinkos_server::{PythonError, PythonSide, RestartPolicy, Upstream, supervise};
use thinkos_types::bridge::Hello;
use tokio::sync::watch;

const MODE: &str = "FAKE_PYTHON_MODE";
const PATIENCE: Duration = Duration::from_secs(15);

fn main() -> ExitCode {
    let bridge = env::args()
        .nth(1)
        .is_some_and(|arg| arg.ends_with("thinkos_bridge.py"));
    if bridge {
        return fake::run(&env::var(MODE).unwrap_or_default());
    }
    let trial = |name: &str, test: fn()| {
        Trial::test(name, move || {
            test();
            Ok::<(), Failed>(())
        })
    };
    let mut trials = vec![
        trial(
            "requests_wait_for_ready_then_reach_python",
            requests_wait_for_ready_then_reach_python,
        ),
        trial(
            "a_crash_is_followed_by_a_new_start_with_a_new_key",
            a_crash_is_followed_by_a_new_start_with_a_new_key,
        ),
        trial(
            "the_reads_can_be_switched_off",
            the_reads_can_be_switched_off,
        ),
        trial(
            "python_learns_of_a_line_that_its_key_opens",
            python_learns_of_a_line_that_its_key_opens,
        ),
        trial(
            "python_ends_when_the_server_is_killed",
            python_ends_when_the_server_is_killed,
        ),
        trial(
            "a_ledger_that_cannot_be_opened_refuses_the_clock_and_the_server_goes_on",
            a_ledger_that_cannot_be_opened_refuses_the_clock_and_the_server_goes_on,
        ),
        trial("a_missing_python_is_reported", a_missing_python_is_reported),
        trial("too_many_crashes_are_the_end", too_many_crashes_are_the_end),
        trial(
            "a_python_whose_turn_it_is_not_ends_the_server_with_its_code",
            a_python_whose_turn_it_is_not_ends_the_server_with_its_code,
        ),
        trial(
            "crashes_long_ago_do_not_count",
            crashes_long_ago_do_not_count,
        ),
        trial(
            "a_python_that_never_gets_ready_counts_as_a_crash",
            a_python_that_never_gets_ready_counts_as_a_crash,
        ),
        trial(
            "a_ready_python_outlives_the_time_to_get_ready",
            a_ready_python_outlives_the_time_to_get_ready,
        ),
        trial(
            "another_protocol_version_counts_as_a_crash",
            another_protocol_version_counts_as_a_crash,
        ),
        trial(
            "a_process_left_behind_does_not_block_the_restart",
            a_process_left_behind_does_not_block_the_restart,
        ),
        trial(
            "a_dead_python_is_forgotten_before_its_last_output",
            a_dead_python_is_forgotten_before_its_last_output,
        ),
        trial(
            "a_stop_closes_stdin_and_waits",
            a_stop_closes_stdin_and_waits,
        ),
        trial(
            "a_python_that_does_not_stop_is_killed",
            a_python_that_does_not_stop_is_killed,
        ),
        trial(
            "a_stop_during_the_pause_ends_at_once",
            a_stop_during_the_pause_ends_at_once,
        ),
    ];
    if cfg!(unix) {
        trials.push(trial(
            "a_signal_ends_both_cleanly",
            a_signal_ends_both_cleanly,
        ));
    }
    libtest_mimic::run(&Arguments::from_args(), trials).exit_code()
}

/// What this program does as the Python side.
mod fake {
    use super::*;

    pub fn run(mode: &str) -> ExitCode {
        let mut stdin = BufReader::new(io::stdin());
        let mut line = String::new();
        stdin.read_line(&mut line).unwrap();
        let hello: Hello = serde_json::from_str(&line).unwrap();
        match mode {
            "crash" => return ExitCode::from(3),
            "not-its-turn" => return ExitCode::from(75),
            "other-version" => {
                say(r#"THINKOS-BRIDGE {"v":2,"port":1}"#);
                thread::sleep(PATIENCE);
                return ExitCode::SUCCESS;
            }
            "never-ready" => {
                thread::sleep(2 * PATIENCE);
                return ExitCode::SUCCESS;
            }
            "orphan" => {
                leave_a_process_behind(&line);
                return ExitCode::FAILURE;
            }
            "ready-orphan" => {
                say(r#"THINKOS-BRIDGE {"v":1,"port":1}"#);
                say(r#"THINKOS-BRIDGE {"v":1,"ready":true,"state_dir":"no-such-folder"}"#);
                thread::sleep(Duration::from_millis(200));
                leave_a_process_behind(&line);
                return ExitCode::FAILURE;
            }
            "left-behind" => {
                thread::sleep(Duration::from_secs(3));
                return ExitCode::SUCCESS;
            }
            _ => {}
        }
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = listener.local_addr().unwrap().port();
        say(&format!(r#"THINKOS-BRIDGE {{"v":1,"port":{port}}}"#));
        say(&format!(
            "public {}:{}",
            env::var("JAVIS_HOST").unwrap(),
            env::var("JAVIS_PORT").unwrap()
        ));
        thread::spawn(move || answer_all(&listener, &hello));
        if mode == "slow" {
            thread::sleep(Duration::from_millis(700));
        }
        say(r#"THINKOS-BRIDGE {"v":1,"ready":true,"state_dir":"no-such-folder"}"#);
        if mode == "stubborn" {
            thread::sleep(PATIENCE);
        }
        io::copy(&mut stdin, &mut io::sink()).unwrap();
        say("stdin closed");
        if let Some(file) = env::var_os("FAKE_PYTHON_FAREWELL") {
            std::fs::write(file, "stdin closed").unwrap();
        }
        ExitCode::SUCCESS
    }

    /// It keeps our stdout open after we are gone.
    fn leave_a_process_behind(hello: &str) {
        Command::new(env::current_exe().unwrap())
            .arg("thinkos_bridge.py")
            .env(MODE, "left-behind")
            .stdin(Stdio::piped())
            .spawn()
            .unwrap()
            .stdin
            .take()
            .unwrap()
            .write_all(hello.as_bytes())
            .unwrap();
    }

    fn say(line: &str) {
        let mut stdout = io::stdout().lock();
        // Nobody may be left to read it.
        let _ = writeln!(stdout, "{line}");
        let _ = stdout.flush();
    }

    fn ask_the_line(port: u16, key: &str, open: &str, job: &str) -> String {
        let mut line = TcpStream::connect(("127.0.0.1", port)).unwrap();
        writeln!(
            line,
            r#"{{"v":1,"key":"{key}","open":"{open}","job":{job}}}"#
        )
        .unwrap();
        let mut answer = String::new();
        BufReader::new(line).read_line(&mut answer).unwrap();
        answer
    }

    /// Answers each request with what this process knows. "/crash" ends it instead.
    fn answer_all(listener: &TcpListener, hello: &Hello) {
        let key = &hello.key;
        for stream in listener.incoming() {
            let mut stream = stream.unwrap();
            let mut head = String::new();
            let mut reader = BufReader::new(stream.try_clone().unwrap());
            while !head.ends_with("\r\n\r\n") && reader.read_line(&mut head).unwrap() > 0 {}
            if head.starts_with("GET /crash ") {
                std::process::exit(4);
            }
            let key_matches = head.contains(&format!("x-thinkos-key: {key}\r\n"));
            let exposed = env::vars_os().any(|(_, value)| value.to_string_lossy().contains(key))
                || env::args().any(|arg| arg.contains(key));
            let line = match hello.line_port {
                Some(port) if head.starts_with("GET /line ") => {
                    let job = r#"{"program":"p","args":[],"env":[],"cwd":null}"#;
                    ask_the_line(port, key, "process", job)
                }
                Some(port) if head.starts_with("GET /clock ") => {
                    ask_the_line(port, key, "clock", "{}")
                }
                port => format!("{port:?}"),
            };
            let offered = head.contains("x-thinkos-can: ");
            let body = format!(
                "key_matches={key_matches} exposed={exposed} offered={offered} line={line} key={key}"
            );
            write!(
                stream,
                "HTTP/1.1 200 OK\r\nconnection: close\r\ncontent-length: {}\r\n\r\n{body}",
                body.len()
            )
            .unwrap();
        }
    }
}

// --- the whole program ---

/// The real binary with this program as its Python. Killed when dropped.
struct Server {
    process: Child,
    output: BufReader<std::process::ChildStdout>,
    port: u16,
    folder: PathBuf,
}

impl Server {
    fn start(name: &str, mode: &str) -> Self {
        Self::start_with(name, mode, ("THINKOS_RUST_READS", ""))
    }

    fn start_with(name: &str, mode: &str, setting: (&str, &str)) -> Self {
        let folder = env::temp_dir().join(format!("thinkos-{name}-{}", std::process::id()));
        std::fs::create_dir_all(folder.join("server")).unwrap();
        std::fs::write(folder.join("server/thinkos_bridge.py"), "").unwrap();
        let mut process = command(mode)
            .env("THINKOS_APP_ROOT", &folder)
            .env(setting.0, setting.1)
            .env("FAKE_PYTHON_FAREWELL", folder.join("farewell"))
            .stdout(Stdio::piped())
            .spawn()
            .unwrap();
        let mut output = BufReader::new(process.stdout.take().unwrap());
        // The port is only known to Python, which prints it. That line also shows that its output is passed on.
        let mut line = String::new();
        output.read_line(&mut line).unwrap();
        let port = line
            .trim()
            .strip_prefix("public 127.0.0.1:")
            .unwrap_or_else(|| panic!("unexpected output {line:?}"))
            .parse()
            .unwrap();
        Self {
            process,
            output,
            port,
            folder,
        }
    }

    fn get(&self, path: &str) -> io::Result<String> {
        let mut stream = TcpStream::connect(("127.0.0.1", self.port))?;
        stream.set_read_timeout(Some(PATIENCE))?;
        write!(
            stream,
            "GET {path} HTTP/1.1\r\nHost: a\r\nConnection: close\r\n\r\n"
        )?;
        let mut answer = String::new();
        stream.read_to_string(&mut answer)?;
        Ok(answer)
    }

    /// Asks until the answer is a 200.
    fn get_when_ready(&self) -> String {
        eventually("no answer from Python", || {
            self.get("/")
                .ok()
                .filter(|answer| answer.starts_with("HTTP/1.1 200"))
        })
    }

    fn farewell(&self) -> Option<String> {
        std::fs::read_to_string(self.folder.join("farewell")).ok()
    }
}

impl Drop for Server {
    fn drop(&mut self) {
        let _ = self.process.kill();
        let _ = self.process.wait();
        let _ = std::fs::remove_dir_all(&self.folder);
    }
}

fn command(mode: &str) -> Command {
    let mut command = Command::new(env!("CARGO_BIN_EXE_thinkos-server"));
    command
        .env("THINKOS_HOST", "127.0.0.1")
        .env("THINKOS_PORT", "0")
        .env("THINKOS_PYTHON", env::current_exe().unwrap())
        .env("RUST_LOG", "off")
        .env(MODE, mode);
    command
}

fn eventually<T>(problem: &str, mut check: impl FnMut() -> Option<T>) -> T {
    let start = Instant::now();
    loop {
        if let Some(found) = check() {
            return found;
        }
        assert!(start.elapsed() < PATIENCE, "{problem}");
        thread::sleep(Duration::from_millis(20));
    }
}

fn requests_wait_for_ready_then_reach_python() {
    let server = Server::start("ready", "slow");
    let early = server.get("/").unwrap();
    assert!(early.starts_with("HTTP/1.1 503"), "{early}");
    assert!(early.contains("retry-after: 1\r\n"), "{early}");
    let health = server.get("/healthz").unwrap();
    assert!(health.starts_with("HTTP/1.1 200"), "{health}");

    let answer = server.get_when_ready();
    assert!(answer.contains("key_matches=true"), "{answer}");
    assert!(answer.contains("exposed=false"), "{answer}");
}

fn a_crash_is_followed_by_a_new_start_with_a_new_key() {
    let key = |answer: &str| answer.split("key=").last().unwrap().to_owned();
    let server = Server::start("crash", "serve");
    let before = server.get_when_ready();
    let crash = server.get("/crash").unwrap();
    assert!(crash.starts_with("HTTP/1.1 502"), "{crash}");
    let after = server.get_when_ready();
    assert!(after.contains("key_matches=true"), "{after}");
    assert_ne!(key(&before), key(&after));
}

fn the_reads_can_be_switched_off() {
    for (value, offered) in [("", "offered=true"), ("0", "offered=false")] {
        let name = format!("reads{value}");
        let server = Server::start_with(&name, "serve", ("THINKOS_RUST_READS", value));
        server.get_when_ready();
        let answer = server.get("/graph").unwrap();
        assert!(answer.contains(offered), "{value:?}: {answer}");
    }
}

fn python_learns_of_a_line_that_its_key_opens() {
    let server = Server::start("line", "serve");
    server.get_when_ready();
    let answer = server.get("/line").unwrap();
    // Python speaks to the line with its key, and this kind of work is off unless asked for.
    assert!(
        answer.contains(r#"{"type":"refused","why":"off"}"#),
        "{answer}"
    );
    let off = Server::start_with("no-line", "serve", ("THINKOS_RUST_ENGINE", "0"));
    let answer = off.get_when_ready();
    assert!(answer.contains("line=None"), "{answer}");
}

fn a_ledger_that_cannot_be_opened_refuses_the_clock_and_the_server_goes_on() {
    let server = Server::start("clock", "serve");
    server.get_when_ready();
    // The state folder that this Python names does not exist.
    let answer = server.get("/clock").unwrap();
    let refused = r#"{"type":"refused","why":"the ledger cannot be used"}"#;
    assert!(answer.contains(refused), "{answer}");
    server.get_when_ready();
}

fn python_ends_when_the_server_is_killed() {
    let mut server = Server::start("killed", "serve");
    server.get_when_ready();
    server.process.kill().unwrap();
    server.process.wait().unwrap();
    eventually("the Python side is still running", || server.farewell());
}

fn a_missing_python_is_reported() {
    let folder = env::temp_dir().join(format!("thinkos-missing-{}", std::process::id()));
    std::fs::create_dir_all(folder.join("server")).unwrap();
    std::fs::write(folder.join("server/thinkos_bridge.py"), "").unwrap();
    let output = command("serve")
        .env("THINKOS_APP_ROOT", &folder)
        .env("THINKOS_PYTHON", folder.join("no-python"))
        .output()
        .unwrap();
    std::fs::remove_dir_all(&folder).unwrap();
    let stderr = String::from_utf8_lossy(&output.stderr);
    assert_eq!(output.status.code(), Some(1), "{stderr}");
    assert!(stderr.contains("no-python"), "{stderr}");
}

/// Ctrl+C in a terminal goes to the whole process group. On Windows Python has no part in the console.
fn a_signal_ends_both_cleanly() {
    for signal in ["-INT", "-TERM"] {
        let mut server = Server::start(&format!("signal{signal}"), "serve");
        server.get_when_ready();
        let sent = Command::new("kill")
            .args([signal, &server.process.id().to_string()])
            .status()
            .unwrap();
        assert!(sent.success());
        assert!(server.process.wait().unwrap().success());
        let mut rest = String::new();
        server.output.read_to_string(&mut rest).unwrap();
        assert!(rest.contains("stdin closed"), "{rest}");
        assert!(server.farewell().is_some());
    }
}

// --- the supervisor alone, with short times ---

fn python(mode: &str) -> PythonSide {
    PythonSide {
        program: env::current_exe().unwrap(),
        script: "server/thinkos_bridge.py".into(),
        env: vec![
            (MODE, mode.into()),
            ("JAVIS_HOST", "127.0.0.1".into()),
            ("JAVIS_PORT", "1".into()),
        ],
        line: None,
    }
}

fn quick() -> RestartPolicy {
    RestartPolicy {
        first_delay: Duration::from_millis(10),
        longest_delay: Duration::from_millis(40),
        crashes: 3,
        window: Duration::from_secs(60),
        stop_timeout: Duration::from_secs(5),
        ready_timeout: PATIENCE,
    }
}

/// Runs the supervisor, and asks for a stop once `until` returns.
fn supervised(
    mode: &str,
    policy: &RestartPolicy,
    until: impl AsyncFnOnce(watch::Receiver<Option<Arc<Upstream>>>),
) -> (Result<(), PythonError>, Duration) {
    let runtime = tokio::runtime::Builder::new_multi_thread()
        .worker_threads(2)
        .enable_all()
        .build()
        .unwrap();
    let outcome = runtime.block_on(async {
        let (current, seen) = watch::channel(None);
        let (stop, stopping) = watch::channel(false);
        let side = python(mode);
        let supervisor = supervise(&side, policy, &current, stopping);
        tokio::pin!(supervisor);
        tokio::select! {
            outcome = &mut supervisor => (outcome, Duration::ZERO),
            () = until(seen) => {
                let asked = Instant::now();
                stop.send_replace(true);
                // From the first moment of a stop nothing may go to Python any more, however long it takes to end.
                let closed = async {
                    tokio::time::sleep(Duration::from_millis(100)).await;
                    assert!(current.borrow().is_none());
                };
                let ended = tokio::time::timeout(PATIENCE, supervisor);
                let (outcome, ()) = tokio::join!(ended, closed);
                let outcome = outcome.unwrap();
                assert!(current.borrow().is_none());
                (outcome, asked.elapsed())
            }
        }
    });
    runtime.shutdown_background();
    outcome
}

async fn ready(mut seen: watch::Receiver<Option<Arc<Upstream>>>) {
    let ready = seen.wait_for(Option::is_some);
    drop(
        tokio::time::timeout(PATIENCE, ready)
            .await
            .unwrap()
            .unwrap(),
    );
}

async fn never(_: watch::Receiver<Option<Arc<Upstream>>>) {
    std::future::pending().await
}

fn a_python_whose_turn_it_is_not_ends_the_server_with_its_code() {
    let (outcome, _) = supervised("not-its-turn", &quick(), never);
    assert!(
        matches!(outcome, Err(PythonError::NotItsTurn)),
        "{outcome:?}"
    );
    let folder = env::temp_dir().join(format!("thinkos-turn-{}", std::process::id()));
    std::fs::create_dir_all(folder.join("server")).unwrap();
    std::fs::write(folder.join("server/thinkos_bridge.py"), "").unwrap();
    let ended = command("not-its-turn")
        .env("THINKOS_APP_ROOT", &folder)
        .output()
        .unwrap();
    let _ = std::fs::remove_dir_all(&folder);
    assert_eq!(ended.status.code(), Some(75));
    let said = String::from_utf8(ended.stderr).unwrap();
    assert_eq!(said.lines().count(), 1, "{said}");
}

fn too_many_crashes_are_the_end() {
    let (outcome, _) = supervised("crash", &quick(), never);
    assert!(
        matches!(outcome, Err(PythonError::GaveUp(4))),
        "{outcome:?}"
    );
}

fn crashes_long_ago_do_not_count() {
    let policy = RestartPolicy {
        crashes: 1,
        window: Duration::from_millis(1),
        ..quick()
    };
    let (outcome, _) = supervised("crash", &policy, async |_| {
        tokio::time::sleep(Duration::from_secs(1)).await;
    });
    assert!(outcome.is_ok(), "{outcome:?}");
}

fn a_python_that_never_gets_ready_counts_as_a_crash() {
    let policy = RestartPolicy {
        crashes: 1,
        ready_timeout: Duration::from_millis(300),
        ..quick()
    };
    let start = Instant::now();
    let (outcome, _) = supervised("never-ready", &policy, never);
    assert!(
        matches!(outcome, Err(PythonError::GaveUp(2))),
        "{outcome:?}"
    );
    assert!(start.elapsed() < PATIENCE);
}

fn a_ready_python_outlives_the_time_to_get_ready() {
    let policy = RestartPolicy {
        ready_timeout: Duration::from_secs(2),
        ..quick()
    };
    let (outcome, _) = supervised("serve", &policy, async |mut seen| {
        ready(seen.clone()).await;
        seen.mark_unchanged();
        let change = tokio::time::timeout(Duration::from_millis(2500), seen.changed());
        assert!(change.await.is_err(), "it was ended");
    });
    assert!(outcome.is_ok(), "{outcome:?}");
}

fn another_protocol_version_counts_as_a_crash() {
    let start = Instant::now();
    let (outcome, _) = supervised("other-version", &quick(), never);
    assert!(
        matches!(outcome, Err(PythonError::GaveUp(4))),
        "{outcome:?}"
    );
    assert!(start.elapsed() < PATIENCE, "it was not ended");
}

fn a_process_left_behind_does_not_block_the_restart() {
    let policy = RestartPolicy {
        crashes: 1,
        ..quick()
    };
    let start = Instant::now();
    let (outcome, _) = supervised("orphan", &policy, never);
    assert!(
        matches!(outcome, Err(PythonError::GaveUp(2))),
        "{outcome:?}"
    );
    assert!(start.elapsed() < Duration::from_millis(2900));
}

fn a_dead_python_is_forgotten_before_its_last_output() {
    let policy = RestartPolicy {
        crashes: 1,
        first_delay: Duration::from_secs(60),
        longest_delay: Duration::from_secs(60),
        ..quick()
    };
    let (outcome, _) = supervised("ready-orphan", &policy, async |mut seen| {
        ready(seen.clone()).await;
        let start = Instant::now();
        seen.wait_for(Option::is_none).await.unwrap();
        // 200 ms until it dies. Its output stays open for half a second more, and another program could take the port.
        assert!(start.elapsed() < Duration::from_millis(550));
    });
    assert!(outcome.is_ok(), "{outcome:?}");
}

fn a_stop_closes_stdin_and_waits() {
    let (outcome, took) = supervised("serve", &quick(), ready);
    assert!(outcome.is_ok(), "{outcome:?}");
    assert!(took < Duration::from_secs(4), "it was killed: {took:?}");
}

fn a_python_that_does_not_stop_is_killed() {
    let policy = RestartPolicy {
        stop_timeout: Duration::from_millis(300),
        ..quick()
    };
    let (outcome, took) = supervised("stubborn", &policy, ready);
    assert!(outcome.is_ok(), "{outcome:?}");
    assert!(
        took >= Duration::from_millis(300) && took < Duration::from_secs(5),
        "{took:?}"
    );
}

fn a_stop_during_the_pause_ends_at_once() {
    let policy = RestartPolicy {
        first_delay: Duration::from_secs(60),
        longest_delay: Duration::from_secs(60),
        ..quick()
    };
    let (outcome, took) = supervised("crash", &policy, async |_| {
        tokio::time::sleep(Duration::from_secs(1)).await;
    });
    assert!(outcome.is_ok(), "{outcome:?}");
    assert!(took < Duration::from_secs(5), "{took:?}");
}
