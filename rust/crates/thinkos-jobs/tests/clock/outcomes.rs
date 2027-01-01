//! How long an outcome is known.

use serde_json::{Value, json};
use thinkos_types::line::{FromClock, Lane};

use crate::rig::*;

const EMPTY: &str = "null";

#[tokio::test]
async fn a_settled_outcome_is_emptied_once_it_is_no_longer_due() {
    let rig = Rig::new();
    let due = item("a", Lane::Task);
    let mut python = rig.connect(std::slice::from_ref(&due)).await;
    let (key, ..) = python.fired().await;
    python.outcome(&key, json!("private")).await;
    python.nothing_but_questions(3).await;
    assert_eq!(rig.outcomes(), [Some(r#""private""#.to_owned())]);
    python.settle(&key).await;
    python.nothing_but_questions(3).await;
    assert_eq!(rig.outcomes(), [Some(EMPTY.to_owned())]);
    // An old copy of the file came back: it does not run again.
    python.due = vec![due];
    assert!(
        matches!(python.hear().await, FromClock::Finish { outcome, .. } if outcome == Value::Null)
    );
    python.settle(&key).await;
    python.nothing_but_questions(3).await;
    assert_eq!(rig.row(), row("settled", 1));
}

#[tokio::test]
async fn what_could_not_be_written_stays_unsettled_with_its_outcome() {
    let rig = Rig::new();
    let due = item("a", Lane::Task);
    let mut python = rig.connect(std::slice::from_ref(&due)).await;
    let (key, ..) = python.fired().await;
    python.outcome(&key, json!("x")).await;
    // Refused after the run: not written. It rests, so for a while it is not due.
    python.due.clear();
    python.refuse(&key).await;
    for _ in 0..3 {
        python.nothing_but_questions(3).await;
        assert_eq!(rig.row(), row("finished", 1));
        python.due = vec![due.clone()];
        let FromClock::Finish { outcome, .. } = python.hear().await else {
            panic!("not finished");
        };
        assert_eq!(outcome, json!("x"));
        python.due.clear();
        python.refuse(&key).await;
    }
}

#[tokio::test]
async fn a_settled_outcome_that_is_told_again_is_unsettled_until_it_is_written() {
    let rig = Rig::new();
    let due = item("a", Lane::Task);
    let mut python = rig.connect(std::slice::from_ref(&due)).await;
    let (key, ..) = python.fired().await;
    python.outcome(&key, json!("x")).await;
    python.settle(&key).await;
    python.due = vec![due];
    assert!(matches!(python.hear().await, FromClock::Finish { .. }));
    python.due.clear();
    python.refuse(&key).await;
    python.nothing_but_questions(3).await;
    assert_eq!(rig.row(), row("finished", 1));
    assert_eq!(rig.outcomes(), [Some(r#""x""#.to_owned())]);
}
