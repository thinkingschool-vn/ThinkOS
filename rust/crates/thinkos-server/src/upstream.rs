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
        Extensions, request,
        uri::{Authority, PathAndQuery, Scheme},
    },
};
use hyper_util::{
    client::legacy::{
        Client, Error,
        connect::{CaptureConnection, capture_connection},
    },
    rt::{TokioExecutor, TokioIo, TokioTimer},
};
use thinkos_config::SettingsReader;
use tower_service::Service;

use crate::{
    body::RequestBody,
    gate::Place,
    link::{Kept, Link, Links},
    reads::{Readers, Worker},
};

/// Shorter than the 75 seconds of the Python side, so that no request goes out on a connection it is closing.
const POOL_IDLE_TIMEOUT: Duration = Duration::from_secs(60);

/// What is read ahead of an answer. Enough for the fastest line, and little for a thousand slow callers.
const BUFFER: usize = 128 * 1024;

/// One run of the Python side that is ready for requests.
pub struct Upstream {
    authority: Authority,
    key: HeaderValue,
    settings: SettingsReader,
    client: Client<Connector, RequestBody>,
    /// For WebSockets.
    tunnels: Client<Connector, RequestBody>,
    worker: Arc<dyn Worker>,
    links: Links,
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
        let links = Links::new(port);
        let client = |is_tunnel| {
            Client::builder(TokioExecutor::new())
                .pool_timer(TokioTimer::new())
                .pool_idle_timeout(POOL_IDLE_TIMEOUT)
                .http1_preserve_header_case(true)
                .http1_max_buf_size(BUFFER)
                .set_host(false)
                .build(Connector {
                    links: links.clone(),
                    is_tunnel,
                })
        };
        Ok(Self {
            authority: local_authority(port),
            key,
            settings,
            client: client(false),
            tunnels: client(true),
            worker: Arc::new(Readers::default()),
            links,
        })
    }

    /// Replaces how many connections without a caller are held before new ones wait.
    pub fn with_most_held(self, most: usize) -> Self {
        self.links.hold_at_most(most);
        self
    }

    /// Replaces what carries out the plans of this run.
    pub fn with_worker(self, worker: Arc<dyn Worker>) -> Self {
        Self { worker, ..self }
    }

    pub(crate) fn worker(&self) -> Arc<dyn Worker> {
        Arc::clone(&self.worker)
    }

    /// This run of Python is over: nobody connects to its port any more, and its databases are let go, also when a request
    /// still holds on to this value.
    pub fn retire(&self) {
        self.links.retire();
        let worker = self.worker();
        // Closing a database can block.
        tokio::task::spawn_blocking(move || worker.close());
    }

    pub(crate) fn is_retired(&self) -> bool {
        self.links.is_retired()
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
    ///
    /// A [`Place`] among the extensions of `head` is kept after such an end until Python has taken the connection.
    pub async fn send(
        &self,
        mut head: request::Parts,
        target: PathAndQuery,
        body: RequestBody,
    ) -> Result<Response<Incoming>, Error> {
        head.uri = self.uri(target);
        let place = head.extensions.remove::<Place>();
        let client = if head.headers.contains_key(UPGRADE) {
            &self.tunnels
        } else {
            &self.client
        };
        let mut request = Request::from_parts(head, body);
        let connection = capture_connection(&mut request);
        let mut unanswered = Unanswered {
            connection: &connection,
            place,
        };
        let answer = client.request(request).await;
        unanswered.place = None;
        let answer = answer?;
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

/// A request without an answer. When its caller leaves, its connection may be held for a while, and its place as long.
struct Unanswered<'a> {
    connection: &'a CaptureConnection,
    place: Option<Place>,
}

impl Drop for Unanswered<'_> {
    fn drop(&mut self) {
        if let Some(place) = self.place.take()
            && let Some(connection) = self.connection.connection_metadata().as_ref()
        {
            let mut extras = Extensions::new();
            connection.get_extras(&mut extras);
            if let Some(kept) = extras.get::<Kept>() {
                kept.keep(place);
            }
        }
    }
}

/// Opens connections to the one port of Python, whatever the address says.
#[derive(Clone)]
struct Connector {
    links: Links,
    is_tunnel: bool,
}

impl Service<Uri> for Connector {
    type Response = TokioIo<Link>;
    type Error = io::Error;
    type Future = Pin<Box<dyn Future<Output = io::Result<TokioIo<Link>>> + Send>>;

    fn poll_ready(&mut self, _cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Poll::Ready(Ok(()))
    }

    fn call(&mut self, _address: Uri) -> Self::Future {
        let opening = self.links.clone().open(self.is_tunnel);
        Box::pin(async move { opening.await.map(TokioIo::new) })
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
