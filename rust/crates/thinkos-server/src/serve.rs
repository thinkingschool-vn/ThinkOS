use std::{
    collections::HashSet,
    future::{Future, poll_fn},
    io,
    net::{IpAddr, Ipv4Addr, Ipv6Addr, SocketAddr},
    sync::{
        Arc,
        atomic::{AtomicUsize, Ordering},
    },
    task::Poll,
    time::Duration,
};

use hyper::{server::conn::http1, service::service_fn};
use hyper_util::rt::{TokioIo, TokioTimer};
use socket2::{Domain, Protocol, Socket, Type};
use thinkos_config::RustEngine;
use thiserror::Error;
use tokio::{
    net::{TcpListener, TcpStream, lookup_host},
    signal,
    sync::watch,
    task::{JoinHandle, JoinSet},
    time::{sleep, timeout},
};

use crate::{
    App, Config,
    line::{Crates, Line},
    python::{PythonError, PythonSide, RestartPolicy, stopped, supervise},
};

/// How long a caller may take to send the head of a request. An unused connection ends after this time too.
const HEADER_READ_TIMEOUT: Duration = Duration::from_secs(30);
/// Python takes any number; hyper stops at 100 unless told otherwise.
const MAX_HEADERS: usize = 512;
/// Without free sockets every accept fails at once. Waiting keeps that from using a whole core.
const ACCEPT_PAUSE: Duration = Duration::from_millis(500);
/// For the last bytes to callers after Python has ended.
const LAST_ANSWERS: Duration = Duration::from_secs(1);

#[derive(Debug, Error)]
pub enum ServeError {
    #[error("cannot listen on {host}:{port}: {source}")]
    Bind {
        host: String,
        port: u16,
        source: io::Error,
    },
    #[error("the server stopped: {0}")]
    Serve(#[from] io::Error),
    #[error(transparent)]
    Python(#[from] PythonError),
}

/// The public sockets: one, or one for each address of a name such as `localhost`.
#[derive(Debug)]
pub struct Listeners {
    all: Vec<TcpListener>,
    /// Who is asked first. It moves on, so that one that is busy or broken cannot keep the others waiting.
    first: AtomicUsize,
}

impl From<TcpListener> for Listeners {
    fn from(listener: TcpListener) -> Self {
        vec![listener].into()
    }
}

impl From<Vec<TcpListener>> for Listeners {
    fn from(all: Vec<TcpListener>) -> Self {
        Self {
            all,
            first: AtomicUsize::new(0),
        }
    }
}

impl Listeners {
    /// The first address. All of them have the same port.
    pub fn local_addr(&self) -> io::Result<SocketAddr> {
        let first = self.all.first().ok_or(io::ErrorKind::AddrNotAvailable)?;
        first.local_addr()
    }

    async fn accept(&self) -> io::Result<(TcpStream, SocketAddr)> {
        let first = self.first.fetch_add(1, Ordering::Relaxed) % self.all.len().max(1);
        let (later, sooner) = self.all.split_at(first);
        poll_fn(|cx| {
            sooner
                .iter()
                .chain(later)
                .map(|listener| listener.poll_accept(cx))
                .find(Poll::is_ready)
                .unwrap_or(Poll::Pending)
        })
        .await
    }
}

/// Opens the listening sockets, on every address that the host stands for, as Python does. One that is taken is an error:
/// the tools of this machine call 127.0.0.1, and must not reach another program there.
pub async fn bind(config: &Config) -> Result<Listeners, ServeError> {
    listen_on_all(&config.host, config.port)
        .await
        .map_err(|source| ServeError::Bind {
            host: config.host.clone(),
            port: config.port,
            source,
        })
}

async fn listen_on_all(host: &str, mut port: u16) -> io::Result<Listeners> {
    let mut listeners = Vec::new();
    // A hosts file can name the same address twice.
    let mut seen = HashSet::new();
    let mut unavailable = io::Error::from(io::ErrorKind::AddrNotAvailable);
    for mut address in lookup_host((host, port)).await? {
        if !seen.insert(address.ip()) {
            continue;
        }
        address.set_port(port);
        match listen(address) {
            Ok(listener) => {
                // Port 0 means any: the other addresses then get the same one.
                port = listener.local_addr()?.port();
                listeners.push(listener);
            }
            // A name can stand for ::1 on a machine without IPv6.
            Err(error)
                if address.is_ipv6()
                    && matches!(
                        error.kind(),
                        io::ErrorKind::AddrNotAvailable | io::ErrorKind::Unsupported
                    ) =>
            {
                unavailable = error;
            }
            Err(error) => return Err(error),
        }
    }
    if listeners.is_empty() {
        return Err(unavailable);
    }
    Ok(listeners.into())
}

fn loopback_is_free(address: SocketAddr) -> io::Result<()> {
    let loopback: IpAddr = if address.is_ipv6() {
        Ipv6Addr::LOCALHOST.into()
    } else {
        Ipv4Addr::LOCALHOST.into()
    };
    let address = SocketAddr::new(loopback, address.port());
    let socket = Socket::new(Domain::for_address(address), Type::STREAM, None)?;
    #[cfg(unix)]
    socket.set_reuse_address(true)?;
    #[cfg(windows)]
    socket.set_exclusive_address(true)?;
    socket.bind(&address.into())
}

pub(crate) fn listen(address: SocketAddr) -> io::Result<TcpListener> {
    let socket = Socket::new(
        Domain::for_address(address),
        Type::STREAM,
        Some(Protocol::TCP),
    )?;
    if address.is_ipv6() {
        // As asyncio: "::" does not take IPv4 callers too, who would look like ::ffff:127.0.0.1 and count as strangers.
        socket.set_only_v6(true)?;
    }
    // On Unix it allows a quick restart. On Windows it would let two programs share the port.
    #[cfg(unix)]
    socket.set_reuse_address(true)?;
    #[cfg(windows)]
    socket.set_exclusive_address(true)?;
    // "Every address" can succeed next to a program that holds the port on loopback only, where the tools of this machine
    // call. Seen on Windows, and macOS allows it too.
    if address.ip().is_unspecified() {
        loopback_is_free(address)?;
    }
    socket.bind(&address.into())?;
    socket.listen(1024)?;
    socket.set_nonblocking(true)?;
    TcpListener::from_std(socket.into())
}

/// Serves `listeners` with the Python side behind it, until `shutdown` completes or Python cannot be kept running.
pub async fn run(
    listeners: Listeners,
    mut python: PythonSide,
    app_root: &std::path::Path,
    rust_reads: bool,
    rust_engine: RustEngine,
    shutdown: impl Future<Output = ()>,
) -> Result<(), ServeError> {
    let (current, upstream) = watch::channel(None);
    let (stop, stopping) = watch::channel(false);
    let server = tokio::spawn(serve(
        listeners,
        App::new(upstream, app_root).with_rust_reads(rust_reads),
        until(stopping.clone()),
    ));
    // Apart from `stop`: Python ends its turns first, which still need their lines.
    let (hang_up, hung_up) = watch::channel(false);
    let line = open_line(rust_engine, &mut python, hung_up).await;
    let policy = RestartPolicy::default();
    let supervisor = supervise(&python, &policy, &current, stopping);
    tokio::pin!(supervisor);
    let outcome = tokio::select! {
        outcome = &mut supervisor => {
            stop.send_replace(true);
            outcome
        }
        () = shutdown => {
            stop.send_replace(true);
            supervisor.await
        }
    };
    // What still ran here has lost its Python. Dropping it takes no time, and is given little.
    hang_up.send_replace(true);
    if let Some(line) = line {
        let _ = timeout(LAST_ANSWERS, line).await;
    }
    let abort = server.abort_handle();
    match timeout(LAST_ANSWERS, server).await {
        Ok(Ok(served)) => served?,
        Ok(Err(error)) => tracing::error!(%error, "the server task failed"),
        Err(_) => abort.abort(),
    }
    tracing::info!("stopped");
    Ok(outcome?)
}

/// Without it Python does everything itself, so a port that cannot be opened is no reason not to start.
async fn open_line(
    wanted: RustEngine,
    python: &mut PythonSide,
    stop: watch::Receiver<bool>,
) -> Option<JoinHandle<()>> {
    if wanted == RustEngine::OFF {
        return None;
    }
    match Line::bind(wanted, Crates).await {
        Ok(line) => {
            python.line = Some(line.door());
            Some(tokio::spawn(line.serve(stop)))
        }
        Err(error) => {
            tracing::error!(%error, "no line to Python: it runs the turns itself");
            None
        }
    }
}

async fn until(mut stop: watch::Receiver<bool>) {
    stopped(&mut stop).await;
}

/// Serves until `shutdown` completes, then lets running requests finish.
pub async fn serve(
    listeners: impl Into<Listeners>,
    app: App,
    shutdown: impl Future<Output = ()> + Send + 'static,
) -> Result<(), ServeError> {
    serve_with(listeners, app, HEADER_READ_TIMEOUT, shutdown).await
}

/// [`serve`] with another limit for reading the head of a request.
pub async fn serve_with(
    listeners: impl Into<Listeners>,
    app: App,
    header_read_timeout: Duration,
    shutdown: impl Future<Output = ()> + Send + 'static,
) -> Result<(), ServeError> {
    let listeners = listeners.into();
    for listener in &listeners.all {
        tracing::info!(address = %listener.local_addr()?, "listening");
    }
    let mut http = http1::Builder::new();
    http.timer(TokioTimer::new())
        .header_read_timeout(header_read_timeout)
        .max_headers(MAX_HEADERS)
        .preserve_header_case(true);
    let http = Arc::new(http);
    let (stop, stopping) = watch::channel(false);
    let mut connections = JoinSet::new();
    tokio::pin!(shutdown);
    loop {
        tokio::select! {
            () = &mut shutdown => break,
            accepted = listeners.accept() => match accepted {
                Ok((stream, peer)) => {
                    let connection =
                        connection(Arc::clone(&http), stream, peer, app.clone(), stopping.clone());
                    connections.spawn(connection);
                }
                Err(error) => {
                    tracing::warn!(%error, "cannot accept a connection");
                    sleep(ACCEPT_PAUSE).await;
                }
            },
            // Forgets finished connections.
            Some(ended) = connections.join_next() => report(ended),
        }
    }
    drop(listeners);
    stop.send_replace(true);
    while let Some(ended) = connections.join_next().await {
        report(ended);
    }
    Ok(())
}

fn report(ended: Result<(), tokio::task::JoinError>) {
    if let Err(error) = ended
        && error.is_panic()
    {
        tracing::error!("a connection failed unexpectedly");
    }
}

/// Serves one connection. When it ends, so does everything that was running for it, the request to Python included.
async fn connection(
    http: Arc<http1::Builder>,
    stream: TcpStream,
    peer: SocketAddr,
    app: App,
    mut stop: watch::Receiver<bool>,
) {
    if let Err(error) = stream.set_nodelay(true) {
        tracing::debug!(%error, "cannot turn off send delays");
    }
    let service = service_fn(move |request| app.clone().answer(peer, request));
    let connection = http
        .serve_connection(TokioIo::new(stream), service)
        .with_upgrades();
    tokio::pin!(connection);
    let ended = tokio::select! {
        ended = connection.as_mut() => ended,
        () = stopped(&mut stop) => {
            connection.as_mut().graceful_shutdown();
            connection.await
        }
    };
    if let Err(error) = ended {
        tracing::debug!(%error, "a connection broke");
    }
}

/// Completes on Ctrl+C, and on SIGTERM (Unix) or Ctrl+Break (Windows). Fails when a handler cannot be installed.
pub fn shutdown_signal() -> io::Result<impl Future<Output = ()> + Send + 'static> {
    #[cfg(unix)]
    let (mut interrupt, mut terminate) = (
        signal::unix::signal(signal::unix::SignalKind::interrupt())?,
        signal::unix::signal(signal::unix::SignalKind::terminate())?,
    );
    #[cfg(windows)]
    let (mut interrupt, mut terminate) =
        (signal::windows::ctrl_c()?, signal::windows::ctrl_break()?);
    Ok(async move {
        tokio::select! {
            _ = interrupt.recv() => {}
            _ = terminate.recv() => {}
        }
        tracing::info!("shutting down");
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_program_on_loopback_keeps_every_address_from_being_taken() {
        let taken = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let everywhere = SocketAddr::from(([0, 0, 0, 0], taken.local_addr().unwrap().port()));
        // Only the check: listening on every address would make a firewall ask.
        assert!(loopback_is_free(everywhere).is_err());
        drop(taken);
        assert!(loopback_is_free(everywhere).is_ok());
    }

    #[test]
    fn ipv6_does_not_take_ipv4_callers() {
        let address = "[::1]:0".parse().unwrap();
        let runtime = tokio::runtime::Runtime::new().unwrap();
        let _inside = runtime.enter();
        // Not on a machine without IPv6.
        if let Ok(listener) = listen(address) {
            assert!(socket2::SockRef::from(&listener).only_v6().unwrap());
        }
    }
}
