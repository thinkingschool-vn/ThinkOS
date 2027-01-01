use std::{
    path::PathBuf,
    sync::{
        Arc,
        atomic::{AtomicI64, Ordering},
    },
    time::Duration,
};

use rusqlite::Connection;
use serde_json::Value;
use tempfile::TempDir;
use thinkos_jobs::{Pace, Seat, serve_at};
use thinkos_types::line::{ClockJob, DueItem, Firing, FiringKind, FromClock, Lane, ToClock};
use tokio::{
    sync::mpsc::{Receiver, Sender, channel},
    task::JoinHandle,
    time::timeout,
};

pub const EVERY: Duration = Duration::from_millis(10);
pub const PATIENCE: Duration = Duration::from_secs(20);
pub const DAY: i64 = 24 * 60 * 60;
pub const START: i64 = 1_800_000_000;

pub struct Rig {
    pub folder: TempDir,
    pub seat: Seat,
    pub time: Arc<AtomicI64>,
}

impl Rig {
    pub fn new() -> Self {
        Self {
            folder: tempfile::tempdir().unwrap(),
            seat: Seat::default(),
            time: Arc::new(AtomicI64::new(START)),
        }
    }

    /// A new run of Python.
    pub async fn connect(&self, due: &[DueItem]) -> Python {
        self.connect_again(&[], due).await
    }

    /// The same run of Python, which still works on the keys in `running`.
    pub async fn connect_again(&self, running: &[&str], due: &[DueItem]) -> Python {
        let running = running.iter().map(|key| (*key).to_owned()).collect();
        let ledger = self.seat.open(self.folder.path()).await.unwrap();
        let time = Arc::clone(&self.time);
        let pace = Pace {
            every: EVERY,
            now: Arc::new(move || time.load(Ordering::Relaxed)),
        };
        let (to, from_python) = channel(32);
        let (to_python, from) = channel(32);
        Python {
            due: due.to_vec(),
            to,
            from,
            serving: tokio::spawn(serve_at(
                pace,
                ClockJob { running },
                ledger,
                from_python,
                to_python,
            )),
        }
    }

    pub fn ledger(&self) -> PathBuf {
        self.folder.path().join("firings.sqlite3")
    }

    pub fn db(&self) -> Connection {
        Connection::open(self.ledger()).unwrap()
    }

    /// State and attempts of the only row, `None` without one.
    pub fn row(&self) -> Option<(String, u32)> {
        self.rows().pop()
    }

    /// What is left of the outcomes, by row.
    pub fn outcomes(&self) -> Vec<Option<String>> {
        let db = self.db();
        let mut rows = db
            .prepare("SELECT outcome FROM firings ORDER BY rowid")
            .unwrap();
        let rows = rows.query_map([], |row| row.get(0)).unwrap();
        rows.map(Result::unwrap).collect()
    }

    pub fn rows(&self) -> Vec<(String, u32)> {
        let db = self.db();
        let mut rows = db
            .prepare("SELECT state, attempts FROM firings ORDER BY rowid")
            .unwrap();
        let rows = rows
            .query_map([], |row| Ok((row.get(0)?, row.get(1)?)))
            .unwrap();
        rows.map(Result::unwrap).collect()
    }
}

pub fn row(state: &str, attempts: u32) -> Option<(String, u32)> {
    Some((state.to_owned(), attempts))
}

/// Answers each question with `due`.
pub struct Python {
    pub due: Vec<DueItem>,
    pub to: Sender<ToClock>,
    pub from: Receiver<FromClock>,
    pub serving: JoinHandle<()>,
}

impl Python {
    pub async fn say(&self, frame: ToClock) {
        self.to.send(frame).await.unwrap();
    }

    pub async fn next(&mut self) -> FromClock {
        let frame = timeout(PATIENCE, self.from.recv()).await;
        frame
            .expect("no frame in time")
            .expect("the clock has ended")
    }

    /// The next frame that is no question.
    pub async fn hear(&mut self) -> FromClock {
        loop {
            match self.next().await {
                FromClock::AskDue { id } => self.answer(id).await,
                frame => return frame,
            }
        }
    }

    pub async fn answer(&self, id: u64) {
        let items = self.due.clone();
        self.say(ToClock::Due { id, items }).await;
    }

    /// Through so many questions nothing else comes.
    pub async fn nothing_but_questions(&mut self, count: usize) {
        for _ in 0..count {
            match self.next().await {
                FromClock::AskDue { id } => self.answer(id).await,
                frame => panic!("unexpected {frame:?}"),
            }
        }
    }

    pub async fn fired(&mut self) -> (String, String, u32) {
        match self.hear().await {
            FromClock::Fire {
                key,
                firing,
                attempt,
            } => (key, firing.item, attempt),
            frame => panic!("expected a fire, got {frame:?}"),
        }
    }

    pub async fn outcome(&mut self, key: &str, outcome: Value) {
        let key = key.to_owned();
        self.say(ToClock::Outcome {
            key: key.clone(),
            outcome,
        })
        .await;
        assert_eq!(self.hear().await, FromClock::Kept { key });
    }

    pub async fn settle(&mut self, key: &str) {
        self.due.retain(|item| key_of(item) != key);
        self.say(ToClock::Settled { key: key.into() }).await;
    }

    pub async fn refuse(&mut self, key: &str) {
        let (key, why) = (key.to_owned(), "cancelled".to_owned());
        self.say(ToClock::Refused { key, why }).await;
    }

    /// The process is gone: what it said before still arrives.
    pub async fn die(self) {
        drop(self.to);
        drop(self.from);
        timeout(PATIENCE, self.serving).await.unwrap().unwrap();
    }
}

/// As Python would work it out.
pub fn key_of(item: &DueItem) -> String {
    use sha2::{Digest, Sha256};
    let Firing {
        kind,
        brain,
        item,
        slot,
    } = &item.firing;
    let fields = serde_json::json!([kind, brain, item, slot]).to_string();
    format!("{:x}", Hex(Sha256::digest(fields).to_vec()))
}

struct Hex(Vec<u8>);

impl std::fmt::LowerHex for Hex {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        self.0.iter().try_for_each(|byte| write!(f, "{byte:02x}"))
    }
}

pub fn item(name: &str, lane: Lane) -> DueItem {
    slot_of(name, lane, "1")
}

pub fn slot_of(name: &str, lane: Lane, slot: &str) -> DueItem {
    DueItem {
        firing: Firing {
            kind: match lane {
                Lane::Loop => FiringKind::Loop,
                _ => FiringKind::Reminder,
            },
            brain: "/brain".into(),
            item: name.into(),
            slot: slot.into(),
        },
        lane,
    }
}
