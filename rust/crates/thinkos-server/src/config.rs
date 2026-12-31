use thiserror::Error;

const DEFAULT_HOST: &str = "127.0.0.1";
const DEFAULT_PORT: u16 = 7777;

/// Where the server listens.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Config {
    pub host: String,
    pub port: u16,
}

#[derive(Debug, Error, PartialEq, Eq)]
pub enum ConfigError {
    #[error("{name}={value:?} is not a port number (0 to 65535)")]
    InvalidPort { name: String, value: String },
}

impl Config {
    /// Reads `THINKOS_HOST` and `THINKOS_PORT`, then the old `JAVIS_*` names, then the defaults.
    pub fn from_env() -> Result<Self, ConfigError> {
        Self::from_lookup(|name| {
            std::env::var_os(name).map(|value| value.to_string_lossy().into_owned())
        })
    }

    fn from_lookup(lookup: impl Fn(&str) -> Option<String>) -> Result<Self, ConfigError> {
        let host = setting(&lookup, "HOST").map_or_else(|| DEFAULT_HOST.into(), |(_, host)| host);
        let port = match setting(&lookup, "PORT") {
            None => DEFAULT_PORT,
            Some((name, value)) => match value.parse() {
                Ok(port) => port,
                Err(_) => return Err(ConfigError::InvalidPort { name, value }),
            },
        };
        Ok(Self { host, port })
    }
}

/// The first of `THINKOS_<key>` and `JAVIS_<key>` that is set, with its name. A blank value counts as not set, so an
/// empty host can never open the server to every network interface.
fn setting(lookup: impl Fn(&str) -> Option<String>, key: &str) -> Option<(String, String)> {
    ["THINKOS", "JAVIS"].into_iter().find_map(|prefix| {
        let name = format!("{prefix}_{key}");
        let value = lookup(&name)?.trim().to_owned();
        (!value.is_empty()).then_some((name, value))
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn load(env: &[(&str, &str)]) -> Result<Config, ConfigError> {
        Config::from_lookup(|name| {
            env.iter()
                .find(|(key, _)| *key == name)
                .map(|(_, value)| (*value).to_owned())
        })
    }

    fn config(host: &str, port: u16) -> Result<Config, ConfigError> {
        Ok(Config {
            host: host.into(),
            port,
        })
    }

    #[test]
    fn listens_on_loopback_by_default() {
        assert_eq!(load(&[]), config("127.0.0.1", 7777));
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
}
