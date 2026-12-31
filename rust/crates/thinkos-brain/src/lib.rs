//! Read-only work on brain folders that answers exactly as the Python server does.
//! See `docs/dev/rust/dot-3-dac-ta.md`, sections 5 and 6. Every call blocks.
//!
//! An error means "let Python answer": it is returned instead of an answer that
//! could differ from the Python one.

mod fsutil;
mod graph;
mod parallel;
#[doc(hidden)]
pub mod probe;
mod pytext;
mod search;

pub use graph::{GraphAnswer, GraphCache};
pub use search::files_search;

#[derive(Debug, thiserror::Error)]
pub enum BrainError {
    /// Something on disk that Python treats in a way this crate cannot repeat.
    #[error("left to Python: {0}")]
    Unsupported(&'static str),
    /// The same of what was asked for. The folder is not to blame.
    #[error("question left to Python: {0}")]
    Question(&'static str),
    #[error("nobody waits for the answer any more")]
    Cancelled,
    #[error("could not read the folder: {0}")]
    Io(#[from] std::io::Error),
    #[error("could not write the answer: {0}")]
    Json(#[from] serde_json::Error),
}
