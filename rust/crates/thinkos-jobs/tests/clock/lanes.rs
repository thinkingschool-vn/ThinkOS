//! What runs side by side.

use serde_json::json;
use thinkos_types::line::{FromClock, Lane};

use crate::rig::*;

#[tokio::test]
async fn six_notices_and_one_of_each_other_lane_run_at_once() {
    let rig = Rig::new();
    let mut due: Vec<_> = (0..8)
        .map(|n| item(&format!("n{n}"), Lane::Notify))
        .collect();
    for (name, lane) in [("t", Lane::Task), ("s", Lane::Script), ("l", Lane::Loop)] {
        due.extend((0..2).map(|n| item(&format!("{name}{n}"), lane)));
    }
    let mut python = rig.connect(&due).await;
    let mut running = Vec::new();
    for _ in 0..9 {
        let (key, name, _) = python.fired().await;
        running.push((key, name));
    }
    let names: Vec<_> = running.iter().map(|(_, name)| name.as_str()).collect();
    assert_eq!(
        names,
        ["n0", "n1", "n2", "n3", "n4", "n5", "t0", "s0", "l0"]
    );
    python.nothing_but_questions(3).await;
    // A place is free once the run is settled, and the next one takes it.
    let (loop_key, _) = running.pop().unwrap();
    python.outcome(&loop_key, json!(1)).await;
    python.nothing_but_questions(3).await;
    python.settle(&loop_key).await;
    assert_eq!(python.fired().await.1, "l1");
    // Or refused.
    python.due.retain(|item| item.firing.item != "n3");
    python.refuse(&running[3].0).await;
    assert_eq!(python.fired().await.1, "n6");
    python.nothing_but_questions(3).await;
}

#[tokio::test]
async fn a_free_place_is_taken_without_a_new_question() {
    let rig = Rig::new();
    let mut python = rig
        .connect(&[item("a", Lane::Task), item("b", Lane::Task)])
        .await;
    let (key, ..) = python.fired().await;
    python.nothing_but_questions(1).await;
    // From here on no question is answered.
    python.due.clear();
    python.outcome(&key, json!(1)).await;
    python.due = vec![item("b", Lane::Task)];
    python.nothing_but_questions(1).await;
    python.settle(&key).await;
    assert_eq!(python.fired().await.1, "b");
}

#[tokio::test]
async fn two_slots_of_one_item_do_not_run_at_once() {
    let rig = Rig::new();
    let mut python = rig.connect(&[slot_of("a", Lane::Notify, "1")]).await;
    let (key, ..) = python.fired().await;
    // The owner gave it another time meanwhile.
    python.due = vec![slot_of("a", Lane::Notify, "2")];
    python.nothing_but_questions(3).await;
    python.outcome(&key, json!(1)).await;
    python.settle(&key).await;
    let (next, ..) = python.fired().await;
    assert_ne!(next, key);
}

#[tokio::test]
async fn a_report_that_is_not_settled_does_not_hold_the_next_slot() {
    let rig = Rig::new();
    let mut python = rig.connect(&[slot_of("a", Lane::Task, "1")]).await;
    let (key, ..) = python.fired().await;
    python.outcome(&key, json!(1)).await;
    python.die().await;
    let mut python = rig.connect(&[slot_of("a", Lane::Task, "2")]).await;
    assert!(matches!(python.hear().await, FromClock::Finish { .. }));
    assert_ne!(python.fired().await.0, key);
}
