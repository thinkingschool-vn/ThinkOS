//! What the line knows about the current run of Python: its key, its state folder, and whether it has its clock.

use std::{
    path::{Path, PathBuf},
    sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
    },
    time::Duration,
};

use thinkos_jobs::{Ledger, Seat};
use tokio::{sync::watch, time::timeout};

/// Python waits 10 seconds for the answer. Its word about the state folder and its first clock can cross each other.
const LEDGER_WAIT: Duration = Duration::from_secs(8);

/// What the keeper of the Python process needs: the port to tell, and where to put what belongs to each run.
#[derive(Debug, Clone)]
pub struct Door {
    pub port: u16,
    run: watch::Sender<Option<Arc<Run>>>,
}

impl Door {
    pub(super) fn new(port: u16) -> Self {
        let run = watch::Sender::new(None);
        Self { port, run }
    }

    pub(super) fn current(&self) -> watch::Receiver<Option<Arc<Run>>> {
        self.run.subscribe()
    }

    /// A new run of Python: from now on this key opens the line.
    pub fn open(&self, key: &str) {
        self.run.send_replace(Some(Arc::new(Run {
            key: key.to_owned(),
            state_dir: watch::Sender::new(None),
            has_clock: Arc::default(),
        })));
    }

    /// The run is ready and has said where its data is.
    pub fn ready(&self, state_dir: &Path) {
        if let Some(run) = &*self.run.borrow() {
            run.state_dir.send_replace(Some(state_dir.to_owned()));
        }
    }

    /// No key does, and every connection made with the last one ends.
    pub fn close(&self) {
        self.run.send_replace(None);
    }
}

pub(super) struct Run {
    pub key: String,
    state_dir: watch::Sender<Option<PathBuf>>,
    has_clock: Arc<AtomicBool>,
}

/// The place of the one clock. Dropping it lets Python open another one.
pub(super) struct ClockPlace(Arc<AtomicBool>);

impl Drop for ClockPlace {
    fn drop(&mut self) {
        self.0.store(false, Ordering::Relaxed);
    }
}

impl std::fmt::Debug for Run {
    /// Without the key.
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Run").finish_non_exhaustive()
    }
}

impl Run {
    /// The ledger for a clock, or why there is none: one at a time.
    pub async fn take_clock(&self, seat: &Seat) -> Result<(Ledger, ClockPlace), &'static str> {
        if self.has_clock.swap(true, Ordering::Relaxed) {
            return Err("this run already has its clock");
        }
        let place = ClockPlace(Arc::clone(&self.has_clock));
        let ledger = timeout(LEDGER_WAIT, self.ledger(seat)).await;
        let ledger = ledger.unwrap_or(Err("the ledger was not ready in time"))?;
        Ok((ledger, place))
    }

    async fn ledger(&self, seat: &Seat) -> Result<Ledger, &'static str> {
        let mut known = self.state_dir.subscribe();
        // The sender lives as long as this run.
        let state_dir = known.wait_for(Option::is_some).await;
        let state_dir = state_dir.ok().and_then(|dir| dir.clone());
        let state_dir = state_dir.ok_or("the state folder is not known")?;
        seat.open(&state_dir).await.map_err(|error| {
            tracing::error!(%error, "the ledger of reminders and loops cannot be used, Python keeps the time itself");
            "the ledger cannot be used"
        })
    }
}
