//! A Job Object holds the tree and dies with this process. process-wrap creates the program suspended, so it cannot
//! start a child outside the job.

use std::{io, os::windows::io::AsRawHandle, sync::Arc, time::Duration};

use process_wrap::tokio::{ChildWrapper, CommandWrap, CommandWrapper, CreationFlags, JobObject};
use thinkos_types::line::ProcessJob;
use tokio::{
    process::{ChildStderr, ChildStdin, ChildStdout, Command},
    time::timeout,
};
use win32job::{ExtendedLimitInfo, Job};

use crate::Leftovers;

const CREATE_NO_WINDOW: u32 = 0x0800_0000;
const KILL_LIMIT: Duration = Duration::from_secs(10);

/// A second job around the one of process-wrap, because "kill on close" must be taken back when the program exits by
/// itself. It is assigned while the program is still suspended.
#[derive(Debug)]
struct Lifeline(Arc<Job>);

impl CommandWrapper for Lifeline {
    fn wrap_child(
        &mut self,
        mut child: Box<dyn ChildWrapper>,
        _core: &CommandWrap,
    ) -> io::Result<Box<dyn ChildWrapper>> {
        let assigned = child
            .process_handle()
            .ok_or_else(|| io::Error::other("the program has no handle"))
            .and_then(|handle| {
                self.0
                    .assign_process(handle.as_raw_handle() as isize)
                    .map_err(io::Error::other)
            });
        match assigned {
            Ok(()) => Ok(child),
            Err(error) => {
                let _ = child.start_kill();
                Err(error)
            }
        }
    }
}

pub(crate) struct Tree {
    child: Box<dyn ChildWrapper>,
    lifeline: Arc<Job>,
    ended: bool,
}

impl Tree {
    pub(crate) fn command(job: &ProcessJob, _leftovers: Leftovers) -> io::Result<Command> {
        let mut command = Command::new(&job.program);
        command.args(&job.args);
        Ok(command)
    }

    pub(crate) fn start(command: Command, _leftovers: Leftovers) -> io::Result<Self> {
        let mut limits = ExtendedLimitInfo::new();
        limits.limit_kill_on_job_close();
        let lifeline = Job::create_with_limit_info(&limits).map_err(io::Error::other)?;
        let lifeline = Arc::new(lifeline);
        let child = CommandWrap::from(command)
            .wrap(CreationFlags(CREATE_NO_WINDOW))
            .wrap(Lifeline(lifeline.clone()))
            .wrap(JobObject)
            .spawn()?;
        Ok(Self {
            child,
            lifeline,
            ended: false,
        })
    }

    pub(crate) fn id(&self) -> Option<u32> {
        self.child.id()
    }

    pub(crate) fn pipes(
        &mut self,
    ) -> (Option<ChildStdin>, Option<ChildStdout>, Option<ChildStderr>) {
        let child = &mut self.child;
        (
            child.stdin().take(),
            child.stdout().take(),
            child.stderr().take(),
        )
    }

    pub(crate) async fn wait(&mut self) -> io::Result<Option<i32>> {
        let status = self.child.inner_mut().wait().await?;
        Ok(status.code())
    }

    pub(crate) fn has_exited(&mut self) -> bool {
        !matches!(self.child.inner_mut().try_wait(), Ok(None))
    }

    pub(crate) async fn end(&mut self) -> bool {
        if !self.ended {
            // Fails when everything has left already.
            let _ = self.child.start_kill();
            self.ended = matches!(timeout(KILL_LIMIT, self.child.wait()).await, Ok(Ok(_)));
        }
        self.ended
    }

    pub(crate) fn release(&mut self) {
        if let Err(error) = self
            .lifeline
            .set_extended_limit_info(&ExtendedLimitInfo::new())
        {
            tracing::warn!(%error, "what the program left running will end with it");
        }
    }
}
