//! Looks at the processes of the machine from outside, to check what was left behind.

use std::time::{Duration, Instant};

use sysinfo::{Pid, ProcessRefreshKind, ProcessStatus, ProcessesToUpdate, System};

/// A process id with its start time: the id alone can belong to another process a second later.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Process {
    pub pid: u32,
    started: u64,
}

fn snapshot() -> System {
    let mut system = System::new();
    system.refresh_processes_specifics(ProcessesToUpdate::All, true, ProcessRefreshKind::nothing());
    system
}

/// The running ones of `pids`.
pub fn alive(pids: &[u32]) -> Vec<Process> {
    let system = snapshot();
    pids.iter()
        .filter_map(|&pid| {
            let process = system.process(Pid::from_u32(pid))?;
            (process.status() != ProcessStatus::Zombie).then(|| Process {
                pid,
                started: process.start_time(),
            })
        })
        .collect()
}

pub fn survivors(processes: &[Process]) -> Vec<Process> {
    let pids: Vec<u32> = processes.iter().map(|process| process.pid).collect();
    let now = alive(&pids);
    now.into_iter()
        .filter(|process| processes.contains(process))
        .collect()
}

#[allow(dead_code, reason = "the tests of thinkos-hub share this file")]
pub fn kill(processes: &[Process]) {
    let system = snapshot();
    for process in survivors(processes) {
        if let Some(found) = system.process(Pid::from_u32(process.pid)) {
            found.kill();
        }
    }
}

/// Waits until none is left; gives those that are after `limit`.
pub fn gone_within(processes: &[Process], limit: Duration) -> Vec<Process> {
    let deadline = Instant::now() + limit;
    loop {
        let left = survivors(processes);
        if left.is_empty() || Instant::now() > deadline {
            return left;
        }
        std::thread::sleep(Duration::from_millis(50));
    }
}
