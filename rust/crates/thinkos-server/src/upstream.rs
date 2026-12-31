//! The HTTP client that talks to one run of the Python side.

use std::{net::Ipv4Addr, time::Duration};

use hyper::{
    Request, Response, Uri,
    body::Incoming,
    header::{HeaderValue, InvalidHeaderValue},
    http::{
        request,
        uri::{Authority, PathAndQuery, Scheme},
    },
};
use hyper_util::{
    client::legacy::{Client, Error, connect::HttpConnector},
    rt::{TokioExecutor, TokioTimer},
};
use thinkos_config::SettingsReader;

use crate::body::RequestBody;

const CONNECT_TIMEOUT: Duration = Duration::from_secs(5);
/// Shorter than the 75 seconds of the Python side, so that no request goes out on a connection it is closing.
const POOL_IDLE_TIMEOUT: Duration = Duration::from_secs(60);

/// One run of the Python side that is ready for requests.
#[derive(Debug)]
pub struct Upstream {
    authority: Authority,
    key: HeaderValue,
    settings: SettingsReader,
    client: Client<HttpConnector, RequestBody>,
}

impl Upstream {
    /// `port` is on 127.0.0.1. `key` proves to Python that a request came through this server.
    pub fn new(port: u16, key: &str, settings: SettingsReader) -> Result<Self, InvalidHeaderValue> {
        let mut key = HeaderValue::from_str(key)?;
        key.set_sensitive(true);
        let client = Client::builder(TokioExecutor::new())
            .pool_timer(TokioTimer::new())
            .pool_idle_timeout(POOL_IDLE_TIMEOUT)
            .http1_preserve_header_case(true)
            .set_host(false)
            .build(connector());
        Ok(Self {
            authority: local_authority(port),
            key,
            settings,
            client,
        })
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
        self.client.request(Request::from_parts(head, body)).await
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

fn connector() -> HttpConnector {
    let mut http = HttpConnector::new();
    http.set_connect_timeout(Some(CONNECT_TIMEOUT));
    http.set_nodelay(true);
    http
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
    fn idle_connections_end_here_before_python_closes_them() {
        let bridge = include_str!("../../../../server/thinkos_bridge.py");
        let (_, rest) = bridge.split_once("\nKEEP_ALIVE_S = ").unwrap();
        let digits: String = rest.chars().take_while(char::is_ascii_digit).collect();
        let python = Duration::from_secs(digits.parse().unwrap());
        assert!(POOL_IDLE_TIMEOUT + Duration::from_secs(5) < python);
    }
}
