//! What a refusal means: the event for people, whether the turn is worth running again, and which fallback helps.

use hyper::HeaderMap;
use serde_json::{Value, json};

use crate::http::Failure;
use crate::limits::LimitFact;
use crate::retry_after::parse_retry_after;
use crate::text::{self, as_text, get, get_str, head, strip};
use crate::words::{Lang, error, retried};

const SHOWN_CHARS: usize = 300;
const SHOWN_CAUSE_CHARS: usize = 140;

const TEMPORARY: [&str; 8] = [
    "overloaded",
    "at capacity",
    "over capacity",
    "temporarily unavailable",
    "too many requests",
    "try again in",
    "please retry after",
    "rate limit",
];
/// Narrower than [`TEMPORARY`]: a usage limit inside a stream is a quota, not a busy server.
const BUSY: [&str; 9] = [
    "overloaded",
    "high demand",
    "at capacity",
    "over capacity",
    "temporarily unavailable",
    "server_error",
    "server error",
    "internal error",
    "service unavailable",
];
const TOOL_SYNTAX: [&str; 3] = [
    "tool_use_failed",
    "failed to call a function",
    "failed_generation",
];

fn holds_any(text: &str, words: &[&str]) -> bool {
    let low = text.to_lowercase();
    words.iter().any(|word| low.contains(word))
}

fn is_temporary_status(status: u16) -> bool {
    matches!(status, 408 | 429 | 502 | 503 | 504 | 529)
}

/// `ev_loi_http`. A known limit is never marked as temporary: the same request would meet it again.
pub fn http_error(
    label: &str,
    status: u16,
    body: &str,
    headers: &HeaderMap,
    fact: Option<&LimitFact>,
) -> Value {
    let message = provider_message(body);
    let mut event = error(format!("{label} {status}: {}", head(&message, SHOWN_CHARS)));
    if fact.is_none() && (is_temporary_status(status) || holds_any(body, &TEMPORARY)) {
        event["tam_thoi"] = json!(true);
        event["ma"] = json!(status);
        if let Some(seconds) = parse_retry_after(headers) {
            event["cho"] = json!(seconds);
        }
    }
    event
}

/// The sentence inside a provider's JSON error with its own code in brackets, or the body as it came.
pub fn provider_message(body: &str) -> String {
    let raw = strip(body);
    if !raw.starts_with(['{', '[']) {
        return raw.to_owned();
    }
    message_in(raw).unwrap_or_else(|| raw.to_owned())
}

fn message_in(raw: &str) -> Option<String> {
    let answer = text::loads(raw).ok()?;
    let answer = match &answer {
        Value::Array(items) => items.first()?,
        other => other,
    };
    let cause = answer.as_object()?.get("error").unwrap_or(&Value::Null);
    let message = match cause {
        Value::Object(cause) => cause.get("message"),
        Value::String(_) => Some(cause),
        _ => answer.get("message"),
    };
    let message = strip(message?.as_str()?);
    if message.is_empty() {
        return None;
    }
    let kind = get(cause, "type").or_else(|| get(cause, "status"));
    let kind = kind
        .and_then(Value::as_str)
        .filter(|kind| !strip(kind).is_empty());
    Some(kind.map_or_else(|| message.to_owned(), |kind| format!("{message} ({kind})")))
}

/// `ev_stream_error`: a failure that a provider reports inside an open stream.
pub fn stream_error_event(lang: &str, label: &str, cause: &Value) -> Value {
    let stripped = |value: Option<&Value>| {
        value.map_or(String::new(), |value| strip(&as_text(value)).to_owned())
    };
    let (message, code) = if cause.is_object() {
        let code = get(cause, "code").or_else(|| get(cause, "type"));
        (stripped(get(cause, "message")), stripped(code))
    } else {
        (
            stripped(Some(cause).filter(|cause| text::truthy(cause))),
            String::new(),
        )
    };
    let shown = [message.as_str(), code.as_str()]
        .into_iter()
        .find(|text| !text.is_empty())
        .unwrap_or(Lang::of(lang).pick("lỗi", "error"));
    let mut event = error(format!("{label}: {shown}"));
    let all = format!("{message} {code}");
    if holds_any(&all, &BUSY) {
        let overloaded = holds_any(&all, &["overloaded", "high demand", "capacity"]);
        event["tam_thoi"] = json!(true);
        event["ma"] = json!(if overloaded { 529 } else { 503 });
    }
    event
}

/// `ev_loi_exc`. Only the network is worth another run, and not when this round was already sent again and again.
pub fn failure_event(lang: Lang, label: &str, failure: &Failure) -> Value {
    let detail = failure.detail.trim().replace('\n', " ");
    let detail = match head(&detail, SHOWN_CAUSE_CHARS) {
        "" => String::new(),
        whole if whole.len() == detail.len() => format!("({whole})"),
        cut => format!("({cut}…)"),
    };
    let mut content = format!("{label}: {}{detail}", failure.kind);
    if failure.sent_times > 0 {
        content += &retried(lang, failure.sent_times);
        return error(content);
    }
    let mut event = error(content);
    if failure.is_network() || failure.is_timeout() {
        event["tam_thoi"] = json!(true);
    }
    if failure.is_network() {
        event["mang"] = json!(true);
    }
    event
}

/// `_ma_loi_stream`: the status a failure inside a stream would have had as an answer of its own.
pub fn status_of_stream_error(cause: &Value) -> u16 {
    let code = cause.get("code").and_then(|code| match code {
        Value::String(text) => strip(text).parse().ok(),
        Value::Number(number) => number
            .as_i64()
            .or_else(|| number.as_f64().map(|float| float as i64)),
        _ => None,
    });
    if let Some(code) = code
        && (400..=599).contains(&code)
    {
        return u16::try_from(code).unwrap_or(502);
    }
    match get_str(cause, "type").unwrap_or_default() {
        "overloaded_error" => 529,
        "rate_limit_error" | "insufficient_quota" => 429,
        "invalid_request_error" => 400,
        "authentication_error" => 401,
        "permission_error" => 403,
        "not_found_error" => 404,
        "request_too_large" => 413,
        _ => 502,
    }
}

pub fn refuses_stream(status: u16, body: &str) -> bool {
    matches!(status, 400 | 404 | 415 | 422 | 501) && holds_any(body, &["stream"])
}

/// `fast_mode.refused`: the provider does not take the fast field `key`.
pub fn refuses_fast(status: u16, body: &str, key: &str) -> bool {
    (key == "speed" && matches!(status, 429 | 529))
        || (matches!(status, 400 | 422) && holds_any(body, &[key]))
}

/// A 400 about thinking itself: history without `reasoning_content`, or a forced tool.
pub fn refuses_thinking(status: u16, body: &str) -> bool {
    status == 400 && holds_any(body, &["reasoning_content", "thinking"])
}

/// The model made up its own way to call a tool.
pub fn is_tool_syntax_failure(body: &str) -> bool {
    holds_any(body, &TOOL_SYNTAX)
}
