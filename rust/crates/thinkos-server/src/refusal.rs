//! Requests that neither this server nor Python answers.

use std::{
    sync::{Mutex, PoisonError},
    time::{Duration, Instant},
};

use hyper::{
    HeaderMap, Method, Response, StatusCode,
    header::{
        ACCEPT, CACHE_CONTROL, CONNECTION, CONTENT_TYPE, HeaderName, HeaderValue, RETRY_AFTER,
    },
    http::request,
};
use serde_json::json;

use crate::{
    body::{ResponseBody, full},
    headers,
    static_files::ROBOTS_TAG,
};

/// What a browser shows while Python starts, or while there is no room. It asks again by itself.
const STARTING_PAGE: &str = include_str!("starting.html");
const SAY_AGAIN: Duration = Duration::from_secs(60);

pub enum Refusal {
    Busy,
    /// There is no connection to keep either.
    Crowded,
    BadRequest(&'static str),
    Headers(headers::HeaderError),
    NotReady,
    BadGateway(String),
}

impl Refusal {
    /// Never the path or a header: both can hold secrets.
    pub fn log(&self, method: &Method) {
        match self {
            Self::BadRequest(reason) => tracing::debug!(%method, reason, "refused a request"),
            Self::Headers(reason) => tracing::debug!(%method, %reason, "refused a request"),
            Self::Busy | Self::Crowded => warn_busy("requests"),
            Self::NotReady => tracing::debug!(%method, "the Python side is not ready"),
            Self::BadGateway(reason) => {
                tracing::warn!(%method, reason, "the Python side did not answer");
            }
        }
    }

    /// `to_a_person`: a browser shows the answer as a page.
    pub fn into_response(self, to_a_person: bool) -> Response<ResponseBody> {
        let (status, error) = match &self {
            Self::BadRequest(_) | Self::Headers(_) => (StatusCode::BAD_REQUEST, "bad request"),
            Self::Busy | Self::Crowded => (StatusCode::SERVICE_UNAVAILABLE, "busy"),
            Self::NotReady => (StatusCode::SERVICE_UNAVAILABLE, "starting"),
            Self::BadGateway(_) => (StatusCode::BAD_GATEWAY, "the server did not answer"),
        };
        let passes = matches!(self, Self::NotReady | Self::Busy | Self::Crowded);
        let (body, content_type) = if to_a_person && passes {
            (full(STARTING_PAGE), "text/html; charset=utf-8")
        } else {
            (
                full(json!({ "error": error }).to_string()),
                "application/json",
            )
        };
        let mut response = Response::new(body);
        *response.status_mut() = status;
        let headers = response.headers_mut();
        let mut set = |name, value| headers.insert(name, HeaderValue::from_static(value));
        set(CONTENT_TYPE, content_type);
        set(CACHE_CONTROL, "no-store");
        set(HeaderName::from_static("x-robots-tag"), ROBOTS_TAG);
        if status == StatusCode::SERVICE_UNAVAILABLE {
            set(RETRY_AFTER, "1");
        }
        if matches!(self, Self::Crowded) {
            set(CONNECTION, "close");
        }
        response
    }
}

/// Whether a browser would show the answer as a page.
pub fn is_page_view(request: &request::Parts) -> bool {
    let text = |headers: &HeaderMap, name: &HeaderName| {
        headers
            .get(name)
            .and_then(|value| value.to_str().ok())
            .map(str::to_owned)
    };
    let target = text(&request.headers, &HeaderName::from_static("sec-fetch-dest"));
    request.method == Method::GET
        && text(&request.headers, &ACCEPT).is_some_and(|accept| accept.contains("text/html"))
        && target.is_none_or(|target| target == "document")
}

/// Once a minute at most: whoever fills the server must not fill the log as well.
pub fn warn_busy(what: &str) {
    static SAID: Mutex<Option<Instant>> = Mutex::new(None);
    let mut said = SAID.lock().unwrap_or_else(PoisonError::into_inner);
    if said.is_none_or(|at| at.elapsed() >= SAY_AGAIN) {
        *said = Some(Instant::now());
        tracing::warn!(what, "no room for more, callers are told to come back");
    }
}
