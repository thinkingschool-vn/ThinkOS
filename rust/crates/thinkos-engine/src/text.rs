//! What Python does with strings and values: lengths in code points, truth of a value. JSON is in `pyjson`.

use std::borrow::Cow;

use serde_json::Value;

pub use crate::pyjson::{dumps, loads, sorted};

/// `bool(value)`.
pub fn truthy(value: &Value) -> bool {
    match value {
        Value::Null => false,
        Value::Bool(flag) => *flag,
        Value::Number(number) => number.as_f64() != Some(0.0),
        Value::String(text) => !text.is_empty(),
        Value::Array(items) => !items.is_empty(),
        Value::Object(map) => !map.is_empty(),
    }
}

/// `map.get(key) or None`.
pub fn get<'a>(value: &'a Value, key: &str) -> Option<&'a Value> {
    value.get(key).filter(|found| truthy(found))
}

pub fn get_str<'a>(value: &'a Value, key: &str) -> Option<&'a str> {
    get(value, key).and_then(Value::as_str)
}

/// `value.get(key) or 0` of a token count.
pub fn count(value: &Value, key: &str) -> i64 {
    let found = value.get(key);
    found
        .and_then(Value::as_i64)
        .or_else(|| found.and_then(Value::as_f64).map(|float| float as i64))
        .unwrap_or(0)
}

/// A key for a map, the same for values that one dict of Python holds as one key: 1 and 1.0.
pub fn dict_key(value: &Value) -> String {
    match value {
        Value::Bool(flag) => i32::from(*flag).to_string(),
        Value::Number(number) => match number.as_f64() {
            Some(float) if number.as_i64().is_none() && float.fract() == 0.0 => {
                format!("{float:.0}")
            }
            _ => number.to_string(),
        },
        other => dumps(other),
    }
}

/// `str(value)`; lists and dicts are written as JSON.
pub fn as_text(value: &Value) -> String {
    match value {
        Value::String(text) => text.clone(),
        Value::Null => "None".into(),
        Value::Bool(true) => "True".into(),
        Value::Bool(false) => "False".into(),
        other => dumps(other),
    }
}

pub fn len(text: &str) -> usize {
    text.chars().count()
}

/// `text[:n]`.
pub fn head(text: &str, n: usize) -> &str {
    text.char_indices()
        .nth(n)
        .map_or(text, |(end, _)| &text[..end])
}

/// `text.strip()`.
pub fn strip(text: &str) -> &str {
    text.trim_matches(|c: char| c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c))
}

/// `f"{n:,}"`.
pub fn thousands(n: usize) -> String {
    let digits = n.to_string();
    let mut out = String::with_capacity(digits.len() + digits.len() / 3);
    for (i, digit) in digits.chars().enumerate() {
        if i > 0 && (digits.len() - i).is_multiple_of(3) {
            out.push(',');
        }
        out.push(digit);
    }
    out
}

/// A lone surrogate becomes U+FFFD: serde_json refuses the whole text for one.
pub fn mend_surrogates(text: &str) -> Cow<'_, str> {
    if !text.contains("\\ud") && !text.contains("\\uD") {
        return Cow::Borrowed(text);
    }
    let mut out = String::with_capacity(text.len());
    let mut rest = text;
    while let Some(at) = rest.find('\\') {
        out.push_str(&rest[..at]);
        rest = &rest[at..];
        let taken = match (escaped_unit(rest), rest.get(6..).and_then(escaped_unit)) {
            (Some(0xD800..=0xDBFF), Some(0xDC00..=0xDFFF)) => 12,
            (Some(0xD800..=0xDFFF), _) => {
                out.push_str("\\ufffd");
                rest = &rest[6..];
                continue;
            }
            // The character after the backslash goes along: in `\\ud800` nothing is a surrogate.
            _ => 1 + rest[1..].chars().next().map_or(0, char::len_utf8),
        };
        out.push_str(&rest[..taken]);
        rest = &rest[taken..];
    }
    out.push_str(rest);
    Cow::Owned(out)
}

fn escaped_unit(text: &str) -> Option<u16> {
    let digits = text.strip_prefix("\\u")?.get(..4)?;
    u16::from_str_radix(digits, 16).ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_lone_surrogate_does_not_lose_the_chunk() {
        let read = |text: &str| loads(text).unwrap()["a"].as_str().unwrap().to_owned();
        assert_eq!(read(r#"{"a":"x\ud83dy"}"#), "x\u{fffd}y");
        assert_eq!(
            read(r#"{"a":"\uDE00\ud83d\ud83d\ude00"}"#),
            "\u{fffd}\u{fffd}😀"
        );
        assert_eq!(read(r#"{"a":"\\ud83d"}"#), "\\ud83d");
        assert_eq!(read(r#"{"a":"đ\ud83dđ"}"#), "đ\u{fffd}đ");
        assert!(loads(r#"{"a":"\ud83"}"#).is_err());
    }

    #[test]
    fn slices_count_characters_and_not_bytes() {
        assert_eq!(head("đồng", 2), "đồ");
        assert_eq!(head("đồ", 9), "đồ");
        assert_eq!(thousands(1_234_567), "1,234,567");
        assert_eq!(thousands(999), "999");
    }
}
