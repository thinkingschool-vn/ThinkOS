//! `limit_learner.parse_limit_error`: the limit a provider names in its own refusal, and what helps against it.

use std::sync::LazyLock;

use regex::{Captures, Regex};
use serde_json::{Value, json};

use crate::text::{head, strip};

const LONGEST_WAIT: f64 = 300.0;
const SMALLEST_SHRINK: u64 = 256;
const SHRINK_SAFETY: f64 = 0.75;

#[derive(Debug, Clone, PartialEq)]
pub struct LimitFact {
    /// `tpm`, `tpd`, `rpm`, `rpd`, `context` or `rate`.
    pub kind: &'static str,
    pub limit: u64,
    pub requested: u64,
    pub source: String,
    pub used: u64,
    pub retry_after: f64,
    pub raw: String,
}

impl LimitFact {
    /// Earlier requests filled the window; this one alone would fit.
    pub fn window_full(&self) -> bool {
        self.used > 0 && self.requested > 0 && self.requested <= self.limit
    }

    pub fn remedy(&self) -> &'static str {
        match self.kind {
            "context" => "shrink",
            "tpm" if self.window_full() => "wait",
            "tpm" => "shrink",
            "tpd" | "rpd" => "wait_long",
            "rpm" => "wait",
            "rate" if self.retry_after > 0.0 => "wait",
            _ => "unknown",
        }
    }

    /// Tokens to aim for next time; 0 where a smaller request does not help.
    pub fn shrink_target(&self) -> u64 {
        if !matches!(self.kind, "tpm" | "context") || self.limit == 0 {
            return 0;
        }
        SMALLEST_SHRINK.max((self.limit as f64 * SHRINK_SAFETY) as u64)
    }

    /// What Python needs to remember it.
    pub fn note(&self, provider: &str, model: &str) -> Value {
        json!({
            "provider": provider, "model": model, "kind": self.kind, "limit": self.limit,
            "requested": self.requested, "source": self.source, "used": self.used,
            "retry_after": self.retry_after, "raw": self.raw,
        })
    }
}

/// Groq and its like name the dimension: `on tokens per minute (TPM): Limit 12000, Used 8812, Requested 4701`.
static BY_DIMENSION: LazyLock<Option<Regex>> = LazyLock::new(|| {
    Regex::new(
        r"(?i)\bon\s+(tokens?|requests?)\s+per\s+(minute|hour|day)[^:]{0,40}:\s*Limit\s+(\d+)\s*,\s*(?:Used\s+(\d+)\s*,\s*)?Requested\s+(\d+)",
    )
    .ok()
});

struct Pattern {
    name: &'static str,
    kind: &'static str,
    regex: &'static str,
    /// The request is named before the limit.
    reversed: bool,
}

const PATTERNS: [Pattern; 4] = [
    Pattern {
        name: "openai_context",
        kind: "context",
        regex: r"(?is)maximum\s+context\s+length\s+is\s+(\d+)\s+tokens?.{0,40}?requested\s+(\d+)",
        reversed: false,
    },
    Pattern {
        name: "openai_tpm",
        kind: "tpm",
        regex: r"(?is)rate\s+limit[^.]{0,80}?Limit\s+(\d+)[^0-9]{1,20}Requested\s+(\d+)",
        reversed: false,
    },
    Pattern {
        name: "anthropic_context",
        kind: "context",
        regex: r"(?i)prompt\s+is\s+too\s+long:\s*(\d+)\s+tokens?\s*>\s*(\d+)\s+maximum",
        reversed: true,
    },
    Pattern {
        name: "gemini_context",
        kind: "context",
        regex: r"(?i)input\s+token\s+count\s*\((\d+)\)\s*exceeds[^()]{0,60}\((\d+)\)",
        reversed: true,
    },
];

static COMPILED: LazyLock<Vec<(&'static Pattern, Regex)>> = LazyLock::new(|| {
    PATTERNS
        .iter()
        .filter_map(|pattern| Some((pattern, Regex::new(pattern.regex).ok()?)))
        .collect()
});

const SIZE_HINTS: [&str; 8] = [
    "request too large",
    "too many tokens",
    "maximum context length",
    "prompt is too long",
    "reduce your message size",
    "context_length_exceeded",
    "input token count",
    "exceeds the maximum",
];
const RATE_HINTS: [&str; 3] = [
    "rate limit reached",
    "rate_limit_exceeded",
    "too many requests",
];

static RETRY_AFTER: LazyLock<Option<Regex>> = LazyLock::new(|| {
    Regex::new(r"(?i)try\s+again\s+in\s+([0-9]+(?:\.[0-9]+)?)\s*(ms|s|m)?\b").ok()
});

fn number(found: &Captures<'_>, group: usize) -> Option<u64> {
    found.get(group)?.as_str().parse().ok()
}

fn retry_after(text: &str) -> f64 {
    let Some(found) = RETRY_AFTER.as_ref().and_then(|regex| regex.captures(text)) else {
        return 0.0;
    };
    let value: f64 = found[1].parse().unwrap_or(0.0);
    let unit = found
        .get(2)
        .map_or(String::new(), |unit| unit.as_str().to_lowercase());
    let seconds = match unit.as_str() {
        "ms" => value / 1000.0,
        "m" => value * 60.0,
        _ => value,
    };
    seconds.clamp(0.0, LONGEST_WAIT)
}

fn by_dimension(text: &str) -> Option<(&'static str, u64, u64, u64)> {
    let found = BY_DIMENSION.as_ref()?.captures(text)?;
    let unit = found[1].trim_end_matches('s').to_lowercase();
    let kind = match (unit.as_str(), found[2].to_lowercase().as_str()) {
        ("token", "minute" | "hour") => "tpm",
        ("token", "day") => "tpd",
        ("request", "minute" | "hour") => "rpm",
        ("request", "day") => "rpd",
        _ => return None,
    };
    let limit = number(&found, 3).filter(|limit| *limit > 0)?;
    let requested = number(&found, 5)?;
    Some((kind, limit, number(&found, 4).unwrap_or(0), requested))
}

/// The limit a refusal speaks of, whatever its status: every provider picks another one. None for anything else.
pub fn parse_limit_error(text: &str) -> Option<LimitFact> {
    let fact = |kind, limit, requested, source: String, used| LimitFact {
        kind,
        limit,
        requested,
        source,
        used,
        retry_after: retry_after(text),
        raw: head(strip(text), 300).to_owned(),
    };
    if let Some((kind, limit, used, requested)) = by_dimension(text) {
        return Some(fact(kind, limit, requested, format!("groq_{kind}"), used));
    }
    for (pattern, regex) in COMPILED.iter() {
        let Some(found) = regex.captures(text) else {
            continue;
        };
        let (Some(first), Some(second)) = (number(&found, 1), number(&found, 2)) else {
            continue;
        };
        let (limit, requested) = if pattern.reversed {
            (second, first)
        } else {
            (first, second)
        };
        if limit > 0 {
            return Some(fact(pattern.kind, limit, requested, pattern.name.into(), 0));
        }
    }
    let low = text.to_lowercase();
    if SIZE_HINTS.iter().any(|hint| low.contains(hint)) {
        let mut unread = fact("context", 0, 0, "unparsed_size_error".into(), 0);
        unread.retry_after = 0.0;
        return Some(unread);
    }
    RATE_HINTS
        .iter()
        .any(|hint| low.contains(hint))
        .then(|| fact("rate", 0, 0, "unparsed_rate_limit".into(), 0))
}
