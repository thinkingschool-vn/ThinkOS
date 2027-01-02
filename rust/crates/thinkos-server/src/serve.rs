//! Takes the connections of callers and runs the parts of the server together.

use std::{future::Future, io, net::SocketAddr, sync::Arc, time::Duration};

use hyper::{server::conn::http1, service::service_fn};
use hyper_util::rt::{TokioIo, TokioTimer};
use thiserror::Error;
use tokio::{
    net::TcpStream,
    signal,
    sync::watch,
    task::{JoinHandle, JoinSet},
    time::{sleep, timeout},
};

use crate::{
    App, Config, Limits, Listeners, RustEngine,
    caller::{Caller, turn_away},
    exchange::{self, Call},
    gate::Place,
    line::{Crates, Line},
    python::{PythonError, PythonSide, RestartPolicy, stopped, supervise},
    refusal::warn_busy,
    room::HealthPlaces,
    visitor::TrustedProxies,
};

/// Python takes any number; hyper stops at 100 unless told otherwise.
const MAX_HEADERS: usize = 512;
/// What is kept of a request or an answer on its way. Enough for the fastest line, and little for a thousand slow ones.
const BUFFER: usize = 128 * 1024;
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

/// Serves `listeners` with the Python side behind it, until `shutdown` completes or Python cannot be kept running.
pub async fn run(
    listeners: Listeners,
    mut python: PythonSide,
    config: &Config,
    limits: Limits,
    shutdown: impl Future<Output = ()>,
) -> Result<(), ServeError> {
    let (current, upstream) = watch::channel(None);
    let (stop, stopping) = watch::channel(false);
    let app = App::new(upstream, &config.app_root)
        .with_rust_reads(config.rust_reads)
        .with_limits(limits)
        .with_proxies(TrustedProxies::parse(&config.forwarded_allow_ips));
    let server = tokio::spawn(serve(listeners, app, until(stopping.clone())));
    // Apart from `stop`: Python ends its turns first, which still need their lines.
    let (hang_up, hung_up) = watch::channel(false);
    let line = open_line(config.rust_engine, &mut python, hung_up).await;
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
    let listeners = listeners.into();
    for address in listeners.addresses() {
        tracing::info!(address = %address?, "listening");
    }
    let crowd = Crowd::new(app);
    let (stop, stopping) = watch::channel(false);
    let mut connections = JoinSet::new();
    tokio::pin!(shutdown);
    loop {
        tokio::select! {
            () = &mut shutdown => break,
            accepted = listeners.accept() => match accepted {
                Ok((stream, peer)) => match crowd.let_in(peer) {
                    Some(guest) => {
                        connections.spawn(connection(guest, stream, stopping.clone()));
                    }
                    None => {
                        warn_busy("connections");
                        turn_away(stream);
                    }
                },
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

/// Everybody who is connected.
struct Crowd {
    app: App,
    for_health: HealthPlaces,
    usual: Arc<http1::Builder>,
    hurried: Arc<http1::Builder>,
    /// For a question about the health of the server: one, and soon.
    one_question: Arc<http1::Builder>,
}

/// Somebody who may connect.
struct Guest {
    app: App,
    peer: SocketAddr,
    http: Arc<http1::Builder>,
    /// It may only ask whether the server is alive.
    only_health: bool,
    place: Place,
}

impl Crowd {
    fn new(app: App) -> Self {
        let limits = *app.room().limits();
        let http = |head_time, keep_alive| {
            let mut http = http1::Builder::new();
            http.timer(TokioTimer::new())
                .header_read_timeout(head_time)
                .max_headers(MAX_HEADERS)
                .max_header_size(limits.head_size)
                .max_buf_size(BUFFER)
                .preserve_header_case(true)
                .keep_alive(keep_alive);
            Arc::new(http)
        };
        let soon = limits.head_time_when_crowded.min(limits.head_time);
        Self {
            for_health: HealthPlaces::default(),
            usual: http(limits.head_time, true),
            hurried: http(soon, true),
            one_question: http(soon, false),
            app,
        }
    }

    fn let_in(&self, peer: SocketAddr) -> Option<Guest> {
        let connections = self.app.room().connections();
        let is_crowded = connections.is_half_full();
        let counted = self.app.proxies().counted_peer(peer.ip());
        let place = connections.enter(counted);
        let only_health = place.is_none();
        let http = if only_health {
            &self.one_question
        } else if is_crowded {
            &self.hurried
        } else {
            &self.usual
        };
        Some(Guest {
            place: place.or_else(|| self.for_health.enter(peer.ip()))?,
            app: self.app.clone(),
            peer,
            http: Arc::clone(http),
            only_health,
        })
    }
}

fn report(ended: Result<(), tokio::task::JoinError>) {
    if let Err(error) = ended
        && error.is_panic()
    {
        tracing::error!("a connection failed unexpectedly");
    }
}

/// Serves one connection. When it ends, so does everything that was running for it, see [`exchange::answer`].
async fn connection(guest: Guest, stream: TcpStream, mut stop: watch::Receiver<bool>) {
    let room = guest.app.room();
    let caller = Caller::new(stream, room, guest.place);
    let line = caller.line();
    let left = line.left(room.limits().look_after);
    let service = service_fn(|request| {
        let call = Call {
            peer: guest.peer,
            only_health: guest.only_health,
            line: Arc::clone(&line),
        };
        exchange::answer(guest.app.clone(), call, request)
    });
    let connection = guest
        .http
        .serve_connection(TokioIo::new(caller), service)
        .with_upgrades();
    tokio::pin!(connection, left);
    let ended = tokio::select! {
        ended = connection.as_mut() => ended,
        () = left.as_mut() => return,
        () = stopped(&mut stop) => {
            connection.as_mut().graceful_shutdown();
            tokio::select! {
                ended = connection => ended,
                () = left => return,
            }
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
