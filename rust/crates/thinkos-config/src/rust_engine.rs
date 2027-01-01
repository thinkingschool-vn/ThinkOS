//! `THINKOS_RUST_ENGINE`: which parts of a chat turn this server does. See `docs/dev/rust/dot-4-dac-ta.md`, section 7.

/// The parts of a chat turn that Python may hand over. Off, Python does them as before.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct RustEngine {
    /// The turns of the API providers.
    pub api: bool,
    /// The sessions with MCP servers.
    pub mcp: bool,
    /// The processes of `claude` and `codex`.
    pub process: bool,
}

impl RustEngine {
    pub const OFF: Self = Self {
        api: false,
        mcp: false,
        process: false,
    };

    /// Reads a list such as `api,mcp`. `None` when a part is unknown: a typing error must not switch anything silently.
    pub(crate) fn parse(list: &str) -> Option<Self> {
        let list = list.trim().to_lowercase();
        match list.as_str() {
            "" | "1" | "true" | "yes" | "on" => return Some(Self::default()),
            "0" | "false" | "no" | "off" => return Some(Self::OFF),
            _ => {}
        }
        list.split(',')
            .map(str::trim)
            .filter(|part| !part.is_empty())
            .try_fold(Self::OFF, |chosen, part| match part {
                "api" => Some(Self {
                    api: true,
                    ..chosen
                }),
                "mcp" => Some(Self {
                    mcp: true,
                    ..chosen
                }),
                "process" => Some(Self {
                    process: true,
                    ..chosen
                }),
                _ => None,
            })
    }
}

impl Default for RustEngine {
    /// `process` waits for a trial with the real `claude`.
    fn default() -> Self {
        Self {
            api: true,
            mcp: true,
            process: false,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_list_names_the_parts() {
        let of = |api, mcp, process| Some(RustEngine { api, mcp, process });
        for (list, expected) in [
            ("", of(true, true, false)),
            ("1", of(true, true, false)),
            ("0", of(false, false, false)),
            (" Off ", of(false, false, false)),
            ("api", of(true, false, false)),
            (" mcp , API ", of(true, true, false)),
            ("api,mcp,process", of(true, true, true)),
            ("api,mpc", None),
        ] {
            assert_eq!(RustEngine::parse(list), expected, "{list:?}");
        }
    }
}
