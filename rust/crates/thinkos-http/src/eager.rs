//! Windows throws away what has arrived and was not read once the other side resets the connection. A server that
//! refuses a long request does just that: it answers and closes while the request is still coming in. The answer
//! survives only when a read was already waiting for it, and tokio reads after it is told that something came.
//! So two threads stand between the socket and the client, one of them always in a read.

use std::io::{self, Read, Write};
use std::net::{Shutdown, TcpStream};
use std::pin::Pin;
use std::sync::{Arc, Mutex, PoisonError, mpsc};
use std::task::{Context, Poll, ready};
use std::thread;

use tokio::io::{
    AsyncRead, AsyncReadExt, AsyncWrite, AsyncWriteExt, DuplexStream, ReadBuf, ReadHalf, WriteHalf,
    duplex, split,
};
use tokio::runtime::Handle;

use crate::timed::Health;

const PIECE: usize = 64 * 1024;

type Failure = Arc<Mutex<Option<io::Error>>>;

/// Dropping it closes the socket, which ends whatever the two threads wait for.
pub struct Eager {
    near: DuplexStream,
    socket: TcpStream,
    /// Why reading ended, when it was not the end of the stream.
    failure: Failure,
}

pub fn eager(stream: tokio::net::TcpStream, health: Health) -> io::Result<Eager> {
    let socket = stream.into_std()?;
    socket.set_nonblocking(false)?;
    let (for_reading, for_writing) = (socket.try_clone()?, socket.try_clone()?);
    let (near, far) = duplex(PIECE);
    let (to_send, arrived) = split(far);
    let failure = Failure::default();
    let (runtime, why) = (Handle::current(), Arc::clone(&failure));
    let (ready, reading) = mpsc::channel();
    thread::Builder::new().name("http-read".into()).spawn({
        let runtime = runtime.clone();
        move || {
            // An error means that the other thread did not start.
            let _ = ready.send(());
            read_all(&runtime, &for_reading, arrived, &why);
        }
    })?;
    // Should this one not start, the socket is shut down and the other thread ends.
    let started = thread::Builder::new()
        .name("http-write".into())
        .spawn(move || {
            // Nothing goes out before the other thread is about to read: the answer may be there at once.
            let _ = reading.recv();
            write_all(&runtime, to_send, &for_writing, &health);
        });
    if let Err(error) = started {
        let _ = socket.shutdown(Shutdown::Both);
        return Err(error);
    }
    Ok(Eager {
        near,
        socket,
        failure,
    })
}

/// Once the server takes nothing more, the rest of the request is thrown away: the answer may still come.
fn write_all(
    runtime: &Handle,
    mut from: ReadHalf<DuplexStream>,
    mut socket: &TcpStream,
    health: &Health,
) {
    let mut piece = vec![0; PIECE];
    let mut is_open = true;
    while let Ok(count @ 1..) = runtime.block_on(from.read(&mut piece)) {
        if is_open && let Err(error) = socket.write_all(&piece[..count]) {
            tracing::debug!(%error, "the server stopped reading, its answer may be there");
            is_open = false;
            health.broke();
        }
    }
    // An error means that the socket is closed already.
    let _ = socket.shutdown(Shutdown::Write);
}

fn read_all(
    runtime: &Handle,
    mut socket: &TcpStream,
    mut to: WriteHalf<DuplexStream>,
    failure: &Failure,
) {
    let mut piece = vec![0; PIECE];
    loop {
        match socket.read(&mut piece) {
            Ok(0) => break,
            Ok(count) => {
                if runtime.block_on(to.write_all(&piece[..count])).is_err() {
                    return;
                }
            }
            Err(error) if error.kind() == io::ErrorKind::Interrupted => {}
            Err(error) => {
                *failure.lock().unwrap_or_else(PoisonError::into_inner) = Some(error);
                break;
            }
        }
    }
    // Nobody left to tell is fine.
    let _ = runtime.block_on(to.shutdown());
}

impl Drop for Eager {
    fn drop(&mut self) {
        // An error means that it is closed already.
        let _ = self.socket.shutdown(Shutdown::Both);
    }
}

impl AsyncRead for Eager {
    fn poll_read(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buf: &mut ReadBuf<'_>,
    ) -> Poll<io::Result<()>> {
        let before = buf.filled().len();
        ready!(Pin::new(&mut self.near).poll_read(cx, buf))?;
        if buf.filled().len() == before {
            let mut failure = self.failure.lock().unwrap_or_else(PoisonError::into_inner);
            if let Some(error) = failure.take() {
                return Poll::Ready(Err(error));
            }
        }
        Poll::Ready(Ok(()))
    }
}

impl AsyncWrite for Eager {
    fn poll_write(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buf: &[u8],
    ) -> Poll<io::Result<usize>> {
        Pin::new(&mut self.near).poll_write(cx, buf)
    }

    fn poll_flush(self: Pin<&mut Self>, _: &mut Context<'_>) -> Poll<io::Result<()>> {
        Poll::Ready(Ok(()))
    }

    fn poll_shutdown(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Pin::new(&mut self.near).poll_shutdown(cx)
    }
}
