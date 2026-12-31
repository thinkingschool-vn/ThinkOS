//! The answers of the real Python code (tests/fixtures/make_parity.py) must be the answers of this crate.

use std::{error::Error, fs};

use serde::Deserialize;
use serde_json::{Value, json};
use thinkos_config::{SettingsReader, judge};

#[derive(Deserialize)]
struct Fixtures {
    cases: Vec<Case>,
}

#[derive(Deserialize)]
struct Case {
    name: String,
    settings: Value,
    key_file: Option<String>,
    has_password: bool,
    attempts: Vec<Attempt>,
}

#[derive(Deserialize)]
struct Attempt {
    name: String,
    password: String,
    code: String,
    unix_seconds: u64,
    expected: Value,
}

#[test]
fn verdicts_match_python() -> Result<(), Box<dyn Error>> {
    let fixtures: Fixtures = serde_json::from_str(include_str!("fixtures/parity.json"))?;
    let mut wrong = Vec::new();
    for case in &fixtures.cases {
        let state = tempfile::tempdir()?;
        fs::write(
            state.path().join("settings.json"),
            serde_json::to_string_pretty(&case.settings)?,
        )?;
        if let Some(key) = &case.key_file {
            fs::write(state.path().join(".secret_key"), key)?;
        }
        let snapshot = SettingsReader::new(state.path()).snapshot()?;
        assert_eq!(snapshot.has_password(), case.has_password, "{}", case.name);
        for attempt in &case.attempts {
            let verdict = judge(
                &snapshot,
                &attempt.password,
                &attempt.code,
                attempt.unix_seconds,
            );
            let got = json!(verdict);
            if got != attempt.expected {
                wrong.push(format!(
                    "{} / {}: got {got}, Python says {}",
                    case.name, attempt.name, attempt.expected
                ));
            }
        }
    }
    assert!(wrong.is_empty(), "{}", wrong.join("\n"));
    Ok(())
}
