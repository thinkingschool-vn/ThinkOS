//! Body types of both directions.

use std::{
    convert::Infallible,
    pin::Pin,
    task::{Context, Poll},
};

use bytes::Bytes;
use http_body_util::{BodyExt, Empty, Full, combinators::UnsyncBoxBody};
use hyper::body::{Body, Frame, Incoming, SizeHint};

pub type ResponseBody = UnsyncBoxBody<Bytes, hyper::Error>;
pub type RequestBody = UnsyncBoxBody<Bytes, hyper::Error>;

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
