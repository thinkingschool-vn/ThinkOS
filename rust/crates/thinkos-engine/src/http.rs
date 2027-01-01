//! Requests to a provider, and what their failures mean for a turn.

use std::time::Duration;

use bytes::Bytes;
use hyper::HeaderMap;
use hyper::header::{CONTENT_TYPE, HeaderName, HeaderValue, USER_AGENT};
use thinkos_http::{Client, Problem, Response};
use thinkos_types::line::Net;

/// How long the end of an answer may take after its last word. Reading it lets the next round reuse the connection.
const LONGEST_TAIL: Duration = Duration::from_secs(1);

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Failure {
    /// The class name in Python.
    pub kind: &'static str,
    pub detail: String,
    /// How often the same request went out, once sending it again was given up.
    pub sent_times: u32,
}

impl From<Problem> for Failure {
    fn from(problem: Problem) -> Self {
        Self::new(problem.kind, problem.detail)
    }
}

impl Failure {
    pub fn new(kind: &'static str, detail: impl Into<String>) -> Self {
        Self {
            kind,
            detail: detail.into(),
            sent_times: 0,
        }
    }

    /// The connection broke: nothing came back, so the same request may go out again.
    pub fn is_network(&self) -> bool {
        matches!(
            self.kind,
            "ConnectError" | "ReadError" | "WriteError" | "RemoteProtocolError"
        )
    }

    pub fn is_timeout(&self) -> bool {
        matches!(self.kind, "ConnectTimeout" | "ReadTimeout")
    }
}

/// Where the requests of a turn go.
pub struct Endpoint {
    client: Client,
    url: String,
}

impl Endpoint {
    pub fn new(url: &str, net: &Net) -> Result<Self, Failure> {
        let scheme = url.split_once("://").map_or("", |(scheme, _)| scheme);
        match scheme.to_ascii_lowercase().as_str() {
            "http" | "https" => Ok(Self {
                client: Client::of(net),
                url: url.to_owned(),
            }),
            "" => Err(Failure::new(
                "UnsupportedProtocol",
                "Request URL is missing an 'http://' or 'https://' protocol.",
            )),
            _ => Err(Failure::new(
                "UnsupportedProtocol",
                format!("Request URL has an unsupported protocol '{scheme}://'."),
            )),
        }
    }

    pub async fn post(&self, headers: &HeaderMap, body: Bytes) -> Result<Response, Failure> {
        Ok(self.client.post(&self.url, headers.clone(), body).await?)
    }
}

/// Later entries replace earlier ones of the same name, as in a dict. The error never holds the value: it may be a key.
pub fn header_map<'a>(
    entries: impl Iterator<Item = &'a (String, String)>,
) -> Result<HeaderMap, Failure> {
    let mut map = HeaderMap::new();
    for (name, value) in entries {
        let (Ok(name), Ok(mut value)) = (name.parse::<HeaderName>(), HeaderValue::from_str(value))
        else {
            return Err(Failure::new(
                "LocalProtocolError",
                format!("Illegal header value for '{name}'"),
            ));
        };
        value.set_sensitive(true);
        map.insert(name, value);
    }
    map.entry(CONTENT_TYPE)
        .or_insert(HeaderValue::from_static("application/json"));
    map.entry(USER_AGENT)
        .or_insert(HeaderValue::from_static(concat!(
            "ThinkOS-engine/",
            env!("CARGO_PKG_VERSION")
        )));
    Ok(map)
}

/// Reads what is left of an answer nobody waits for, so that its connection can be used again.
pub fn finish_in_background(mut response: Response) {
    tokio::spawn(async move {
        let rest = async { while let Ok(Some(_)) = response.chunk().await {} };
        // Too slow is fine: the connection closes instead.
        let _ = tokio::time::timeout(LONGEST_TAIL, rest).await;
    });
}

/// Random letters for an id. Not a secret.
pub fn random_hex(bytes: usize) -> String {
    let mut raw = vec![0_u8; bytes];
    if getrandom::fill(&mut raw).is_err() {
        tracing::warn!("no random numbers from this machine");
    }
    raw.iter().map(|byte| format!("{byte:02x}")).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_bad_header_is_refused_without_showing_it() {
        let bad = [("x-api-key".to_owned(), "marker\nsecond".to_owned())];
        let error = header_map(bad.iter()).unwrap_err();
        assert_eq!(error.kind, "LocalProtocolError");
        assert!(!error.detail.contains("marker"));
    }

    #[tokio::test]
    async fn an_address_without_a_protocol_is_refused_as_httpx_does() {
        let refused = |url: &str| Endpoint::new(url, &Net::default()).err().unwrap().detail;
        assert!(refused("host/v1").contains("missing an 'http://' or 'https://'"));
        assert!(refused("ftp://host").contains("unsupported protocol 'ftp://'"));
    }
}
