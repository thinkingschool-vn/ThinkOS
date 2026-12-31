//! Answers one request: here, or by forwarding it to Python and streaming the answer back.

use std::{
    convert::Infallible, error::Error, net::SocketAddr, path::Path, sync::Arc, time::Duration,
};

use http_body_util::BodyExt;
use hyper::{
    Method, Request, Response, StatusCode, Version,
    body::{Body, Incoming},
    header::{CONTENT_TYPE, HeaderName, HeaderValue, RETRY_AFTER},
    http::{request, uri::PathAndQuery},
    upgrade::{self, OnUpgrade},
};
use serde_json::json;
use thinkos_types::bridge::SIGN_IN_HEADER;
use tokio::sync::watch;

use crate::{
    body::{Patient, RequestBody, ResponseBody, empty, full},
    gate::{Gate, Held, Place},
    headers, health,
    sign_in::{Judge, SignIn, is_sign_in},
    static_files::{self, StaticFiles},
    tunnel,
    upstream::Upstream,
};

/// Asked by watchdogs and container health checks. Answered by Python.
const HEALTH: &str = "/health";
const NO_BODY: &str = "the body did not arrive";
/// How long a caller may pause in the middle of sending a body.
const BODY_PATIENCE: Duration = Duration::from_secs(120);

/// The Python side as it is now: `None` until it is ready, and again after it has gone.
pub type CurrentUpstream = watch::Receiver<Option<Arc<Upstream>>>;

/// What every request needs.
#[derive(Clone)]
pub struct App {
    upstream: CurrentUpstream,
    static_files: StaticFiles,
    sign_in: SignIn,
    gate: Gate,
    health_gate: Gate,
    body_patience: Duration,
}

impl App {
    pub fn new(upstream: CurrentUpstream, app_root: impl AsRef<Path>) -> Self {
        Self {
            upstream,
            static_files: StaticFiles::new(app_root.as_ref()),
            sign_in: SignIn::default(),
            gate: Gate::default(),
            health_gate: Gate::for_health(),
            body_patience: BODY_PATIENCE,
        }
    }

    /// Replaces the password check.
    pub fn with_judge(self, judge: Judge) -> Self {
        Self {
            sign_in: SignIn::new(judge),
            ..self
        }
    }

    /// Replaces how many requests may be on their way to Python, in all and for one caller.
    pub fn with_room_for(self, all: usize, one_caller: usize) -> Self {
        Self {
            gate: Gate::new(all, one_caller),
            ..self
        }
    }

    /// Replaces how long a caller may pause in the middle of sending a body.
    pub fn with_body_patience(self, body_patience: Duration) -> Self {
        Self {
            body_patience,
            ..self
        }
    }

    /// Answers a request of `peer`, the address at the other end of the socket. Dropping the future, which happens when
    /// the caller hangs up, also ends the request to Python.
    pub async fn answer(
        self,
        peer: SocketAddr,
        request: Request<Incoming>,
    ) -> Result<Response<ResponseBody>, Infallible> {
        let method = request.method().clone();
        Ok(self.route(peer, request).await.unwrap_or_else(|refusal| {
            refusal.log(&method);
            refusal.into_response()
        }))
    }

    async fn route(
        &self,
        peer: SocketAddr,
        mut request: Request<Incoming>,
    ) -> Result<Response<ResponseBody>, Refusal> {
        // Taken out in any case, so that it does not travel on with the request.
        let caller = upgrade::on(&mut request);
        let (mut head, body) = request.into_parts();
        if let Some(response) = health::answer(&head, self.upstream.borrow().is_some()) {
            return Ok(response);
        }
        // This server is no way to other hosts. "GET host:80" has no path to forward either.
        let target = match head.uri.path_and_query() {
            Some(target) if head.method != Method::CONNECT => target.clone(),
            _ => return Err(Refusal::BadRequest("the request target is not a path")),
        };
        let mut forwarded = headers::forward(&head).map_err(Refusal::Headers)?;
        if forwarded.websocket && !body.is_end_stream() {
            return Err(Refusal::BadRequest("a WebSocket request has no body"));
        }
        let upstream = self.python()?;

        if !forwarded.websocket
            && let Some(response) = self.static_file(&head, &upstream).await
        {
            return Ok(response);
        }
        let is_health =
            head.method == Method::GET && head.uri.path() == HEALTH && body.is_end_stream();
        let reserved = || is_health.then(|| self.health_gate.enter(peer.ip()))?;
        let place = self
            .gate
            .enter(peer.ip())
            .or_else(reserved)
            .ok_or(Refusal::Busy)?;
        let attempt = is_sign_in(&head).then(|| self.sign_in.attempt(peer.ip()));
        let body = if attempt.is_some() {
            let (verdict, body) = self
                .sign_in
                .examine(peer.ip(), &head, body, upstream.settings())
                .await
                .map_err(|_| Refusal::BadRequest(NO_BODY))?;
            if let Some(verdict) = verdict {
                let name = HeaderName::from_static(SIGN_IN_HEADER);
                forwarded.headers.insert(name, verdict);
            }
            body
        } else {
            body.boxed_unsync()
        };
        // Python may have gone during the waits above, and another program may have its old port by now.
        let upstream = self.python()?;
        headers::identify(&mut forwarded.headers, upstream.key(), peer);
        head.headers = forwarded.headers;
        // An HTTP/1.0 caller has no say in how this server talks to Python. Its own answer stays HTTP/1.0.
        head.version = Version::HTTP_11;
        let (body, broken) = Patient::new(body, self.body_patience);
        let answer = match send(&upstream, head, target, body.boxed_unsync()).await {
            Err(_) if broken.is_set() => return Err(Refusal::BadRequest(NO_BODY)),
            answer => answer?,
        };
        let (websocket, place) = if forwarded.websocket {
            (Some((caller, place)), None)
        } else {
            (None, Some(place))
        };
        let answer = pass_on(answer, websocket)?;
        if let Some(attempt) = attempt {
            attempt.answered(answer.status());
        }
        Ok(match place {
            Some(place) => hold(answer, place),
            None => answer,
        })
    }

    async fn static_file(
        &self,
        head: &request::Parts,
        upstream: &Upstream,
    ) -> Option<Response<ResponseBody>> {
        if !head.uri.path().starts_with(static_files::PREFIX) {
            return None;
        }
        let settings = upstream.settings().clone();
        // Settings that cannot be read count as no password: the stricter rules then apply.
        let password_set = move || settings.snapshot().is_ok_and(|now| now.has_password());
        self.static_files.answer(head, password_set).await
    }

    /// The Python side, unless it has gone.
    fn python(&self) -> Result<Arc<Upstream>, Refusal> {
        self.upstream.borrow().clone().ok_or(Refusal::NotReady)
    }
}

async fn send(
    upstream: &Upstream,
    head: request::Parts,
    target: PathAndQuery,
    body: RequestBody,
) -> Result<Response<Incoming>, Refusal> {
    upstream
        .send(head, target, body)
        .await
        .map_err(|error| Refusal::BadGateway(chain(&error)))
}

/// An answer of Python as the caller gets it. `websocket` is the connection of a caller who asked for one.
fn pass_on(
    mut answer: Response<Incoming>,
    websocket: Option<(OnUpgrade, Place)>,
) -> Result<Response<ResponseBody>, Refusal> {
    let switched = answer.status() == StatusCode::SWITCHING_PROTOCOLS;
    let python = switched.then(|| upgrade::on(&mut answer));
    let (mut head, body) = answer.into_parts();
    head.headers = headers::backward(&head.headers, switched);
    // The answer to a caller always carries the version of this server's own connection.
    head.version = Version::HTTP_11;
    match (python, websocket) {
        (None, _) => Ok(Response::from_parts(head, body.boxed_unsync())),
        (Some(python), Some((caller, place))) => {
            tokio::spawn(async move {
                tunnel::run(caller, python).await;
                drop(place);
            });
            Ok(Response::from_parts(head, empty()))
        }
        (Some(_), None) => Err(Refusal::BadGateway(
            "it switched protocols without being asked".into(),
        )),
    }
}

/// `answer`, which keeps `place` until it has been sent.
fn hold(answer: Response<ResponseBody>, place: Place) -> Response<ResponseBody> {
    answer.map(|body| Held::new(body, place).boxed_unsync())
}

/// A request that neither this server nor Python answers.
enum Refusal {
    Busy,
    BadRequest(&'static str),
    Headers(headers::HeaderError),
    NotReady,
    BadGateway(String),
}

impl Refusal {
    /// Never the path or a header: both can hold secrets.
    fn log(&self, method: &Method) {
        match self {
            Self::BadRequest(reason) => tracing::debug!(%method, reason, "refused a request"),
            Self::Headers(reason) => tracing::debug!(%method, %reason, "refused a request"),
            Self::Busy => tracing::debug!(%method, "no room for another request"),
            Self::NotReady => tracing::debug!(%method, "the Python side is not ready"),
            Self::BadGateway(reason) => {
                tracing::warn!(%method, reason, "the Python side did not answer");
            }
        }
    }

    fn into_response(self) -> Response<ResponseBody> {
        let (status, error) = match self {
            Self::BadRequest(_) | Self::Headers(_) => (StatusCode::BAD_REQUEST, "bad request"),
            Self::Busy => (StatusCode::SERVICE_UNAVAILABLE, "busy"),
            Self::NotReady => (StatusCode::SERVICE_UNAVAILABLE, "starting"),
            Self::BadGateway(_) => (StatusCode::BAD_GATEWAY, "the server did not answer"),
        };
        let mut response = Response::new(full(json!({ "error": error }).to_string()));
        *response.status_mut() = status;
        let headers = response.headers_mut();
        headers.insert(CONTENT_TYPE, HeaderValue::from_static("application/json"));
        if status == StatusCode::SERVICE_UNAVAILABLE {
            headers.insert(RETRY_AFTER, HeaderValue::from_static("1"));
        }
        response
    }
}

/// An error with its causes. The errors of the client name no address, header or body.
fn chain(error: &dyn Error) -> String {
    std::iter::successors(Some(error), |&error| error.source())
        .map(ToString::to_string)
        .collect::<Vec<_>>()
        .join(": ")
}
