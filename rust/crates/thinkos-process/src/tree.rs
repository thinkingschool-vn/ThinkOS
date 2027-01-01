use std::{ffi::OsString, io, process::Stdio, sync::OnceLock};

use thinkos_types::line::ProcessJob;
use tokio::process::{ChildStderr, ChildStdin, ChildStdout, Command};

#[cfg(unix)]
use crate::unix::Tree;
#[cfg(windows)]
use crate::windows::Tree;

static GUARD: OnceLock<Vec<OsString>> = OnceLock::new();

/// The command that runs [`crate::guard::run`], for example `["/opt/thinkos/thinkos-server", "guard"]`. Needed on Unix
/// before the first program starts, not used on Windows. False when another one was set before.
pub fn set_guard(command: Vec<OsString>) -> bool {
    GUARD.set(command).is_ok()
}

/// Without a guard no program starts on Unix.
pub fn guard_is_set() -> bool {
    GUARD.get().is_some()
}

#[cfg(unix)]
pub(crate) fn guard_command() -> io::Result<&'static [OsString]> {
    GUARD
        .get()
        .map(Vec::as_slice)
        .ok_or_else(|| io::Error::other("no guard program was set"))
}

/// What happens to the processes a program leaves behind when it exits by itself. When it is stopped, or when we are
/// gone, they always go.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Leftovers {
    Keep,
    End,
}

/// A running program that owns everything it starts. Dropping it ends the whole tree.
pub struct TreeChild {
    pub stdin: Option<ChildStdin>,
    pub stdout: Option<ChildStdout>,
    pub stderr: Option<ChildStderr>,
    pid: u32,
    tree: Tree,
}

impl TreeChild {
    /// The program gets exactly the environment of the job.
    pub fn spawn(job: &ProcessJob, leftovers: Leftovers) -> io::Result<Self> {
        let mut command = Tree::command(job, leftovers)?;
        command
            .env_clear()
            .envs(job.env.iter().map(|(name, value)| (name, value)))
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        if let Some(cwd) = &job.cwd {
            command.current_dir(cwd);
        }
        Self::start(command, leftovers)
    }

    fn start(command: Command, leftovers: Leftovers) -> io::Result<Self> {
        let mut tree = Tree::start(command, leftovers)?;
        let pid = tree
            .id()
            .ok_or_else(|| io::Error::other("the program left at once"))?;
        let (stdin, stdout, stderr) = tree.pipes();
        Ok(Self {
            stdin,
            stdout,
            stderr,
            pid,
            tree,
        })
    }

    /// On Unix this is the guard, whose id is also the process group and the session of the program.
    pub fn pid(&self) -> u32 {
        self.pid
    }

    /// Waits for the program itself, not for what it left behind. `None` when a signal ended it. May be dropped and
    /// called again.
    pub async fn wait(&mut self) -> io::Result<Option<i32>> {
        self.tree.wait().await
    }

    pub fn has_exited(&mut self) -> bool {
        self.tree.has_exited()
    }

    /// Ends the whole tree. False when something is still there after the time allowed for it.
    pub async fn end(&mut self) -> bool {
        self.tree.end().await
    }

    /// The program has exited by itself: what it left behind lives on.
    pub(crate) fn release(&mut self) {
        self.tree.release();
    }
}
