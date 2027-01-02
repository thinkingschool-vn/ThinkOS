//! How many files and sockets this process may have open.

use crate::limits::WANTED_FILES;

/// Lifts the limit on open files as `server/fd_limit.py` does, and returns the one in force. Services often start with 256
/// or 1024, and the limit that only an administrator can pass is far higher.
#[cfg(unix)]
pub fn raise_open_files() -> usize {
    use rustix::process::{Resource, Rlimit, getrlimit, setrlimit};

    let now = getrlimit(Resource::Nofile);
    // No limit at all reads as `None`.
    let open = |limit: Option<u64>| {
        let limit = limit.and_then(|limit| usize::try_from(limit).ok());
        limit.unwrap_or(WANTED_FILES).min(WANTED_FILES)
    };
    let (current, most) = (open(now.current), open(now.maximum));
    // macOS refuses more than it gives to one process: then a smaller step.
    for wanted in [most, 4096, 2048, 1024] {
        if wanted <= current {
            break;
        }
        let raised = Rlimit {
            current: Some(wanted as u64),
            maximum: now.maximum,
        };
        if setrlimit(Resource::Nofile, raised).is_ok() {
            tracing::info!(
                from = current,
                to = wanted,
                "raised the limit on open files"
            );
            return wanted;
        }
    }
    current
}

/// Windows has no such limit.
#[cfg(not(unix))]
pub fn raise_open_files() -> usize {
    WANTED_FILES
}
