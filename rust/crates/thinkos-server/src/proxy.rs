//! Answers one request: here, or by forwarding it to Python and streaming the answer back.

use std::{
    convert::Infallible, error::Error, io, net::SocketAddr, path::Path, sync::Arc, time::Duration,
};

use http_body_util::BodyExt;
use hyper::{
    Method, Request, Response, StatusCode, Version,
    body::{Body, Incoming},
    header::HeaderName,
    http::{request, uri::PathAndQuery},
    upgrade::{self, OnUpgrade},
};
use thinkos_types::{bridge::SIGN_IN_HEADER, plan::CAN_HEADER};
use tokio::sync::watch;

use crate::{
    body::{Patient, RequestBody, ResponseBody, Upload, empty, no_request_body},
    exchange::Call,
    gate::{Held, Place},
    headers, health,
    limits::Limits,
    reads::{Kind, Offer, Reads, is_plan},
    refusal::{Refusal, is_page_view},
    room::{HealthPlaces, Room},
    sign_in::{Judge, SignIn, is_sign_in},
    static_files::{self, StaticFiles},
    tunnel,
    upstream::Upstream,
    visitor::{TrustedProxies, is_forwarded},
};

/// Asked by watchdogs and container health checks. Answered by Python.
const HEALTH: &str = "/health";
const NO_BODY: &str = "the body did not arrive";
const FOREIGN_PLAN: &str = "it sent a plan that was not asked for";

/// The Python side as it is now: `None` until it is ready, and again after it has gone.
pub type CurrentUpstream = watch::Receiver<Option<Arc<Upstream>>>;

/// What every request needs.
#[derive(Clone)]
pub struct App {
    upstream: CurrentUpstream,
    static_files: StaticFiles,
    sign_in: SignIn,
    reads: Reads,
    room: Room,
    for_health: HealthPlaces,
    proxies: TrustedProxies,
}

impl App {
    pub fn new(upstream: CurrentUpstream, app_root: impl AsRef<Path>) -> Self {
        Self {
            upstream,
            static_files: StaticFiles::new(app_root.as_ref()),
            sign_in: SignIn::default(),
            reads: Reads::default(),
            room: Room::new(Limits::default()),
            for_health: HealthPlaces::default(),
            proxies: TrustedProxies::parse("127.0.0.1"),
        }
    }

    /// Replaces how much callers may use.
    pub fn with_limits(self, limits: Limits) -> Self {
        Self {
            room: Room::new(limits),
            ..self
        }
    }

    pub fn limits(&self) -> &Limits {
        self.room.limits()
    }

    pub(crate) fn room(&self) -> &Room {
        &self.room
    }

    /// Replaces who may say where a request comes from, 127.0.0.1 unless told otherwise.
    pub fn with_proxies(self, proxies: TrustedProxies) -> Self {
        Self { proxies, ..self }
    }

    pub(crate) fn proxies(&self) -> &TrustedProxies {
        &self.proxies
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
        let limits = Limits {
            requests: all,
            requests_of_one: one_caller,
            ..*self.limits()
        };
        self.with_limits(limits)
    }

    /// Replaces how long a caller may pause in the middle of sending a body.
    pub fn with_body_patience(self, upload_pause: Duration) -> Self {
        let limits = Limits {
            upload_pause,
            ..*self.limits()
        };
        self.with_limits(limits)
    }

    /// Whether to do the reads that Python hands over. On unless told otherwise.
    pub fn with_rust_reads(self, enabled: bool) -> Self {
        Self {
            reads: self.reads.enabled(enabled),
            ..self
        }
    }

    /// Replaces how long a read may take before Python does it.
    pub fn with_longest_read(self, longest: Duration) -> Self {
        Self {
            reads: self.reads.with_longest_work(longest),
            ..self
        }
    }

    /// Answers a request. Dropping the future also ends the request to Python.
    pub(crate) async fn answer(
        self,
        call: Call,
        request: Request<Upload>,
    ) -> Result<Response<ResponseBody>, Infallible> {
        let method = request.method().clone();
        // Taken out in any case, so that it does not travel on with the request.
        let mut request = request;
        let caller = upgrade::on(&mut request);
        let (head, body) = request.into_parts();
        let to_a_person = is_page_view(&head);
        let answer = self.route(call, caller, head, body).await;
        Ok(answer.unwrap_or_else(|refusal| {
            refusal.log(&method);
            refusal.into_response(to_a_person)
        }))
    }

    async fn route(
        &self,
        call: Call,
        caller: OnUpgrade,
        mut head: request::Parts,
        mut body: Upload,
    ) -> Result<Response<ResponseBody>, Refusal> {
        let Call {
            peer,
            only_health,
            line,
        } = call;
        if let Some(response) = health::answer(&head, self.upstream.borrow().is_some()) {
            return Ok(response);
        }
        let is_health =
            head.method == Method::GET && head.uri.path() == HEALTH && body.is_end_stream();
        if only_health && !is_health {
            return Err(Refusal::Crowded);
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

        let visitor = self.proxies.visitor(peer.ip(), &head.headers);
        let counted = self.proxies.counted(visitor);
        let place = if forwarded.websocket {
            self.room.websockets().enter(counted)
        } else {
            self.room.requests().enter(counted)
        };
        let asks_itself = is_health && !is_forwarded(&head.headers);
        let reserved = || asks_itself.then(|| self.for_health.enter(peer.ip()))?;
        let place = place.or_else(reserved).ok_or(Refusal::Busy)?;
        line.answers(&place);
        // Goes with the request, for its connection to Python, see `Upstream::send`.
        head.extensions.insert(place.clone());
        // Else the socket of a caller who has left would stay open for as long as its request goes on.
        drop(line);
        let mut seats = vec![place.seat()];
        if !body.is_end_stream() {
            let arriving = place.arriving().ok_or(Refusal::Busy)?;
            seats.push(arriving.seat());
            body.holds(arriving);
        }
        if !forwarded.websocket
            && let Some(response) = self.static_file(&head, &upstream).await
        {
            return Ok(hold(response, place));
        }
        // Without a body the request can be sent once more, should the work fail here.
        let is_plain = !forwarded.websocket && body.is_end_stream();
        if let Some(kind) = Kind::of(&head).filter(|_| is_plain && self.reads.is_enabled()) {
            head.headers = forwarded.headers;
            head.version = Version::HTTP_11;
            let answer = self.read(kind, peer, head, target).await?;
            return Ok(hold(answer, place));
        }
        let attempt = is_sign_in(&head).then(|| self.sign_in.attempt(visitor));
        let body = if attempt.is_some() {
            let (verdict, body) = self
                .sign_in
                .examine(visitor, &head, body, upstream.settings())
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
        let (body, broken) = Patient::new(body, &self.room, seats);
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

    /// A read that this server can do, if Python says so.
    async fn read(
        &self,
        kind: Kind,
        peer: SocketAddr,
        mut head: request::Parts,
        target: PathAndQuery,
    ) -> Result<Response<ResponseBody>, Refusal> {
        let upstream = self.python()?;
        headers::identify(&mut head.headers, upstream.key(), peer);
        let mut asking = head.clone();
        let can = HeaderName::from_static(CAN_HEADER);
        asking.headers.insert(can, kind.header());
        let answer = send(&upstream, asking, target.clone(), no_request_body()).await?;
        let (plan, body) = answer.into_parts();
        match Offer::of(kind, &plan) {
            Offer::Answer => return pass_on(Response::from_parts(plan, body), None),
            Offer::Foreign => return Err(Refusal::BadGateway(FOREIGN_PLAN.into())),
            Offer::Plan => {}
        }
        let done = self
            .reads
            .carry_out(kind, &plan, body, upstream.worker(), &head.headers)
            .await;
        match done {
            Ok(answer) => return Ok(answer),
            Err(reason) if reason.is_routine() => {
                tracing::debug!(kind = kind.name(), %reason, "Python does a read again");
            }
            Err(reason) => {
                tracing::warn!(kind = kind.name(), %reason, "Python does a read again");
            }
        }
        // A renewed session is told to the caller only once, so its cookie goes out with a refusal too.
        let method = head.method.clone();
        let again = self.once_more(peer, head, target).await;
        let mut answer = again.unwrap_or_else(|refusal| {
            refusal.log(&method);
            refusal.into_response(false)
        });
        headers::keep_cookies(&plan.headers, answer.headers_mut());
        Ok(answer)
    }

    /// The request as it came, to the run of Python there is now: the one that made the plan may have ended.
    async fn once_more(
        &self,
        peer: SocketAddr,
        mut head: request::Parts,
        target: PathAndQuery,
    ) -> Result<Response<ResponseBody>, Refusal> {
        let upstream = self.python()?;
        headers::identify(&mut head.headers, upstream.key(), peer);
        pass_on(
            send(&upstream, head, target, no_request_body()).await?,
            None,
        )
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
    let answer = upstream.send(head, target, body).await;
    answer.map_err(|error| {
        // Without a connection nothing of the request has left.
        if error.is_connect() && upstream.is_retired() {
            Refusal::NotReady
        } else if error.is_connect() && is_timeout(&error) {
            Refusal::Busy
        } else {
            Refusal::BadGateway(chain(&error))
        }
    })
}

fn is_timeout(error: &dyn Error) -> bool {
    causes(error)
        .filter_map(|cause| cause.downcast_ref::<io::Error>())
        .any(|cause| cause.kind() == io::ErrorKind::TimedOut)
}

/// An answer of Python as the caller gets it. `websocket` is the connection of a caller who asked for one.
fn pass_on(
    mut answer: Response<Incoming>,
    websocket: Option<(OnUpgrade, Place)>,
) -> Result<Response<ResponseBody>, Refusal> {
    if is_plan(answer.headers()) {
        return Err(Refusal::BadGateway(FOREIGN_PLAN.into()));
    }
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

fn causes(error: &dyn Error) -> impl Iterator<Item = &(dyn Error + 'static)> {
    std::iter::successors(error.source(), |&error| error.source())
}

/// An error with its causes. The errors of the client name no address, header or body.
fn chain(error: &dyn Error) -> String {
    std::iter::once(error.to_string())
        .chain(causes(error).map(ToString::to_string))
        .collect::<Vec<_>>()
        .join(": ")
}
