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
    /// As [`Self::Close`], after it has heard everything that Python sent before.
    HearOut(Duration),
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
        let hear_out = matches!(on_loss, OnLoss::HearOut(_));
        let mut listening = pin!(listen(frames, arriving, hear_out).fuse());
        let all_said = tokio::select! {
            () = &mut listening => false,
            all_said = work_and_speak(work.as_mut(), leaving, &mut writer) => all_said,
        };
        if all_said && writer.shutdown().await.is_ok() {
            // Nothing is left that could be late.
            let _ = timeout(GOODBYE, &mut listening).await;
        }
        if let OnLoss::HearOut(limit) = on_loss
            && !all_said
            && !listening.is_terminated()
            && !work.is_terminated()
        {
            // The line broke while the work spoke. Both ends move: what waits may be more than the channel holds.
            let heard = async {
                tokio::select! {
                    () = &mut listening => {}
                    () = &mut work => {}
                }
            };
            let _ = timeout(limit, heard).await;
        }
        all_said
    };
    // Both ends of its channels are gone here.
    if let OnLoss::Close(limit) | OnLoss::HearOut(limit) = on_loss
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
    hear_out: bool,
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
                let Ok(Some(line)) = line else { break };
                let Some(frame) = In::from_line(&line) else {
                    // Without the error: it can quote what was sent.
                    tracing::warn!("Python sent a frame that is not valid, closing its line");
                    break;
                };
                held += line.len();
                waiting.push_back((frame, line.len()));
            }
        }
    }
    if hear_out {
        for (frame, _) in waiting {
            if arriving.send(frame).await.is_err() {
                return;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use std::cell::Cell;

    use super::*;
    use thinkos_types::line::{FromClock, ToClock};

    #[tokio::test]
    async fn a_work_that_hears_out_gets_every_frame_of_a_python_that_is_gone() {
        const FRAMES: usize = 200;
        for speaks_first in [false, true] {
            let (mut python, rust) = tokio::io::duplex(1024 * 1024);
            for key in 0..FRAMES {
                let line = format!("{{\"type\":\"settled\",\"key\":\"{key}\"}}\n");
                python.write_all(line.as_bytes()).await.unwrap();
            }
            drop(python);
            let (reader, writer) = tokio::io::split(rust);
            let heard = Cell::new(0);
            let work = |to: mpsc::Sender<FromClock>, mut from: mpsc::Receiver<ToClock>| {
                let heard = &heard;
                async move {
                    if speaks_first {
                        let _ = to.send(FromClock::AskDue { id: 1 }).await;
                        to.closed().await;
                    }
                    while from.recv().await.is_some() {
                        heard.set(heard.get() + 1);
                    }
                }
            };
            let limit = OnLoss::HearOut(Duration::from_secs(10));
            relay(Frames::new(reader), writer, limit, work).await;
            assert_eq!(heard.get(), FRAMES, "{speaks_first}");
        }
    }
}
