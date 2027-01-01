//! Child processes whose whole tree can be ended. See `docs/dev/rust/dot-4-dac-ta.md`, section 6.

#[cfg(unix)]
pub mod guard;
#[cfg(windows)]
mod own_handles;
mod serve;
mod text;
mod tree;
#[cfg(unix)]
mod unix;
#[cfg(windows)]
mod windows;

#[cfg(windows)]
pub use own_handles::keep_own_handles;
pub use serve::serve;
pub use tree::{Leftovers, TreeChild, guard_is_set, set_guard};
