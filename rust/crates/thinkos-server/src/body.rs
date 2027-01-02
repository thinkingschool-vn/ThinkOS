//! Body types of both directions.

use std::{
    convert::Infallible,
    error::Error,
    pin::Pin,
    sync::{
        Arc, OnceLock, Weak,
        atomic::{AtomicBool, Ordering},
    },
    task::{Context, Poll, ready},
};

use bytes::Bytes;
use http_body_util::{BodyExt, Empty, Full, combinators::UnsyncBoxBody};
use hyper::body::{Body, Frame, Incoming, SizeHint};
use tokio::time::Instant;

use crate::{
    caller::{Line, Uploading},
    gate::{Arriving, Seat},
    patience::Patience,
    room::Room,
};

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
/// it only serves to keep a place. A slow Python is no fault of the caller.
pub struct Patient {
    body: UnsyncBoxBody<Bytes, hyper::Error>,
    patience: Patience,
    /// The places that its caller has.
    seats: Vec<Weak<Seat>>,
    broken: Broken,
}

impl Patient {
    pub fn new(
        body: UnsyncBoxBody<Bytes, hyper::Error>,
        room: &Room,
        seats: Vec<Weak<Seat>>,
    ) -> (Self, Broken) {
        let broken = Broken::default();
        let body = Self {
            body,
            patience: Patience::new(room, room.limits().upload_pause),
            seats,
            broken: broken.clone(),
        };
        (body, broken)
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
        let Poll::Ready(frame) = Pin::new(&mut self.body).poll_frame(cx) else {
            let Self {
                patience, seats, ..
            } = &mut *self;
            ready!(patience.poll_over(cx, || seats.clone()));
            return self.fail("the body stopped arriving".into());
        };
        let data = frame
            .as_ref()
            .and_then(|frame| frame.as_ref().ok()?.data_ref());
        let length = data.map_or(0, Bytes::len);
        self.patience.moved(length);
        match frame {
            Some(Err(error)) => self.fail(error.into()),
            other => Poll::Ready(other.map(|frame| frame.map_err(Into::into))),
        }
    }

    fn is_end_stream(&self) -> bool {
        self.body.is_end_stream()
    }

    fn size_hint(&self) -> SizeHint {
        self.body.size_hint()
    }
}

/// The body of a caller. It knows when it has arrived, and lets go then of what it held until that moment.
pub struct Upload {
    body: Incoming,
    held: Option<(Uploading, Option<Arriving>)>,
    arrived: Arrived,
}

/// When the whole request had arrived.
pub type Arrived = Arc<OnceLock<Instant>>;

impl Upload {
    pub fn new(body: Incoming, line: &Arc<Line>, arrived: Arrived) -> Self {
        let held = (!body.is_end_stream()).then(|| (line.uploading(), None));
        let mut upload = Self {
            body,
            held,
            arrived,
        };
        if upload.is_end_stream() {
            upload.ended();
        }
        upload
    }

    pub fn holds(&mut self, arriving: Arriving) {
        if let Some((_, place)) = &mut self.held {
            *place = Some(arriving);
        }
    }

    fn ended(&mut self) {
        self.held = None;
        // Set already when it is asked once more after its end.
        let _ = self.arrived.set(Instant::now());
    }
}

impl Body for Upload {
    type Data = Bytes;
    type Error = hyper::Error;

    fn poll_frame(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
    ) -> Poll<Option<Result<Frame<Bytes>, hyper::Error>>> {
        let frame = ready!(Pin::new(&mut self.body).poll_frame(cx));
        if frame.is_none() || self.is_end_stream() {
            self.ended();
        }
        Poll::Ready(frame)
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
    rest: Upload,
}

impl Replayed {
    pub fn new(first: Bytes, rest: Upload) -> Self {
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
