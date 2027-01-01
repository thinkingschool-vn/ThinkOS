//! Stands between the server and a program on Unix. `claude` runs every shell command in a session of its own, so no
//! process group holds the whole tree. As a child subreaper the guard inherits whatever loses its parent, and takes the
//! tree down when it is told to and when the server is gone; an engine is asked to end first. When the program exits by
//! itself the guard steps aside: background work that a turn started may live on.
//!
//! Without a subreaper (macOS) a process that left its parent is not found again.

use std::{ffi::OsString, io, pin::pin, process::Command, time::Duration};

use rustix::{
    io::Errno,
    process::{self, Pid, Signal, WaitOptions},
};
use sysinfo::{ProcessRefreshKind, ProcessesToUpdate, System};
use tokio::{
    signal::unix::{SignalKind, signal},
    time::{Instant, interval, sleep, timeout},
};

use crate::Leftovers;

const PARENT_CHECK: Duration = Duration::from_millis(250);
/// A server that dies, or drops a run, closes the input of the program first, and the program may leave before we hear
/// of the reason. So its end counts as its own only when nothing else shows up in this time.
const SETTLE: Duration = Duration::from_millis(100);
/// What an engine gets between being asked to end and being killed: it may be writing its sign-in file.
const GRACE: Duration = Duration::from_secs(2);
const SWEEP_LIMIT: Duration = Duration::from_secs(8);
/// Behind the parent's id: end what the program leaves behind, too.
const END_LEFTOVERS: &str = ":all";

pub(crate) fn parent_argument(parent: u32, leftovers: Leftovers) -> String {
    match leftovers {
        Leftovers::Keep => parent.to_string(),
        Leftovers::End => format!("{parent}{END_LEFTOVERS}"),
    }
}

/// How the program ended.
#[derive(Debug, Clone, Copy)]
enum End {
    Code(i32),
    Signal,
}

/// Runs `args` (`PARENT_PID PROGRAM ARGS...`, as [`crate::TreeChild`] passes them) and gives the exit code to leave
/// with. Must be called in a process of its own.
pub async fn run(args: &[OsString]) -> io::Result<i32> {
    let [parent, program, args @ ..] = args else {
        return Err(io::Error::other("PARENT_PID PROGRAM ARGS..."));
    };
    let (parent, leftovers) = read_parent(parent)?;
    let mut stop = signal(SignalKind::terminate())?;
    let mut hung_up = signal(SignalKind::hangup())?;
    let mut interrupted = signal(SignalKind::interrupt())?;
    let mut child_left = signal(SignalKind::child())?;
    // Away from the terminal of the server. Fails when the guard leads a group already, which does as well.
    let _ = process::setsid();
    #[cfg(target_os = "linux")]
    process::set_child_subreaper(Some(process::getpid()))?;

    let has_parent = || process::getppid().is_some_and(|pid| pid.as_raw_nonzero().get() == parent);
    // The server may have died before the line above; nothing would ever tell us.
    if !has_parent() {
        return Ok(1);
    }
    let program = Pid::from_child(&Command::new(program).args(args).spawn()?);
    let mut check = interval(PARENT_CHECK);
    let mut end = None;
    let mut settled = pin!(sleep(Duration::ZERO));
    let by_itself = loop {
        tokio::select! {
            _ = child_left.recv() => if end.is_none() {
                end = reap(program);
                settled.as_mut().reset(Instant::now() + SETTLE);
            },
            () = &mut settled, if end.is_some() => break has_parent(),
            _ = stop.recv() => break false,
            _ = hung_up.recv() => break false,
            _ = interrupted.recv() => break false,
            _ = check.tick() => if !has_parent() { break false },
        }
    };
    if !by_itself && end.is_none() && leftovers == Leftovers::Keep {
        let _ = process::kill_process(program, Signal::TERM);
        let ended = async {
            while end.is_none() && child_left.recv().await.is_some() {
                end = reap(program);
            }
        };
        let _ = timeout(GRACE, ended).await;
    }
    if !by_itself || leftovers == Leftovers::End {
        sweep().await;
    }
    leave(end)
}

fn read_parent(text: &OsString) -> io::Result<(i32, Leftovers)> {
    let text = text.to_str().unwrap_or_default();
    let (number, leftovers) = match text.strip_suffix(END_LEFTOVERS) {
        Some(number) => (number, Leftovers::End),
        None => (text, Leftovers::Keep),
    };
    let number = number
        .parse()
        .map_err(|_| io::Error::other("the parent pid is not a number"))?;
    Ok((number, leftovers))
}

/// A program that a signal ended has no exit code, and neither has its guard.
fn leave(end: Option<End>) -> io::Result<i32> {
    match end {
        Some(End::Code(code)) => Ok(code),
        Some(End::Signal) => {
            process::kill_process(process::getpid(), Signal::KILL)?;
            Ok(1)
        }
        None => Ok(1),
    }
}

/// Collects everything that has ended; gives the program's own end when it is among them.
fn reap(program: Pid) -> Option<End> {
    let mut end = None;
    // `wait`, not `waitpid(None)`: that one only waits for our own process group.
    while let Ok(Some((pid, status))) = process::wait(WaitOptions::NOHANG) {
        if pid == program {
            end = Some(status.exit_status().map_or(End::Signal, End::Code));
        }
    }
    end
}

/// Kills until no child is left. A killed parent hands its children to us, so each round reaches one level deeper.
async fn sweep() {
    let deadline = Instant::now() + SWEEP_LIMIT;
    while Instant::now() < deadline {
        for pid in descendants() {
            let _ = process::kill_process(pid, Signal::KILL);
        }
        while let Ok(Some(_)) = process::wait(WaitOptions::NOHANG) {}
        if matches!(process::wait(WaitOptions::NOHANG), Err(Errno::CHILD)) {
            return;
        }
        sleep(Duration::from_millis(5)).await;
    }
}

/// Everything below this process, parents first.
fn descendants() -> Vec<Pid> {
    let mut system = System::new();
    system.refresh_processes_specifics(ProcessesToUpdate::All, true, ProcessRefreshKind::nothing());
    let mut found = vec![sysinfo::Pid::from_u32(std::process::id())];
    let mut next = 0;
    while let Some(&parent) = found.get(next) {
        next += 1;
        let children = system
            .processes()
            .values()
            // Threads are listed too on Linux.
            .filter(|child| child.parent() == Some(parent) && child.thread_kind().is_none())
            .map(sysinfo::Process::pid)
            .filter(|pid| !found.contains(pid))
            .collect::<Vec<_>>();
        found.extend(children);
    }
    found
        .iter()
        .skip(1)
        .filter_map(|pid| Pid::from_raw(i32::try_from(pid.as_u32()).ok()?))
        .collect()
}
