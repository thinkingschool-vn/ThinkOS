//! Copies the bytes of a WebSocket between the caller and Python, without looking at them.

use std::{future::Future, io, time::Duration};

use hyper::upgrade::OnUpgrade;
use hyper_util::rt::TokioIo;
use tokio::io::{AsyncRead, AsyncWrite, AsyncWriteExt, copy, split};

/// How long the other direction may still deliver after one side has ended.
const LINGER: Duration = Duration::from_secs(5);

/// Runs until either side ends. Both connections are closed when this returns.
pub async fn run(caller: OnUpgrade, python: OnUpgrade) {
    let (caller, python) = match tokio::try_join!(caller, python) {
        Ok(ends) => ends,
        Err(error) => {
            tracing::debug!(%error, "a WebSocket ended before it began");
            return;
        }
    };
    join(TokioIo::new(caller), TokioIo::new(python), LINGER).await;
}

async fn join<A, B>(caller: A, python: B, linger: Duration)
where
    A: AsyncRead + AsyncWrite,
    B: AsyncRead + AsyncWrite,
{
    let (caller_read, caller_write) = split(caller);
    let (python_read, python_write) = split(python);
    let up = one_way(caller_read, python_write);
    let down = one_way(python_read, caller_write);
    tokio::pin!(up, down);
    tokio::select! {
        ended = &mut up => finish(ended, down, linger).await,
        ended = &mut down => finish(ended, up, linger).await,
    }
}

/// Copies until `from` ends, then passes the end on.
async fn one_way(
    mut from: impl AsyncRead + Unpin,
    mut to: impl AsyncWrite + Unpin,
) -> io::Result<()> {
    copy(&mut from, &mut to).await?;
    to.shutdown().await
}

/// After a clean end the last bytes of the other direction still arrive. After a broken connection there is nobody left.
async fn finish(
    ended: io::Result<()>,
    other: impl Future<Output = io::Result<()>>,
    linger: Duration,
) {
    if ended.is_ok() {
        // Either way it is over: the result says nothing more.
        let _ = tokio::time::timeout(linger, other).await;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use tokio::io::{AsyncReadExt, duplex};

    const SHORT: Duration = Duration::from_millis(50);

    #[tokio::test]
    async fn the_last_bytes_arrive_after_a_half_close() {
        let (mut caller, caller_end) = duplex(64);
        let (mut python, python_end) = duplex(64);
        let tunnel = tokio::spawn(join(caller_end, python_end, Duration::from_secs(10)));

        caller.write_all(b"bye").await.unwrap();
        caller.shutdown().await.unwrap();
        let mut heard = Vec::new();
        python.read_to_end(&mut heard).await.unwrap();
        assert_eq!(heard, b"bye");
        python.write_all(b"goodbye").await.unwrap();
        drop(python);

        let mut answer = Vec::new();
        caller.read_to_end(&mut answer).await.unwrap();
        assert_eq!(answer, b"goodbye");
        tunnel.await.unwrap();
    }

    #[tokio::test]
    async fn a_side_that_never_ends_is_dropped() {
        for caller_ends in [true, false] {
            let (caller, caller_end) = duplex(64);
            let (python, python_end) = duplex(64);
            let tunnel = tokio::spawn(join(caller_end, python_end, SHORT));
            let (mut ends, mut stays) = if caller_ends {
                (caller, python)
            } else {
                (python, caller)
            };
            ends.shutdown().await.unwrap();
            tokio::time::timeout(Duration::from_secs(5), tunnel)
                .await
                .unwrap()
                .unwrap();
            assert_eq!(stays.read(&mut [0; 8]).await.unwrap(), 0);
        }
    }
}
