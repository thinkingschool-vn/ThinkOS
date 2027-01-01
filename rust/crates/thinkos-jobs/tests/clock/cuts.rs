//! What a new run of Python, or of this server, finds after the last one was cut short.

use serde_json::json;
use thinkos_types::line::{FromClock, Lane, ToClock};

use crate::rig::*;

#[tokio::test]
async fn a_run_without_an_outcome_runs_again_three_times_in_all() {
    let rig = Rig::new();
    let due = item("a", Lane::Task);
    for attempt in 1..=3 {
        let mut python = rig.connect(std::slice::from_ref(&due)).await;
        assert_eq!(python.fired().await.2, attempt);
        assert_eq!(rig.row(), row("running", attempt));
        python.die().await;
    }
    let given_up = FromClock::GiveUp {
        key: key_of(&due),
        firing: due.firing.clone(),
        attempts: 3,
    };
    // Python dies before it has told the owner.
    let mut python = rig.connect(std::slice::from_ref(&due)).await;
    assert_eq!(python.hear().await, given_up);
    python.nothing_but_questions(3).await;
    python.die().await;
    let mut python = rig.connect(std::slice::from_ref(&due)).await;
    assert_eq!(python.hear().await, given_up);
    python.settle(&key_of(&due)).await;
    python.nothing_but_questions(3).await;
    assert_eq!(rig.row(), row("settled", 3));
    // It could not move on to the next time. It never runs again.
    python.due = vec![due.clone()];
    assert_eq!(python.hear().await, given_up);
    python.refuse(&key_of(&due)).await;
    assert_eq!(python.hear().await, given_up);
}

#[tokio::test]
async fn the_next_slot_starts_to_count_again() {
    let rig = Rig::new();
    for _ in 0..3 {
        let mut python = rig.connect(&[slot_of("a", Lane::Task, "1")]).await;
        python.fired().await;
        python.die().await;
    }
    let mut python = rig.connect(&[slot_of("a", Lane::Task, "2")]).await;
    assert_eq!(python.fired().await.2, 1);
}

#[tokio::test]
async fn a_kept_outcome_is_finished_at_once_and_not_run() {
    let rig = Rig::new();
    let due = item("a", Lane::Task);
    let mut python = rig.connect(std::slice::from_ref(&due)).await;
    let (key, ..) = python.fired().await;
    python.outcome(&key, json!({"ok": true})).await;
    python.die().await;
    for _ in 0..4 {
        // Also when it is not due any more: only the last frame was lost then.
        let mut python = rig.connect(&[]).await;
        let finish = FromClock::Finish {
            key: key.clone(),
            firing: due.firing.clone(),
            outcome: json!({"ok": true}),
        };
        assert_eq!(python.next().await, finish);
        python.due = vec![due.clone()];
        python.nothing_but_questions(3).await;
        python.die().await;
    }
    let mut python = rig.connect(std::slice::from_ref(&due)).await;
    python.hear().await;
    python.settle(&key).await;
    python.nothing_but_questions(3).await;
    python.die().await;
    rig.connect(&[]).await.nothing_but_questions(3).await;
    assert_eq!(rig.row(), row("settled", 1));
}

#[tokio::test]
async fn a_cut_run_that_is_not_due_any_more_stays_as_it_is() {
    let rig = Rig::new();
    let mut python = rig.connect(&[item("a", Lane::Task)]).await;
    python.fired().await;
    python.die().await;
    rig.connect(&[]).await.nothing_but_questions(5).await;
    assert_eq!(rig.row(), row("running", 1));
}

#[tokio::test]
async fn the_last_words_of_a_python_that_is_gone_are_written_down() {
    let rig = Rig::new();
    let mut python = rig
        .connect(&[item("a", Lane::Task), item("b", Lane::Loop)])
        .await;
    for outcome in ["a", "b"] {
        let (key, ..) = python.fired().await;
        let outcome = json!(outcome);
        python.say(ToClock::Outcome { key, outcome }).await;
    }
    python.die().await;
    let finished = ("finished".to_owned(), 1);
    assert_eq!(rig.rows(), [finished.clone(), finished]);
}

#[tokio::test]
async fn nothing_is_counted_for_a_python_that_cannot_hear_it() {
    let rig = Rig::new();
    let mut python = rig.connect(&[item("a", Lane::Task)]).await;
    let FromClock::AskDue { id } = python.next().await else {
        panic!("no question");
    };
    python.from.close();
    python.answer(id).await;
    python.die().await;
    assert_eq!(rig.row(), None);
}
