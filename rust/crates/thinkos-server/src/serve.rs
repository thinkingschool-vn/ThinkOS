use std::{future::Future, io};

use thiserror::Error;
use tokio::{net::TcpListener, signal};

use crate::{Config, router};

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
}

/// Opens the listening socket.
pub async fn bind(config: &Config) -> Result<TcpListener, ServeError> {
    TcpListener::bind((config.host.as_str(), config.port))
        .await
        .map_err(|source| ServeError::Bind {
            host: config.host.clone(),
            port: config.port,
            source,
        })
}

/// Serves until `shutdown` completes, then lets running requests finish.
pub async fn serve(
    listener: TcpListener,
    shutdown: impl Future<Output = ()> + Send + 'static,
) -> Result<(), ServeError> {
    tracing::info!(address = %listener.local_addr()?, "listening");
    axum::serve(listener, router())
        .with_graceful_shutdown(shutdown)
        .await?;
    tracing::info!("stopped");
    Ok(())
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
