//! What Python has been told and has not settled.

use serde_json::Value;
use thinkos_types::line::{Firing, Lane};

use crate::row::State;

/// How far Python is with a firing.
#[derive(Debug)]
pub(crate) enum Phase {
    Running,
    /// It ran, but that could not be written down yet.
    Unkept(Value),
    /// It may report.
    Kept,
    /// It was told to finish or to give up.
    Closing,
}

pub(crate) struct Active {
    pub firing: Firing,
    /// `None` when it began under an earlier clock of the same Python, which takes care of its places itself.
    pub lane: Option<Lane>,
    pub phase: Phase,
}

impl Active {
    /// Still at work in Python when this clock began.
    pub fn taken_over(firing: Firing, state: State) -> Self {
        let phase = match state {
            State::Running => Phase::Running,
            State::Finished | State::Settled => Phase::Kept,
        };
        Self {
            firing,
            lane: None,
            phase,
        }
    }

    /// The run keeps its place until it is settled. A report alone needs none.
    pub fn has_place(&self) -> bool {
        !matches!(self.phase, Phase::Closing)
    }

    pub fn is_of_item(&self, firing: &Firing) -> bool {
        (self.firing.kind, &self.firing.brain, &self.firing.item)
            == (firing.kind, &firing.brain, &firing.item)
    }
}
