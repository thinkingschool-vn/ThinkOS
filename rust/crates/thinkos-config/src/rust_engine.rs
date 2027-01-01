//! `THINKOS_RUST_ENGINE`: which parts of the work of Python this server does. See `docs/dev/rust/dot-4-dac-ta.md`,
//! section 7, and for `jobs` `dot-5-dac-ta.md`, section 6.

/// The parts that Python may hand over. Off, Python does them as before.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct RustEngine {
    /// The turns of the API providers.
    pub api: bool,
    /// The sessions with MCP servers.
    pub mcp: bool,
    /// The processes of `claude` and `codex`.
    pub process: bool,
    /// The clock of reminders and loops.
    pub jobs: bool,
}

impl RustEngine {
    pub const OFF: Self = Self {
        api: false,
        mcp: false,
        process: false,
        jobs: false,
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
                "jobs" => Some(Self {
                    jobs: true,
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
            jobs: true,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_list_names_the_parts() {
        let of = |api, mcp, process, jobs| {
            Some(RustEngine {
                api,
                mcp,
                process,
                jobs,
            })
        };
        for (list, expected) in [
            ("", of(true, true, false, true)),
            ("1", of(true, true, false, true)),
            ("0", of(false, false, false, false)),
            (" Off ", of(false, false, false, false)),
            ("api", of(true, false, false, false)),
            (" mcp , API ", of(true, true, false, false)),
            ("jobs", of(false, false, false, true)),
            ("api,mcp,jobs", of(true, true, false, true)),
            ("api,mcp,process", of(true, true, true, false)),
            ("api,mpc", None),
        ] {
            assert_eq!(RustEngine::parse(list), expected, "{list:?}");
        }
    }
}
