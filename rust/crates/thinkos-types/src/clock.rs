//! The frames of a `clock` connection: this server keeps the rhythm and the ledger, Python knows what is due and runs it.
//! See `docs/dev/rust/dot-5-dac-ta.md`, section 3.

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::exact::plain;

/// A run of Python has one clock at a time. It opens another one when the last one has closed.
#[derive(Debug, Clone, Default, PartialEq, Eq, Deserialize)]
pub struct ClockJob {
    /// The keys of the firings that Python still works on. They were not cut short.
    #[serde(default)]
    pub running: Vec<String>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum FiringKind {
    Reminder,
    Loop,
}

/// What shares a place. Python chooses it.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Lane {
    Notify,
    Task,
    Script,
    Loop,
}

/// One time that one thing is due. Two with the same four fields are the same.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Firing {
    pub kind: FiringKind,
    /// The root of the brain, normalized by Python.
    pub brain: String,
    pub item: String,
    pub slot: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct DueItem {
    #[serde(flatten)]
    pub firing: Firing,
    pub lane: Lane,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum FromClock {
    /// Answered by [`ToClock::Due`]. The next question waits for that answer.
    AskDue {
        #[serde(deserialize_with = "plain")]
        id: u64,
    },
    /// Run it. The ledger holds it already.
    Fire {
        key: String,
        #[serde(flatten)]
        firing: Firing,
        #[serde(deserialize_with = "plain")]
        attempt: u32,
    },
    /// The outcome is in the ledger: now Python may report it and write its files.
    Kept { key: String },
    /// It ran before, with this outcome. Python reports it and writes its files, and does not run it again.
    Finish {
        key: String,
        #[serde(flatten)]
        firing: Firing,
        outcome: Value,
    },
    /// It was cut short too often. Python tells the owner and moves on to the next time.
    GiveUp {
        key: String,
        #[serde(flatten)]
        firing: Firing,
        #[serde(deserialize_with = "plain")]
        attempts: u32,
    },
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum ToClock {
    Due {
        #[serde(deserialize_with = "plain")]
        id: u64,
        items: Vec<DueItem>,
    },
    /// It did not run and will not: cancelled, paused, changed, or running by hand. After `kept`, `finish` or `give_up`:
    /// it could not be reported or written, and has to be told again.
    Refused { key: String, why: String },
    /// It ran. Nothing has been reported or written yet.
    Outcome { key: String, outcome: Value },
    /// Reported and written.
    Settled { key: String },
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        FromLine,
        line::{Open, Opening},
    };

    fn firing() -> Firing {
        Firing {
            kind: FiringKind::Reminder,
            brain: "/b".into(),
            item: "r1".into(),
            slot: "1700000000.5".into(),
        }
    }

    #[test]
    fn the_opening_names_what_still_runs() {
        for (job, running) in [
            (r#"{}"#, vec![]),
            (r#"{"running":["a","b"]}"#, vec!["a", "b"]),
        ] {
            let line = format!(r#"{{"v":1,"key":"k","open":"clock","job":{job}}}"#);
            let opening: Opening = serde_json::from_str(&line).unwrap();
            let Open::Clock(job) = opening.open else {
                panic!("another job");
            };
            assert_eq!(job.running, running);
        }
    }

    #[test]
    fn frames_to_python_have_the_fields_of_the_spec() {
        let same = r#""key":"k","kind":"reminder","brain":"/b","item":"r1","slot":"1700000000.5""#;
        let key = || "k".to_owned();
        let digits = "123456789012345678901234567890123456789012345";
        let frames = [
            (
                FromClock::AskDue { id: 7 },
                r#"{"type":"ask_due","id":7}"#.to_owned(),
            ),
            (
                FromClock::Fire {
                    key: key(),
                    firing: firing(),
                    attempt: 2,
                },
                format!(r#"{{"type":"fire",{same},"attempt":2}}"#),
            ),
            (
                FromClock::Kept { key: key() },
                r#"{"type":"kept","key":"k"}"#.to_owned(),
            ),
            (
                FromClock::Finish {
                    key: key(),
                    firing: firing(),
                    outcome: serde_json::from_str(digits).unwrap(),
                },
                format!(r#"{{"type":"finish",{same},"outcome":{digits}}}"#),
            ),
            (
                FromClock::GiveUp {
                    key: key(),
                    firing: firing(),
                    attempts: 3,
                },
                format!(r#"{{"type":"give_up",{same},"attempts":3}}"#),
            ),
        ];
        for (frame, text) in frames {
            assert_eq!(serde_json::to_string(&frame).unwrap(), text);
            assert_eq!(serde_json::from_str::<FromClock>(&text).unwrap(), frame);
        }
    }

    #[test]
    fn frames_from_python_are_read_with_their_numbers() {
        let due = br#"{"type":"due","id":7,"items":[{"kind":"reminder","brain":"/b","item":"r1","slot":"1700000000.5","lane":"notify"}]}"#;
        let items = vec![DueItem {
            firing: firing(),
            lane: Lane::Notify,
        }];
        assert_eq!(ToClock::from_line(due), Some(ToClock::Due { id: 7, items }));
        let outcome = r#"{"ok":true,"n":123456789012345678901234567890123456789012345,"f":1.0}"#;
        let line = format!(r#"{{"type":"outcome","key":"k","outcome":{outcome}}}"#);
        let Some(ToClock::Outcome { outcome: read, .. }) = ToClock::from_line(line.as_bytes())
        else {
            panic!("another frame");
        };
        assert_eq!(read.to_string(), outcome);
        for none in [
            r#"{"type":"outcome","key":"k"}"#,
            r#"{"type":"due","id":1,"items":[{"kind":"other"}]}"#,
            r#"{"type":"settled"}"#,
        ] {
            assert_eq!(ToClock::from_line(none.as_bytes()), None, "{none}");
        }
    }
}
