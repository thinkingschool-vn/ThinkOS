//! One request of a turn: streamed or whole, sent again when the connection breaks before anything was shown.

use std::{sync::LazyLock, time::Duration};

use bytes::Bytes;
use hyper::HeaderMap;
use hyper::header::CONTENT_TYPE;
use serde::ser::{Serialize, SerializeMap, Serializer};
use serde_json::{Map, Value, json};
use thinkos_http::Response;
use thinkos_types::line::Wire;

use crate::anthropic_merge::{AnthropicMerge, Step};
use crate::cc_merge::CcMerge;
use crate::errors::status_of_stream_error;
use crate::http::{Endpoint, Failure, finish_in_background};
use crate::lines::{LONGEST_ANSWER, Lines, too_long};
use crate::link::{Gone, Link};
use crate::pyjson::unfold;
use crate::text::{as_text, dumps, get, loads, strip};

const MOST_SENDS: u32 = 3;
const LONGEST_BACKOFF: f64 = 8.0;
const JITTER: f64 = 0.3;

/// The fields of a request in their order. `messages` is filled in from the history, which is too long to copy.
pub struct Payload<'a> {
    pub fields: Map<String, Value>,
    pub messages: Vec<&'a Value>,
}

impl Serialize for Payload<'_> {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        let mut map = serializer.serialize_map(Some(self.fields.len()))?;
        for (key, value) in &self.fields {
            if key == "messages" {
                map.serialize_entry(key, &self.messages)?;
            } else {
                map.serialize_entry(key, value)?;
            }
        }
        map.end()
    }
}

impl Payload<'_> {
    pub fn body(&self) -> Bytes {
        // Maps with string keys always serialise.
        unfold(serde_json::to_string(self).unwrap_or_default()).into()
    }

    pub fn ask_for_stream(&mut self, wire: Wire) {
        self.fields.insert("stream".into(), json!(true));
        if wire == Wire::Cc {
            self.fields
                .entry("stream_options")
                .or_insert_with(|| json!({"include_usage": true}));
        }
    }
}

/// A whole answer, or a stream gathered into the same shape.
pub struct Reply {
    pub status: u16,
    pub headers: HeaderMap,
    pub text: String,
    data: Option<Value>,
}

impl Reply {
    pub fn is_ok(&self) -> bool {
        self.status == 200
    }

    /// The gathered answer, if it came as a stream.
    pub fn streamed(&self) -> Option<&Value> {
        self.data
            .as_ref()
            .filter(|_| is_event_stream(&self.headers))
    }

    /// The answer as JSON, or the error Python names for a body that is none.
    pub fn into_json(self) -> Result<Value, Failure> {
        let data = match self.data {
            Some(data) => data,
            None => loads(&self.text).map_err(|error| not_json(&self.text, &error))?,
        };
        if data.is_object() {
            return Ok(data);
        }
        Err(Failure::new("TypeError", "the answer is not a JSON object"))
    }
}

fn not_json(text: &str, error: &serde_json::Error) -> Failure {
    let start = text.len() - text.trim_start().len();
    let detail = if text[start..].starts_with(['{', '[', '"']) {
        format!("line {} column {}", error.line(), error.column())
    } else {
        let line = text[..start].matches('\n').count() + 1;
        let column = start - text[..start].rfind('\n').map_or(0, |at| at + 1) + 1;
        format!("Expecting value: line {line} column {column} (char {start})")
    };
    Failure::new("JSONDecodeError", detail)
}

pub enum Stop {
    Gone,
    Failed(Failure),
}

impl From<Gone> for Stop {
    fn from(_: Gone) -> Self {
        Self::Gone
    }
}

impl From<Failure> for Stop {
    fn from(failure: Failure) -> Self {
        Self::Failed(failure)
    }
}

/// What the person already saw as a preview.
#[derive(Default)]
pub struct Shown {
    pub this_round: String,
    /// Some round of this turn showed text: the next one starts a new paragraph.
    pub before: bool,
}

/// Waits before the next send of a request whose connection broke, or gives it up and says how often it went out.
pub async fn wait_to_resend(mut broken: Failure, sent: u32) -> Result<(), Failure> {
    if sent >= MOST_SENDS {
        broken.sent_times = sent;
        return Err(broken);
    }
    let delay = backoff(sent);
    tracing::info!(
        sent,
        kind = broken.kind,
        seconds = delay,
        "connection broke, sending again"
    );
    pause(delay).await;
    Ok(())
}

/// Waits `seconds`. Tests shorten every pause with `THINKOS_TEST_PAUSE_SCALE`; it can not lengthen one.
pub async fn pause(seconds: f64) {
    static SCALE: LazyLock<f64> = LazyLock::new(|| {
        std::env::var("THINKOS_TEST_PAUSE_SCALE")
            .ok()
            .and_then(|scale| scale.parse().ok())
            .filter(|scale| (0.0..=1.0).contains(scale))
            .unwrap_or(1.0)
    });
    tokio::time::sleep(Duration::from_secs_f64(seconds * *SCALE)).await;
}

fn backoff(attempt: u32) -> f64 {
    let base = f64::from(1_u32 << attempt.saturating_sub(1).min(8)).min(LONGEST_BACKOFF);
    let mut raw = [0_u8; 2];
    // Without random numbers every turn waits the same time, which still works.
    let _ = getrandom::fill(&mut raw);
    base * (1.0 + JITTER * f64::from(u16::from_ne_bytes(raw)) / f64::from(u16::MAX))
}

/// Sends a request once and reads the whole answer.
pub async fn post(
    link: &Link,
    endpoint: &Endpoint,
    headers: &HeaderMap,
    body: Bytes,
) -> Result<Reply, Stop> {
    let id = link.request_started().await?;
    let response = endpoint.post(headers, body).await?;
    let reply = read_whole(response).await?;
    if id.is_some()
        && let Ok(data) = loads(&reply.text)
        && data.is_object()
    {
        link.request_done(id.as_deref(), &data).await?;
    }
    Ok(reply)
}

async fn read_whole(mut response: Response) -> Result<Reply, Failure> {
    let mut body = Vec::new();
    while let Some(piece) = response.chunk().await? {
        if body.len() + piece.len() > LONGEST_ANSWER {
            return Err(too_long());
        }
        body.extend_from_slice(&piece);
    }
    Ok(Reply {
        status: response.status(),
        headers: response.headers().clone(),
        text: String::from_utf8_lossy(&body).into_owned(),
        data: None,
    })
}

fn is_event_stream(headers: &HeaderMap) -> bool {
    headers
        .get(CONTENT_TYPE)
        .and_then(|value| value.to_str().ok())
        .is_some_and(|value| value.to_lowercase().contains("event-stream"))
}

/// Sends a request that asks for a stream and shows its text as it comes. A broken connection is tried again only while
/// nothing was shown: the same words would appear twice.
pub async fn stream(
    link: &Link,
    endpoint: &Endpoint,
    headers: &HeaderMap,
    body: Bytes,
    wire: Wire,
    shown: &mut Shown,
) -> Result<Reply, Stop> {
    let mut sent = 0;
    loop {
        sent += 1;
        match stream_once(link, endpoint, headers, body.clone(), wire, shown).await {
            Err(Stop::Failed(mut broken)) if broken.is_network() => {
                if !shown.this_round.is_empty() {
                    broken.sent_times = sent;
                    return Err(broken.into());
                }
                wait_to_resend(broken, sent).await?;
            }
            other => return other,
        }
    }
}

async fn stream_once(
    link: &Link,
    endpoint: &Endpoint,
    headers: &HeaderMap,
    body: Bytes,
    wire: Wire,
    shown: &mut Shown,
) -> Result<Reply, Stop> {
    let id = link.request_started().await?;
    let response = endpoint.post(headers, body).await?;
    if response.status() != 200 || !is_event_stream(response.headers()) {
        let mut reply = read_whole(response).await?;
        if reply.is_ok() {
            reply.data = loads(&reply.text).ok().filter(Value::is_object);
            if let Some(data) = &reply.data {
                link.request_done(id.as_deref(), data).await?;
            }
        }
        return Ok(reply);
    }
    let headers = response.headers().clone();
    match gather(link, response, wire, shown).await? {
        Ok(data) => {
            link.request_done(id.as_deref(), &data).await?;
            Ok(Reply {
                status: 200,
                headers,
                text: String::new(),
                data: Some(data),
            })
        }
        Err(cause) => Ok(refused_midway(&cause, wire)),
    }
}

/// A failure inside an open stream, as the HTTP error it would have been.
fn refused_midway(cause: &Value, wire: Wire) -> Reply {
    let body = match wire {
        Wire::Cc => json!({"error": cause}),
        Wire::Anthropic => json!({"type": "error", "error": cause}),
    };
    Reply {
        status: status_of_stream_error(cause),
        headers: HeaderMap::new(),
        text: dumps(&body),
        data: None,
    }
}

enum Merge {
    Cc(CcMerge),
    Anthropic(AnthropicMerge),
}

impl Merge {
    fn add(&mut self, event: &Value) -> Step {
        match self {
            Self::Anthropic(merge) => merge.add(event),
            Self::Cc(merge) => match get(event, "error") {
                Some(cause) if get(event, "choices").is_none() => Step::Failed(match cause {
                    Value::Object(_) => cause.clone(),
                    other => json!({"message": as_text(other)}),
                }),
                _ => Step::Text(merge.add(event)),
            },
        }
    }

    /// How much there is to hold, roughly.
    fn size(&self) -> usize {
        match self {
            Self::Cc(merge) => merge.size(),
            Self::Anthropic(merge) => merge.size(),
        }
    }

    fn finish(self) -> Value {
        match self {
            Self::Cc(merge) => merge.finish(),
            Self::Anthropic(merge) => merge.finish(),
        }
    }
}

/// Reads a stream to its end: the message it makes, or the failure the provider put into it.
async fn gather(
    link: &Link,
    mut response: Response,
    wire: Wire,
    shown: &mut Shown,
) -> Result<Result<Value, Value>, Stop> {
    let mut merge = match wire {
        Wire::Cc => Merge::Cc(CcMerge::default()),
        Wire::Anthropic => Merge::Anthropic(AnthropicMerge::default()),
    };
    let mut lines = Lines::default();
    loop {
        let more = response.chunk().await.map_err(Failure::from)?;
        let open = more.is_some();
        lines.add(more.as_deref())?;
        while let Some(line) = lines.next() {
            match read_line(&line, &mut merge) {
                Step::Text(piece) => show(link, shown, piece).await?,
                Step::Failed(cause) => return Ok(Err(cause)),
                Step::Over => {
                    if open {
                        finish_in_background(response);
                    }
                    return Ok(Ok(merge.finish()));
                }
            }
        }
        if merge.size() > LONGEST_ANSWER {
            return Err(too_long().into());
        }
        if !open {
            return Ok(Ok(merge.finish()));
        }
    }
}

/// Anything that is no event of the stream is passed over, as comments and keep-alives are.
fn read_line(line: &str, merge: &mut Merge) -> Step {
    let nothing = Step::Text(String::new());
    let Some(data) = strip(line).strip_prefix("data:").map(strip) else {
        return nothing;
    };
    if data == "[DONE]" {
        return Step::Over;
    }
    match loads(data) {
        Ok(event) if event.is_object() => merge.add(&event),
        _ => nothing,
    }
}

async fn show(link: &Link, shown: &mut Shown, piece: String) -> Result<(), Gone> {
    if piece.is_empty() {
        return Ok(());
    }
    if shown.this_round.is_empty() && shown.before {
        link.event(json!({"type": "delta", "content": "\n\n"}))
            .await?;
    }
    shown.this_round.push_str(&piece);
    shown.before = true;
    link.event(json!({"type": "delta", "content": piece})).await
}
