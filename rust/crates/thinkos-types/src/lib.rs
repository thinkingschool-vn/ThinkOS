//! Data types shared by the ThinkOS crates. No I/O lives here.

pub mod bridge;
mod event;
pub mod plan;

pub use event::{EngineEvent, ErrorEvent, FinalEvent, TextEvent, ToolCallEvent, ToolResultEvent};
