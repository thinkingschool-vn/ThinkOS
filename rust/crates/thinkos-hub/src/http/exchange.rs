//! One request of a session that others share: they all use the same `Mcp-Session-Id`.

use std::{
    mem,
    sync::{
        Arc, Mutex, MutexGuard, PoisonError,
        atomic::{AtomicU64, Ordering},
    },
    time::Duration,
};

use reqwest::{
    Client, Response, StatusCode,
    header::{ACCEPT, CONTENT_TYPE, HeaderMap, HeaderName, HeaderValue, USER_AGENT},
};
use serde_json::Value;
use tokio::{sync::Mutex as AsyncMutex, time::timeout};

use super::{
    HTTP_ERROR,
    answer::{is_event_stream, problem_of, read_answer, read_body, summary},
};
use crate::{
    protocol::{INITIALIZE, INITIALIZED, PROTOCOL, Problem, hello, message, outcome},
    serve::too_slow,
};

const SESSION_ID: &str = "mcp-session-id";
const PROTOCOL_VERSION: &str = "mcp-protocol-version";
/// The silence of a server starts when it has the request. A slow line may take this long for it on top.
const SLOWEST_UPLOAD_BYTES_PER_S: usize = 64 * 1024;

/// The standard asks for a 404 when a session is gone; the TypeScript SDK answers 400 with one of these.
const LOST_SESSION: [&str; 7] = [
    "session not found",
    "no valid session",
    "session expired",
    "invalid session",
    "session id",
    "mcp-session-id",
    "session has expired",
];

/// The `Mcp-Session-Id`, if the server gave one.
type Named = Option<HeaderValue>;

pub(super) struct Shared {
    url: String,
    headers: Vec<(String, String)>,
    next_id: AtomicU64,
    session: Mutex<Named>,
    /// What the server said to the handshake. Held during one, so that there is never a second at the same time.
    hello: AsyncMutex<Option<Value>>,
}

impl Shared {
    pub(super) fn new(url: String, headers: Vec<(String, String)>) -> Self {
        Self {
            url,
            headers,
            next_id: AtomicU64::new(0),
            session: Mutex::new(None),
            hello: AsyncMutex::new(None),
        }
    }

    fn session(&self) -> MutexGuard<'_, Named> {
        self.session.lock().unwrap_or_else(PoisonError::into_inner)
    }
}

pub(super) struct Exchange {
    pub(super) client: Client,
    pub(super) shared: Arc<Shared>,
    /// Replace headers of the same name.
    pub(super) extra: Vec<(String, String)>,
    /// The longest the server may say nothing.
    pub(super) silence: Duration,
}

/// One message on its way out.
struct Message<'a> {
    method: &'static str,
    params: Option<&'a Value>,
    wants_answer: bool,
    /// Whether a lost session is worth a new handshake.
    may_renew: bool,
}

/// What the server made of it.
enum Reply {
    Answer(Value),
    /// It does not know this session any more. Nothing was done.
    LostSession(Named),
}

impl Exchange {
    /// What the server said to the handshake, which is done once for all requests.
    pub(super) async fn handshake(&self, sent: &mut bool) -> Result<Value, Problem> {
        Ok(self.open(sent).await?.0)
    }

    /// The handshake and the session to use after it. Read later, the session could be gone: others renew it.
    async fn open(&self, sent: &mut bool) -> Result<(Value, Named), Problem> {
        let mut known = self.shared.hello.lock().await;
        let hello = match &*known {
            Some(hello) => hello.clone(),
            None => known.insert(self.greet(sent).await?).clone(),
        };
        Ok((hello, self.shared.session().clone()))
    }

    async fn greet(&self, sent: &mut bool) -> Result<Value, Problem> {
        let params = hello();
        let greeting = Message {
            method: INITIALIZE,
            params: Some(&params),
            wants_answer: true,
            may_renew: false,
        };
        let answer = self.send(greeting, None, sent).await?.result();
        let answer = answer.map_err(|problem| problem.of_handshake(HTTP_ERROR))?;
        let done = Message {
            method: INITIALIZED,
            params: None,
            wants_answer: false,
            may_renew: false,
        };
        let session = self.shared.session().clone();
        self.send(done, session, sent).await?;
        Ok(answer)
    }

    /// A server may drop our session at any time; then we shake hands again and repeat the request, once.
    pub(super) async fn ask(
        &self,
        method: &'static str,
        params: Option<&Value>,
        sent: &mut bool,
    ) -> Result<Value, Problem> {
        // What the handshake sends is not the request.
        let (_, session) = self.open(&mut false).await?;
        let message = |may_renew| Message {
            method,
            params,
            wants_answer: true,
            may_renew,
        };
        let reply = self.send(message(true), session, sent).await?;
        let Reply::LostSession(lost) = reply else {
            return reply.result();
        };
        let session = self.renew(lost, sent).await?;
        self.send(message(false), session, sent).await?.result()
    }

    /// Another request may have done it already.
    async fn renew(&self, lost: Named, sent: &mut bool) -> Result<Named, Problem> {
        let mut known = self.shared.hello.lock().await;
        let current = self.shared.session().clone();
        if known.is_some() && current != lost {
            return Ok(current);
        }
        *known = None;
        *self.shared.session() = None;
        *known = Some(self.greet(sent).await?);
        Ok(self.shared.session().clone())
    }

    async fn send(
        &self,
        what: Message<'_>,
        session: Named,
        sent: &mut bool,
    ) -> Result<Reply, Problem> {
        let number = self.shared.next_id.fetch_add(1, Ordering::Relaxed) + 1;
        let id = what.wants_answer.then_some(number);
        let body = message(what.method, id, what.params);
        let upload = Duration::from_secs((body.len() / SLOWEST_UPLOAD_BYTES_PER_S) as u64);
        let request = self
            .client
            .post(&self.shared.url)
            .headers(self.request_headers(session.as_ref())?)
            .body(body);
        let before = mem::replace(sent, true);
        let response = timeout(self.silence + upload, request.send())
            .await
            .map_err(|_| too_slow("ReadTimeout", self.silence))?
            .map_err(|error| {
                if error.is_connect() || error.is_builder() {
                    *sent = before;
                }
                problem_of(error)
            })?;
        self.keep_session(&response, session.as_ref());
        if response.status().as_u16() >= 400 {
            return self.refused(response, what.may_renew, session).await;
        }
        match id {
            Some(id) => read_answer(response, id, self.silence)
                .await
                .map(Reply::Answer),
            None => {
                if !is_event_stream(&response) {
                    read_body(response, self.silence).await?;
                }
                Ok(Reply::Answer(Value::Null))
            }
        }
    }

    /// Servers repeat the session in each answer. One that was asked before a new handshake must not undo it.
    fn keep_session(&self, response: &Response, used: Option<&HeaderValue>) {
        let named = response.headers().get(SESSION_ID);
        let mut current = self.shared.session();
        if let Some(named) = named.filter(|named| !named.is_empty())
            && current.as_ref() == used
        {
            *current = Some(named.clone());
        }
    }

    async fn refused(
        &self,
        response: Response,
        may_renew: bool,
        session: Named,
    ) -> Result<Reply, Problem> {
        let status = response.status();
        let body = read_body(response, self.silence).await?;
        let lost = match status {
            StatusCode::NOT_FOUND => true,
            StatusCode::BAD_REQUEST => {
                let body = body.to_lowercase();
                LOST_SESSION.iter().any(|hint| body.contains(hint))
            }
            _ => false,
        };
        // Without a session a 404 is a wrong address.
        if lost && may_renew && session.is_some() {
            return Ok(Reply::LostSession(session));
        }
        let code = status.as_u16();
        Err(Problem::failed(
            HTTP_ERROR,
            format!("HTTP {code}: {}", summary(&body)),
        ))
    }

    fn request_headers(&self, session: Option<&HeaderValue>) -> Result<HeaderMap, Problem> {
        let mut headers = HeaderMap::new();
        headers.insert(CONTENT_TYPE, HeaderValue::from_static("application/json"));
        let accepted = HeaderValue::from_static("application/json, text/event-stream");
        headers.insert(ACCEPT, accepted);
        headers.insert(USER_AGENT, HeaderValue::from_static("javis-os/1.0"));
        for (name, value) in self.shared.headers.iter().chain(&self.extra) {
            // Neither the name nor the value is repeated: either can hold a key in the wrong box.
            let bad = || {
                Problem::failed(
                    "LocalProtocolError",
                    "a header of this connection is not valid",
                )
            };
            let name = HeaderName::from_bytes(name.as_bytes()).map_err(|_| bad())?;
            let mut value = HeaderValue::from_str(value).map_err(|_| bad())?;
            value.set_sensitive(true);
            headers.insert(name, value);
        }
        if let Some(session) = session {
            headers.insert(SESSION_ID, session.clone());
            headers.insert(PROTOCOL_VERSION, HeaderValue::from_static(PROTOCOL));
        }
        Ok(headers)
    }
}

impl Reply {
    fn result(self) -> Result<Value, Problem> {
        match self {
            Self::Answer(answer) => outcome(answer),
            Self::LostSession(_) => Err(Problem::failed(HTTP_ERROR, "the session was lost again")),
        }
    }
}
