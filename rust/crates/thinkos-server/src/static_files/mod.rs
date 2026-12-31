//! `/static/*` straight from `dashboard/`, for the requests where the answer is certain to equal Python's.
//!
//! Everything else is `None`: the caller then asks Python. The rules mirror `server/main.py` (`_TinhGonStatic`,
//! `_NenTinh`, `_static_cache_headers`, `_csrf_guard`), `server/bot_shield.py` and Starlette's `StaticFiles`.

mod compress;
mod file;
mod request;
mod validators;

use std::{
    convert::Infallible,
    path::{Path, PathBuf},
    pin::Pin,
    sync::Arc,
    task::{Context, Poll},
};

use bytes::Bytes;
use http_body::Frame;
use http_body_util::BodyExt;
use hyper::{
    HeaderMap, Response, StatusCode,
    header::{self, HeaderName, HeaderValue},
    http::request::Parts,
};

use crate::body::{ResponseBody, empty, full};
use compress::GzipCache;
use file::FoundFile;
use request::StaticRequest;
use validators::Validators;

/// `ROBOTS_TAG` of `server/bot_shield.py`, on every answer.
pub(crate) const ROBOTS_TAG: &str =
    "noindex, nofollow, noarchive, nosnippet, noimageindex, noai, noimageai";
/// Where the files are on the web.
pub const PREFIX: &str = "/static/";
const FOREVER: &str = "public, max-age=31536000, immutable";
/// The files of `dashboard/`. Cheap to clone: the clones share one cache.
#[derive(Clone)]
pub struct StaticFiles {
    inner: Arc<Inner>,
}

struct Inner {
    dashboard: PathBuf,
    gzip: GzipCache,
}

impl StaticFiles {
    /// `app_root` is the folder that holds `dashboard/` and `server/`.
    pub fn new(app_root: &Path) -> Self {
        Self {
            inner: Arc::new(Inner {
                dashboard: app_root.join("dashboard"),
                gzip: GzipCache::default(),
            }),
        }
    }

    /// The answer to a request, or `None` to let Python answer it. `password_set` may block; it is asked last, and only
    /// when the answer depends on it.
    pub async fn answer(
        &self,
        parts: &Parts,
        password_set: impl FnOnce() -> bool + Send + 'static,
    ) -> Option<Response<ResponseBody>> {
        let request = StaticRequest::from_parts(parts)?;
        let inner = Arc::clone(&self.inner);
        // File access and compression both block.
        tokio::task::spawn_blocking(move || {
            let is_open = !request.needs_password || password_set();
            is_open.then(|| inner.answer(&request)).flatten()
        })
        .await
        .ok()?
    }
}

impl Inner {
    fn answer(&self, request: &StaticRequest) -> Option<Response<ResponseBody>> {
        let mut file = FoundFile::open(&self.dashboard, &request.path)?;
        let validators = Validators::new(file.modified, file.size)?;
        let mut headers = HeaderMap::new();
        headers.insert(
            HeaderName::from_static("x-robots-tag"),
            HeaderValue::from_static(ROBOTS_TAG),
        );
        headers.insert(header::ETAG, value(&validators.etag)?);
        if let Some(rule) = request.cache_control() {
            headers.insert(header::CACHE_CONTROL, HeaderValue::from_static(rule));
        }
        if validators.is_not_modified(&request.conditions) {
            return Some(respond(
                StatusCode::NOT_MODIFIED,
                headers,
                NoBody
                    .map_err(|never: Infallible| match never {})
                    .boxed_unsync(),
            ));
        }

        headers.insert(
            header::CONTENT_TYPE,
            HeaderValue::from_static(request.kind.content_type),
        );
        headers.insert(header::LAST_MODIFIED, value(&validators.last_modified)?);
        headers.insert(header::ACCEPT_RANGES, HeaderValue::from_static("bytes"));
        if request.is_head {
            // Python compresses the body it sends, and a HEAD has none: the size of the file, no Vary.
            headers.insert(header::CONTENT_LENGTH, HeaderValue::from(file.size));
            return Some(respond(StatusCode::OK, headers, empty()));
        }
        // The 1024 byte minimum in `server/main.py` never applies: the middlewares inside `_NenTinh` turn each answer
        // into a stream, whose size it does not know. Only an empty file is left alone. `Vary` does not need a caller
        // that takes gzip.
        let body = if request.kind.compressible && file.size > 0 {
            headers.insert(header::VARY, HeaderValue::from_static("Accept-Encoding"));
            if request.takes_gzip {
                headers.insert(header::CONTENT_ENCODING, HeaderValue::from_static("gzip"));
                self.gzip.get_or_compress(&request.path, &mut file)?
            } else {
                file.read()?
            }
        } else {
            file.read()?
        };
        headers.insert(header::CONTENT_LENGTH, HeaderValue::from(body.len()));
        Some(respond(StatusCode::OK, headers, full(body)))
    }
}

/// The body of a 304. It has no known size: with one, `Content-Length: 0` would claim that the file is empty.
struct NoBody;

impl http_body::Body for NoBody {
    type Data = Bytes;
    type Error = Infallible;

    fn poll_frame(
        self: Pin<&mut Self>,
        _context: &mut Context<'_>,
    ) -> Poll<Option<Result<Frame<Bytes>, Infallible>>> {
        Poll::Ready(None)
    }

    fn is_end_stream(&self) -> bool {
        true
    }
}

fn value(text: &str) -> Option<HeaderValue> {
    HeaderValue::from_str(text).ok()
}

fn respond(status: StatusCode, headers: HeaderMap, body: ResponseBody) -> Response<ResponseBody> {
    let mut response = Response::new(body);
    *response.status_mut() = status;
    *response.headers_mut() = headers;
    response
}
