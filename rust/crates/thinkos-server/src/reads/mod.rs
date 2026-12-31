//! Reads that Python hands over: it checks the caller and answers with a plan, this server does the work. See
//! `docs/dev/rust/dot-3-dac-ta.md`, section 3.
//!
//! Everything that goes wrong here ends in a [`Failure`]. The caller of this module then lets Python answer.

mod answer;
mod kind;
mod lanes;
mod offer;
mod worker;

use std::{sync::Arc, time::Duration};

use hyper::{HeaderMap, Response, body::Incoming, http::response};
use thinkos_types::plan::Cancel;
use thiserror::Error;
use tokio::time::timeout;

use crate::body::ResponseBody;
use answer::Wishes;
pub(crate) use kind::Kind;
use lanes::{Lanes, Subject};
pub(crate) use offer::{Offer, is_plan};
pub(crate) use worker::Readers;
pub use worker::{Answer, WorkError, Worker};

/// After this Python does the work, and later work on the same folder too: one on a dead network drive never ends.
const LONGEST_WORK: Duration = Duration::from_secs(20);
const _: () = assert!(LONGEST_WORK.as_secs() <= 30, "browsers and people give up");

/// Why a plan was not carried out. The texts name no query and no path.
#[derive(Debug, Error)]
pub(crate) enum Failure {
    #[error("the plan did not arrive in time")]
    LatePlan,
    #[error("the plan did not arrive whole, or is too large")]
    BrokenPlan,
    #[error("the plan is not valid for this request")]
    InvalidPlan,
    #[error("too many others are being worked on")]
    Busy,
    #[error("the folder was too much for this server a moment ago")]
    LeftToPython,
    #[error("the work took too long")]
    Overdue,
    #[error("the work ended unexpectedly")]
    Panicked,
    #[error("the answer does not fit in the headers")]
    OddAnswer,
    #[error(transparent)]
    Work(#[from] WorkError),
}

impl Failure {
    /// Part of ordinary running, not worth a warning each time.
    pub fn is_routine(&self) -> bool {
        matches!(
            self,
            Self::Busy
                | Self::LeftToPython
                | Self::Work(WorkError::Gone | WorkError::Closed | WorkError::OddQuestion)
        )
    }
}

/// Asks for plans and carries them out, a bounded number at a time. The clones share the bounds.
#[derive(Debug, Clone)]
pub(crate) struct Reads {
    enabled: bool,
    lanes: Lanes,
    longest_work: Duration,
}

impl Default for Reads {
    fn default() -> Self {
        Self {
            enabled: true,
            lanes: Lanes::default(),
            longest_work: LONGEST_WORK,
        }
    }
}

/// Dropped when the caller hangs up or the time is over: work that can stop then does.
struct Stop(Cancel);

impl Drop for Stop {
    fn drop(&mut self) {
        self.0.cancel();
    }
}

impl Reads {
    pub fn enabled(self, enabled: bool) -> Self {
        Self { enabled, ..self }
    }

    pub fn with_longest_work(self, longest_work: Duration) -> Self {
        Self {
            longest_work,
            ..self
        }
    }

    pub fn is_enabled(&self) -> bool {
        self.enabled
    }

    /// Does the work of the plan in `body` and answers with it. `head` is that of the answer of Python, `request` the
    /// headers of the caller.
    pub async fn carry_out(
        &self,
        kind: Kind,
        head: &response::Parts,
        body: Incoming,
        worker: Arc<dyn Worker>,
        request: &HeaderMap,
    ) -> Result<Response<ResponseBody>, Failure> {
        let plan = offer::read(kind, body).await?;
        let subject = Subject::of(&plan);
        if self.lanes.is_left_to_python(&subject) {
            return Err(Failure::LeftToPython);
        }
        let place = self.lanes.enter(subject.lane).await.ok_or(Failure::Busy)?;
        let wishes = Wishes::of(request);
        let stop = Stop(Cancel::default());
        let cancel = stop.0.clone();
        // Work can be stuck in the system for good. It gives its place back when its time is over, whether or not the
        // caller is still there, and until it ends nothing of the kind is tried again.
        let running = Arc::new(());
        let mark = Arc::downgrade(&running);
        let (lanes, longest) = (self.lanes.clone(), self.longest_work);
        let watched = tokio::spawn(async move {
            let _place = place;
            let work = tokio::task::spawn_blocking(move || {
                let _running = running;
                worker
                    .work(&plan, &cancel)
                    .map(|answer| answer::finish(answer, &wishes))
            });
            let Ok(joined) = timeout(longest, work).await else {
                lanes.overdue(subject, mark);
                return Err(Failure::Overdue);
            };
            let finished = joined.map_err(|_| Failure::Panicked)?;
            if matches!(finished, Err(WorkError::Unsuited)) {
                lanes.unsuited(subject);
            }
            Ok(finished?)
        });
        let finished = watched.await.map_err(|_| Failure::Panicked)??;
        finished.into_response(head).ok_or(Failure::OddAnswer)
    }
}
