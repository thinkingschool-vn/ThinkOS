//! The program runs under a guard (see [`crate::guard`]), which is told to stop instead of being killed: killing it
//! would leave the tree behind.

use std::{io, path::Path, time::Duration};

use rustix::process::{Pid, Signal, kill_process};
use thinkos_types::line::ProcessJob;
use tokio::{
    process::{Child, ChildStderr, ChildStdin, ChildStdout, Command},
    time::timeout,
};

use crate::{Leftovers, guard, tree::guard_command};

/// Longer than the guard takes before it gives up.
const KILL_LIMIT: Duration = Duration::from_secs(12);

pub(crate) struct Tree {
    child: Child,
}

impl Tree {
    pub(crate) fn command(job: &ProcessJob, leftovers: Leftovers) -> io::Result<Command> {
        let [guard, first @ ..] = guard_command()? else {
            return Err(io::Error::other("the guard program is empty"));
        };
        find_program(job)?;
        let mut command = Command::new(guard);
        command
            .args(first)
            .arg(guard::parent_argument(std::process::id(), leftovers))
            .arg(&job.program)
            .args(&job.args);
        Ok(command)
    }

    pub(crate) fn start(mut command: Command, _leftovers: Leftovers) -> io::Result<Self> {
        Ok(Self {
            child: command.spawn()?,
        })
    }

    pub(crate) fn id(&self) -> Option<u32> {
        self.child.id()
    }

    pub(crate) fn pipes(
        &mut self,
    ) -> (Option<ChildStdin>, Option<ChildStdout>, Option<ChildStderr>) {
        let child = &mut self.child;
        (child.stdin.take(), child.stdout.take(), child.stderr.take())
    }

    pub(crate) async fn wait(&mut self) -> io::Result<Option<i32>> {
        Ok(self.child.wait().await?.code())
    }

    pub(crate) fn has_exited(&mut self) -> bool {
        !matches!(self.child.try_wait(), Ok(None))
    }

    pub(crate) async fn end(&mut self) -> bool {
        self.tell_to_stop();
        timeout(KILL_LIMIT, self.child.wait()).await.is_ok()
    }

    /// The guard has stepped aside already.
    pub(crate) fn release(&mut self) {}

    fn tell_to_stop(&self) {
        // No id once the guard has been waited for, so this never reaches a stranger with the same number.
        let guard = self.child.id().and_then(|id| i32::try_from(id).ok());
        if let Some(pid) = guard.and_then(Pid::from_raw) {
            let _ = kill_process(pid, Signal::TERM);
        }
    }
}

impl Drop for Tree {
    fn drop(&mut self) {
        self.tell_to_stop();
    }
}

/// The guard always starts, so a program that is not there has to be noticed here.
fn find_program(job: &ProcessJob) -> io::Result<()> {
    let program = Path::new(&job.program);
    let cwd = Path::new(job.cwd.as_deref().unwrap_or("."));
    let found = if job.program.contains('/') {
        cwd.join(program).is_file()
    } else {
        let path = job.env.iter().find(|(name, _)| name == "PATH");
        path.is_some_and(|(_, path)| {
            std::env::split_paths(path).any(|folder| cwd.join(folder).join(program).is_file())
        })
    };
    if found {
        return Ok(());
    }
    let what = format!("no such program: {}", job.program);
    Err(io::Error::new(io::ErrorKind::NotFound, what))
}
