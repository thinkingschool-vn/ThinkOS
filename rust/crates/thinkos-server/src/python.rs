//! Keeps the Python side running: starts it, learns its port, starts it again after a crash, stops it.

use std::{
    ffi::OsString,
    fmt::Write as _,
    io,
    path::PathBuf,
    process::{ExitStatus, Stdio},
    sync::Arc,
    time::{Duration, Instant},
};

use thinkos_config::SettingsReader;
use thinkos_types::bridge::{ANNOUNCEMENT_PREFIX, Announcement, Hello, PROTOCOL_VERSION};
use thiserror::Error;
use tokio::{
    io::{AsyncBufReadExt, AsyncRead, AsyncReadExt, AsyncWriteExt, BufReader},
    process::{Child, ChildStdin, Command},
    sync::{mpsc, watch},
    time::timeout,
};

use crate::{line::Door, upstream::Upstream};

/// A longer line is passed on in pieces.
const MAX_LINE: u64 = 64 * 1024;
/// The exit code of a Python that may not run here, because another server uses the data folder (server_lock.py). It waited
/// for its turn and said why, so it is not started again. This server ends with the same code.
pub const NOT_ITS_TURN: u8 = 75;
/// How long the last output of a finished process may take. A process it left behind can hold the pipe open for ever.
const LAST_OUTPUT: Duration = Duration::from_millis(500);

/// How to start the Python side.
#[derive(Debug, Clone)]
pub struct PythonSide {
    pub program: PathBuf,
    pub script: PathBuf,
    pub env: Vec<(&'static str, OsString)>,
    /// Where Python may hand work over.
    pub line: Option<Door>,
}

impl PythonSide {
    /// `host` and `port` are the public address of this server. Python builds the addresses it hands to its tools from them.
    pub fn new(program: PathBuf, app_root: &std::path::Path, host: &str, port: u16) -> Self {
        Self {
            program,
            script: app_root.join("server").join("thinkos_bridge.py"),
            env: vec![
                ("JAVIS_HOST", host.into()),
                ("JAVIS_PORT", port.to_string().into()),
            ],
            line: None,
        }
    }

    fn spawn(&self) -> io::Result<Child> {
        let mut command = Command::new(&self.program);
        command
            .arg(&self.script)
            .envs(self.env.iter().map(|(name, value)| (name, value)))
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::inherit())
            .kill_on_drop(true);
        #[cfg(windows)]
        {
            /// No console window, also when this server itself has none.
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            command.creation_flags(CREATE_NO_WINDOW);
        }
        // Ctrl+C in a terminal goes to this server alone, which then ends Python through its stdin.
        #[cfg(unix)]
        command.process_group(0);
        command.spawn()
    }
}

/// When to start again, and when to stop trying.
#[derive(Debug, Clone)]
pub struct RestartPolicy {
    pub first_delay: Duration,
    pub longest_delay: Duration,
    /// This many crashes within `window` are followed by a new start. One more is the end.
    pub crashes: usize,
    pub window: Duration,
    /// How long Python may take to end by itself.
    pub stop_timeout: Duration,
    /// How long Python may take to get ready. Long: the first start on a small machine compiles everything.
    pub ready_timeout: Duration,
}

impl Default for RestartPolicy {
    fn default() -> Self {
        Self {
            first_delay: Duration::from_secs(1),
            longest_delay: Duration::from_secs(8),
            crashes: 5,
            window: Duration::from_secs(5 * 60),
            stop_timeout: Duration::from_secs(10),
            ready_timeout: Duration::from_secs(5 * 60),
        }
    }
}

impl RestartPolicy {
    fn delay(&self, crash: usize) -> Duration {
        let doublings = u32::try_from(crash.saturating_sub(1)).unwrap_or(u32::MAX);
        self.first_delay
            .saturating_mul(2_u32.saturating_pow(doublings))
            .min(self.longest_delay)
    }
}

#[derive(Debug, Error)]
pub enum PythonError {
    #[error("cannot start {program}: {source}")]
    Spawn { program: PathBuf, source: io::Error },
    #[error("no random key from the operating system: {0}")]
    Random(getrandom::Error),
    #[error("the Python side ended {0} times in a short while, giving up")]
    GaveUp(usize),
    #[error("the Python side may not use the data folder, see its line above")]
    NotItsTurn,
}

/// Runs the Python side until `stop` turns true. `current` always tells where it can be reached.
pub async fn supervise(
    python: &PythonSide,
    policy: &RestartPolicy,
    current: &watch::Sender<Option<Arc<Upstream>>>,
    mut stop: watch::Receiver<bool>,
) -> Result<(), PythonError> {
    let mut crashes: Vec<Instant> = Vec::new();
    let mut first = true;
    loop {
        let run = run_once(python, policy, current, &mut stop).await;
        retire(current);
        match run {
            Ok(Ended::Stopped) => return Ok(()),
            Ok(Ended::NotItsTurn) => return Err(PythonError::NotItsTurn),
            Ok(Ended::Crashed(reason)) => {
                tracing::error!(reason, "the Python side ended by itself");
            }
            // The first time it is a wrong path. Later the file may be missing for a moment, during an update.
            Err(error @ PythonError::Spawn { .. }) if !first => tracing::error!(%error),
            Err(error) => return Err(error),
        }
        first = false;
        let now = Instant::now();
        crashes.retain(|crash| now.duration_since(*crash) < policy.window);
        crashes.push(now);
        if crashes.len() > policy.crashes {
            return Err(PythonError::GaveUp(crashes.len()));
        }
        let delay = policy.delay(crashes.len());
        tracing::info!(?delay, "starting the Python side again");
        tokio::select! {
            () = tokio::time::sleep(delay) => {}
            () = stopped(&mut stop) => return Ok(()),
        }
    }
}

/// Nothing goes to this run of Python any more.
fn retire(current: &watch::Sender<Option<Arc<Upstream>>>) {
    if let Some(upstream) = current.send_replace(None) {
        upstream.retire();
    }
}

enum Ended {
    Stopped,
    NotItsTurn,
    Crashed(String),
}

async fn run_once(
    python: &PythonSide,
    policy: &RestartPolicy,
    current: &watch::Sender<Option<Arc<Upstream>>>,
    stop: &mut watch::Receiver<bool>,
) -> Result<Ended, PythonError> {
    if *stop.borrow() {
        return Ok(Ended::Stopped);
    }
    let key = new_key()?;
    let mut child = python.spawn().map_err(|source| PythonError::Spawn {
        program: python.program.clone(),
        source,
    })?;
    let stdin = child.stdin.take();
    let (announce, mut announced) = mpsc::channel(4);
    let output = child
        .stdout
        .take()
        .map(|stdout| tokio::spawn(pass_output(stdout, tokio::io::stdout(), announce)));
    // Kept open for as long as Python should run: its end is the signal to stop.
    if let Some(line) = &python.line {
        line.open(&key);
    }
    let line_port = python.line.as_ref().map(|line| line.port);
    let stdin = greet(stdin, &key, line_port).await;

    let mut run = Run { key, port: None };
    let ready_by = tokio::time::Instant::now() + policy.ready_timeout;
    let ended = loop {
        tokio::select! {
            status = child.wait() => break ended_by_itself(status),
            () = tokio::time::sleep_until(ready_by), if current.borrow().is_none() => {
                kill(&mut child).await;
                break Ended::Crashed("it did not get ready in time".into());
            }
            () = stopped(stop) => {
                // From here on nothing goes to a port that Python is about to give up.
                retire(current);
                drop(stdin);
                stop_child(&mut child, policy.stop_timeout).await;
                break Ended::Stopped;
            }
            Some(announcement) = announced.recv() => {
                let state_dir = announcement.state_dir.clone();
                match run.hear(announcement) {
                    Ok(None) => {}
                    Ok(Some(upstream)) => {
                        if let (Some(line), Some(state_dir)) = (&python.line, state_dir) {
                            line.ready(state_dir.as_ref());
                        }
                        current.send_replace(Some(Arc::new(upstream)));
                        tracing::info!("the Python side is ready");
                    }
                    Err(reason) => {
                        kill(&mut child).await;
                        break Ended::Crashed(reason.into());
                    }
                }
            }
        }
    };
    // Before the wait below: another program could take the port, and must not be sent the key.
    retire(current);
    if let Some(line) = &python.line {
        line.close();
    }
    if let Some(mut output) = output
        && timeout(LAST_OUTPUT, &mut output).await.is_err()
    {
        output.abort();
    }
    Ok(ended)
}

/// What is known about the current run.
struct Run {
    key: String,
    port: Option<u16>,
}

impl Run {
    /// Returns the way to Python once it is ready.
    fn hear(&mut self, announcement: Announcement) -> Result<Option<Upstream>, &'static str> {
        if announcement.v != PROTOCOL_VERSION {
            return Err("it speaks another version of the bridge protocol");
        }
        // The first one counts: it is printed before any other code runs in that process.
        self.port = self.port.or(announcement.port);
        if !announcement.ready {
            return Ok(None);
        }
        let (Some(port), Some(state_dir)) = (self.port, announcement.state_dir) else {
            return Err("it was ready without a port or a state folder");
        };
        Upstream::new(port, &self.key, SettingsReader::new(state_dir))
            .map(Some)
            .map_err(|_| "its key does not fit in a header")
    }
}

fn new_key() -> Result<String, PythonError> {
    let mut bytes = [0_u8; 32];
    getrandom::fill(&mut bytes).map_err(PythonError::Random)?;
    Ok(bytes.iter().fold(String::new(), |mut hex, byte| {
        // Writing to a String cannot fail.
        let _ = write!(hex, "{byte:02x}");
        hex
    }))
}

/// Sends the key. A process that ended already is noticed by whoever waits for it.
async fn greet(stdin: Option<ChildStdin>, key: &str, line_port: Option<u16>) -> Option<ChildStdin> {
    let mut stdin = stdin?;
    let hello = Hello {
        v: PROTOCOL_VERSION,
        key: key.to_owned(),
        line_port,
    };
    let line = serde_json::to_string(&hello).ok()? + "\n";
    let sent = async {
        stdin.write_all(line.as_bytes()).await?;
        stdin.flush().await
    };
    if let Err(error) = sent.await {
        tracing::debug!(%error, "the Python side did not take its key");
    }
    Some(stdin)
}

/// Completes when the server has to stop.
pub(crate) async fn stopped(stop: &mut watch::Receiver<bool>) {
    // An error means that the sender is gone: nobody is left to ask for more work.
    let _ = stop.wait_for(|stop| *stop).await;
}

async fn stop_child(child: &mut Child, patience: Duration) {
    if timeout(patience, child.wait()).await.is_err() {
        tracing::warn!("the Python side did not end in time");
        kill(child).await;
    }
}

async fn kill(child: &mut Child) {
    if let Err(error) = child.kill().await {
        tracing::error!(%error, "cannot end the Python side");
    }
}

fn ended_by_itself(status: io::Result<ExitStatus>) -> Ended {
    match status {
        Ok(status) if status.code() == Some(NOT_ITS_TURN.into()) => Ended::NotItsTurn,
        Ok(status) => Ended::Crashed(status.to_string()),
        Err(error) => Ended::Crashed(error.to_string()),
    }
}

/// Copies `from` to `to`, except for the announcements up to the one that says ready. Later ones could come from any code
/// in that process, and must not send requests with their key to another port.
async fn pass_output(
    from: impl AsyncRead + Unpin,
    mut to: impl tokio::io::AsyncWrite + Unpin,
    announce: mpsc::Sender<Announcement>,
) {
    let mut from = BufReader::new(from);
    let mut line = Vec::new();
    let (mut at_line_start, mut ready) = (true, false);
    loop {
        line.clear();
        match (&mut from)
            .take(MAX_LINE)
            .read_until(b'\n', &mut line)
            .await
        {
            Ok(0) | Err(_) => return,
            Ok(_) => {}
        }
        let announcement = if at_line_start && !ready {
            parse_announcement(&line)
        } else {
            None
        };
        at_line_start = line.ends_with(b"\n");
        if let Some(announcement) = announcement {
            ready = announcement.ready;
            // The receiver lives as long as the process is wanted.
            let _ = announce.send(announcement).await;
            continue;
        }
        // Without a reader of our own output, Python must still be able to write.
        let _ = to.write_all(&line).await;
        let _ = to.flush().await;
    }
}

fn parse_announcement(line: &[u8]) -> Option<Announcement> {
    let json = line.strip_prefix(ANNOUNCEMENT_PREFIX.as_bytes())?;
    let parsed = serde_json::from_slice(json);
    if parsed.is_err() {
        tracing::warn!("the Python side sent an announcement that is not valid");
    }
    parsed.ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[derive(Default)]
    struct Closing(std::sync::Mutex<Option<std::sync::mpsc::Sender<()>>>);

    impl crate::reads::Worker for Closing {
        fn work(
            &self,
            _: &thinkos_types::plan::Plan,
            _: &thinkos_types::plan::Cancel,
        ) -> Result<crate::reads::Answer, crate::reads::WorkError> {
            Err(crate::reads::WorkError::Closed)
        }

        fn close(&self) {
            self.0.lock().unwrap().take().unwrap().send(()).unwrap();
        }
    }

    #[tokio::test]
    async fn the_end_of_a_run_closes_its_databases_even_while_a_request_goes_on() {
        let (closed, closing) = std::sync::mpsc::channel();
        let worker = Closing(std::sync::Mutex::new(Some(closed)));
        let upstream = Upstream::new(1, "00", SettingsReader::new("/d")).unwrap();
        let upstream = Arc::new(upstream.with_worker(Arc::new(worker)));
        let (current, seen) = watch::channel(Some(Arc::clone(&upstream)));
        retire(&current);
        // The second end of the same run changes nothing.
        retire(&current);
        assert!(seen.borrow().is_none());
        let patience = Duration::from_secs(10);
        let heard = tokio::task::spawn_blocking(move || closing.recv_timeout(patience));
        assert_eq!(heard.await.unwrap(), Ok(()));
        drop(upstream);
    }

    #[test]
    fn delays_double_up_to_the_longest() {
        let policy = RestartPolicy::default();
        let seconds: Vec<_> = (1..=5).map(|n| policy.delay(n).as_secs()).collect();
        assert_eq!(seconds, [1, 2, 4, 8, 8]);
        assert_eq!(policy.delay(usize::MAX).as_secs(), 8);
    }

    #[test]
    fn every_key_is_new_and_is_64_hex_digits() {
        let (one, two) = (new_key().unwrap(), new_key().unwrap());
        assert_ne!(one, two);
        assert_eq!(one.len(), 64);
        assert!(one.bytes().all(|byte| byte.is_ascii_hexdigit()));
    }

    async fn passed(output: &[u8]) -> (Vec<u8>, Vec<Announcement>) {
        let (announce, mut announced) = mpsc::channel(8);
        let mut copy = Vec::new();
        pass_output(output, &mut copy, announce).await;
        let mut heard = Vec::new();
        while let Some(announcement) = announced.recv().await {
            heard.push(announcement);
        }
        (copy, heard)
    }

    #[tokio::test]
    async fn announcements_are_taken_out_and_the_rest_is_copied() {
        let (copy, heard) = passed(
            b"hello \xff\nTHINKOS-BRIDGE {\"v\":1,\"port\":5}\r\nno THINKOS-BRIDGE {\"v\":1}\n\
              THINKOS-BRIDGE {\"v\":1,\"ready\":true,\"state_dir\":\"/d\"}\nlast",
        )
        .await;
        assert_eq!(copy, b"hello \xff\nno THINKOS-BRIDGE {\"v\":1}\nlast");
        assert_eq!(heard.len(), 2);
        assert_eq!(heard[0].port, Some(5));
        assert!(heard[1].ready);
    }

    #[tokio::test]
    async fn an_announcement_after_ready_is_ordinary_output() {
        let late = b"THINKOS-BRIDGE {\"v\":1,\"port\":6,\"ready\":true,\"state_dir\":\"/e\"}\n";
        let first = b"THINKOS-BRIDGE {\"v\":1,\"port\":5,\"ready\":true,\"state_dir\":\"/d\"}\n";
        let (copy, heard) = passed(&[first.as_slice(), late].concat()).await;
        assert_eq!(copy, late);
        assert_eq!(heard.len(), 1);
    }

    #[tokio::test]
    async fn a_line_without_an_end_does_not_pile_up() {
        let long = vec![b'x'; 200_000];
        let (copy, _) = passed(&long).await;
        assert_eq!(copy, long);
    }

    #[test]
    fn the_first_port_counts() {
        let mut run = Run {
            key: "00".into(),
            port: None,
        };
        let say = |port, ready| Announcement {
            v: 1,
            port,
            ready,
            state_dir: ready.then(|| "/d".into()),
        };
        assert!(run.hear(say(Some(5), false)).unwrap().is_none());
        assert!(run.hear(say(Some(6), false)).unwrap().is_none());
        assert_eq!(run.port, Some(5));
        assert!(run.hear(say(None, true)).unwrap().is_some());
    }

    #[test]
    fn an_announcement_that_does_not_fit_is_refused() {
        let hear = |announcement| {
            Run {
                key: "00".into(),
                port: None,
            }
            .hear(announcement)
        };
        let other_version = Announcement {
            v: 2,
            port: Some(5),
            ..Announcement::default()
        };
        assert!(hear(other_version).is_err());
        let no_port = Announcement {
            v: 1,
            ready: true,
            state_dir: Some("/d".into()),
            ..Announcement::default()
        };
        assert!(hear(no_port).is_err());
    }
}
