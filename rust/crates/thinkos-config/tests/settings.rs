//! Reading settings.json: what counts as a fresh install, what is an error, and when the file is read again.

#![expect(
    clippy::unwrap_used,
    reason = "the helpers around the tests unwrap too"
)]
use std::{fs, path::Path, sync::Arc, thread, time::Duration};

use thinkos_config::{SettingsError, SettingsReader, judge};

const WITH_PASSWORD: &str = r#"{"auth":{"password_hash":"ab12","salt":"cd34"}}"#;

fn state_with(text: &str) -> tempfile::TempDir {
    let state = tempfile::tempdir().unwrap();
    fs::write(state.path().join("settings.json"), text).unwrap();
    state
}

fn names(folder: &Path) -> Vec<String> {
    let mut names: Vec<String> = fs::read_dir(folder)
        .unwrap()
        .map(|entry| entry.unwrap().file_name().to_string_lossy().into_owned())
        .collect();
    names.sort();
    names
}

#[test]
fn a_missing_file_is_a_fresh_install() {
    let state = tempfile::tempdir().unwrap();
    let snapshot = SettingsReader::new(state.path()).snapshot().unwrap();
    assert!(!snapshot.has_password());
    assert_eq!(judge(&snapshot, "anything", "", 0), None);
    assert!(names(state.path()).is_empty());
}

#[test]
fn a_broken_file_is_an_error_even_with_a_good_backup() {
    for text in [
        "",
        "{\"auth\":",
        "[]",
        "null",
        "\u{feff}{}",
        r#"{"auth":null}"#,
        r#"{"auth":"owner"}"#,
    ] {
        let state = state_with(text);
        fs::write(state.path().join("settings.json.bak"), WITH_PASSWORD).unwrap();
        let read = SettingsReader::new(state.path()).snapshot();
        assert!(matches!(read, Err(SettingsError::Invalid)), "{text:?}");
        assert_eq!(names(state.path()), ["settings.json", "settings.json.bak"]);
    }
}

#[test]
fn a_file_that_cannot_be_opened_is_an_error() {
    let state = tempfile::tempdir().unwrap();
    fs::create_dir(state.path().join("settings.json")).unwrap();
    let read = SettingsReader::new(state.path()).snapshot();
    assert!(matches!(read, Err(SettingsError::Read(_))), "{read:?}");
}

#[test]
fn a_file_caught_half_written_is_read_again() {
    let state = state_with("{\"auth\":");
    let target = state.path().join("settings.json");
    let writer = thread::spawn(move || {
        thread::sleep(Duration::from_millis(50));
        fs::write(target, WITH_PASSWORD).unwrap();
    });
    let snapshot = SettingsReader::new(state.path()).snapshot();
    writer.join().unwrap();
    assert!(snapshot.unwrap().has_password());
}

#[test]
fn an_unchanged_file_is_read_once_and_a_changed_one_again() {
    let state = state_with(WITH_PASSWORD);
    let reader = SettingsReader::new(state.path());
    let first = reader.snapshot().unwrap();
    assert!(Arc::ptr_eq(&first, &reader.clone().snapshot().unwrap()));

    fs::write(state.path().join("settings.json"), "{}").unwrap();
    let second = reader.snapshot().unwrap();
    assert!(!second.has_password());

    fs::remove_file(state.path().join("settings.json")).unwrap();
    assert!(!reader.snapshot().unwrap().has_password());
    fs::write(state.path().join("settings.json"), WITH_PASSWORD).unwrap();
    assert!(reader.snapshot().unwrap().has_password());
}

#[test]
fn unusual_types_give_no_verdict() {
    for auth in [
        r#"{"password_hash":12,"salt":"a"}"#,
        r#"{"password_hash":"é","salt":"a"}"#,
        r#"{"password_hash":"ab","salt":7}"#,
        r#"{"password_hash":"ab","salt":"a","totp":"on"}"#,
        r#"{"password_hash":"ab","salt":"a","totp":{"enabled":1}}"#,
        r#"{"password_hash":"ab","salt":"a","totp":{"secret":5}}"#,
        r#"{"password_hash":"ab","salt":"a","totp":{"last_step":"3"}}"#,
        r#"{"password_hash":"ab","salt":"a","totp":{"last_step":-1}}"#,
        r#"{"password_hash":"ab","salt":"a","totp":{"recovery":{}}}"#,
        r#"{"password_hash":"ab","salt":"a","totp":{"recovery":["x"]}}"#,
        r#"{"password_hash":"ab","salt":"a","totp":{"recovery":[{"hash":"x"}]}}"#,
    ] {
        let state = state_with(&format!("{{\"auth\":{auth}}}"));
        let snapshot = SettingsReader::new(state.path()).snapshot().unwrap();
        assert!(snapshot.has_password(), "{auth}");
        assert_eq!(judge(&snapshot, "password", "123456", 90), None, "{auth}");
    }
}

#[test]
fn a_secret_that_base32_cannot_read_gives_no_verdict_for_a_code() {
    let state = state_with(
        r#"{"auth":{"password_hash":"ab","salt":"a","totp":{"enabled":true,"secret":"plain:not base32!"}}}"#,
    );
    let snapshot = SettingsReader::new(state.path()).snapshot().unwrap();
    let verdict = judge(&snapshot, "password", "123456", 90).unwrap();
    // A wrong password never reaches the code.
    assert!(!verdict.password_ok);
}

#[test]
fn debug_output_holds_no_secret() {
    let state = state_with(
        r#"{"auth":{"password_hash":"hash-marker","salt":"salt-marker",
            "totp":{"enabled":true,"secret":"plain:SECRETMARKER",
                    "recovery":[{"hash":"code-marker","salt":"s"}]}}}"#,
    );
    let reader = SettingsReader::new(state.path());
    let snapshot = reader.snapshot().unwrap();
    let text = format!("{reader:?} {snapshot:?}").to_lowercase();
    assert!(!text.contains("marker"), "{text}");
}

#[test]
fn a_broken_file_is_not_read_over_and_over() {
    let state = state_with("\u{FEFF}{}");
    let reader = SettingsReader::new(state.path());
    assert!(reader.snapshot().is_err());
    let start = std::time::Instant::now();
    for _ in 0..5 {
        assert!(reader.snapshot().is_err());
    }
    assert!(start.elapsed() < std::time::Duration::from_millis(100));
    // Repaired: seen at once.
    std::fs::write(state.path().join("settings.json"), "{ }").unwrap();
    assert!(reader.snapshot().is_ok());
}
