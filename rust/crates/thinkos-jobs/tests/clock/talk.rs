//! One connection: the order of the frames, and frames that come twice, late or for nothing.

use serde_json::json;
use thinkos_types::line::{FromClock, Lane, ToClock};

use crate::rig::*;

#[tokio::test]
async fn a_run_is_written_down_before_each_step() {
    let rig = Rig::new();
    let due = item("a", Lane::Task);
    let mut python = rig.connect(std::slice::from_ref(&due)).await;
    let FromClock::Fire {
        key,
        firing,
        attempt: 1,
    } = python.hear().await
    else {
        panic!("no first attempt");
    };
    assert_eq!((&key, &firing), (&key_of(&due), &due.firing));
    assert_eq!(rig.row(), row("running", 1));
    // Python still says that it is due while it runs.
    python.nothing_but_questions(3).await;
    python.outcome(&key, json!({"text": "xong"})).await;
    assert_eq!(rig.row(), row("finished", 1));
    python.nothing_but_questions(3).await;
    python.settle(&key).await;
    python.nothing_but_questions(3).await;
    assert_eq!(rig.row(), row("settled", 1));
}

#[tokio::test]
async fn a_question_waits_for_the_answer_to_the_last_one() {
    let rig = Rig::new();
    let mut python = rig.connect(&[item("a", Lane::Notify)]).await;
    assert_eq!(python.next().await, FromClock::AskDue { id: 1 });
    tokio::time::sleep(10 * EVERY).await;
    assert!(python.from.try_recv().is_err());
    // An answer to another question is none.
    python.answer(7).await;
    tokio::time::sleep(5 * EVERY).await;
    assert!(python.from.try_recv().is_err());
    assert_eq!(rig.row(), None);
    python.answer(1).await;
    assert!(matches!(python.next().await, FromClock::Fire { .. }));
    // The same answer once more.
    python.answer(1).await;
    assert_eq!(python.next().await, FromClock::AskDue { id: 2 });
}

#[tokio::test]
async fn a_python_that_answers_nothing_starts_nothing() {
    let rig = Rig::new();
    let mut python = rig.connect(&[]).await;
    assert_eq!(python.next().await, FromClock::AskDue { id: 1 });
    tokio::time::sleep(10 * EVERY).await;
    python.die().await;
    // Nor does one that says nothing about a run.
    let mut python = rig.connect(&[item("a", Lane::Task)]).await;
    python.fired().await;
    python.nothing_but_questions(20).await;
    assert_eq!(rig.row(), row("running", 1));
}

#[tokio::test]
async fn a_refused_run_leaves_no_trace_and_may_come_again() {
    let rig = Rig::new();
    let mut python = rig.connect(&[item("a", Lane::Task)]).await;
    for _ in 0..5 {
        let (key, _, attempt) = python.fired().await;
        assert_eq!(attempt, 1);
        python.refuse(&key).await;
    }
    let (key, ..) = python.fired().await;
    python.due.clear();
    python.refuse(&key).await;
    python.nothing_but_questions(3).await;
    assert_eq!(rig.row(), None);
}

#[tokio::test]
async fn frames_that_come_twice_or_late_change_nothing() {
    let rig = Rig::new();
    let mut python = rig.connect(&[item("a", Lane::Task)]).await;
    for stranger in ["", "other"] {
        let key = || stranger.to_owned();
        let outcome = json!(1);
        python
            .say(ToClock::Outcome {
                key: key(),
                outcome,
            })
            .await;
        python.say(ToClock::Settled { key: key() }).await;
        python.refuse(stranger).await;
    }
    let (key, ..) = python.fired().await;
    python.outcome(&key, json!("first")).await;
    // It is told again that the outcome is kept. The first one counts.
    python.outcome(&key, json!("second")).await;
    assert_eq!(rig.outcomes(), [Some(r#""first""#.to_owned())]);
    python.settle(&key).await;
    python.settle(&key).await;
    let late = ToClock::Outcome {
        key: key.clone(),
        outcome: json!("third"),
    };
    python.say(late).await;
    python.refuse(&key).await;
    python.nothing_but_questions(5).await;
    assert_eq!(rig.row(), row("settled", 1));
}

#[tokio::test]
async fn what_is_due_again_after_it_was_settled_is_finished_again_and_not_run() {
    let rig = Rig::new();
    let due = item("a", Lane::Task);
    let mut python = rig.connect(std::slice::from_ref(&due)).await;
    let (key, ..) = python.fired().await;
    python.outcome(&key, json!("x")).await;
    python.settle(&key).await;
    // Python could not write its file.
    python.due = vec![due.clone()];
    let again = FromClock::Finish {
        key: key.clone(),
        firing: due.firing.clone(),
        outcome: json!("x"),
    };
    assert_eq!(python.hear().await, again);
    // Once, until it is settled again.
    python.nothing_but_questions(3).await;
    python.die().await;
    let mut python = rig.connect(std::slice::from_ref(&due)).await;
    assert_eq!(python.hear().await, again);
    python.settle(&key).await;
    python.nothing_but_questions(3).await;
    assert_eq!(rig.row(), row("settled", 1));
}

#[tokio::test]
async fn an_outcome_of_any_size_is_kept_whole() {
    let rig = Rig::new();
    let mut python = rig.connect(&[item("a", Lane::Loop)]).await;
    let (key, ..) = python.fired().await;
    // More than the 256 KiB that Python should send: the run is over, and must not be lost or repeated for that.
    let long = json!({"text": "ố\n".repeat(300_000), "n": 1.0});
    python.outcome(&key, long.clone()).await;
    python.die().await;
    let mut python = rig.connect(&[]).await;
    let FromClock::Finish { outcome, .. } = python.hear().await else {
        panic!("not finished");
    };
    assert_eq!(outcome, long);
}
