//! HTTP clients that reach a server the way httpx would in the Python process. Python works the settings out and sends
//! them (`net_for` in `server/thinkos_line.py`); nothing here reads the environment or the settings of the system.
//! See `docs/dev/rust/dot-4-dac-ta.md`, section 3.

mod client;
mod connect;
mod decode;
#[cfg(windows)]
mod eager;
mod problem;
mod proxy;
mod reqwest_client;
mod timed;
mod tls;
mod trusted;

pub use client::{Client, Limits, Response};
pub use problem::Problem;
pub use reqwest_client::reqwest_builder;
