//! A running MCP server and its pipes. It reads while it writes: a server that is busy writing would not read.

use std::{collections::VecDeque, io, time::Duration};

use thinkos_process::{Leftovers, TreeChild};
use thinkos_types::line::ProcessJob;
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    process::{ChildStdin, ChildStdout},
    task::JoinSet,
    time::timeout,
};

use crate::{
    lines::{Line, LineReader, MAX_LINE},
    stderr::StderrTail,
};

const CHUNK: usize = 64 * 1024;
const EXIT_WAIT: Duration = Duration::from_secs(1);
const STDERR_WAIT: Duration = Duration::from_millis(500);

pub(crate) struct Pipes {
    child: TreeChild,
    stdin: ChildStdin,
    stdout: ChildStdout,
    lines: LineReader,
    chunk: Vec<u8>,
    /// Messages that the server has not taken yet.
    queue: VecDeque<Message>,
    /// Bytes of the first of them that it has.
    written: usize,
    stderr_reader: JoinSet<()>,
}

struct Message {
    /// `None` for a notification.
    id: Option<u64>,
    line: Vec<u8>,
}

pub(crate) enum Moved {
    Out(usize),
    In(usize),
    /// The server closed a pipe, or has left.
    Closed,
}

impl Pipes {
    pub(crate) fn start(job: &ProcessJob, stderr: &StderrTail) -> io::Result<Self> {
        let mut child = TreeChild::spawn(job, Leftovers::End)?;
        let no_pipe = || io::Error::other("the program has no pipes");
        let stdin = child.stdin.take().ok_or_else(no_pipe)?;
        let stdout = child.stdout.take().ok_or_else(no_pipe)?;
        let mut stderr_reader = JoinSet::new();
        if let Some(pipe) = child.stderr.take() {
            stderr_reader.spawn(stderr.clone().drain(pipe));
        }
        Ok(Self {
            child,
            stdin,
            stdout,
            lines: LineReader::new(MAX_LINE),
            chunk: vec![0; CHUNK],
            queue: VecDeque::new(),
            written: 0,
            stderr_reader,
        })
    }

    pub(crate) fn has_exited(&mut self) -> bool {
        self.child.has_exited()
    }

    pub(crate) fn push(&mut self, id: Option<u64>, mut line: String) {
        line.push('\n');
        let line = line.into_bytes();
        self.queue.push_back(Message { id, line });
    }

    /// True when no byte of this message had left: it never will.
    pub(crate) fn withdraw(&mut self, id: u64) -> bool {
        let place = self.queue.iter().position(|message| message.id == Some(id));
        match place {
            // Half a message would be read together with the next one.
            Some(0) if self.written > 0 => false,
            Some(place) => self.queue.remove(place).is_some(),
            None => false,
        }
    }

    /// One read or write. With `waited_for`, a server whose launcher has left is heard to the end of its output.
    /// May be dropped.
    pub(crate) async fn next(&mut self, waited_for: bool) -> Moved {
        let first = self
            .queue
            .front()
            .map(|message| &message.line[self.written..]);
        tokio::select! {
            count = self.stdin.write(first.unwrap_or_default()), if first.is_some() => match count {
                Ok(count) if count > 0 => Moved::Out(count),
                _ => Moved::Closed,
            },
            count = self.stdout.read(&mut self.chunk) => match count {
                Ok(count) if count > 0 => Moved::In(count),
                _ => Moved::Closed,
            },
            _ = self.child.wait(), if !waited_for => Moved::Closed,
        }
    }

    pub(crate) fn wrote(&mut self, count: usize) {
        self.written += count;
        if self
            .queue
            .front()
            .is_some_and(|message| self.written >= message.line.len())
        {
            self.queue.pop_front();
            self.written = 0;
        }
    }

    /// The lines that are complete now.
    pub(crate) fn read(&mut self, count: usize) -> Vec<Line> {
        self.lines.push(&self.chunk[..count]);
        std::iter::from_fn(|| self.lines.next_line()).collect()
    }

    /// The last line of a server that left without a line break.
    pub(crate) fn rest(&mut self) -> Option<Line> {
        self.lines.rest()
    }

    /// Gives the server the time to say on stderr why it leaves.
    pub(crate) async fn last_words(&mut self) {
        let _ = timeout(EXIT_WAIT, self.child.wait()).await;
        let _ = timeout(STDERR_WAIT, self.stderr_reader.join_next()).await;
    }

    /// Ends the program and everything it started.
    pub(crate) async fn end(mut self) {
        if !self.child.end().await {
            tracing::warn!("a process of an MCP server is still there after the kill");
        }
    }
}
