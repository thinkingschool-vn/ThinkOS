//! What both loops do around tool calls: trimming, repeats, the guard, the token count.

use serde_json::{Value, json};
use thinkos_types::line::EngineJob;

use crate::conversation::{Cell, trim_old_results};
use crate::guard::Guard;
use crate::link::{Gone, Link};
use crate::repeat::RepeatResults;
use crate::text;
use crate::words::{self, Lang};

/// Nobody but the owner gets more rounds than this.
const MOST_ROUNDS_OF_OTHERS: u32 = 120;

/// What the loop does after a round.
pub enum Flow {
    Again,
    Over,
}

pub struct Tools {
    lang: Lang,
    budget: u64,
    rounds: u32,
    owner_turn: bool,
    guard: Guard,
    repeat: RepeatResults,
    tokens_in: i64,
    tokens_out: i64,
}

impl Tools {
    pub fn new(job: &EngineJob) -> Self {
        Self {
            lang: Lang::of(&job.lang),
            budget: job.budget_chars,
            rounds: job.max_rounds,
            owner_turn: job.owner_turn || job.max_rounds > MOST_ROUNDS_OF_OTHERS,
            guard: Guard::default(),
            repeat: RepeatResults::new(job.repeat_refs),
            tokens_in: 0,
            tokens_out: 0,
        }
    }

    pub fn before_round(&mut self, messages: &mut [Value]) {
        trim_old_results(messages, self.budget);
        self.repeat.after_trim(messages);
    }

    /// Runs one tool. `args` is the text of its arguments, `None` when the model gave none. Gives back the text of the result that will sit in `cell`.
    pub async fn call(
        &mut self,
        link: &mut Link,
        messages: &[Value],
        cell: Cell,
        name: &str,
        args: Option<&str>,
    ) -> Result<String, Gone> {
        let args = args.unwrap_or("{}");
        let text = link.call(name, args).await?;
        let len = text::len(&text);
        let (text, is_reference) = self.repeat.place(messages, cell, name, args, text);
        if is_reference {
            let sizes = json!({"kind": "repeat", "tool": name, "raw_chars": len, "sent_chars": text::len(&text)});
            link.note("saving", sizes).await?;
        }
        Ok(text)
    }

    /// Counts a finished round. Gives back the note for the end of its last result, or an empty one.
    pub fn record<'a>(
        &mut self,
        round: u32,
        calls: Vec<(String, String)>,
        results: impl Iterator<Item = &'a str>,
    ) -> String {
        self.guard.record(calls, results);
        self.guard.warning() + &words::rounds_left(round, self.rounds)
    }

    pub fn count_tokens(&mut self, input: i64, output: i64) {
        self.tokens_in += input;
        self.tokens_out += output;
    }

    pub async fn report_tokens(&self, link: &Link) -> Result<(), Gone> {
        if self.tokens_in == 0 && self.tokens_out == 0 {
            return Ok(());
        }
        let usage = json!({"type": "usage", "input": self.tokens_in, "output": self.tokens_out});
        link.event(usage).await
    }

    /// Ends the turn when the model goes round in circles.
    pub async fn stop_if_stuck(&self, link: &Link, round: u32, label: &str) -> Result<Flow, Gone> {
        if !self.guard.stuck() {
            return Ok(Flow::Again);
        }
        tracing::warn!(label, round, why = %self.guard.describe(), "loop guard stopped the turn");
        self.report_tokens(link).await?;
        link.event(words::stuck_loop(self.lang, &self.guard, round + 1))
            .await?;
        Ok(Flow::Over)
    }

    pub async fn report_rounds_used(&self, link: &Link) -> Result<(), Gone> {
        link.event(words::rounds_used(self.lang, self.rounds, self.owner_turn))
            .await
    }
}
