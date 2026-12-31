//! Data types shared by the ThinkOS crates. No I/O lives here.

pub mod bridge;
mod event;

pub use event::{EngineEvent, ErrorEvent, FinalEvent, TextEvent, ToolCallEvent, ToolResultEvent};
