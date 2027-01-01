//! A connection with the clocks of httpx, and with its patience: when the server stops reading, what it has answered
//! so far is still read.

use std::io;
use std::pin::Pin;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::task::{Context, Poll, ready};
use std::time::Duration;

use tokio::io::{AsyncRead, AsyncWrite, ReadBuf};
use tokio::time::{Instant, Sleep, sleep};

use crate::Problem;

/// What a connection has been through. An answer that came before its whole request was out leaves one that no other
/// request may use.
#[derive(Clone, Default)]
pub struct Health {
    sending: Arc<AtomicBool>,
    broken: Arc<AtomicBool>,
}

impl Health {
    pub fn can_be_used_again(&self) -> bool {
        !self.sending.load(Ordering::SeqCst) && !self.broken.load(Ordering::SeqCst)
    }

    /// The server takes nothing more.
    pub fn broke(&self) {
        self.broken.store(true, Ordering::SeqCst);
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Waiting {
    Nothing,
    /// From the first byte of a request to the last.
    ToWrite,
    /// Since the request is out, or since the last bytes came.
    ToRead,
}

pub struct Timed<S> {
    inner: S,
    longest: Duration,
    clock: Pin<Box<Sleep>>,
    waiting: Waiting,
    /// The server takes nothing more. What is written from now on goes nowhere.
    deaf: bool,
    health: Health,
}

impl<S> Timed<S> {
    pub fn new(inner: S, longest: Duration, health: Health) -> Self {
        Self {
            inner,
            longest,
            clock: Box::pin(sleep(longest)),
            waiting: Waiting::Nothing,
            deaf: false,
            health,
        }
    }

    fn start(&mut self, waiting: Waiting) {
        self.waiting = waiting;
        let sending = waiting == Waiting::ToWrite;
        self.health.sending.store(sending, Ordering::SeqCst);
        self.clock.as_mut().reset(Instant::now() + self.longest);
    }

    fn turn_deaf(&mut self) {
        self.deaf = true;
        self.health.broke();
    }

    /// Ready when the time is over. Otherwise the task wakes up then.
    fn poll_over(&mut self, cx: &mut Context<'_>) -> Poll<io::Error> {
        ready!(self.clock.as_mut().poll(cx));
        let kind = match self.waiting {
            Waiting::ToWrite => "WriteTimeout",
            Waiting::ToRead | Waiting::Nothing => "ReadTimeout",
        };
        Poll::Ready(Problem::new(kind, "").into_io())
    }
}

impl<S: AsyncRead + Unpin> AsyncRead for Timed<S> {
    fn poll_read(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buf: &mut ReadBuf<'_>,
    ) -> Poll<io::Result<()>> {
        let this = &mut *self;
        if let Poll::Ready(outcome) = Pin::new(&mut this.inner).poll_read(cx, buf) {
            if this.waiting == Waiting::ToRead {
                this.waiting = Waiting::Nothing;
            }
            return Poll::Ready(outcome);
        }
        match this.waiting {
            // The clock of the write runs.
            Waiting::ToWrite => return Poll::Pending,
            Waiting::Nothing => this.start(Waiting::ToRead),
            Waiting::ToRead => {}
        }
        this.poll_over(cx).map(Err)
    }
}

impl<S: AsyncWrite + Unpin> AsyncWrite for Timed<S> {
    fn poll_write(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buf: &[u8],
    ) -> Poll<io::Result<usize>> {
        let this = &mut *self;
        if this.deaf {
            return Poll::Ready(Ok(buf.len()));
        }
        if this.waiting != Waiting::ToWrite {
            this.start(Waiting::ToWrite);
        }
        match Pin::new(&mut this.inner).poll_write(cx, buf) {
            Poll::Ready(Ok(count)) => Poll::Ready(Ok(count)),
            Poll::Ready(Err(error)) => {
                tracing::debug!(%error, "the server stopped reading, its answer may be there");
                this.turn_deaf();
                Poll::Ready(Ok(buf.len()))
            }
            Poll::Pending => this.poll_over(cx).map(Err),
        }
    }

    /// Everything is out: from here on the answer is waited for.
    fn poll_flush(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        let this = &mut *self;
        if !this.deaf && ready!(Pin::new(&mut this.inner).poll_flush(cx)).is_err() {
            this.turn_deaf();
        }
        if this.waiting == Waiting::ToWrite {
            this.start(Waiting::ToRead);
            if let Poll::Ready(error) = this.poll_over(cx) {
                return Poll::Ready(Err(error));
            }
        }
        Poll::Ready(Ok(()))
    }

    fn poll_shutdown(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        if self.deaf {
            return Poll::Ready(Ok(()));
        }
        Pin::new(&mut self.inner).poll_shutdown(cx)
    }
}
