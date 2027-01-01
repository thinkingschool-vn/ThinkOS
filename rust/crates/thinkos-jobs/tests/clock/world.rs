//! Many kills at chance moments, with a Python that keeps its own files.

use std::collections::HashMap;

use serde_json::json;
use thinkos_types::line::{DueItem, FromClock, Lane, ToClock};

use crate::rig::*;

const ITEMS: usize = 12;

/// What survives a kill.
#[derive(Default)]
struct Files {
    /// Starts of each item, and how many of them had been kept when it was started.
    started: HashMap<String, usize>,
    kept: HashMap<String, usize>,
    reported: HashMap<String, &'static str>,
}

/// xorshift: the same kills in every test run.
struct Chance(u64);

impl Chance {
    fn below(&mut self, limit: u64) -> u64 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        self.0 % limit
    }
}

fn due(files: &Files) -> Vec<DueItem> {
    let lanes = [Lane::Notify, Lane::Task, Lane::Script, Lane::Loop];
    (0..ITEMS)
        .map(|n| item(&format!("i{n}"), lanes[n % 4]))
        .filter(|item| !files.reported.contains_key(&key_of(item)))
        .collect()
}

/// One run of Python, killed after `steps` frames. True when everything is reported.
async fn live(rig: &Rig, files: &mut Files, steps: u64) -> bool {
    let mut python = rig.connect(&due(files)).await;
    for _ in 0..steps {
        python.due = due(files);
        if python.due.is_empty() {
            python.die().await;
            return true;
        }
        match python.hear().await {
            FromClock::Fire { key, .. } => {
                assert!(!files.kept.contains_key(&key), "ran after it was kept");
                *files.started.entry(key.clone()).or_default() += 1;
                let outcome = json!(files.started[&key]);
                python.say(ToClock::Outcome { key, outcome }).await;
            }
            FromClock::Kept { key } => {
                files.kept.insert(key.clone(), files.started[&key]);
                files.reported.insert(key.clone(), "ran");
                python.say(ToClock::Settled { key }).await;
            }
            FromClock::Finish { key, outcome, .. } => {
                // The outcome of the last start.
                assert_eq!(outcome, json!(files.started[&key]));
                files.kept.insert(key.clone(), files.started[&key]);
                files.reported.insert(key.clone(), "ran");
                python.say(ToClock::Settled { key }).await;
            }
            FromClock::GiveUp { key, attempts, .. } => {
                assert_eq!(attempts, 3);
                files.reported.insert(key.clone(), "given up");
                python.say(ToClock::Settled { key }).await;
            }
            FromClock::AskDue { .. } => unreachable!("answered by the rig"),
        }
    }
    // Without waiting for what it said last.
    let serving = python.serving;
    serving.abort();
    let _ = serving.await;
    false
}

#[tokio::test(flavor = "multi_thread")]
async fn kills_at_any_moment_lose_nothing_and_repeat_nothing_that_was_kept() {
    let mut chance = Chance(0x9E37_79B9_7F4A_7C15);
    for round in 0..15 {
        let rig = Rig::new();
        let mut files = Files::default();
        let mut runs = 0;
        loop {
            let steps = 1 + chance.below(9);
            if live(&rig, &mut files, steps).await {
                break;
            }
            runs += 1;
            assert!(runs < 300, "round {round} never ends");
        }
        assert_eq!(files.reported.len(), ITEMS);
        assert!(files.started.values().all(|starts| *starts <= 3));
    }
}
