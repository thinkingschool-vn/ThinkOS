//! The server in front of the Python one: it takes every connection, keeps Python running and forwards to it. `main.rs`
//! only wires the parts together. See `docs/dev/rust/dot-2-dac-ta.md`.

pub mod body;
mod caller;
mod exchange;
mod gate;
mod headers;
mod health;
mod limits;
pub mod line;
mod link;
mod listen;
mod open_files;
mod patience;
mod proxy;
mod python;
pub mod reads;
mod refusal;
mod room;
mod serve;
mod sign_in;
pub mod static_files;
mod tunnel;
mod upstream;
mod visitor;

pub use limits::Limits;
pub use listen::{Listeners, bind};
pub use open_files::raise_open_files;
pub use proxy::{App, CurrentUpstream};
pub use python::{NOT_ITS_TURN, PythonError, PythonSide, RestartPolicy, supervise};
pub use serve::{ServeError, run, serve, shutdown_signal};
pub use sign_in::Judge;
pub use thinkos_config::{Config, ConfigError, RustEngine};
pub use upstream::Upstream;
pub use visitor::TrustedProxies;
