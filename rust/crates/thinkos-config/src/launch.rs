use std::{
    ffi::OsString,
    path::{Path, PathBuf},
};

use thiserror::Error;

use crate::RustEngine;

const DEFAULT_HOST: &str = "127.0.0.1";
const DEFAULT_PORT: u16 = 7787;

const BRIDGE_SCRIPT: [&str; 2] = ["server", "thinkos_bridge.py"];
#[cfg(windows)]
const VENV_PYTHON: [&str; 3] = [".venv", "Scripts", "python.exe"];
#[cfg(not(windows))]
const VENV_PYTHON: [&str; 3] = [".venv", "bin", "python"];

pub const USAGE: &str = "\
Usage: thinkos-server [options]

  --host <address>    address to listen on (THINKOS_HOST, default 127.0.0.1)
  --port <number>     port to listen on (THINKOS_PORT, default 7787)
  --python <path>     Python of the server (THINKOS_PYTHON, default .venv in the app root)
  --app-root <dir>    folder holding server/ and dashboard/ (THINKOS_APP_ROOT, default searched upwards)
  -h, --help          show this text
  --version           show the build id: the same sources give the same one

A value can also be written as --port=8000. A flag wins over its variable.
THINKOS_RUST_READS=0 leaves every read to Python.
THINKOS_RUST_ENGINE lists the parts done here: api,mcp,process,jobs (default api,mcp,jobs). 0 leaves all to Python.
";

/// Where the server listens.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Config {
    pub host: String,
    pub port: u16,
    /// The interpreter that runs the Python server.
    pub python: PathBuf,
    /// The folder that holds `server/` and `dashboard/`.
    pub app_root: PathBuf,
    /// Whether this server does the reads that Python hands over. Off, Python does them all.
    pub rust_reads: bool,
    /// Which parts of the work of Python this server does.
    pub rust_engine: RustEngine,
    /// Which proxies may say where a request comes from, the way uvicorn reads `FORWARDED_ALLOW_IPS`.
    pub forwarded_allow_ips: String,
}

/// What the command line asked for.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Launch {
    Run(Config),
    Help,
    Version,
}

#[derive(Debug, Error, PartialEq, Eq)]
pub enum ConfigError {
    #[error("{name}={value:?} is not a port number (0 to 65535)")]
    InvalidPort { name: String, value: String },
    #[error("THINKOS_RUST_ENGINE={0:?} is not a list of api, mcp, process and jobs, or 0")]
    InvalidRustEngine(String),
    #[error("unknown argument {0:?}, see --help")]
    UnknownArgument(String),
    #[error("{0} needs a value, see --help")]
    MissingValue(String),
    #[error("server/thinkos_bridge.py was not found: pass --app-root or set THINKOS_APP_ROOT")]
    AppRootNotFound,
    #[error("no Python at {0:?}: pass --python or set THINKOS_PYTHON")]
    PythonNotFound(PathBuf),
}

/// The command line, read.
enum Asked {
    Help,
    Version,
    Run(Flags),
}

/// The values given on the command line.
#[derive(Default)]
struct Flags {
    host: Option<OsString>,
    port: Option<OsString>,
    python: Option<OsString>,
    app_root: Option<OsString>,
}

/// Everything the search looks at, so that tests need no real layout on disk.
struct Surroundings<'a> {
    env: &'a dyn Fn(&str) -> Option<OsString>,
    is_file: &'a dyn Fn(&Path) -> bool,
    current_dir: Option<PathBuf>,
    executable: Option<PathBuf>,
}

impl Config {
    /// Reads the command line (without the program name), then the environment.
    pub fn load(args: impl IntoIterator<Item = OsString>) -> Result<Launch, ConfigError> {
        with_process(|around| resolve(args.into_iter().collect(), around))
    }

    /// Like [`Config::load`] with no flags.
    pub fn from_env() -> Result<Self, ConfigError> {
        with_process(|around| build(Flags::default(), around))
    }
}

fn with_process<T>(run: impl FnOnce(&Surroundings) -> T) -> T {
    run(&Surroundings {
        env: &|name| std::env::var_os(name),
        is_file: &|path| path.is_file(),
        current_dir: std::env::current_dir().ok(),
        executable: std::env::current_exe().ok(),
    })
}

fn resolve(args: Vec<OsString>, around: &Surroundings) -> Result<Launch, ConfigError> {
    match parse(args)? {
        Asked::Help => Ok(Launch::Help),
        Asked::Version => Ok(Launch::Version),
        Asked::Run(flags) => build(flags, around).map(Launch::Run),
    }
}

fn parse(args: Vec<OsString>) -> Result<Asked, ConfigError> {
    let mut flags = Flags::default();
    let mut args = args.into_iter();
    while let Some(arg) = args.next() {
        let unknown = || ConfigError::UnknownArgument(arg.to_string_lossy().into_owned());
        let (name, inline) = match arg.to_str() {
            Some("-h" | "--help") => return Ok(Asked::Help),
            Some("--version") => return Ok(Asked::Version),
            Some(text) => match text.split_once('=') {
                Some((name, value)) => (name, Some(OsString::from(value))),
                None => (text, None),
            },
            None => return Err(unknown()),
        };
        let slot = match name {
            "--host" => &mut flags.host,
            "--port" => &mut flags.port,
            "--python" => &mut flags.python,
            "--app-root" => &mut flags.app_root,
            _ => return Err(unknown()),
        };
        let value = inline
            .or_else(|| {
                args.next()
                    .filter(|next| !next.to_string_lossy().starts_with("--"))
            })
            .ok_or_else(|| ConfigError::MissingValue(name.to_owned()))?;
        // A blank flag leaves the variable in charge.
        if let Some(value) = not_blank(value) {
            *slot = Some(value);
        }
    }
    Ok(Asked::Run(flags))
}

fn build(flags: Flags, around: &Surroundings) -> Result<Config, ConfigError> {
    let host = flags
        .host
        .or_else(|| setting(around.env, "HOST").map(|(_, value)| value))
        .map_or_else(
            || DEFAULT_HOST.into(),
            |host| host.to_string_lossy().into_owned(),
        );
    let port = flags
        .port
        .map(|value| ("--port".to_owned(), value))
        .or_else(|| setting(around.env, "PORT"));
    let port = match port {
        None => DEFAULT_PORT,
        Some((name, value)) => {
            let value = value.to_string_lossy().into_owned();
            match value.parse() {
                Ok(port) => port,
                Err(_) => return Err(ConfigError::InvalidPort { name, value }),
            }
        }
    };
    let given = |flag: Option<OsString>, variable: &str| {
        flag.or_else(|| (around.env)(variable).and_then(not_blank))
            .map(PathBuf::from)
    };
    let app_root = match given(flags.app_root, "THINKOS_APP_ROOT") {
        Some(root) => root,
        None => find_app_root(around).ok_or(ConfigError::AppRootNotFound)?,
    };
    let python = match given(flags.python, "THINKOS_PYTHON") {
        Some(python) => python,
        None => {
            let python = join(&app_root, &VENV_PYTHON);
            if !(around.is_file)(&python) {
                return Err(ConfigError::PythonNotFound(python));
            }
            python
        }
    };
    Ok(Config {
        host,
        port,
        python,
        app_root,
        rust_reads: !is_off((around.env)("THINKOS_RUST_READS")),
        rust_engine: rust_engine((around.env)("THINKOS_RUST_ENGINE"))?,
        // Blank trusts nobody, as in uvicorn.
        forwarded_allow_ips: (around.env)("FORWARDED_ALLOW_IPS").map_or_else(
            || DEFAULT_HOST.into(),
            |list| list.to_string_lossy().into_owned(),
        ),
    })
}

fn rust_engine(list: Option<OsString>) -> Result<RustEngine, ConfigError> {
    let list = list.unwrap_or_default().to_string_lossy().into_owned();
    RustEngine::parse(&list).ok_or(ConfigError::InvalidRustEngine(list))
}

fn is_off(switch: Option<OsString>) -> bool {
    let switch = switch.unwrap_or_default().to_string_lossy().to_lowercase();
    matches!(switch.trim(), "0" | "false" | "no" | "off")
}

/// The nearest folder with the bridge script, above the current folder first and then above the executable.
fn find_app_root(around: &Surroundings) -> Option<PathBuf> {
    let from_current = around.current_dir.iter().flat_map(|dir| dir.ancestors());
    let from_executable = around
        .executable
        .iter()
        .flat_map(|file| file.ancestors().skip(1));
    from_current
        .chain(from_executable)
        .filter(|dir| !dir.as_os_str().is_empty())
        .find(|dir| (around.is_file)(&join(dir, &BRIDGE_SCRIPT)))
        .map(Path::to_path_buf)
}

fn join(root: &Path, parts: &[&str]) -> PathBuf {
    parts
        .iter()
        .fold(root.to_path_buf(), |path, part| path.join(part))
}

/// Trimmed, and `None` when nothing is left. A value that is not Unicode (a path) is kept as it is.
fn not_blank(value: OsString) -> Option<OsString> {
    match value.to_str() {
        Some(text) => Some(text.trim())
            .filter(|text| !text.is_empty())
            .map(OsString::from),
        None => Some(value),
    }
}

/// The first of `THINKOS_<key>` and `JAVIS_<key>` that is set, with its name. A blank value counts as not set, so an
/// empty host can never open the server to every network interface.
fn setting(env: &dyn Fn(&str) -> Option<OsString>, key: &str) -> Option<(String, OsString)> {
    ["THINKOS", "JAVIS"].into_iter().find_map(|prefix| {
        let name = format!("{prefix}_{key}");
        let value = not_blank(env(&name)?)?;
        Some((name, value))
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    const ROOT: &str = "repo";

    fn venv_python(root: &str) -> PathBuf {
        let parts = if cfg!(windows) {
            [".venv", "Scripts", "python.exe"]
        } else {
            [".venv", "bin", "python"]
        };
        parts
            .iter()
            .fold(PathBuf::from(root), |path, part| path.join(part))
    }

    fn bridge(root: &str) -> PathBuf {
        Path::new(root).join("server").join("thinkos_bridge.py")
    }

    fn launch(
        args: &[&str],
        env: &[(&str, &str)],
        files: &[PathBuf],
        current_dir: &str,
        executable: &str,
    ) -> Result<Launch, ConfigError> {
        let env_of = |name: &str| {
            env.iter()
                .find(|(key, _)| *key == name)
                .map(|(_, value)| OsString::from(value))
        };
        let is_file = |path: &Path| files.iter().any(|file| file == path);
        resolve(
            args.iter().map(OsString::from).collect(),
            &Surroundings {
                env: &env_of,
                is_file: &is_file,
                current_dir: Some(current_dir.into()),
                executable: Some(executable.into()),
            },
        )
    }

    /// A run inside a checkout that has its virtual environment.
    fn run(args: &[&str], env: &[(&str, &str)]) -> Result<Config, ConfigError> {
        let files = [bridge(ROOT), venv_python(ROOT)];
        match launch(args, env, &files, ROOT, "bin/thinkos-server")? {
            Launch::Run(config) => Ok(config),
            other => panic!("{other:?}"),
        }
    }

    fn load(env: &[(&str, &str)]) -> Result<(String, u16), ConfigError> {
        run(&[], env).map(|config| (config.host, config.port))
    }

    fn config(host: &str, port: u16) -> Result<(String, u16), ConfigError> {
        Ok((host.into(), port))
    }

    #[test]
    fn listens_on_loopback_by_default() {
        assert_eq!(load(&[]), config("127.0.0.1", 7787));
    }

    #[test]
    fn falls_back_to_the_old_names() {
        let env = [("JAVIS_HOST", "0.0.0.0"), ("JAVIS_PORT", "8000")];
        assert_eq!(load(&env), config("0.0.0.0", 8000));
    }

    #[test]
    fn new_names_win_over_old_names() {
        let env = [
            ("JAVIS_HOST", "0.0.0.0"),
            ("JAVIS_PORT", "broken"),
            ("THINKOS_HOST", "::1"),
            ("THINKOS_PORT", " 9000 "),
        ];
        assert_eq!(load(&env), config("::1", 9000));
    }

    #[test]
    fn blank_values_count_as_not_set() {
        let env = [
            ("THINKOS_HOST", " "),
            ("THINKOS_PORT", ""),
            ("JAVIS_PORT", "8000"),
        ];
        assert_eq!(load(&env), config("127.0.0.1", 8000));
    }

    #[test]
    fn a_bad_port_names_the_variable_it_came_from() {
        for (name, value) in [("THINKOS_PORT", "70000"), ("JAVIS_PORT", "abc")] {
            let error = load(&[(name, value)]).unwrap_err().to_string();
            assert!(error.contains(name) && error.contains(value), "{error}");
        }
    }

    #[test]
    fn flags_win_over_the_environment() {
        let env = [
            ("THINKOS_HOST", "0.0.0.0"),
            ("THINKOS_PORT", "broken"),
            ("THINKOS_PYTHON", "from-env"),
            ("THINKOS_APP_ROOT", "env-root"),
        ];
        let args = [
            "--host",
            "::1",
            "--port=9000",
            "--python",
            "from-flag",
            "--app-root=flag-root",
        ];
        let config = run(&args, &env).unwrap();
        assert_eq!((config.host.as_str(), config.port), ("::1", 9000));
        assert_eq!(config.python, PathBuf::from("from-flag"));
        assert_eq!(config.app_root, PathBuf::from("flag-root"));
    }

    #[test]
    fn reads_are_done_here_unless_switched_off() {
        assert!(run(&[], &[]).unwrap().rust_reads);
        for (value, expected) in [("0", false), (" Off ", false), ("1", true), ("", true)] {
            let config = run(&[], &[("THINKOS_RUST_READS", value)]).unwrap();
            assert_eq!(config.rust_reads, expected, "{value:?}");
        }
    }

    #[test]
    fn the_trusted_proxies_are_those_of_uvicorn() {
        let trusted = |env: &[(&str, &str)]| run(&[], env).unwrap().forwarded_allow_ips;
        assert_eq!(trusted(&[]), "127.0.0.1");
        assert_eq!(trusted(&[("FORWARDED_ALLOW_IPS", "")]), "");
        assert_eq!(trusted(&[("FORWARDED_ALLOW_IPS", "*")]), "*");
    }

    #[test]
    fn the_parts_of_a_turn_are_chosen_by_name() {
        let chosen = |env: &[(&str, &str)]| run(&[], env).map(|config| config.rust_engine);
        assert_eq!(chosen(&[]), Ok(RustEngine::default()));
        let off = [("THINKOS_RUST_ENGINE", "0")];
        assert_eq!(chosen(&off), Ok(RustEngine::OFF));
        let error = chosen(&[("THINKOS_RUST_ENGINE", "apo")]).unwrap_err();
        assert!(error.to_string().contains("apo"), "{error}");
        assert!(USAGE.contains("default api,mcp,jobs"));
    }

    #[test]
    fn a_blank_flag_counts_as_not_set() {
        let env = [("THINKOS_HOST", "::1")];
        let config = run(&["--host= ", "--port", ""], &env).unwrap();
        assert_eq!((config.host.as_str(), config.port), ("::1", 7787));
    }

    #[test]
    fn a_bad_port_flag_is_named() {
        let error = run(&["--port", "abc"], &[]).unwrap_err().to_string();
        assert!(error.contains("--port") && error.contains("abc"), "{error}");
    }

    #[test]
    fn unknown_arguments_and_missing_values_are_errors() {
        for args in [["--hots=x"], ["serve"], ["-p"]] {
            assert_eq!(
                run(&args, &[]),
                Err(ConfigError::UnknownArgument(args[0].into()))
            );
        }
        for args in [&["--host"][..], &["--host", "--port", "1"][..]] {
            assert_eq!(
                run(args, &[]),
                Err(ConfigError::MissingValue("--host".into()))
            );
        }
    }

    #[test]
    fn help_needs_no_installation() {
        for flag in ["--help", "-h"] {
            let launched = launch(&[flag], &[], &[], "nowhere", "nowhere/x");
            assert_eq!(launched, Ok(Launch::Help));
        }
        let launched = launch(&["--version"], &[], &[], "nowhere", "nowhere/x");
        assert_eq!(launched, Ok(Launch::Version));
        for flag in ["--host", "--port", "--python", "--app-root"] {
            assert!(USAGE.contains(flag), "{flag}");
        }
    }

    #[test]
    fn the_app_root_is_searched_upwards_from_the_current_folder_first() {
        let files = [bridge("here"), bridge("there"), venv_python("here")];
        let launched = launch(&[], &[], &files, "here/a/b", "there/target/thinkos-server");
        let Ok(Launch::Run(config)) = launched else {
            panic!("{launched:?}");
        };
        assert_eq!(config.app_root, PathBuf::from("here"));
        assert_eq!(config.python, venv_python("here"));
    }

    #[test]
    fn the_app_root_is_searched_upwards_from_the_executable_next() {
        let files = [bridge("there"), venv_python("there")];
        let launched = launch(&[], &[], &files, "home/a", "there/target/thinkos-server");
        let Ok(Launch::Run(config)) = launched else {
            panic!("{launched:?}");
        };
        assert_eq!(config.app_root, PathBuf::from("there"));
    }

    #[test]
    fn a_missing_app_root_or_python_is_an_error() {
        let launched = launch(&[], &[], &[], "a", "b/c");
        assert_eq!(launched, Err(ConfigError::AppRootNotFound));
        let launched = launch(&[], &[], &[bridge("a")], "a", "b/c");
        assert_eq!(launched, Err(ConfigError::PythonNotFound(venv_python("a"))));
    }

    #[test]
    fn a_given_python_needs_no_virtual_environment() {
        let env = [("THINKOS_PYTHON", "python3")];
        let launched = launch(&[], &env, &[bridge("a")], "a", "b/c");
        let Ok(Launch::Run(config)) = launched else {
            panic!("{launched:?}");
        };
        assert_eq!(config.python, PathBuf::from("python3"));
    }
}
