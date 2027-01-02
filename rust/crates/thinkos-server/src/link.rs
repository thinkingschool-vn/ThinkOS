//! The connections to Python, and how each of them ends.
//!
//! Callers who hang up must not use up the ports of this machine, and a connection that is closed the usual way keeps its
//! port for minutes. A reset gives it back at once, but on Windows one that Python has not taken from its queue yet stops
//! its listener for a while. So a connection is reset only when Python is known to have taken it, and held until then.

mod leaving;

use std::{
    io,
    net::Ipv4Addr,
    pin::Pin,
    sync::{
        Arc, Mutex, MutexGuard, PoisonError,
        atomic::{AtomicUsize, Ordering},
    },
    task::{Context, Poll},
    time::Duration,
};

use leaving::{Leaving, MOST_LEAVING};

use hyper_util::client::legacy::connect::{Connected, Connection};
use tokio::{
    io::{AsyncRead, AsyncReadExt, AsyncWrite, AsyncWriteExt, ReadBuf},
    net::TcpStream,
    sync::{Semaphore, watch},
    time::{sleep, timeout},
};

use crate::gate::Place;

/// How long a request waits for a connection in all.
const CONNECT_TIMEOUT: Duration = Duration::from_secs(5);
/// A system that got no answer asks again less and less often. Starting over keeps a knock from waiting long after Python
/// has room again.
const START_OVER: Duration = Duration::from_secs(3);
const BETWEEN_TRIES: Duration = Duration::from_millis(100);
/// Connections without a request that are kept for the next one.
const MOST_SPARE: usize = 64;
/// Connections that are being opened at once, also those for callers who have left. That takes no time unless Python is busy.
const MOST_OPENING: usize = 256;

/// All connections to one run of Python.
#[derive(Clone)]
pub struct Links(Arc<Shared>);

struct Shared {
    port: u16,
    opening: Arc<Semaphore>,
    spare: Mutex<Vec<TcpStream>>,
    leaving: Mutex<Leaving>,
    most_leaving: AtomicUsize,
    /// Python has ended or is about to, and anybody may listen on its port after that.
    is_retired: watch::Sender<bool>,
}

impl Links {
    /// `port` is on 127.0.0.1.
    pub fn new(port: u16) -> Self {
        Self(Arc::new(Shared {
            port,
            opening: Arc::new(Semaphore::new(MOST_OPENING)),
            spare: Mutex::default(),
            leaving: Mutex::default(),
            most_leaving: AtomicUsize::new(MOST_LEAVING),
            is_retired: watch::Sender::new(false),
        }))
    }

    /// A connection for one request, or for a WebSocket. Nobody waits long for it: not while too many others are held, and
    /// not after this run of Python is over.
    pub async fn open(self, is_tunnel: bool) -> io::Result<Link> {
        let opening = async {
            loop {
                if !self.is_crowded() {
                    if let Some(stream) = self.take_spare() {
                        return Ok(Link::new(stream, self.clone(), is_tunnel));
                    }
                    match self.clone().connect(is_tunnel).await {
                        // Windows refuses connections while the queue of a busy Python is full. That passes.
                        Err(error) if error.kind() == io::ErrorKind::ConnectionRefused => {}
                        connected => return connected,
                    }
                }
                sleep(BETWEEN_TRIES).await;
            }
        };
        self.until_retired(timeout(CONNECT_TIMEOUT, opening))
            .await??
    }

    pub fn hold_at_most(&self, most: usize) {
        self.0.most_leaving.store(most, Ordering::Relaxed);
    }

    /// From now on no connection is opened, and none that is open gets its first request.
    pub fn retire(&self) {
        self.0.is_retired.send_replace(true);
        lock(&self.0.spare).clear();
        self.let_go();
    }

    pub fn is_retired(&self) -> bool {
        *self.0.is_retired.borrow()
    }

    async fn until_retired<T>(&self, doing: impl Future<Output = T>) -> io::Result<T> {
        let mut is_retired = self.0.is_retired.subscribe();
        tokio::select! {
            biased;
            _ = is_retired.wait_for(|is_retired| *is_retired) => Err(retired()),
            done = doing => Ok(done),
        }
    }

    /// In a task of its own: a connection that nobody waits for any more is finished and kept.
    async fn connect(self, is_tunnel: bool) -> io::Result<Link> {
        let turn = Arc::clone(&self.0.opening).acquire_owned().await;
        let turn = turn.map_err(io::Error::other)?;
        let connecting = tokio::spawn(async move {
            let _turn = turn;
            let reaching = timeout(CONNECT_TIMEOUT, self.reach());
            let stream = self.until_retired(reaching).await???;
            Ok(Link::new(stream, self, is_tunnel))
        });
        connecting.await.map_err(io::Error::other)?
    }

    async fn reach(&self) -> io::Result<TcpStream> {
        let stream = TcpStream::connect((Ipv4Addr::LOCALHOST, self.0.port)).await?;
        stream.set_nodelay(true)?;
        Ok(stream)
    }

    /// Completes when Python has taken a new connection. It closes this one at once, because nothing comes. Waits for as
    /// long as Python takes none or refuses them. An error means that none can be opened here.
    async fn knock(&self) -> io::Result<()> {
        loop {
            let knocking = async {
                let mut stream = timeout(START_OVER, self.reach()).await??;
                stream.shutdown().await?;
                stream.read(&mut [0; 1]).await
            };
            match knocking.await {
                Ok(_) => return Ok(()),
                Err(error)
                    if matches!(
                        error.kind(),
                        io::ErrorKind::ConnectionRefused
                            | io::ErrorKind::ConnectionReset
                            | io::ErrorKind::ConnectionAborted
                            | io::ErrorKind::TimedOut
                    ) =>
                {
                    sleep(BETWEEN_TRIES).await;
                }
                Err(error) => return Err(error),
            }
        }
    }

    fn take_spare(&self) -> Option<TcpStream> {
        let mut spare = lock(&self.0.spare);
        while let Some(kept) = spare.pop() {
            if is_open(&kept) {
                return Some(kept);
            }
        }
        None
    }

    fn keep(&self, stream: TcpStream) {
        let mut spare = lock(&self.0.spare);
        if self.is_retired() {
            return;
        }
        if spare.len() < MOST_SPARE {
            spare.push(stream);
            return;
        }
        drop(spare);
        self.see_off(stream, Kept::default());
    }
}

/// Python says nothing first: anything to read is an answer or the end of the connection.
fn is_open(stream: &TcpStream) -> bool {
    let read = stream.try_read(&mut [0; 1]);
    read.is_err_and(|error| error.kind() == io::ErrorKind::WouldBlock)
}

fn retired() -> io::Error {
    io::Error::new(io::ErrorKind::NotConnected, "the Python side has ended")
}

fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(PoisonError::into_inner)
}

fn reset_when_dropped(stream: &TcpStream) {
    if let Err(error) = stream.set_zero_linger() {
        tracing::debug!(%error, "a connection to Python closes the slow way");
    }
}

/// The place of a caller who has left, for as long as its connection is there.
#[derive(Clone, Default)]
pub struct Kept(Arc<Mutex<Option<Place>>>);

impl Kept {
    pub fn keep(&self, place: Place) {
        *lock(&self.0) = Some(place);
    }
}

/// One connection. The client lets go of it when the exchange is over or nobody wants it any more.
pub struct Link {
    /// Only empty while it is dropped.
    stream: Option<TcpStream>,
    links: Links,
    kept: Kept,
    /// For a WebSocket, which ends in order: one side can be done before the other.
    is_tunnel: bool,
    has_sent: bool,
    /// Python has sent something or closed it, so it had taken this connection.
    is_taken: bool,
}

impl Link {
    fn new(stream: TcpStream, links: Links, is_tunnel: bool) -> Self {
        Self {
            stream: Some(stream),
            links,
            kept: Kept::default(),
            is_tunnel,
            has_sent: false,
            is_taken: false,
        }
    }

    /// The last look before a request goes out.
    fn begin(&mut self) -> io::Result<()> {
        if !self.has_sent && self.links.is_retired() {
            return Err(retired());
        }
        self.has_sent = true;
        Ok(())
    }

    fn stream(&mut self) -> io::Result<Pin<&mut TcpStream>> {
        let stream = self.stream.as_mut().map(Pin::new);
        stream.ok_or_else(|| io::ErrorKind::NotConnected.into())
    }
}

impl Drop for Link {
    fn drop(&mut self) {
        let Some(stream) = self.stream.take() else {
            return;
        };
        if self.is_taken {
            reset_when_dropped(&stream);
        } else if self.has_sent {
            self.links.see_off(stream, self.kept.clone());
        } else {
            self.links.keep(stream);
        }
    }
}

impl Connection for Link {
    fn connected(&self) -> Connected {
        Connected::new().extra(self.kept.clone())
    }
}

impl AsyncRead for Link {
    fn poll_read(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buffer: &mut ReadBuf<'_>,
    ) -> Poll<io::Result<()>> {
        let read = self.stream()?.poll_read(cx, buffer);
        if read.is_ready() && !self.is_taken {
            self.is_taken = true;
        }
        read
    }
}

impl AsyncWrite for Link {
    fn poll_write(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        bytes: &[u8],
    ) -> Poll<io::Result<usize>> {
        self.begin()?;
        self.stream()?.poll_write(cx, bytes)
    }

    fn poll_flush(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        self.stream()?.poll_flush(cx)
    }

    /// Does nothing unless a WebSocket is under way: how the connection ends is decided when it is dropped.
    fn poll_shutdown(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        if self.is_tunnel && self.has_sent {
            self.stream()?.poll_shutdown(cx)
        } else {
            Poll::Ready(Ok(()))
        }
    }

    fn is_write_vectored(&self) -> bool {
        self.stream
            .as_ref()
            .is_some_and(AsyncWrite::is_write_vectored)
    }

    fn poll_write_vectored(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        parts: &[io::IoSlice<'_>],
    ) -> Poll<io::Result<usize>> {
        self.begin()?;
        self.stream()?.poll_write_vectored(cx, parts)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use futures_util::FutureExt;
    use tokio::net::TcpListener;

    async fn python() -> (TcpListener, Links) {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let links = Links::new(listener.local_addr().unwrap().port());
        (listener, links)
    }

    #[tokio::test]
    async fn a_connection_without_a_request_is_kept_for_the_next_one() {
        let (listener, links) = python().await;
        let unused = links.clone().open(false).await.unwrap();
        let (mut stream, peer) = listener.accept().await.unwrap();
        drop(unused);
        let mut link = links.open(true).await.unwrap();
        let here = link.stream.as_ref().unwrap().local_addr().unwrap();
        assert_eq!(here, peer);
        link.write_all(b"ok").await.unwrap();
        assert_eq!(stream.read(&mut [0; 9]).await.unwrap(), 2);
    }

    #[tokio::test]
    async fn a_connection_nobody_waited_for_is_kept_too() {
        let (listener, links) = python().await;
        // Given up before it is there.
        assert!(links.clone().open(false).now_or_never().is_none());
        let (_stream, peer) = listener.accept().await.unwrap();
        let kept = async {
            while lock(&links.0.spare).is_empty() {
                sleep(Duration::from_millis(5)).await;
            }
        };
        timeout(Duration::from_secs(5), kept).await.unwrap();
        let link = links.open(false).await.unwrap();
        let here = link.stream.as_ref().unwrap().local_addr().unwrap();
        assert_eq!(here, peer);
    }

    #[tokio::test]
    async fn a_queue_that_is_full_for_a_moment_is_waited_for() {
        let (listener, links) = python().await;
        let address = listener.local_addr().unwrap();
        // Refused, as by a system whose queue is full.
        drop(listener);
        let opening = tokio::spawn(links.open(false));
        sleep(Duration::from_secs(3)).await;
        let _listener = TcpListener::bind(address).await.unwrap();
        assert!(opening.await.unwrap().is_ok());
    }

    #[tokio::test]
    async fn a_kept_connection_that_python_closed_is_not_used() {
        let (listener, links) = python().await;
        drop(links.clone().open(false).await.unwrap());
        let (stream, old) = listener.accept().await.unwrap();
        drop(stream);
        sleep(Duration::from_millis(100)).await;
        let link = links.open(false).await.unwrap();
        assert_ne!(link.stream.as_ref().unwrap().local_addr().unwrap(), old);
    }

    #[tokio::test]
    async fn nothing_goes_to_the_port_of_a_python_that_has_ended() {
        let (listener, links) = python().await;
        drop(links.clone().open(false).await.unwrap());
        let (_unused, _) = listener.accept().await.unwrap();
        let mut idle = links.clone().open(false).await.unwrap();
        drop(listener);
        let waiting = tokio::spawn(links.clone().open(false));
        sleep(Duration::from_millis(100)).await;
        links.retire();
        let end = Duration::from_secs(1);
        assert!(timeout(end, waiting).await.unwrap().unwrap().is_err());
        assert!(links.open(false).await.is_err());
        // Also not on a connection that was there before.
        assert!(idle.write_all(b"cookie").await.is_err());
    }

    #[tokio::test]
    async fn a_knock_is_answered_by_whoever_takes_connections() {
        let (listener, links) = python().await;
        let knocks = async |patience| timeout(patience, links.knock()).await.is_ok();
        assert!(!knocks(Duration::from_millis(200)).await);
        let taking = tokio::spawn(async move {
            loop {
                let (mut stream, _) = listener.accept().await.unwrap();
                assert_eq!(stream.read(&mut [0; 1]).await.unwrap(), 0);
            }
        });
        assert!(knocks(Duration::from_secs(5)).await);
        taking.abort();
        assert!(taking.await.unwrap_err().is_cancelled());
        assert!(!knocks(Duration::from_secs(3)).await);
    }
}
