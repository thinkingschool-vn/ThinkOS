//! The last check before a tool call leaves: `classify` and `allowed` of `server/mcp_catalog.py`. Where Python reads
//! something unknown as "everything is allowed", this says no.

mod classify;
mod judge;
mod pattern;
mod rule;
mod sql;
mod text;

pub use classify::{Class, WRITE_HINTS, classify};
pub use judge::{Mode, Perm, allowed, effective_perm, judge, stricter};
pub use sql::is_read_only_sql;
