//! Requests to a model provider. One client for each setting of the network, kept for the life of the process.

use std::sync::{Arc, Mutex, PoisonError};
use std::time::Duration;

use bytes::Bytes;
use http_body_util::{BodyExt, Full};
use hyper::body::Incoming;
use hyper::header::{ACCEPT, ACCEPT_ENCODING, AUTHORIZATION, HeaderValue, PROXY_AUTHORIZATION};
use hyper::{HeaderMap, Method, Request, Uri};
use hyper_util::client::legacy;
use hyper_util::client::legacy::connect::{CaptureConnection, capture_connection};
use hyper_util::rt::{TokioExecutor, TokioTimer};
use percent_encoding::percent_decode_str;
use rustls::ClientConfig;
use thinkos_types::line::{Net, NetProxy};
use url::Url;

use crate::connect::Connector;
use crate::decode::Decoder;
use crate::timed::Health;
use crate::{Problem, proxy, tls};

/// Settings rarely change, and each address may have another proxy.
const MOST_CLIENTS: usize = 32;

#[derive(Debug, Clone, Copy)]
pub struct Limits {
    /// To send a whole request, and then between two pieces of the answer: `Timeout(180)` of httpx.
    pub silence: Duration,
    /// To reach the server, and once more for TLS.
    pub connect: Duration,
    /// Long enough for most tools to run between two rounds, short enough that few providers hang up first.
    pub idle: Duration,
}

impl Default for Limits {
    fn default() -> Self {
        Self {
            silence: Duration::from_secs(180),
            connect: Duration::from_secs(15),
            idle: Duration::from_secs(30),
        }
    }
}

#[derive(Clone)]
pub struct Client {
    inner: legacy::Client<Connector, Full<Bytes>>,
    /// For requests in plain http, which the proxy itself reads.
    proxy_auth: Option<HeaderValue>,
}

struct Known {
    net: Net,
    tls: Arc<ClientConfig>,
    client: Client,
}

static CLIENTS: Mutex<Vec<Known>> = Mutex::new(Vec::new());

impl Client {
    /// The client for these settings. Its connections are shared by all turns. Other certificates in the same place
    /// make another client.
    pub fn of(net: &Net) -> Self {
        let limits = Limits::default();
        let Ok(tls) = tls::shared_config(net) else {
            return Self::new(net, limits);
        };
        let mut clients = CLIENTS.lock().unwrap_or_else(PoisonError::into_inner);
        let is_it = |known: &&Known| known.net == *net && Arc::ptr_eq(&known.tls, &tls);
        if let Some(known) = clients.iter().find(is_it) {
            return known.client.clone();
        }
        let client = Self::over(
            Connector::new(net, Ok(Arc::clone(&tls)), limits),
            net,
            limits,
        );
        if clients.len() >= MOST_CLIENTS {
            clients.remove(0);
        }
        clients.push(Known {
            net: net.clone(),
            tls,
            client: client.clone(),
        });
        client
    }

    /// A client of its own with other limits.
    pub fn new(net: &Net, limits: Limits) -> Self {
        let tls = tls::shared_config(net);
        Self::over(Connector::new(net, tls, limits), net, limits)
    }

    fn over(connector: Connector, net: &Net, limits: Limits) -> Self {
        let inner = legacy::Client::builder(TokioExecutor::new())
            .pool_timer(TokioTimer::new())
            .pool_idle_timeout(limits.idle)
            .build(connector);
        let is_http = |proxy: &&NetProxy| matches!(proxy.scheme.as_str(), "http" | "https");
        Self {
            inner,
            proxy_auth: net
                .proxy
                .as_ref()
                .filter(is_http)
                .and_then(proxy::basic_auth),
        }
    }

    /// Redirects are not followed.
    pub async fn post(
        &self,
        url: &str,
        mut headers: HeaderMap,
        body: Bytes,
    ) -> Result<Response, Problem> {
        let invalid = || Problem::new("InvalidURL", "Invalid URL");
        let mut url = Url::parse(url).map_err(|_| invalid())?;
        if let Some(auth) = sign_in_of(&url) {
            headers.insert(AUTHORIZATION, auth);
        }
        // Neither can fail on an address with a host.
        let _ = url.set_username("").and_then(|()| url.set_password(None));
        url.set_fragment(None);
        let target: Uri = url.as_str().parse().map_err(|_| invalid())?;
        headers
            .entry(ACCEPT)
            .or_insert(HeaderValue::from_static("*/*"));
        headers
            .entry(ACCEPT_ENCODING)
            .or_insert(HeaderValue::from_static("gzip, deflate"));
        if target.scheme_str() == Some("http")
            && let Some(auth) = &self.proxy_auth
        {
            headers.insert(PROXY_AUTHORIZATION, auth.clone());
        }
        let mut request = Request::new(Full::new(body));
        *request.method_mut() = Method::POST;
        *request.uri_mut() = target;
        *request.headers_mut() = headers;
        let connection = capture_connection(&mut request);
        let answer = self.inner.request(request).await;
        let (head, body) = answer.map_err(|error| Problem::of(&error))?.into_parts();
        let response = Response {
            status: head.status.as_u16(),
            decoder: Decoder::of(&head.headers),
            headers: head.headers,
            body,
            health: head.extensions.get::<Health>().cloned().unwrap_or_default(),
            connection,
        };
        response.part_with_a_spoiled_connection();
        Ok(response)
    }
}

/// `https://name:word@host/` signs in with them, as httpx does.
fn sign_in_of(url: &Url) -> Option<HeaderValue> {
    if url.username().is_empty() && url.password().is_none() {
        return None;
    }
    let plain = |text: &str| percent_decode_str(text).decode_utf8_lossy().into_owned();
    let auth = (
        plain(url.username()),
        plain(url.password().unwrap_or_default()),
    );
    proxy::basic_auth(&NetProxy {
        scheme: String::new(),
        host: String::new(),
        port: 0,
        auth: Some(auth),
    })
}

pub struct Response {
    status: u16,
    headers: HeaderMap,
    body: Incoming,
    decoder: Decoder,
    health: Health,
    connection: CaptureConnection,
}

impl Response {
    pub fn status(&self) -> u16 {
        self.status
    }

    pub fn headers(&self) -> &HeaderMap {
        &self.headers
    }

    /// The next piece of the answer, unpacked. `None` is its end.
    pub async fn chunk(&mut self) -> Result<Option<Bytes>, Problem> {
        while let Some(frame) = self.body.frame().await {
            let frame = frame.map_err(|error| Problem::of(&error))?;
            let Ok(data) = frame.into_data() else {
                continue;
            };
            let piece = self.decoder.add(data)?;
            if !piece.is_empty() {
                return Ok(Some(piece));
            }
        }
        self.part_with_a_spoiled_connection();
        Ok(None)
    }

    fn part_with_a_spoiled_connection(&self) {
        if !self.health.can_be_used_again()
            && let Some(connection) = self.connection.connection_metadata().as_ref()
        {
            connection.poison();
        }
    }
}
