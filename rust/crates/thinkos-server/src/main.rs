use std::{env, error::Error, process::ExitCode};

use thinkos_config::{Config, Launch, USAGE};
use thinkos_server::{
    Limits, NOT_ITS_TURN, PythonError, PythonSide, ServeError, bind, raise_open_files, run,
    shutdown_signal,
};
use tracing_subscriber::EnvFilter;

fn main() -> ExitCode {
    #[cfg(unix)]
    {
        let args = env::args_os().skip(1).collect::<Vec<_>>();
        if let [first, args @ ..] = args.as_slice()
            && first == GUARD
        {
            return guard(args);
        }
    }
    #[cfg(windows)]
    thinkos_process::keep_own_handles();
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
            match error.downcast_ref() {
                Some(ServeError::Python(PythonError::NotItsTurn)) => ExitCode::from(NOT_ITS_TURN),
                _ => ExitCode::FAILURE,
            }
        }
    }
}

/// The first argument with which this program stands between the server and a child process.
const GUARD: &str = "guard";

#[cfg(unix)]
fn guard(args: &[std::ffi::OsString]) -> ExitCode {
    let code = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .and_then(|runtime| runtime.block_on(thinkos_process::guard::run(args)));
    match code {
        // As the program left, whatever the number.
        Ok(code) => std::process::exit(code),
        Err(error) => {
            eprintln!("thinkos-server guard: {error}");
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
        Launch::Version => {
            println!("thinkos-server {}", env!("THINKOS_BUILD_ID"));
            return Ok(());
        }
    };
    thinkos_process::set_guard(vec![env::current_exe()?.into(), GUARD.into()]);
    // Before anything opens one: this process holds the sockets of every caller.
    let limits = Limits::for_open_files(raise_open_files());
    let runtime = tokio::runtime::Builder::new_multi_thread()
        .enable_all()
        .build()?;
    let outcome = runtime.block_on(async {
        let shutdown = shutdown_signal()?;
        let listeners = bind(&config).await?;
        let port = listeners.local_addr()?.port();
        let python = PythonSide::new(&config, port);
        Ok(run(listeners, python, &config, limits, shutdown).await?)
    });
    // Not waiting for blocking threads: one may read the output of a process that Python left behind.
    runtime.shutdown_background();
    outcome
}
