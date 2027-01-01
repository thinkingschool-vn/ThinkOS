//! The server in front of the Python one: it takes every connection, keeps Python running and forwards to it. `main.rs`
//! only wires the parts together. See `docs/dev/rust/dot-2-dac-ta.md`.

pub mod body;
mod gate;
mod headers;
mod health;
pub mod line;
mod proxy;
mod python;
pub mod reads;
mod serve;
mod sign_in;
pub mod static_files;
mod tunnel;
mod upstream;

pub use proxy::{App, CurrentUpstream};
pub use python::{NOT_ITS_TURN, PythonError, PythonSide, RestartPolicy, supervise};
pub use serve::{Listeners, ServeError, bind, run, serve, serve_with, shutdown_signal};
pub use sign_in::Judge;
pub use thinkos_config::{Config, ConfigError, RustEngine};
pub use upstream::Upstream;
