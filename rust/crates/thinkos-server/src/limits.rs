//! How much callers may use, and for how long. The table in `rust/README.md` explains the numbers.

use std::time::Duration;

/// Open files that are wanted: as `server/fd_limit.py`.
pub const WANTED_FILES: usize = 8192;
/// Open files that are kept for everything that is not a caller: databases, pipes of tools, connections to providers.
const OTHER_FILES: usize = 512;

#[derive(Debug, Clone, Copy)]
pub struct Limits {
    /// For the head of a request to arrive. An unused connection ends after this time too.
    pub head_time: Duration,
    /// The same, once half of all connections are taken.
    pub head_time_when_crowded: Duration,
    pub head_size: usize,
    /// Connections of callers: in all, from one address, from one IPv6 /48, and from one address near this machine,
    /// which can be a proxy, a tunnel or the gateway of a container. A proxy that is known by name has no limit.
    pub connections: usize,
    pub connections_of_one: usize,
    pub connections_of_network: usize,
    pub connections_of_near: usize,
    /// Requests that are running, in the same way, where a proxy tells its visitors apart. Half of them may still be
    /// uploading.
    pub requests: usize,
    pub requests_of_one: usize,
    pub requests_of_network: usize,
    pub requests_of_near: usize,
    /// Open WebSockets, in the same way.
    pub websockets: usize,
    pub websockets_of_one: usize,
    pub websockets_of_network: usize,
    pub websockets_of_near: usize,
    /// How long a caller may pause while it sends a body, once half of the places are taken, of all or of those for its
    /// own address or network.
    pub upload_pause: Duration,
    /// The same while an answer waits to be taken. Time without anything to send does not count.
    pub answer_pause: Duration,
    /// How long a caller may pause in any case.
    pub longest_pause: Duration,
    /// How often to look whether a caller is still there that sent more than was asked for.
    pub look_after: Duration,
    /// How long a complete request stays on its way to Python after its caller has left.
    pub delivery: Duration,
}

impl Limits {
    /// For a process that may have `files` open. Each caller can need two: its own connection and one to Python.
    pub fn for_open_files(files: usize) -> Self {
        let connections = (files - OTHER_FILES.min(files / 2)) / 2;
        let most = |all: usize| all * 3 / 4;
        // The rest of the connections stays free for pages.
        let websockets = connections.div_ceil(2);
        // A request keeps its place, and its connection to Python, for a while after its caller has left. So those count apart
        // from the connections of callers.
        let requests = (connections.div_ceil(2) + OTHER_FILES / 4).clamp(1, 2048.min(connections));
        Self {
            head_time: Duration::from_secs(30),
            head_time_when_crowded: Duration::from_secs(5),
            head_size: 64 * 1024,
            connections,
            connections_of_one: connections / 4,
            connections_of_network: connections / 2,
            connections_of_near: most(connections),
            requests,
            requests_of_one: 256.min(requests.div_ceil(4)),
            requests_of_network: requests / 2,
            requests_of_near: most(requests),
            websockets,
            websockets_of_one: 1024.min(most(websockets)),
            websockets_of_network: most(websockets),
            websockets_of_near: most(websockets),
            upload_pause: Duration::from_secs(120),
            answer_pause: Duration::from_secs(300),
            longest_pause: Duration::from_secs(60 * 60),
            look_after: Duration::from_secs(1),
            delivery: Duration::from_secs(3),
        }
    }
}

impl Default for Limits {
    fn default() -> Self {
        Self::for_open_files(WANTED_FILES)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn callers_never_take_all_open_files() {
        for files in [64, 256, 1024, 4096, WANTED_FILES] {
            let limits = Limits::for_open_files(files);
            let to_python = limits.requests + limits.websockets;
            assert!(
                files < 1024 || limits.connections + to_python < files,
                "{files}"
            );
            assert!(limits.requests_of_one > 0, "{files}");
            assert!(limits.connections * 2 < files, "{files}");
            assert!(limits.connections_of_one > 0, "{files}");
            assert!(limits.connections_of_near < limits.connections, "{files}");
            assert!(limits.websockets < limits.connections, "{files}");
            assert!(limits.websockets_of_near < limits.websockets, "{files}");
            assert!(limits.websockets_of_one > 0, "{files}");
        }
        let usual = Limits::default();
        assert!(usual.connections > usual.requests);
        assert_eq!((usual.requests, usual.requests_of_one), (2048, 256));
        assert!(usual.connections_of_one > usual.requests_of_one);
        assert_eq!(usual.websockets_of_one, 1024);
        // Some providers share one /48 among their customers. Together they still leave half to others.
        assert_eq!(usual.requests_of_network, usual.requests / 2);
        // Docker Desktop shows everybody as one address near this machine: that has to do for an office.
        assert!(usual.requests_of_near < usual.requests);
        assert!(usual.requests_of_near >= 4 * usual.requests_of_one);
    }
}
