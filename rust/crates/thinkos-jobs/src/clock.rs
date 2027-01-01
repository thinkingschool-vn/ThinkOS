//! One connection of the clock, which is one run of Python.

use std::{
    collections::HashMap,
    fmt,
    sync::{Arc, Mutex, PoisonError},
    time::{Duration, SystemTime},
};

use serde_json::Value;
use thinkos_types::line::{ClockJob, DueItem, Firing, FromClock, Lane, ToClock};
use tokio::{
    sync::mpsc::{Receiver, Sender},
    task::spawn_blocking,
    time::{Instant, MissedTickBehavior, interval},
};

use crate::{
    Ledger, LedgerError,
    active::{Active, Phase},
    row::{Claim, key_of},
};

const EVERY: Duration = Duration::from_secs(5);
const KEEP_SECONDS: i64 = 30 * 24 * 60 * 60;
const PRUNE_EVERY: Duration = Duration::from_secs(24 * 60 * 60);
/// What Python should keep to. A longer outcome is kept too: the run is over, and refusing it would repeat it.
const LONG_OUTCOME: usize = 256 * 1024;

/// How often Python is asked, and the time that goes into the ledger.
#[derive(Clone)]
pub struct Pace {
    pub every: Duration,
    /// Seconds since 1970. Only the age of a row depends on it.
    pub now: Arc<dyn Fn() -> i64 + Send + Sync>,
}

impl Default for Pace {
    fn default() -> Self {
        Self {
            every: EVERY,
            now: Arc::new(unix_time),
        }
    }
}

impl fmt::Debug for Pace {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Pace")
            .field("every", &self.every)
            .finish_non_exhaustive()
    }
}

fn unix_time() -> i64 {
    let since = SystemTime::now().duration_since(SystemTime::UNIX_EPOCH);
    since.map_or(0, |since| since.as_secs().try_into().unwrap_or(i64::MAX))
}

/// Keeps the clock until `from_python` closes. What Python said before that is still written down. `job` names what an
/// earlier clock of the same Python has started and is not over.
pub async fn serve(
    job: ClockJob,
    ledger: Ledger,
    from_python: Receiver<ToClock>,
    to_python: Sender<FromClock>,
) {
    serve_at(Pace::default(), job, ledger, from_python, to_python).await;
}

/// [`serve`] with another pace.
pub async fn serve_at(
    pace: Pace,
    job: ClockJob,
    ledger: Ledger,
    mut from_python: Receiver<ToClock>,
    to_python: Sender<FromClock>,
) {
    let mut ticks = interval(pace.every);
    ticks.set_missed_tick_behavior(MissedTickBehavior::Delay);
    let mut clock = Clock {
        now: pace.now,
        ledger: Arc::new(Mutex::new(ledger)),
        to_python,
        active: HashMap::new(),
        waiting: Vec::new(),
        last_id: 0,
        asked: false,
        prune_at: Instant::now(),
    };
    // Without the ledger Python could wait for ever for a word about what it still runs. It opens another clock.
    if clock.take_over(job.running).await.is_none() {
        return;
    }
    loop {
        tokio::select! {
            frame = from_python.recv() => match frame {
                Some(frame) => clock.hear(frame).await,
                None => return,
            },
            _ = ticks.tick() => clock.tick().await,
        }
    }
}

struct Clock {
    now: Arc<dyn Fn() -> i64 + Send + Sync>,
    ledger: Arc<Mutex<Ledger>>,
    to_python: Sender<FromClock>,
    /// By key: what Python has been told and has not settled.
    active: HashMap<String, Active>,
    /// From the last answer: what found no place.
    waiting: Vec<DueItem>,
    last_id: u64,
    /// The last question has no answer yet.
    asked: bool,
    prune_at: Instant,
}

impl Clock {
    /// Goes on with what is `running` in Python, and has the rest of what ran before reported.
    async fn take_over(&mut self, running: Vec<String>) -> Option<()> {
        let (known, finished) = self
            .on_ledger(move |ledger| Ok((ledger.find(&running)?, ledger.finished()?)))
            .await?;
        for (firing, state) in known {
            let active = Active::taken_over(firing, state);
            self.active.insert(key_of(&active.firing), active);
        }
        for (firing, outcome) in finished {
            if !self.active.contains_key(&key_of(&firing)) {
                self.finish(firing, outcome).await;
            }
        }
        Some(())
    }

    async fn tick(&mut self) {
        let unkept: Vec<_> = self
            .active
            .iter()
            .filter(|(_, active)| matches!(active.phase, Phase::Unkept(_)))
            .map(|(key, _)| key.clone())
            .collect();
        for key in unkept {
            self.keep(key).await;
        }
        if !self.asked {
            self.asked = true;
            self.last_id += 1;
            self.say(FromClock::AskDue { id: self.last_id }).await;
        }
    }

    async fn hear(&mut self, frame: ToClock) {
        match frame {
            ToClock::Due { id, items } if self.asked && id == self.last_id => {
                self.asked = false;
                let due: Vec<_> = items.iter().map(|item| key_of(&item.firing)).collect();
                self.waiting = items;
                self.start_what_fits().await;
                self.empty_outcomes(due).await;
                self.prune().await;
            }
            ToClock::Due { .. } => tracing::debug!("an answer to no question of the clock"),
            ToClock::Outcome { key, outcome } => self.ran(key, outcome).await,
            ToClock::Settled { key } => self.settled(key).await,
            ToClock::Refused { key, why } => {
                tracing::debug!(key, why, "a run was refused");
                self.refused(key).await;
            }
        }
    }

    /// Starts what is due and finds a place, in the order of Python. The rest waits for a place or the next answer.
    async fn start_what_fits(&mut self) {
        for item in std::mem::take(&mut self.waiting) {
            if self.is_active(&item.firing) {
                continue;
            }
            if self.has_place(item.lane) {
                self.start(item).await;
            } else {
                self.waiting.push(item);
            }
        }
    }

    /// Python has it already, or another slot of the same item runs.
    fn is_active(&self, firing: &Firing) -> bool {
        self.active.contains_key(&key_of(firing))
            || self
                .active
                .values()
                .any(|active| active.has_place() && active.is_of_item(firing))
    }

    fn has_place(&self, lane: Lane) -> bool {
        let places = match lane {
            Lane::Notify => 6,
            Lane::Task | Lane::Script | Lane::Loop => 1,
        };
        let taken = self
            .active
            .values()
            .filter(|active| active.has_place() && active.lane == Some(lane));
        taken.count() < places
    }

    async fn start(&mut self, DueItem { firing, lane }: DueItem) {
        // First a place for the frame: an attempt that nobody can hear of is not counted.
        let to_python = self.to_python.clone();
        let Ok(place) = to_python.reserve().await else {
            return;
        };
        let (wanted, now) = (firing.clone(), (self.now)());
        // Without the ledger nothing starts. It is still due at the next answer.
        let Some(claim) = self
            .on_ledger(move |ledger| ledger.claim(&wanted, now))
            .await
        else {
            return;
        };
        match claim {
            Claim::Run { attempt } => {
                let key = key_of(&firing);
                place.send(FromClock::Fire {
                    key: key.clone(),
                    firing: firing.clone(),
                    attempt,
                });
                let (lane, phase) = (Some(lane), Phase::Running);
                let active = Active {
                    firing,
                    lane,
                    phase,
                };
                self.active.insert(key, active);
            }
            Claim::Finish { outcome } => {
                drop(place);
                self.finish(firing, outcome).await;
            }
            Claim::GiveUp { attempts } => {
                drop(place);
                self.close(firing, |key, firing| FromClock::GiveUp {
                    key,
                    firing,
                    attempts,
                })
                .await;
            }
        }
    }

    async fn finish(&mut self, firing: Firing, outcome: Value) {
        self.close(firing, |key, firing| FromClock::Finish {
            key,
            firing,
            outcome,
        })
        .await;
    }

    /// Nothing runs any more for this firing: Python only reports.
    async fn close(&mut self, firing: Firing, frame: impl FnOnce(String, Firing) -> FromClock) {
        let key = key_of(&firing);
        let frame = frame(key.clone(), firing.clone());
        let (lane, phase) = (None, Phase::Closing);
        let active = Active {
            firing,
            lane,
            phase,
        };
        self.active.insert(key, active);
        self.say(frame).await;
    }

    async fn ran(&mut self, key: String, outcome: Value) {
        let Some(active) = self.active.get_mut(&key) else {
            return tracing::warn!(key, "an outcome of something that does not run");
        };
        match active.phase {
            Phase::Running => {
                active.phase = Phase::Unkept(outcome);
                self.keep(key).await;
            }
            // Said twice. The first one counts.
            Phase::Kept => self.say(FromClock::Kept { key }).await,
            Phase::Unkept(_) | Phase::Closing => {}
        }
    }

    /// Writes the outcome down and tells Python. When that fails, the next tick tries again.
    async fn keep(&mut self, key: String) {
        let phase = self.active.get(&key).map(|active| &active.phase);
        let Some(Phase::Unkept(outcome)) = phase else {
            return;
        };
        let outcome = outcome.to_string();
        if outcome.len() > LONG_OUTCOME {
            tracing::warn!(
                key,
                bytes = outcome.len(),
                "an outcome is longer than agreed"
            );
        }
        let (row, now) = (key.clone(), (self.now)());
        let kept = self
            .on_ledger(move |ledger| ledger.finish(&row, &outcome, now))
            .await;
        if kept.is_none() {
            return;
        }
        if let Some(active) = self.active.get_mut(&key) {
            active.phase = Phase::Kept;
        }
        self.say(FromClock::Kept { key }).await;
    }

    async fn settled(&mut self, key: String) {
        if self.active.remove(&key).is_none() {
            return;
        }
        let now = (self.now)();
        // A failure leaves an outcome that is finished once more after the next start, which changes nothing.
        self.on_ledger(move |ledger| ledger.settle(&key, now)).await;
        self.start_what_fits().await;
    }

    async fn refused(&mut self, key: String) {
        let Some(active) = self.active.remove(&key) else {
            return;
        };
        // After the run, or after it was given up, its row stays. Python could not write, and says later that it is due.
        if matches!(active.phase, Phase::Running) {
            self.on_ledger(move |ledger| ledger.forget(&key)).await;
        }
        self.start_what_fits().await;
    }

    /// What is settled and was not said to be `due` is not needed again: it may be private.
    async fn empty_outcomes(&mut self, due: Vec<String>) {
        let in_use: Vec<_> = self.active.keys().cloned().chain(due).collect();
        self.on_ledger(move |ledger| ledger.empty_outcomes(&in_use))
            .await;
    }

    /// Right after an answer: everything that is due is in use then, and stays however far the machine clock jumped.
    async fn prune(&mut self) {
        if Instant::now() < self.prune_at {
            return;
        }
        self.prune_at = Instant::now() + PRUNE_EVERY;
        let waiting = self.waiting.iter().map(|item| key_of(&item.firing));
        let in_use: Vec<_> = self.active.keys().cloned().chain(waiting).collect();
        let before = (self.now)().saturating_sub(KEEP_SECONDS);
        let removed = self
            .on_ledger(move |ledger| ledger.prune(before, &in_use))
            .await;
        if let Some(removed @ 1..) = removed {
            tracing::info!(removed, "old rows left the ledger of the clock");
        }
    }

    /// A line that broke is noticed by its end.
    async fn say(&self, frame: FromClock) {
        let _ = self.to_python.send(frame).await;
    }

    /// `None` when it failed. When this clock is dropped, a write that has begun still ends before the next one reads.
    async fn on_ledger<T: Send + 'static>(
        &self,
        work: impl FnOnce(&mut Ledger) -> Result<T, LedgerError> + Send + 'static,
    ) -> Option<T> {
        let ledger = Arc::clone(&self.ledger);
        let done = spawn_blocking(move || {
            work(&mut ledger.lock().unwrap_or_else(PoisonError::into_inner))
        })
        .await
        .unwrap_or(Err(LedgerError::Panicked));
        done.inspect_err(|error| tracing::error!(%error, "the ledger of the clock failed"))
            .ok()
    }
}
