//! The socket of a caller. It gives up on a caller that takes nothing, and notices one that left although hyper does not
//! read: hyper reads no further while it holds bytes that came after a request.

use std::{
    io::{self, IoSlice},
    pin::Pin,
    sync::{
        Arc, Mutex, MutexGuard, PoisonError, Weak,
        atomic::{AtomicBool, Ordering},
    },
    task::{Context, Poll, ready},
    time::Duration,
};

use bytes::{Buf, BytesMut};
use socket2::{SockRef, TcpKeepalive};
use tokio::{
    io::{AsyncRead, AsyncWrite, ReadBuf},
    net::TcpStream,
    time::sleep,
};

use crate::{
    gate::{Place, Seat},
    patience::Patience,
    room::Room,
};

/// What a caller may send on top of a request that is being answered. Browsers and proxies send nothing.
const MOST_AHEAD: usize = 64 * 1024;
/// Handed to the system at a time. Windows takes a write of any size, and then nobody knows how much has arrived.
const MOST_AT_ONCE: usize = 64 * 1024;
/// When the system starts to ask whether a silent caller still exists, and how often it repeats that. Its machine answers
/// by itself, so a quiet caller is never cut off.
const ASK_AFTER: Duration = Duration::from_secs(120);
const ASK_AGAIN: Duration = Duration::from_secs(30);

pub struct Caller {
    line: Arc<Line>,
    patience: Patience,
    /// As long as the socket is open, also when a WebSocket has taken it over.
    place: Place,
}

/// The part of the socket that others than hyper look at.
pub struct Line {
    stream: TcpStream,
    ahead: Mutex<Ahead>,
    /// The body of a request is on its way: hyper reads it, as fast as Python takes it.
    uploading: AtomicBool,
    /// The place of the newest request or WebSocket.
    seat: Mutex<Weak<Seat>>,
}

#[derive(Default)]
struct Ahead {
    /// Read, but not yet asked for by hyper.
    bytes: BytesMut,
    /// Hyper waits for bytes, and so learns by itself when the caller leaves.
    is_wanted: bool,
}

/// Held while the body of a request arrives.
pub struct Uploading(Arc<Line>);

impl Caller {
    pub fn new(stream: TcpStream, room: &Room, place: Place) -> Self {
        if let Err(error) = prepare(&stream) {
            tracing::debug!(%error, "cannot set up a connection");
        }
        Self {
            line: Arc::new(Line {
                stream,
                ahead: Mutex::default(),
                uploading: AtomicBool::new(false),
                seat: Mutex::default(),
            }),
            patience: Patience::new(room, room.limits().answer_pause),
            place,
        }
    }

    pub fn line(&self) -> Arc<Line> {
        Arc::clone(&self.line)
    }

    fn poll_write_with(
        &mut self,
        cx: &mut Context<'_>,
        write: impl Fn(&TcpStream) -> io::Result<usize>,
    ) -> Poll<io::Result<usize>> {
        let stream = &self.line.stream;
        loop {
            let written = match stream.poll_write_ready(cx) {
                Poll::Ready(Ok(())) => write(stream),
                Poll::Ready(Err(error)) => return Poll::Ready(Err(error)),
                Poll::Pending => {
                    let seats = || vec![self.place.seat(), self.line.seat().clone()];
                    ready!(self.patience.poll_over(cx, seats));
                    // What the system still holds for this caller goes too.
                    let _ = stream.set_zero_linger();
                    return Poll::Ready(Err(io::ErrorKind::TimedOut.into()));
                }
            };
            match written {
                Err(error) if error.kind() == io::ErrorKind::WouldBlock => {}
                written => {
                    self.patience.moved(*written.as_ref().unwrap_or(&0));
                    return Poll::Ready(written);
                }
            }
        }
    }
}

fn prepare(stream: &TcpStream) -> io::Result<()> {
    stream.set_nodelay(true)?;
    let socket = SockRef::from(stream);
    // Else the system takes megabytes for a slow line at once, and then nothing for minutes, like a caller that is gone.
    #[cfg(any(target_os = "linux", target_os = "android"))]
    socket.set_tcp_notsent_lowat(MOST_AT_ONCE as u32)?;
    let ask = TcpKeepalive::new()
        .with_time(ASK_AFTER)
        .with_interval(ASK_AGAIN);
    socket.set_tcp_keepalive(&ask)
}

impl Line {
    pub fn uploading(self: &Arc<Self>) -> Uploading {
        self.uploading.store(true, Ordering::Release);
        Uploading(Arc::clone(self))
    }

    /// Completes when the caller has left, or sends so much without waiting for its answer that nobody can tell.
    pub async fn left(&self, look_after: Duration) {
        loop {
            sleep(look_after).await;
            if !self.uploading.load(Ordering::Acquire) && self.has_left() {
                return;
            }
        }
    }

    fn has_left(&self) -> bool {
        let mut ahead = self.ahead();
        if ahead.is_wanted {
            return false;
        }
        while ahead.bytes.len() < MOST_AHEAD {
            match self.stream.try_read_buf(&mut ahead.bytes) {
                Ok(0) => return true,
                Ok(_) => {}
                Err(error) => return error.kind() != io::ErrorKind::WouldBlock,
            }
        }
        true
    }

    /// What is sent from now on is the answer to whoever has `place`.
    pub fn answers(&self, place: &Place) {
        *self.seat() = place.seat();
    }

    fn seat(&self) -> MutexGuard<'_, Weak<Seat>> {
        self.seat.lock().unwrap_or_else(PoisonError::into_inner)
    }

    fn ahead(&self) -> MutexGuard<'_, Ahead> {
        self.ahead.lock().unwrap_or_else(PoisonError::into_inner)
    }
}

impl Drop for Uploading {
    fn drop(&mut self) {
        self.0.uploading.store(false, Ordering::Release);
    }
}

impl AsyncRead for Caller {
    fn poll_read(
        self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buffer: &mut ReadBuf<'_>,
    ) -> Poll<io::Result<()>> {
        let line = &self.line;
        let mut ahead = line.ahead();
        ahead.is_wanted = false;
        if !ahead.bytes.is_empty() {
            let length = ahead.bytes.len().min(buffer.remaining());
            buffer.put_slice(&ahead.bytes[..length]);
            ahead.bytes.advance(length);
            return Poll::Ready(Ok(()));
        }
        loop {
            if line.stream.poll_read_ready(cx)?.is_pending() {
                ahead.is_wanted = true;
                return Poll::Pending;
            }
            match line.stream.try_read_buf(buffer) {
                Err(error) if error.kind() == io::ErrorKind::WouldBlock => {}
                read => return Poll::Ready(read.map(|_| ())),
            }
        }
    }
}

impl AsyncWrite for Caller {
    fn poll_write(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        bytes: &[u8],
    ) -> Poll<io::Result<usize>> {
        let bytes = &bytes[..bytes.len().min(MOST_AT_ONCE)];
        self.poll_write_with(cx, |stream| stream.try_write(bytes))
    }

    fn poll_write_vectored(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        parts: &[IoSlice<'_>],
    ) -> Poll<io::Result<usize>> {
        let mut few = [IoSlice::new(&[]); 16];
        let count = first_bytes(parts, &mut few);
        self.poll_write_with(cx, |stream| stream.try_write_vectored(&few[..count]))
    }

    fn is_write_vectored(&self) -> bool {
        self.line.stream.is_write_vectored()
    }

    fn poll_flush(self: Pin<&mut Self>, _cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Poll::Ready(Ok(()))
    }

    fn poll_shutdown(self: Pin<&mut Self>, _cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Poll::Ready(SockRef::from(&self.line.stream).shutdown(std::net::Shutdown::Write))
    }
}

/// Puts the start of `parts` into `few`, [`MOST_AT_ONCE`] bytes at most, and returns how many of them it took.
fn first_bytes<'a>(parts: &'a [IoSlice<'a>], few: &mut [IoSlice<'a>]) -> usize {
    let mut room = MOST_AT_ONCE;
    let mut count = 0;
    let filled = parts.iter().filter(|part| !part.is_empty());
    for (slot, part) in few.iter_mut().zip(filled) {
        let length = part.len().min(room);
        *slot = IoSlice::new(&part[..length]);
        count += 1;
        room -= length;
        if room == 0 {
            break;
        }
    }
    count
}

/// Tells a caller for whom there is no connection left to come back. It gets what fits without waiting.
pub fn turn_away(stream: TcpStream) {
    const BUSY: &[u8] = b"HTTP/1.1 503 Service Unavailable\r\ncontent-type: application/json\r\n\
        retry-after: 1\r\nconnection: close\r\ncontent-length: 16\r\n\r\n{\"error\":\"busy\"}";
    // Straight to the socket: the runtime does not know yet whether it can be written to.
    let _ = SockRef::from(&stream).send(BUSY);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_write_is_cut_to_size_without_losing_its_order() {
        let (head, body) = ([b'h'; 10], vec![b'b'; MOST_AT_ONCE]);
        let parts = [&head[..], &[], &body, &body].map(IoSlice::new);
        let mut few = [IoSlice::new(&[]); 16];
        let count = first_bytes(&parts, &mut few);
        let lengths: Vec<_> = few[..count].iter().map(|part| part.len()).collect();
        assert_eq!(lengths, [10, MOST_AT_ONCE - 10]);
        assert_eq!(few[0][0], b'h');
    }

    #[tokio::test]
    async fn the_system_asks_whether_a_silent_caller_exists() {
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let _caller = TcpStream::connect(listener.local_addr().unwrap())
            .await
            .unwrap();
        let (stream, _) = listener.accept().await.unwrap();
        prepare(&stream).unwrap();
        assert!(SockRef::from(&stream).keepalive().unwrap());
    }
}
