use std::{env, error::Error, process::ExitCode};

use thinkos_config::{Config, Launch, USAGE};
use thinkos_server::{PythonSide, bind, run, shutdown_signal};
use tracing_subscriber::EnvFilter;

fn main() -> ExitCode {
    tracing_subscriber::fmt()
        .with_env_filter(
            EnvFilter::try_from_default_env().unwrap_or_else(|_| EnvFilter::new("info")),
        )
        .with_writer(std::io::stderr)
        .init();
    match start() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            // Not through tracing: RUST_LOG must not be able to hide why the server did not start.
            eprintln!("thinkos-server: {error}");
            ExitCode::FAILURE
        }
    }
}

fn start() -> Result<(), Box<dyn Error>> {
    let config = match Config::load(env::args_os().skip(1))? {
        Launch::Run(config) => config,
        Launch::Help => {
            print!("{USAGE}");
            return Ok(());
        }
    };
    let runtime = tokio::runtime::Builder::new_multi_thread()
        .enable_all()
        .build()?;
    let outcome = runtime.block_on(async {
        let shutdown = shutdown_signal()?;
        let listeners = bind(&config).await?;
        let port = listeners.local_addr()?.port();
        let python = PythonSide::new(config.python, &config.app_root, &config.host, port);
        Ok(run(
            listeners,
            python,
            &config.app_root,
            config.rust_reads,
            shutdown,
        )
        .await?)
    });
    // Not waiting for blocking threads: one may read the output of a process that Python left behind.
    runtime.shutdown_background();
    outcome
}
