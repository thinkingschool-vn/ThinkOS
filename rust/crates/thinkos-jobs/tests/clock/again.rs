//! The line closes while Python goes on, and Python opens another one.

use serde_json::json;
use thinkos_types::line::{FromClock, Lane};

use crate::rig::*;

#[tokio::test]
async fn a_run_that_goes_on_in_python_was_not_cut_short() {
    let rig = Rig::new();
    let due = [item("a", Lane::Task), item("b", Lane::Loop)];
    let mut python = rig.connect(&due).await;
    let (a, ..) = python.fired().await;
    python.fired().await;
    python.die().await;
    let mut python = rig.connect_again(&[&a], &due).await;
    // The other one was.
    let (_, name, attempt) = python.fired().await;
    assert_eq!((name.as_str(), attempt), ("b", 2));
    python.nothing_but_questions(3).await;
    python.outcome(&a, json!("a")).await;
    python.settle(&a).await;
    python.nothing_but_questions(3).await;
    assert_eq!(rig.rows()[0], ("settled".to_owned(), 1));
}

#[tokio::test]
async fn a_run_that_goes_on_holds_back_another_slot_of_its_item() {
    let rig = Rig::new();
    let mut python = rig.connect(&[slot_of("a", Lane::Task, "1")]).await;
    let (key, ..) = python.fired().await;
    python.die().await;
    let next = [slot_of("a", Lane::Task, "2")];
    let mut python = rig.connect_again(&[&key], &next).await;
    python.nothing_but_questions(3).await;
    python.refuse(&key).await;
    assert_ne!(python.fired().await.0, key);
}

#[tokio::test]
async fn an_outcome_that_python_still_reports_is_not_sent_to_it() {
    let rig = Rig::new();
    let due = item("a", Lane::Task);
    let mut python = rig.connect(std::slice::from_ref(&due)).await;
    let (key, ..) = python.fired().await;
    python.outcome(&key, json!("x")).await;
    python.die().await;
    let mut python = rig.connect_again(&[&key], std::slice::from_ref(&due)).await;
    python.nothing_but_questions(3).await;
    // Python did not hear that it was kept.
    python.outcome(&key, json!("x")).await;
    python.settle(&key).await;
    python.nothing_but_questions(3).await;
    assert_eq!(rig.row(), row("settled", 1));
}

#[tokio::test]
async fn a_key_that_nobody_knows_changes_nothing() {
    let rig = Rig::new();
    let mut python = rig.connect_again(&["x"], &[item("a", Lane::Task)]).await;
    assert!(matches!(python.hear().await, FromClock::Fire { .. }));
}
