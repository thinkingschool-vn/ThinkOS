//! Joins one connection to the work it asked for.

use std::{collections::VecDeque, pin::pin, time::Duration};

use futures_util::future::{FusedFuture, FutureExt};
use serde::Serialize;
use thinkos_types::{FromLine, line::MAX_LINE_BYTES};
use tokio::{
    io::{AsyncRead, AsyncWrite, AsyncWriteExt},
    sync::mpsc,
    time::timeout,
};

use super::frames::Frames;

const CHANNEL: usize = 32;
/// Python closes first when all is well: closing with unread bytes in the socket can destroy the last frames.
const GOODBYE: Duration = Duration::from_secs(2);

/// What a broken connection does to the work.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum OnLoss {
    /// Dropped where it stands.
    Drop,
    /// It hears that nobody is there any more and has this long to put things in order. The socket closes after that:
    /// Python waits for it, and then knows that no process is left.
    Close(Duration),
}

/// Runs `work` until it ends or the connection does.
pub async fn relay<In, Out, Work>(
    frames: Frames<impl AsyncRead + Unpin>,
    mut writer: impl AsyncWrite + Unpin,
    on_loss: OnLoss,
    work: impl FnOnce(mpsc::Sender<Out>, mpsc::Receiver<In>) -> Work,
) where
    In: FromLine,
    Out: Serialize,
    Work: Future<Output = ()>,
{
    let (to_python, leaving) = mpsc::channel(CHANNEL);
    let (arriving, from_python) = mpsc::channel(CHANNEL);
    let mut work = pin!(work(to_python, from_python).fuse());
    let all_said = {
        let mut listening = pin!(listen(frames, arriving));
        let all_said = tokio::select! {
            () = &mut listening => false,
            all_said = work_and_speak(work.as_mut(), leaving, &mut writer) => all_said,
        };
        if all_said && writer.shutdown().await.is_ok() {
            // Nothing is left that could be late.
            let _ = timeout(GOODBYE, listening).await;
        }
        all_said
    };
    // Both ends of its channels are gone here.
    if let OnLoss::Close(limit) = on_loss
        && !all_said
        && !work.is_terminated()
        && timeout(limit, work).await.is_err()
    {
        tracing::warn!("the work of a line took too long to close");
    }
}

async fn work_and_speak<Out: Serialize>(
    mut work: impl Future<Output = ()> + Unpin,
    leaving: mpsc::Receiver<Out>,
    writer: &mut (impl AsyncWrite + Unpin),
) -> bool {
    let mut speaking = pin!(speak(leaving, writer));
    tokio::select! {
        () = &mut work => speaking.await,
        all_said = &mut speaking => {
            if all_said {
                work.await;
            }
            all_said
        }
    }
}

/// True when the work has nothing more to say and all of it was sent.
async fn speak<Out: Serialize>(
    mut leaving: mpsc::Receiver<Out>,
    writer: &mut (impl AsyncWrite + Unpin),
) -> bool {
    while let Some(frame) = leaving.recv().await {
        if let Err(error) = send(writer, &frame).await {
            tracing::debug!(%error, "a line to Python broke");
            return false;
        }
    }
    true
}

pub async fn send(
    writer: &mut (impl AsyncWrite + Unpin),
    frame: &impl Serialize,
) -> std::io::Result<()> {
    let mut line = serde_json::to_vec(frame)?;
    line.push(b'\n');
    writer.write_all(&line).await?;
    writer.flush().await
}

/// Reads until the connection ends or says something that is no frame. It reads on while the work is busy, as only a
/// read can tell that Python is gone; what waits meanwhile may be as long as one longest line.
async fn listen<In: FromLine>(
    mut frames: Frames<impl AsyncRead + Unpin>,
    arriving: mpsc::Sender<In>,
) {
    let mut waiting: VecDeque<(In, usize)> = VecDeque::new();
    let mut held = 0;
    loop {
        tokio::select! {
            place = arriving.reserve(), if !waiting.is_empty() => match (place, waiting.pop_front()) {
                (Ok(place), Some((frame, size))) => {
                    held -= size;
                    place.send(frame);
                }
                // The work no longer listens, but may still have something to say.
                _ => {
                    waiting.clear();
                    held = 0;
                }
            },
            line = frames.next(), if held < MAX_LINE_BYTES => {
                let Ok(Some(line)) = line else { return };
                let Some(frame) = In::from_line(&line) else {
                    // Without the error: it can quote what was sent.
                    tracing::warn!("Python sent a frame that is not valid, closing its line");
                    return;
                };
                held += line.len();
                waiting.push_back((frame, line.len()));
            }
        }
    }
}
