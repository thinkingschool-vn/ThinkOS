//! Against `server/engine.py`: `tests/make_fixtures.py` writes what Python answers, and the same has to come out here.

mod functions;
mod loops;

use std::sync::LazyLock;

use regex::{Captures, Regex};
use serde_json::Value;

static RUN: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"⟦([^⟧*]+)\*(\d+)⟧").unwrap());

/// The cases of one group, long runs unpacked.
fn cases(file: &str, group: &str) -> Vec<Value> {
    let path = format!("{}/tests/fixtures/{file}", env!("CARGO_MANIFEST_DIR"));
    let packed = std::fs::read_to_string(path).unwrap();
    let text = RUN.replace_all(&packed, |run: &Captures<'_>| {
        run[1].repeat(run[2].parse().unwrap())
    });
    let mut all: Value = serde_json::from_str(&text).unwrap();
    let Value::Array(cases) = all[group].take() else {
        panic!("no group {group}");
    };
    cases
}
