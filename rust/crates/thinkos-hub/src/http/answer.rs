//! Reads what an MCP server answered over HTTP.

use std::{error::Error, time::Duration};

use bytes::Bytes;
use encoding_rs::{Encoding, UTF_8};
use reqwest::{Response, header::CONTENT_TYPE};
use serde_json::{Value, json};
use tokio::time::timeout;

use crate::{
    json::{self, Unreadable},
    protocol::Problem,
    serve::too_slow,
    sse::EventStream,
};

/// The answer has to fit into one line to Python.
const MAX_BODY: usize = 48 * 1024 * 1024;
const SHOWN_CHARS: usize = 300;

pub(super) fn is_event_stream(response: &Response) -> bool {
    let kind = response.headers().get(CONTENT_TYPE);
    let kind = kind.and_then(|kind| kind.to_str().ok()).unwrap_or_default();
    kind.to_ascii_lowercase().contains("text/event-stream")
}

/// What the server says its text is written in, UTF-8 without a word of it. An event stream is cut at its line breaks
/// before it is read, so an encoding with other line breaks does not count.
fn charset(response: &Response) -> &'static Encoding {
    let kind = response.headers().get(CONTENT_TYPE);
    let kind = kind.and_then(|kind| kind.to_str().ok()).unwrap_or_default();
    let named = kind.split(';').skip(1).find_map(|part| {
        let (name, value) = part.split_once('=')?;
        let value = value.trim().trim_matches('"');
        name.trim().eq_ignore_ascii_case("charset").then_some(value)
    });
    named
        .and_then(|name| Encoding::for_label(name.as_bytes()))
        .filter(|encoding| encoding.is_ascii_compatible())
        .unwrap_or(UTF_8)
}

pub(super) async fn read_answer(
    mut response: Response,
    id: u64,
    silence: Duration,
) -> Result<Value, Problem> {
    if is_event_stream(&response) {
        let mut stream = EventStream::new(charset(&response));
        let mut size = 0;
        while let Some(chunk) = next_chunk(&mut response, silence).await? {
            size += chunk.len();
            if size > MAX_BODY {
                return Err(too_long());
            }
            if let Some(answer) = stream.push(&chunk, id) {
                return answer;
            }
        }
        let missing = "the event stream ended without an answer";
        return stream
            .finish(id)
            .unwrap_or_else(|| Err(Problem::failed("RemoteProtocolError", missing)));
    }
    let status = response.status().as_u16();
    let body = read_body(response, silence).await?;
    match json::parse(&body) {
        Ok(answer @ Value::Object(_)) => Ok(answer),
        Ok(_) => Err(Problem::failed(
            "RemoteProtocolError",
            "the answer is not a JSON object",
        )),
        Err(why @ Unreadable::TooDeep) => Err(Problem::unreadable(why)),
        Err(Unreadable::NotJson | Unreadable::LongNumber) => {
            Ok(json!({"error": {"code": status, "message": cut(&body)}}))
        }
    }
}

pub(super) async fn read_body(
    mut response: Response,
    silence: Duration,
) -> Result<String, Problem> {
    let mut body = Vec::new();
    while let Some(chunk) = next_chunk(&mut response, silence).await? {
        if body.len() + chunk.len() > MAX_BODY {
            return Err(too_long());
        }
        body.extend_from_slice(&chunk);
    }
    let text = String::from_utf8_lossy(&body);
    Ok(text.trim_start_matches('\u{feff}').to_owned())
}

/// As long as something comes, the server may take its time.
async fn next_chunk(response: &mut Response, silence: Duration) -> Result<Option<Bytes>, Problem> {
    timeout(silence, response.chunk())
        .await
        .map_err(|_| too_slow("ReadTimeout", silence))?
        .map_err(problem_of)
}

fn too_long() -> Problem {
    Problem::failed(
        "ReadError",
        format!("the answer is longer than {MAX_BODY} bytes"),
    )
}

/// The sentence for a person: the message of a JSON-RPC error, or of a tool result that came with an error code.
pub(super) fn summary(body: &str) -> String {
    let answer = json::parse(body).unwrap_or_default();
    let message = match &answer["error"]["message"] {
        Value::Null => String::new(),
        Value::String(text) => text.clone(),
        other => other.to_string(),
    };
    if !message.is_empty() {
        return cut(&message);
    }
    let result = &answer["result"];
    if result["isError"].as_bool() == Some(true) {
        let content = result["content"].as_array().into_iter().flatten();
        let texts: Vec<&str> = content.filter_map(|part| part["text"].as_str()).collect();
        let text = texts.join(" ");
        if !text.trim().is_empty() {
            return cut(text.trim());
        }
    }
    cut(body.trim())
}

fn cut(text: &str) -> String {
    text.chars().take(SHOWN_CHARS).collect()
}

/// The class httpx raises at the same place. The address stays out of the message: some hold a key.
pub(super) fn problem_of(error: reqwest::Error) -> Problem {
    let kind = match (error.is_connect(), error.is_timeout()) {
        (true, true) => "ConnectTimeout",
        (true, false) => "ConnectError",
        (false, true) => "ReadTimeout",
        _ if error.is_builder() => "UnsupportedProtocol",
        _ => "ReadError",
    };
    let error = error.without_url();
    let mut reason: &dyn Error = &error;
    while let Some(deeper) = reason.source() {
        reason = deeper;
    }
    Problem::failed(kind, reason.to_string())
}

#[cfg(test)]
mod tests {
    use super::summary;

    #[test]
    fn the_summary_finds_the_sentence_for_a_person() {
        let cases = [
            (
                r#"{"error":{"code":1,"message":"no such key"}}"#,
                "no such key",
            ),
            (
                r#"{"result":{"isError":true,"content":[{"text":"API key"},{"text":"not valid"}]}}"#,
                "API key not valid",
            ),
            (
                r#"{"result":{"content":[]}}"#,
                r#"{"result":{"content":[]}}"#,
            ),
            ("  <h1>Bad gateway</h1>\n", "<h1>Bad gateway</h1>"),
            ("[1]", "[1]"),
        ];
        for (body, expected) in cases {
            assert_eq!(summary(body), expected);
        }
        assert_eq!(summary(&"ế".repeat(1000)).chars().count(), 300);
    }
}
