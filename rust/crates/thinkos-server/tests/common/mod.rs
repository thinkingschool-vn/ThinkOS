//! A running server between a caller and a fake Python side. Both ends are raw sockets that the test drives by hand, so
//! that every byte on the wire can be checked.
#![allow(
    dead_code,
    clippy::unwrap_used,
    reason = "test helpers, and no test file uses all of them"
)]

use std::{net::SocketAddr, sync::Arc, time::Duration};

use thinkos_config::SettingsReader;
use thinkos_server::{App, Upstream, reads::Worker, serve_with};
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::{TcpListener, TcpSocket, TcpStream},
    sync::{oneshot, watch},
    task::JoinHandle,
    time::timeout,
};

pub const KEY: &str = "00112233445566778899aabbccddeeff";
/// Far more than anything here needs, so that a hang fails instead of blocking for ever.
pub const PATIENCE: Duration = Duration::from_secs(10);
/// Long enough to be sure that something does not happen.
pub const QUIET: Duration = Duration::from_millis(200);

pub struct Rig {
    pub address: SocketAddr,
    python: TcpListener,
    pub server: JoinHandle<()>,
    pub stop: Option<oneshot::Sender<()>>,
    pub upstream: watch::Sender<Option<Arc<Upstream>>>,
}

impl Rig {
    pub async fn new() -> Self {
        Self::with(|app| app, Duration::from_secs(30)).await
    }

    pub async fn with(change: impl FnOnce(App) -> App, header_read_timeout: Duration) -> Self {
        Self::build(change, |upstream| upstream, header_read_timeout).await
    }

    /// A server whose reads are over after `longest`.
    pub async fn with_worker_for(worker: Arc<dyn Worker>, longest: Duration) -> Self {
        let patience = Duration::from_secs(30);
        let change = |app: App| app.with_longest_read(longest);
        Self::build(change, |upstream| upstream.with_worker(worker), patience).await
    }

    /// Puts another run of Python, with another key, in the place of this one. It listens on the same port.
    pub fn restart_python(&self, key: &str) {
        let port = self.python.local_addr().unwrap().port();
        let settings = SettingsReader::new("no-such-folder");
        let ready = Arc::new(Upstream::new(port, key, settings).unwrap());
        self.upstream.send_replace(Some(ready));
    }

    /// `worker` does what the plans of Python ask for.
    pub async fn with_worker(worker: Arc<dyn Worker>) -> Self {
        let patience = Duration::from_secs(30);
        Self::build(|app| app, |upstream| upstream.with_worker(worker), patience).await
    }

    async fn build(
        change: impl FnOnce(App) -> App,
        change_upstream: impl FnOnce(Upstream) -> Upstream,
        header_read_timeout: Duration,
    ) -> Self {
        let python = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let port = python.local_addr().unwrap().port();
        let settings = SettingsReader::new("no-such-folder");
        let ready = Arc::new(change_upstream(Upstream::new(port, KEY, settings).unwrap()));
        let (upstream, current) = watch::channel(Some(ready));
        let app = change(App::new(current, "no-such-folder"));
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        let (stop, stopped) = oneshot::channel::<()>();
        let server = tokio::spawn(async move {
            serve_with(listener, app, header_read_timeout, async {
                stopped.await.ok();
            })
            .await
            .unwrap();
        });
        Self {
            address,
            python,
            server,
            stop: Some(stop),
            upstream,
        }
    }

    /// Connects as a caller and sends `bytes`.
    pub async fn call(&self, bytes: impl AsRef<[u8]>) -> Peer {
        let mut peer = Peer::new(TcpStream::connect(self.address).await.unwrap());
        peer.send(bytes).await;
        peer
    }

    /// [`Rig::call`] from another loopback address. macOS has only 127.0.0.1.
    pub async fn call_from(&self, source: [u8; 4], bytes: impl AsRef<[u8]>) -> Peer {
        let socket = TcpSocket::new_v4().unwrap();
        socket.bind(SocketAddr::from((source, 0))).unwrap();
        let mut peer = Peer::new(socket.connect(self.address).await.unwrap());
        peer.send(bytes).await;
        peer
    }

    /// The next connection the server opens to Python.
    pub async fn accept(&self) -> Peer {
        let (stream, _) = timeout(PATIENCE, self.python.accept())
            .await
            .expect("the server opened no connection to Python")
            .unwrap();
        Peer::new(stream)
    }

    pub async fn expect_no_connection(&self) {
        let accepted = timeout(QUIET, self.python.accept()).await;
        assert!(accepted.is_err(), "the server connected to Python");
    }
}

/// One end of a connection.
pub struct Peer {
    pub stream: TcpStream,
    unread: Vec<u8>,
}

impl Peer {
    fn new(stream: TcpStream) -> Self {
        stream.set_nodelay(true).unwrap();
        Self {
            stream,
            unread: Vec::new(),
        }
    }

    pub async fn send(&mut self, bytes: impl AsRef<[u8]>) {
        self.stream.write_all(bytes.as_ref()).await.unwrap();
    }

    /// A 200 with a declared length.
    pub async fn answer(&mut self, body: &str) {
        let length = body.len();
        self.send(format!(
            "HTTP/1.1 200 OK\r\ncontent-length: {length}\r\n\r\n{body}"
        ))
        .await;
    }

    pub async fn read_head(&mut self) -> Head {
        loop {
            if let Some(end) = find(&self.unread, b"\r\n\r\n") {
                let rest = self.unread.split_off(end + 4);
                return Head::parse(&std::mem::replace(&mut self.unread, rest));
            }
            assert!(self.fill().await > 0, "closed before the end of the head");
        }
    }

    pub async fn read(&mut self, length: usize) -> Vec<u8> {
        while self.unread.len() < length {
            assert!(self.fill().await > 0, "closed too early");
        }
        let rest = self.unread.split_off(length);
        std::mem::replace(&mut self.unread, rest)
    }

    pub async fn read_until(&mut self, end: &[u8]) -> Vec<u8> {
        loop {
            if let Some(start) = find(&self.unread, end) {
                return self.read(start + end.len()).await;
            }
            assert!(self.fill().await > 0, "closed too early");
        }
    }

    /// Everything up to the end of the connection, clean or not.
    pub async fn read_to_end(&mut self) -> Vec<u8> {
        while self.fill().await > 0 {}
        std::mem::take(&mut self.unread)
    }

    pub async fn expect_silence(&mut self) {
        assert_eq!(self.unread, b"", "unexpected bytes");
        let read = timeout(QUIET, self.stream.read_buf(&mut self.unread)).await;
        assert!(read.is_err(), "unexpected bytes or end: {:?}", self.unread);
    }

    /// Closes at once, with a reset instead of an orderly end.
    pub fn reset(self) {
        self.stream.set_zero_linger().unwrap();
    }

    async fn fill(&mut self) -> usize {
        timeout(PATIENCE, self.stream.read_buf(&mut self.unread))
            .await
            .expect("nothing arrived in time")
            .unwrap_or(0)
    }
}

fn find(haystack: &[u8], needle: &[u8]) -> Option<usize> {
    haystack
        .windows(needle.len())
        .position(|window| window == needle)
}

/// The first line and the headers of a message, as sent.
#[derive(Debug, Clone)]
pub struct Head {
    pub first: String,
    pub headers: Vec<(String, Vec<u8>)>,
}

impl Head {
    fn parse(bytes: &[u8]) -> Self {
        let mut lines = bytes.split(|byte| *byte == b'\n').map(|line| {
            line.strip_suffix(b"\r")
                .expect("a line without a carriage return")
        });
        let first = String::from_utf8(lines.next().unwrap().to_vec()).unwrap();
        let headers = lines
            .take_while(|line| !line.is_empty())
            .map(|line| {
                let colon = find(line, b":").unwrap();
                let name = String::from_utf8(line[..colon].to_vec()).unwrap();
                (name, line[colon + 1..].trim_ascii().to_vec())
            })
            .collect();
        Self { first, headers }
    }

    /// All values of a header, whatever the case of its name.
    pub fn all(&self, name: &str) -> Vec<&[u8]> {
        self.headers
            .iter()
            .filter(|(candidate, _)| candidate.eq_ignore_ascii_case(name))
            .map(|(_, value)| value.as_slice())
            .collect()
    }

    /// The value of a header that must be there exactly once.
    pub fn one(&self, name: &str) -> String {
        let all = self.all(name);
        assert_eq!(all.len(), 1, "{name} in {self:?}");
        String::from_utf8(all[0].to_vec()).unwrap()
    }

    pub fn has(&self, name: &str) -> bool {
        !self.all(name).is_empty()
    }

    pub fn status(&self) -> u16 {
        self.first.split(' ').nth(1).unwrap().parse().unwrap()
    }
}
