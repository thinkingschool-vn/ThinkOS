//! Data types shared by the ThinkOS crates. No I/O lives here.

mod event;

pub use event::{EngineEvent, ErrorEvent, FinalEvent, TextEvent, ToolCallEvent, ToolResultEvent};
