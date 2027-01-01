//! `json.loads` and `json.dumps` of Python over the values of serde_json.
//!
//! Python reads some JSON that serde_json refuses or changes: NaN, Infinity, numbers that are too large for a float,
//! integers beyond 64 bits, hundreds of levels. Each such piece is kept as its text, in an object with one secret key,
//! and written out again as that text. Outside this file it is an object that nothing looks into.

use std::fmt::Write;
use std::io;
use std::sync::LazyLock;
use std::sync::atomic::{AtomicBool, Ordering};

use serde::Serialize;
use serde::de::Error;
use serde_json::ser::Formatter;
use serde_json::{Map, Value};

use crate::http::random_hex;

/// serde_json stops at 128 levels. What lies deeper is kept as text.
const LEVELS_AS_VALUES: usize = 90;
/// Python stops near 3,000 levels.
const MOST_FOLDS: usize = 33;
/// `sys.get_int_max_str_digits()`: `json.loads` refuses a longer integer.
const MOST_DIGITS: usize = 4300;
/// Shorter integers fit 64 bits.
const SAFE_DIGITS: usize = 18;

/// Random, so that no provider can write it.
static KEY: LazyLock<String> = LazyLock::new(|| format!("thinkos-text-{}", random_hex(16)));
/// Whether any value of this process holds a piece of text. Most never do.
static IN_USE: AtomicBool = AtomicBool::new(false);

/// `json.loads`, with a lone surrogate read as U+FFFD instead of refusing the whole text.
pub fn loads(text: &str) -> serde_json::Result<Value> {
    let text = text.strip_prefix('\u{feff}').unwrap_or(text);
    let text = crate::text::mend_surrogates(text);
    if !may_hold_a_hard_number(&text)
        && let Ok(value) = serde_json::from_str(&text)
    {
        return Ok(value);
    }
    fold(&text, MOST_FOLDS)
}

/// A long run of digits or `-0`, wherever it stands.
fn may_hold_a_hard_number(text: &str) -> bool {
    let mut digits = 0;
    let mut before = b' ';
    text.bytes().any(|byte| {
        digits = if byte.is_ascii_digit() { digits + 1 } else { 0 };
        let found = digits > SAFE_DIGITS || (before == b'-' && byte == b'0');
        before = byte;
        found
    })
}

fn fold(text: &str, folds: usize) -> serde_json::Result<Value> {
    serde_json::from_str(&folded(text, folds)?)
}

/// The same JSON with every piece that serde_json cannot hold as an object with the secret key. Wrong JSON stays wrong.
fn folded(text: &str, folds: usize) -> serde_json::Result<String> {
    let bytes = text.as_bytes();
    let mut out = String::with_capacity(text.len());
    let (mut at, mut copied, mut level) = (0, 0, 0_usize);
    while let Some(byte) = bytes.get(at) {
        let (end, piece) = match byte {
            b'"' => (end_of_string(bytes, at), None),
            b'[' | b'{' if level == LEVELS_AS_VALUES => {
                let end = end_of_brackets(bytes, at);
                if folds == 0 {
                    return Err(serde_json::Error::custom("too many levels"));
                }
                (end, Some(dumps(&fold(&text[at..end], folds - 1)?)))
            }
            b'[' | b'{' => {
                level += 1;
                (at + 1, None)
            }
            b']' | b'}' => {
                level = level.saturating_sub(1);
                (at + 1, None)
            }
            b'-' | b'N' | b'I' | b'0'..=b'9' => {
                let end = end_of_word(bytes, at);
                (end, spelled(&text[at..end])?)
            }
            _ => (at + 1, None),
        };
        if let Some(piece) = piece {
            out.push_str(&text[copied..at]);
            out.push_str(&kept(&piece));
            copied = end;
        }
        at = end;
    }
    out.push_str(&text[copied..]);
    Ok(out)
}

fn kept(piece: &str) -> String {
    IN_USE.store(true, Ordering::Relaxed);
    let key = &*KEY;
    format!("{{\"{key}\":{}}}", Value::from(piece))
}

/// Behind the closing quote, or the end of a text that has none.
fn end_of_string(bytes: &[u8], start: usize) -> usize {
    let mut at = start + 1;
    while let Some(byte) = bytes.get(at) {
        match byte {
            b'"' => return at + 1,
            b'\\' => at += 2,
            _ => at += 1,
        }
    }
    bytes.len()
}

fn end_of_brackets(bytes: &[u8], start: usize) -> usize {
    let (mut at, mut open) = (start, 0);
    while let Some(byte) = bytes.get(at) {
        match byte {
            b'"' => {
                at = end_of_string(bytes, at);
                continue;
            }
            b'[' | b'{' => open += 1,
            b']' | b'}' => open -= 1,
            _ => {}
        }
        at += 1;
        if open == 0 {
            return at;
        }
    }
    bytes.len()
}

fn end_of_word(bytes: &[u8], start: usize) -> usize {
    let rest = bytes[start..].iter();
    let len = rest
        .take_while(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'+' | b'-' | b'.'))
        .count();
    start + len
}

/// How Python writes a number that serde_json cannot hold as it is. `None` for all others, and for what is no number.
fn spelled(word: &str) -> serde_json::Result<Option<String>> {
    if matches!(word, "NaN" | "Infinity" | "-Infinity") {
        return Ok(Some(word.to_owned()));
    }
    if !is_number(word) {
        return Ok(None);
    }
    if word.contains(['.', 'e', 'E']) {
        return Ok(match word.parse::<f64>() {
            Ok(number) if number.is_infinite() => Some(float_repr(number)),
            _ => None,
        });
    }
    if word.trim_start_matches('-').len() > MOST_DIGITS {
        return Err(serde_json::Error::custom("too many digits"));
    }
    if word == "-0" {
        return Ok(Some("0".into()));
    }
    let fits = word.parse::<i64>().is_ok() || word.parse::<u64>().is_ok();
    Ok((!fits).then(|| word.to_owned()))
}

fn is_number(word: &str) -> bool {
    let digits = |text: &str| !text.is_empty() && text.bytes().all(|byte| byte.is_ascii_digit());
    let word = word.strip_prefix('-').unwrap_or(word);
    let (word, exponent) = match word.split_once(['e', 'E']) {
        Some((word, exponent)) => (word, Some(exponent)),
        None => (word, None),
    };
    let (whole, fraction) = match word.split_once('.') {
        Some((whole, fraction)) => (whole, Some(fraction)),
        None => (word, None),
    };
    digits(whole)
        && (whole == "0" || !whole.starts_with('0'))
        && fraction.is_none_or(digits)
        && exponent.is_none_or(|text| digits(text.strip_prefix(['+', '-']).unwrap_or(text)))
}

/// Puts the kept pieces back into JSON that was written from a value, with or without the spaces of Python.
pub fn unfold(json: String) -> String {
    if !IN_USE.load(Ordering::Relaxed) {
        return json;
    }
    let start = format!("{{\"{}\":", *KEY);
    let mut out = String::new();
    let mut rest = json.as_str();
    while let Some(at) = rest.find(&start) {
        out.push_str(&rest[..at]);
        let piece = rest[at + start.len()..].trim_start_matches(' ');
        let end = end_of_string(piece.as_bytes(), 0);
        // This file wrote the string, so it reads.
        out.push_str(&serde_json::from_str::<String>(&piece[..end]).unwrap_or_default());
        rest = piece.get(end + 1..).unwrap_or_default();
    }
    if out.is_empty() {
        return json;
    }
    out.push_str(rest);
    out
}

/// The same value for a frame to Python, where only serde_json writes: a kept number becomes the nearest one that fits,
/// or null, and a kept list or object its text.
pub fn settled(value: Value) -> Value {
    if !IN_USE.load(Ordering::Relaxed) {
        return value;
    }
    match value {
        Value::Object(map) => match map.get(&*KEY).and_then(Value::as_str) {
            Some(text) if text.starts_with(['[', '{']) => Value::from(text),
            Some(text) => serde_json::from_str(text).unwrap_or_default(),
            None => Value::Object(map.into_iter().map(|(k, v)| (k, settled(v))).collect()),
        },
        Value::Array(items) => Value::Array(items.into_iter().map(settled).collect()),
        other => other,
    }
}

/// `json.dumps(value, ensure_ascii=False)`.
pub fn dumps(value: &Value) -> String {
    let mut out = Vec::new();
    let mut serializer = serde_json::Serializer::with_formatter(&mut out, PythonSpaces);
    if value.serialize(&mut serializer).is_err() {
        return String::new();
    }
    unfold(String::from_utf8(out).unwrap_or_default())
}

/// The same value with its keys in order, to compare two values as `sort_keys=True` does.
pub fn sorted(value: &Value) -> Value {
    match value {
        Value::Object(map) => {
            let mut entries: Vec<_> = map.iter().collect();
            entries.sort_by_key(|(key, _)| *key);
            let sorted_map: Map<_, _> = entries
                .into_iter()
                .map(|(key, item)| (key.clone(), sorted(item)))
                .collect();
            Value::Object(sorted_map)
        }
        Value::Array(items) => Value::Array(items.iter().map(sorted).collect()),
        other => other.clone(),
    }
}

struct PythonSpaces;

impl Formatter for PythonSpaces {
    fn begin_array_value<W: ?Sized + io::Write>(
        &mut self,
        out: &mut W,
        first: bool,
    ) -> io::Result<()> {
        out.write_all(if first { b"" } else { b", " })
    }

    fn begin_object_key<W: ?Sized + io::Write>(
        &mut self,
        out: &mut W,
        first: bool,
    ) -> io::Result<()> {
        out.write_all(if first { b"" } else { b", " })
    }

    fn begin_object_value<W: ?Sized + io::Write>(&mut self, out: &mut W) -> io::Result<()> {
        out.write_all(b": ")
    }

    fn write_f64<W: ?Sized + io::Write>(&mut self, out: &mut W, value: f64) -> io::Result<()> {
        out.write_all(float_repr(value).as_bytes())
    }

    /// Only with the feature `arbitrary_precision`, where a number is kept as it was written.
    fn write_number_str<W: ?Sized + io::Write>(
        &mut self,
        out: &mut W,
        value: &str,
    ) -> io::Result<()> {
        match value.parse::<f64>() {
            Ok(float) if value.contains(['.', 'e', 'E']) => self.write_f64(out, float),
            _ => out.write_all(value.as_bytes()),
        }
    }
}

/// `repr(value)`: both languages write the shortest digits that read back the same, in different shapes.
fn float_repr(value: f64) -> String {
    if value.is_infinite() {
        return if value > 0.0 { "Infinity" } else { "-Infinity" }.into();
    }
    let scientific = format!("{value:e}");
    let (digits, exponent) = scientific.split_once('e').unwrap_or((&scientific, "0"));
    let exponent: i32 = exponent.parse().unwrap_or(0);
    if (-4..16).contains(&exponent) {
        let plain = value.to_string();
        return if plain.contains('.') {
            plain
        } else {
            plain + ".0"
        };
    }
    let mut out = digits.to_owned();
    let sign = if exponent < 0 { '-' } else { '+' };
    // Writing to a string cannot fail.
    let _ = write!(out, "e{sign}{:02}", exponent.abs());
    out
}

#[cfg(test)]
mod tests;
