//! A ledger that cannot be read or written, and a machine whose clock jumps.

use std::{sync::atomic::Ordering, time::Duration};

use serde_json::json;
use thinkos_jobs::LedgerError;
use thinkos_types::line::{FromClock, Lane, ToClock};
use tokio::time::timeout;

use crate::rig::*;

#[tokio::test]
async fn a_ledger_that_cannot_be_read_is_an_error_and_stays_as_it_is() {
    let rig = Rig::new();
    let missing = rig.folder.path().join("missing");
    assert!(rig.seat.open(&missing).await.is_err());
    assert!(!missing.exists());
    let broken = "not a database ".repeat(1000);
    std::fs::write(rig.ledger(), &broken).unwrap();
    assert!(rig.seat.open(rig.folder.path()).await.is_err());
    assert_eq!(std::fs::read_to_string(rig.ledger()).unwrap(), broken);
    std::fs::remove_file(rig.ledger()).unwrap();
    rig.db().execute_batch("PRAGMA user_version = 2").unwrap();
    let newer = rig.seat.open(rig.folder.path()).await;
    assert!(matches!(newer, Err(LedgerError::Newer(2))));
}

#[tokio::test]
async fn a_second_ledger_waits_until_the_first_is_closed() {
    let rig = Rig::new();
    let first = rig.seat.open(rig.folder.path()).await.unwrap();
    let second = rig.seat.open(rig.folder.path());
    tokio::pin!(second);
    let early = timeout(Duration::from_millis(100), &mut second).await;
    assert!(early.is_err());
    drop(first);
    assert!(timeout(PATIENCE, second).await.unwrap().is_ok());
}

#[tokio::test]
async fn what_cannot_be_written_down_does_not_start() {
    let rig = Rig::new();
    let mut python = rig.connect(&[]).await;
    python.nothing_but_questions(1).await;
    let db = rig.db();
    db.execute_batch(
        "CREATE TRIGGER full BEFORE INSERT ON firings BEGIN SELECT RAISE(ABORT, 'full'); END",
    )
    .unwrap();
    python.due = vec![item("a", Lane::Task)];
    python.nothing_but_questions(5).await;
    db.execute_batch("DROP TRIGGER full").unwrap();
    assert_eq!(python.fired().await.2, 1);
}

#[tokio::test]
async fn an_outcome_that_cannot_be_written_down_is_tried_again() {
    let rig = Rig::new();
    let mut python = rig.connect(&[item("a", Lane::Task)]).await;
    let (key, ..) = python.fired().await;
    let db = rig.db();
    db.execute_batch(
        "CREATE TRIGGER full BEFORE UPDATE ON firings BEGIN SELECT RAISE(ABORT, 'full'); END",
    )
    .unwrap();
    let outcome = ToClock::Outcome {
        key: key.clone(),
        outcome: json!("x"),
    };
    python.say(outcome).await;
    // Python is not told that it is kept, and nothing starts twice.
    python.nothing_but_questions(5).await;
    db.execute_batch("DROP TRIGGER full").unwrap();
    assert_eq!(python.hear().await, FromClock::Kept { key });
    assert_eq!(rig.row(), row("finished", 1));
}

#[tokio::test]
async fn jumps_of_the_machine_clock_neither_lose_nor_repeat_a_run() {
    let rig = Rig::new();
    let jump = |to: i64| rig.time.store(to, Ordering::Relaxed);
    for (number, to) in [START + 400 * DAY, 0, -DAY, START].into_iter().enumerate() {
        let name = format!("a{number}");
        let due = item(&name, Lane::Task);
        let mut python = rig.connect(std::slice::from_ref(&due)).await;
        let (key, fired, _) = python.fired().await;
        assert_eq!(fired, name);
        jump(to);
        python.nothing_but_questions(3).await;
        python.outcome(&key, json!(1)).await;
        python.die().await;
        jump(to + 400 * DAY);
        let mut python = rig.connect(std::slice::from_ref(&due)).await;
        assert!(matches!(python.hear().await, FromClock::Finish { .. }));
        python.nothing_but_questions(3).await;
        python.settle(&key).await;
        // Still due: its row must not have been too old.
        python.due = vec![due.clone()];
        python.die().await;
        jump(to + 800 * DAY);
        let mut python = rig.connect(std::slice::from_ref(&due)).await;
        assert!(matches!(python.hear().await, FromClock::Finish { .. }));
        python.settle(&key).await;
        python.nothing_but_questions(2).await;
        python.die().await;
    }
}

#[tokio::test]
async fn rows_are_removed_after_thirty_days() {
    let rig = Rig::new();
    let names = ["cut", "kept", "settled"];
    let due = names.map(|name| item(name, Lane::Notify));
    let mut python = rig.connect(&due).await;
    let mut keys = Vec::new();
    for _ in names {
        keys.push(python.fired().await.0);
    }
    for key in &keys[1..] {
        python.outcome(key, json!(1)).await;
    }
    python.settle(&keys[2]).await;
    python.die().await;
    for (days, left) in [(29, 3), (31, 1)] {
        rig.time.store(START + days * DAY, Ordering::Relaxed);
        let mut python = rig.connect(&[]).await;
        assert!(matches!(python.hear().await, FromClock::Finish { .. }));
        python.nothing_but_questions(3).await;
        python.die().await;
        assert_eq!(rig.rows().len(), left, "after {days} days");
    }
    // An outcome that nobody has reported stays.
    assert_eq!(rig.row(), row("finished", 1));
}
