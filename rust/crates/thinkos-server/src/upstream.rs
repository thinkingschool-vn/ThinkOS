//! The HTTP client that talks to one run of the Python side.

use std::{
    fmt,
    future::Future,
    io,
    net::Ipv4Addr,
    pin::Pin,
    sync::Arc,
    task::{Context, Poll},
    time::Duration,
};

use hyper::{
    Request, Response, Uri,
    body::Incoming,
    header::{HeaderValue, InvalidHeaderValue, UPGRADE},
    http::{
        request,
        uri::{Authority, PathAndQuery, Scheme},
    },
    rt::{Read, ReadBufCursor, Write},
};
use hyper_util::{
    client::legacy::{
        Client, Error,
        connect::{Connected, Connection, capture_connection},
    },
    rt::{TokioExecutor, TokioIo, TokioTimer},
};
use thinkos_config::SettingsReader;
use tokio::{net::TcpStream, time::timeout};
use tower_service::Service;

use crate::{
    body::RequestBody,
    reads::{Readers, Worker},
};

const CONNECT_TIMEOUT: Duration = Duration::from_secs(5);
/// Shorter than the 75 seconds of the Python side, so that no request goes out on a connection it is closing.
const POOL_IDLE_TIMEOUT: Duration = Duration::from_secs(60);

/// One run of the Python side that is ready for requests.
pub struct Upstream {
    authority: Authority,
    key: HeaderValue,
    settings: SettingsReader,
    client: Client<Connector, RequestBody>,
    /// For WebSockets, which end in order: one side can be done before the other.
    tunnels: Client<Connector, RequestBody>,
    worker: Arc<dyn Worker>,
}

impl fmt::Debug for Upstream {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Upstream")
            .field("authority", &self.authority)
            .finish_non_exhaustive()
    }
}

impl Upstream {
    /// `port` is on 127.0.0.1. `key` proves to Python that a request came through this server.
    pub fn new(port: u16, key: &str, settings: SettingsReader) -> Result<Self, InvalidHeaderValue> {
        let mut key = HeaderValue::from_str(key)?;
        key.set_sensitive(true);
        let client = |orderly| {
            Client::builder(TokioExecutor::new())
                .pool_timer(TokioTimer::new())
                .pool_idle_timeout(POOL_IDLE_TIMEOUT)
                .http1_preserve_header_case(true)
                .set_host(false)
                .build(Connector { port, orderly })
        };
        Ok(Self {
            authority: local_authority(port),
            key,
            settings,
            client: client(false),
            tunnels: client(true),
            worker: Arc::new(Readers::default()),
        })
    }

    /// Replaces what carries out the plans of this run.
    pub fn with_worker(self, worker: Arc<dyn Worker>) -> Self {
        Self { worker, ..self }
    }

    pub(crate) fn worker(&self) -> Arc<dyn Worker> {
        Arc::clone(&self.worker)
    }

    /// This run of Python is over: its databases are let go, also when a request still holds on to this value.
    pub fn retire(&self) {
        let worker = self.worker();
        // Closing a database can block.
        tokio::task::spawn_blocking(move || worker.close());
    }

    pub fn key(&self) -> &HeaderValue {
        &self.key
    }

    pub fn settings(&self) -> &SettingsReader {
        &self.settings
    }

    /// Sends a request to `target` (path and query, byte for byte) and waits for the head of the answer, however long
    /// that takes. Dropping the future closes the connection.
    ///
    /// A request of which nothing was written yet may move to another connection. Anything else may have reached Python and
    /// is never sent twice, whatever the method.
    pub async fn send(
        &self,
        mut head: request::Parts,
        target: PathAndQuery,
        body: RequestBody,
    ) -> Result<Response<Incoming>, Error> {
        head.uri = self.uri(target);
        let client = if head.headers.contains_key(UPGRADE) {
            &self.tunnels
        } else {
            &self.client
        };
        let mut request = Request::from_parts(head, body);
        let connection = capture_connection(&mut request);
        let answer = client.request(request).await?;
        // After an error in a route uvicorn closes the connection without saying so. The next request on it could be lost.
        if answer.status().is_server_error()
            && let Some(connection) = connection.connection_metadata().as_ref()
        {
            connection.poison();
        }
        Ok(answer)
    }

    fn uri(&self, target: PathAndQuery) -> Uri {
        let mut parts = hyper::http::uri::Parts::default();
        parts.scheme = Some(Scheme::HTTP);
        parts.authority = Some(self.authority.clone());
        parts.path_and_query = Some(target);
        // Only fails when one of the three is missing.
        Uri::from_parts(parts).unwrap_or_default()
    }
}

/// Opens connections to the one port of Python, whatever the address says.
#[derive(Debug, Clone, Copy)]
struct Connector {
    port: u16,
    orderly: bool,
}

/// A connection to Python. Unless it is `orderly` it is never shut down, only dropped, which resets it: closed the usual
/// way, each would keep one port of this machine busy for minutes, and callers who hang up could use up all of them.
/// The client lets go of a connection only when the exchange is over or nobody wants it any more.
struct Link {
    stream: TokioIo<TcpStream>,
    orderly: bool,
}

impl Connection for Link {
    fn connected(&self) -> Connected {
        self.stream.connected()
    }
}

impl Read for Link {
    fn poll_read(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buffer: ReadBufCursor<'_>,
    ) -> Poll<io::Result<()>> {
        Pin::new(&mut self.stream).poll_read(cx, buffer)
    }
}

impl Write for Link {
    fn poll_write(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        bytes: &[u8],
    ) -> Poll<io::Result<usize>> {
        Pin::new(&mut self.stream).poll_write(cx, bytes)
    }

    fn poll_flush(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Pin::new(&mut self.stream).poll_flush(cx)
    }

    fn poll_shutdown(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        if self.orderly {
            Pin::new(&mut self.stream).poll_shutdown(cx)
        } else {
            Poll::Ready(Ok(()))
        }
    }

    fn is_write_vectored(&self) -> bool {
        self.stream.is_write_vectored()
    }

    fn poll_write_vectored(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        parts: &[io::IoSlice<'_>],
    ) -> Poll<io::Result<usize>> {
        Pin::new(&mut self.stream).poll_write_vectored(cx, parts)
    }
}

impl Service<Uri> for Connector {
    type Response = Link;
    type Error = io::Error;
    type Future = Pin<Box<dyn Future<Output = io::Result<Link>> + Send>>;

    fn poll_ready(&mut self, _cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Poll::Ready(Ok(()))
    }

    fn call(&mut self, _address: Uri) -> Self::Future {
        let orderly = self.orderly;
        let connecting = TcpStream::connect((Ipv4Addr::LOCALHOST, self.port));
        Box::pin(async move {
            let stream = timeout(CONNECT_TIMEOUT, connecting).await??;
            stream.set_nodelay(true)?;
            stream.set_zero_linger()?;
            Ok(Link {
                stream: TokioIo::new(stream),
                orderly,
            })
        })
    }
}

fn local_authority(port: u16) -> Authority {
    format!("{}:{port}", Ipv4Addr::LOCALHOST)
        .parse()
        .unwrap_or_else(|_| Authority::from_static("127.0.0.1"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_key_never_shows_in_debug_output() {
        let upstream = Upstream::new(1, "marker", SettingsReader::new("no-such-folder")).unwrap();
        assert!(!format!("{upstream:?} {:?}", upstream.key()).contains("marker"));
    }

    #[test]
    fn idle_connections_end_here_before_python_closes_them() {
        let bridge = include_str!("../../../../server/thinkos_bridge.py");
        let (_, rest) = bridge.split_once("\nKEEP_ALIVE_S = ").unwrap();
        let digits: String = rest.chars().take_while(char::is_ascii_digit).collect();
        let python = Duration::from_secs(digits.parse().unwrap());
        assert!(POOL_IDLE_TIMEOUT + Duration::from_secs(5) < python);
    }
}
