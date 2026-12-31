//! Body types of both directions.

use std::{
    convert::Infallible,
    error::Error,
    pin::Pin,
    sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
    },
    task::{Context, Poll},
    time::Duration,
};

use bytes::Bytes;
use http_body_util::{BodyExt, Empty, Full, combinators::UnsyncBoxBody};
use hyper::body::{Body, Frame, Incoming, SizeHint};
use tokio::time::{Instant, Sleep, sleep};

/// Bytes a second that earn a caller more time. Slower than any real line.
const SLOWEST: f64 = 256.0;

pub type ResponseBody = UnsyncBoxBody<Bytes, hyper::Error>;
pub type RequestBody = UnsyncBoxBody<Bytes, BodyError>;
type BodyError = Box<dyn Error + Send + Sync>;

/// A body that is already in memory.
pub fn full(bytes: impl Into<Bytes>) -> ResponseBody {
    Full::new(bytes.into())
        .map_err(|never: Infallible| match never {})
        .boxed_unsync()
}

pub fn empty() -> ResponseBody {
    Empty::new()
        .map_err(|never: Infallible| match never {})
        .boxed_unsync()
}

/// The body of a request without one.
pub fn no_request_body() -> RequestBody {
    Empty::new()
        .map_err(|never: Infallible| match never {})
        .boxed_unsync()
}

/// Whether a request body broke off on the side of the caller.
#[derive(Debug, Clone, Default)]
pub struct Broken(Arc<AtomicBool>);

impl Broken {
    pub fn is_set(&self) -> bool {
        self.0.load(Ordering::Relaxed)
    }
}

/// A request body that ends with an error when the caller stops sending for too long, or sends so little at a time that
/// it only serves to keep a place.
pub struct Patient {
    body: UnsyncBoxBody<Bytes, hyper::Error>,
    patience: Duration,
    /// Runs only while more was asked for and nothing came: a slow Python is no fault of the caller.
    waiting: Option<(Instant, Pin<Box<Sleep>>)>,
    /// All the time the caller was waited for, and what came of it.
    waited: Duration,
    received: u64,
    broken: Broken,
}

impl Patient {
    pub fn new(body: UnsyncBoxBody<Bytes, hyper::Error>, patience: Duration) -> (Self, Broken) {
        let broken = Broken::default();
        let body = Self {
            body,
            patience,
            waiting: None,
            waited: Duration::ZERO,
            received: 0,
            broken: broken.clone(),
        };
        (body, broken)
    }

    fn time_left(&self) -> Duration {
        let earned = Duration::from_secs_f64(self.received as f64 / SLOWEST);
        (self.patience + earned)
            .saturating_sub(self.waited)
            .min(self.patience)
    }

    fn fail(&self, error: BodyError) -> Poll<Option<Result<Frame<Bytes>, BodyError>>> {
        self.broken.0.store(true, Ordering::Relaxed);
        Poll::Ready(Some(Err(error)))
    }
}

impl Body for Patient {
    type Data = Bytes;
    type Error = BodyError;

    fn poll_frame(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
    ) -> Poll<Option<Result<Frame<Bytes>, BodyError>>> {
        if let Poll::Ready(frame) = Pin::new(&mut self.body).poll_frame(cx) {
            if let Some((since, _)) = self.waiting.take() {
                self.waited += since.elapsed();
            }
            if let Some(Ok(frame)) = &frame {
                self.received += frame.data_ref().map_or(0, |data| data.len() as u64);
            }
            return match frame {
                Some(Err(error)) => self.fail(error.into()),
                other => Poll::Ready(other.map(|frame| frame.map_err(Into::into))),
            };
        }
        let left = self.time_left();
        let (_, waiting) = self
            .waiting
            .get_or_insert_with(|| (Instant::now(), Box::pin(sleep(left))));
        if waiting.as_mut().poll(cx).is_ready() {
            return self.fail("the body stopped arriving".into());
        }
        Poll::Pending
    }

    fn is_end_stream(&self) -> bool {
        self.body.is_end_stream()
    }

    fn size_hint(&self) -> SizeHint {
        self.body.size_hint()
    }
}

/// The body of a 304.
pub fn none() -> ResponseBody {
    NoBody
        .map_err(|never: Infallible| match never {})
        .boxed_unsync()
}

/// It has no known size: with one, `Content-Length: 0` would claim that what the caller has is empty.
struct NoBody;

impl Body for NoBody {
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

/// A request body whose start was read ahead of time. Sends that, then the rest as it arrives.
pub struct Replayed {
    first: Option<Bytes>,
    rest: Incoming,
}

impl Replayed {
    pub fn new(first: Bytes, rest: Incoming) -> Self {
        Self {
            first: (!first.is_empty()).then_some(first),
            rest,
        }
    }
}

impl Body for Replayed {
    type Data = Bytes;
    type Error = hyper::Error;

    fn poll_frame(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
    ) -> Poll<Option<Result<Frame<Bytes>, hyper::Error>>> {
        match self.first.take() {
            Some(chunk) => Poll::Ready(Some(Ok(Frame::data(chunk)))),
            None => Pin::new(&mut self.rest).poll_frame(cx),
        }
    }

    fn is_end_stream(&self) -> bool {
        self.first.is_none() && self.rest.is_end_stream()
    }

    /// Unknown on purpose: the framing comes from the headers of the caller, never from what was read ahead.
    fn size_hint(&self) -> SizeHint {
        SizeHint::default()
    }
}
