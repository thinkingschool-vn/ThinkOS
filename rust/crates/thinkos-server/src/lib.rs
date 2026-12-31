//! ThinkOS HTTP server: configuration, routes and the serve loop. `main.rs` only wires them together.

mod app;
mod config;
mod serve;

pub use app::router;
pub use config::{Config, ConfigError};
pub use serve::{ServeError, bind, serve, shutdown_signal};
