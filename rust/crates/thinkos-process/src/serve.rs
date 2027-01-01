use std::{collections::VecDeque, time::Duration};

use thinkos_types::line::{FromProcess, ProcessJob, ToProcess};
use tokio::{
    io::{AsyncRead, AsyncReadExt, AsyncWriteExt},
    process::ChildStdin,
    sync::{mpsc, watch},
    task::JoinSet,
    time::{Instant, sleep},
};

use crate::{Leftovers, TreeChild, text::TextDecoder};

const CHUNK: usize = 32 * 1024;
/// How long we wait, all in all, for more output once the program is gone. Background work can hold its pipes open.
const DRAIN_LIMIT: Duration = Duration::from_secs(2);
/// More than a pipe can hold: what comes after this was not written by the program.
const DRAIN_BYTES: usize = 4 * 1024 * 1024;
/// Input that waits for the program. Above this, nothing more is taken from Python, [`ToProcess::Kill`] included.
const MAX_WAITING_INPUT: usize = 64 * 1024 * 1024;

/// Runs one program for Python. A program that cannot start gives a line on stderr and [`FromProcess::Exited`] without
/// [`FromProcess::Started`]. When `from_python` closes, the whole tree goes and nothing more is sent.
pub async fn serve(
    job: ProcessJob,
    mut from_python: mpsc::Receiver<ToProcess>,
    to_python: mpsc::Sender<FromProcess>,
) {
    let mut child = match TreeChild::spawn(&job, Leftovers::Keep) {
        Ok(child) => child,
        Err(error) => {
            let text = format!("{error}\n");
            let _ = to_python.send(FromProcess::Stderr { text }).await;
            let _ = to_python.send(FromProcess::Exited { code: None }).await;
            return;
        }
    };
    let started = FromProcess::Started { pid: child.pid() };
    if to_python.send(started).await.is_err() {
        child.end().await;
        return;
    }
    let mut pumps = Pumps::start(&mut child, &to_python);
    let mut input = Input::new(child.stdin.take());
    let end = run(&mut child, &mut input, &mut from_python, &to_python).await;
    pumps.program_left();
    let code = match end {
        End::Exited(code) => {
            // At once: whoever stops this now must not reach what the program left running.
            child.release();
            let _ = to_python.send(FromProcess::Left { code }).await;
            code
        }
        End::Killed | End::Gone => {
            if !child.end().await {
                tracing::warn!("a process is still there after the kill");
            }
            None
        }
    };
    if matches!(end, End::Gone) {
        return;
    }
    tokio::select! {
        () = pumps.finish() => {}
        () = hung_up(&mut from_python, &to_python) => return,
    }
    let _ = to_python.send(FromProcess::Exited { code }).await;
}

enum End {
    /// By itself.
    Exited(Option<i32>),
    Killed,
    /// Nobody is there any more to hear of it.
    Gone,
}

async fn run(
    child: &mut TreeChild,
    input: &mut Input,
    from_python: &mut mpsc::Receiver<ToProcess>,
    to_python: &mpsc::Sender<FromProcess>,
) -> End {
    loop {
        tokio::select! {
            // First: a program that has left by itself is not stopped any more.
            biased;
            code = child.wait() => return End::Exited(code.unwrap_or_default()),
            message = from_python.recv(), if input.has_room() => match message {
                Some(ToProcess::Stdin { text }) => input.add(text),
                Some(ToProcess::CloseStdin) => input.close(),
                Some(ToProcess::Kill) => return End::Killed,
                None => return End::Gone,
            },
            () = input.advance(), if input.has_work() => {}
            () = to_python.closed() => return End::Gone,
        }
    }
}

/// Until nobody waits for the output any more. There is nothing left to write to or to stop.
async fn hung_up(
    from_python: &mut mpsc::Receiver<ToProcess>,
    to_python: &mpsc::Sender<FromProcess>,
) {
    loop {
        tokio::select! {
            message = from_python.recv() => if message.is_none() {
                return;
            },
            () = to_python.closed() => return,
        }
    }
}

/// What the program has not read yet.
struct Input {
    stdin: Option<ChildStdin>,
    waiting: VecDeque<Vec<u8>>,
    /// Bytes in `waiting`, those already written from its first entry included.
    size: usize,
    written: usize,
    closing: bool,
}

impl Input {
    fn new(stdin: Option<ChildStdin>) -> Self {
        Self {
            stdin,
            waiting: VecDeque::new(),
            size: 0,
            written: 0,
            closing: false,
        }
    }

    fn has_room(&self) -> bool {
        self.size < MAX_WAITING_INPUT
    }

    fn has_work(&self) -> bool {
        self.stdin.is_some() && !self.waiting.is_empty()
    }

    fn add(&mut self, text: String) {
        if self.stdin.is_some() && !self.closing && !text.is_empty() {
            self.size += text.len();
            self.waiting.push_back(text.into_bytes());
        }
    }

    fn close(&mut self) {
        self.closing = true;
        if self.waiting.is_empty() {
            self.stdin = None;
        }
    }

    /// Writes once. Dropped before it is done, it has written nothing.
    async fn advance(&mut self) {
        let (Some(stdin), Some(first)) = (&mut self.stdin, self.waiting.front()) else {
            return;
        };
        match stdin.write(&first[self.written..]).await {
            Ok(count) if count > 0 => self.written += count,
            // The program closed its stdin. Its output and its exit still tell the story.
            _ => {
                self.stdin = None;
                self.waiting.clear();
                self.size = 0;
                return;
            }
        }
        if self.written == first.len() {
            self.size -= first.len();
            self.written = 0;
            self.waiting.pop_front();
        }
        if self.closing {
            self.close();
        }
    }
}

/// The readers of stdout and stderr. They stop reading while Python is slow, so the program waits instead of our memory
/// growing.
struct Pumps {
    tasks: JoinSet<()>,
    left: watch::Sender<bool>,
}

impl Pumps {
    fn start(child: &mut TreeChild, to_python: &mpsc::Sender<FromProcess>) -> Self {
        let (left, has_left) = watch::channel(false);
        let mut tasks = JoinSet::new();
        if let Some(stdout) = child.stdout.take() {
            let wrap = |text| FromProcess::Stdout { text };
            tasks.spawn(pump(stdout, wrap, to_python.clone(), has_left.clone()));
        }
        if let Some(stderr) = child.stderr.take() {
            let wrap = |text| FromProcess::Stderr { text };
            tasks.spawn(pump(stderr, wrap, to_python.clone(), has_left));
        }
        Self { tasks, left }
    }

    fn program_left(&self) {
        self.left.send_replace(true);
    }

    async fn finish(&mut self) {
        while self.tasks.join_next().await.is_some() {}
    }
}

async fn pump(
    mut pipe: impl AsyncRead + Unpin,
    wrap: impl Fn(String) -> FromProcess,
    to_python: mpsc::Sender<FromProcess>,
    mut has_left: watch::Receiver<bool>,
) {
    let mut decoder = TextDecoder::default();
    let mut chunk = vec![0; CHUNK];
    let (mut patience, mut bytes) = (DRAIN_LIMIT, DRAIN_BYTES);
    while bytes > 0 {
        // Only waiting for the pipe uses up the patience, not waiting for Python.
        let draining = has_left.borrow().then(Instant::now);
        let count = tokio::select! {
            biased;
            read = pipe.read(&mut chunk) => read.unwrap_or(0),
            () = expired(&mut has_left, patience) => 0,
        };
        if count == 0 {
            break;
        }
        if let Some(since) = draining {
            patience = patience.saturating_sub(since.elapsed());
            bytes = bytes.saturating_sub(count);
        }
        let text = decoder.push(&chunk[..count]);
        if !text.is_empty() && to_python.send(wrap(text)).await.is_err() {
            return;
        }
    }
    let rest = decoder.finish();
    if !rest.is_empty() {
        let _ = to_python.send(wrap(rest)).await;
    }
}

async fn expired(has_left: &mut watch::Receiver<bool>, patience: Duration) {
    // An error means that the whole run was dropped, and this task is about to be.
    let _ = has_left.wait_for(|left| *left).await;
    sleep(patience).await;
}
