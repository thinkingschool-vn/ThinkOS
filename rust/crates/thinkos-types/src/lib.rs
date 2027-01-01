//! Data types shared by the ThinkOS crates. No I/O lives here.

pub mod bridge;
mod clock;
mod event;
pub mod exact;
mod frame;
pub mod line;
pub mod plan;

pub use event::{EngineEvent, ErrorEvent, FinalEvent, TextEvent, ToolCallEvent, ToolResultEvent};
pub use frame::FromLine;
