//! One line of the ledger in Rust terms.

use rusqlite::types::{FromSql, FromSqlError, FromSqlResult, ValueRef};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use thinkos_types::line::{Firing, FiringKind};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum State {
    /// Started. Of an earlier connection: cut short.
    Running,
    /// It has an outcome that Python may not have reported.
    Finished,
    Settled,
}

/// What to do with a firing that is due.
#[derive(Debug, PartialEq)]
pub(crate) enum Claim {
    Run { attempt: u32 },
    Finish { outcome: Value },
    GiveUp { attempts: u32 },
}

/// The SHA-256 of the four fields as a JSON array, in hex.
pub(crate) fn key_of(firing: &Firing) -> String {
    let fields = json!([
        kind_name(firing.kind),
        firing.brain,
        firing.item,
        firing.slot
    ]);
    let digest = Sha256::digest(fields.to_string());
    digest.iter().map(|byte| format!("{byte:02x}")).collect()
}

pub(crate) fn kind_name(kind: FiringKind) -> &'static str {
    match kind {
        FiringKind::Reminder => "reminder",
        FiringKind::Loop => "loop",
    }
}

pub(crate) fn kind_of(name: &str) -> FromSqlResult<FiringKind> {
    match name {
        "reminder" => Ok(FiringKind::Reminder),
        "loop" => Ok(FiringKind::Loop),
        _ => Err(FromSqlError::InvalidType),
    }
}

impl State {
    pub(crate) fn name(self) -> &'static str {
        match self {
            Self::Running => "running",
            Self::Finished => "finished",
            Self::Settled => "settled",
        }
    }
}

impl FromSql for State {
    fn column_result(value: ValueRef<'_>) -> FromSqlResult<Self> {
        match value.as_str()? {
            "running" => Ok(Self::Running),
            "finished" => Ok(Self::Finished),
            "settled" => Ok(Self::Settled),
            _ => Err(FromSqlError::InvalidType),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_key_tells_the_fields_apart() {
        let firing = |brain: &str, item: &str| Firing {
            kind: FiringKind::Loop,
            brain: brain.into(),
            item: item.into(),
            slot: "0".into(),
        };
        let one = key_of(&firing("a", "bc"));
        assert_ne!(one, key_of(&firing("ab", "c")));
        assert_eq!(one, key_of(&firing("a", "bc")));
        // sha256 of ["loop","a","bc","0"]
        assert_eq!(one, EXPECTED);
    }

    const EXPECTED: &str = "362a8168ec3314afbaf64f385cc49d3095ac8253a84689fe9d838e19c7a71df5";
}
