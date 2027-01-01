//! MCP sessions and the last permission check. See `docs/dev/rust/dot-4-dac-ta.md`, section 5.

mod http;
mod json;
mod lines;
pub mod permission;
mod pipes;
mod protocol;
mod serve;
mod sse;
mod stderr;
mod stdio;

pub use serve::serve;
