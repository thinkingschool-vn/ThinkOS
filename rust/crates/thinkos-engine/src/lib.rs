//! The engine loop of the API providers, as in `server/engine.py`. See `docs/dev/rust/dot-4-dac-ta.md`, section 4.

mod anthropic;
mod anthropic_merge;
mod cc;
mod cc_merge;
mod conversation;
mod errors;
mod guard;
mod http;
mod limits;
mod lines;
mod link;
#[cfg(test)]
mod parity;
mod pyjson;
mod repeat;
mod retry_after;
mod round;
mod text;
mod thinking;
mod tools;
mod words;

pub use errors::stream_error_event;

use thinkos_types::line::{EngineJob, FromEngine, ToEngine, Wire};
use tokio::sync::mpsc::{Receiver, Sender};

/// Runs one prepared turn and sends [`FromEngine::End`] last. Dropping the future, or the other end of either channel,
/// cancels the turn: the request in flight is aborted and no further call goes out.
pub async fn run(job: EngineJob, to_python: Sender<FromEngine>, from_python: Receiver<ToEngine>) {
    let hung_up = to_python.clone();
    tokio::select! {
        biased;
        () = hung_up.closed() => tracing::info!(provider = %job.provider, "the caller left, turn cancelled"),
        () = turn(&job, to_python, from_python) => {}
    }
}

async fn turn(job: &EngineJob, to_python: Sender<FromEngine>, from_python: Receiver<ToEngine>) {
    let mut link = link::Link::new(to_python, from_python, job.observe);
    let outcome = match job.wire {
        Wire::Cc => cc::run(job, &mut link).await,
        Wire::Anthropic => anthropic::run(job, &mut link).await,
    };
    if outcome.is_ok() {
        // Nobody left to tell is the same as told.
        let _ = link.send(FromEngine::End).await;
    }
}
