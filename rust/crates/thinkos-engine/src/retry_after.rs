//! How long a provider asks to wait, from its headers.

use std::time::{SystemTime, UNIX_EPOCH};

use hyper::HeaderMap;

use crate::text::strip;

const LONGEST: f64 = 600.0;
const SECONDS_PER_DAY: f64 = 86_400.0;

/// When a rate limit window of Anthropic opens again. There even without `Retry-After`.
const RESET_HEADERS: [&str; 4] = [
    "anthropic-ratelimit-requests-reset",
    "anthropic-ratelimit-tokens-reset",
    "anthropic-ratelimit-input-tokens-reset",
    "anthropic-ratelimit-output-tokens-reset",
];

pub fn parse_retry_after(headers: &HeaderMap) -> Option<f64> {
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0.0, |elapsed| elapsed.as_secs_f64());
    retry_after_at(headers, now)
}

/// Header `Retry-After` in seconds, or else the first window to open. A moment already past says nothing: two clocks
/// differ, and asking again at once only earns the same refusal.
pub fn retry_after_at(headers: &HeaderMap, now: f64) -> Option<f64> {
    let asked = joined(headers, "retry-after").and_then(|raw| strip(&raw).parse::<f64>().ok());
    if let Some(seconds) = asked {
        return Some(if seconds.is_nan() {
            0.0
        } else {
            seconds.clamp(0.0, LONGEST)
        });
    }
    RESET_HEADERS
        .iter()
        .filter_map(|name| Some(moment(strip(&joined(headers, name)?))? - now))
        .filter(|seconds| *seconds > 0.0)
        .reduce(f64::min)
        .map(|seconds| seconds.min(LONGEST))
}

/// A header sent twice reads as one with a comma, as in httpx.
fn joined(headers: &HeaderMap, name: &str) -> Option<String> {
    let values: Vec<_> = headers
        .get_all(name)
        .iter()
        .map(|value| String::from_utf8_lossy(value.as_bytes()))
        .collect();
    (!values.is_empty()).then(|| values.join(", "))
}

/// `2026-08-09T09:52:31.5Z` as seconds since 1970. Without an offset it is UTC.
fn moment(text: &str) -> Option<f64> {
    let (date, rest) = (text.get(..10)?, text.get(10..)?);
    let days = days_since_1970(date)?;
    if rest.is_empty() {
        return Some(days * SECONDS_PER_DAY);
    }
    let clock = rest.get(1..).filter(|_| text.is_char_boundary(11))?;
    let split = clock.find(['Z', '+', '-']).unwrap_or(clock.len());
    let (time, zone) = clock.split_at(split);
    let offset = match zone.chars().next() {
        None => 0.0,
        Some('Z') => (zone.len() == 1).then_some(0.0)?,
        Some(sign) => time_of_day(&zone[1..])? * if sign == '-' { -1.0 } else { 1.0 },
    };
    Some(days * SECONDS_PER_DAY + time_of_day(time)? - offset)
}

/// `HH:MM`, `HH:MM:SS` or `HH:MM:SS.ffffff` in seconds.
fn time_of_day(text: &str) -> Option<f64> {
    let (whole, fraction) = text.split_once('.').unwrap_or((text, "0"));
    let parts = whole
        .split(':')
        .map(|part| digits(part, 2))
        .collect::<Option<Vec<_>>>()?;
    let (hours, minutes, seconds) = match parts[..] {
        [hours, minutes] => (hours, minutes, 0),
        [hours, minutes, seconds] => (hours, minutes, seconds),
        _ => return None,
    };
    if hours > 23 || minutes > 59 || seconds > 59 || !fraction.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    // Python keeps microseconds.
    let micros = format!("0.{}", fraction.get(..6).unwrap_or(fraction));
    Some(f64::from(hours * 3600 + minutes * 60 + seconds) + micros.parse::<f64>().ok()?)
}

fn digits(text: &str, width: usize) -> Option<u32> {
    (text.len() == width && text.bytes().all(|b| b.is_ascii_digit()))
        .then(|| text.parse().ok())
        .flatten()
}

fn days_since_1970(date: &str) -> Option<f64> {
    let mut parts = date.split('-');
    let year = digits(parts.next()?, 4)?;
    let month = digits(parts.next()?, 2)?;
    let day = digits(parts.next()?, 2)?;
    let leap = year.is_multiple_of(4) && (!year.is_multiple_of(100) || year.is_multiple_of(400));
    let month_days = match month {
        2 => 28 + u32::from(leap),
        4 | 6 | 9 | 11 => 30,
        1..=12 => 31,
        _ => return None,
    };
    if parts.next().is_some() || year == 0 || day == 0 || day > month_days {
        return None;
    }
    // Years that start in March put the leap day last.
    let (year, month) = (i64::from(year), i64::from(month));
    let shifted_year = if month > 2 { year } else { year - 1 };
    let shifted_month = (month + 9) % 12;
    let days = 365 * shifted_year + shifted_year / 4 - shifted_year / 100
        + shifted_year / 400
        + (153 * shifted_month + 2) / 5
        + i64::from(day)
        - 1;
    Some((days - 719_468) as f64)
}
