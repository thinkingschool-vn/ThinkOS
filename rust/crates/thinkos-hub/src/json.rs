//! JSON as Python reads and writes it.

use std::io;

use serde::Serialize;
use serde_json::{Serializer, Value, ser::Formatter};

use crate::protocol::Head;

#[derive(Debug, PartialEq, Eq)]
pub(crate) enum Unreadable {
    NotJson,
    /// More than the 128 levels that serde_json reads.
    TooDeep,
    /// Python refuses it, and with it the whole line that it stands on.
    LongNumber,
}

/// `sys.get_int_max_str_digits()`
const MOST_DIGITS: usize = 4300;

/// Servers written in Python and JavaScript send two things that serde_json refuses and Python accepts: half of a
/// surrogate pair, which becomes U+FFFD, and `NaN` or `Infinity`, which become `null`.
pub(crate) fn parse(text: &str) -> Result<Value, Unreadable> {
    let value = serde_json::from_str(text)
        .or_else(|error| match repair(text) {
            Some(repaired) => serde_json::from_str(&repaired),
            None => Err(error),
        })
        .map_err(|error| {
            // serde_json has no other way to say it.
            if error.to_string().starts_with("recursion limit exceeded") {
                Unreadable::TooDeep
            } else {
                Unreadable::NotJson
            }
        })?;
    if holds_long_integer(&value) {
        return Err(Unreadable::LongNumber);
    }
    Ok(value)
}

fn holds_long_integer(value: &Value) -> bool {
    match value {
        Value::Number(number) => {
            let text = number.as_str();
            text.len() > MOST_DIGITS
                && text.trim_start_matches('-').len() > MOST_DIGITS
                && !text.contains(['.', 'e', 'E'])
        }
        Value::Array(items) => items.iter().any(holds_long_integer),
        Value::Object(fields) => fields.values().any(holds_long_integer),
        _ => false,
    }
}

/// Which request a message answers that [`parse`] cannot read.
pub(crate) fn answered(text: &str) -> Option<u64> {
    let repaired = repair(text);
    let head: Head = serde_json::from_str(repaired.as_deref().unwrap_or(text)).ok()?;
    head.answered()
}

/// `None` when there is nothing to repair.
fn repair(text: &str) -> Option<String> {
    let bytes = text.as_bytes();
    let mut out = String::with_capacity(text.len());
    let (mut index, mut copied, mut in_string) = (0, 0, false);
    while index < bytes.len() {
        let (length, replacement) = match bytes[index] {
            b'"' => {
                in_string = !in_string;
                (1, None)
            }
            b'\\' if in_string => escape(bytes, index),
            b'N' | b'I' | b'-' if !in_string => ["NaN", "Infinity", "-Infinity"]
                .iter()
                .find(|word| bytes[index..].starts_with(word.as_bytes()))
                .map_or((1, None), |word| (word.len(), Some("null"))),
            _ => (1, None),
        };
        if let Some(replacement) = replacement {
            out.push_str(&text[copied..index]);
            out.push_str(replacement);
            copied = index + length;
        }
        index += length;
    }
    (copied > 0).then(|| out + &text[copied..])
}

/// The length of the escape at `at`, and what to put in its place.
fn escape(bytes: &[u8], at: usize) -> (usize, Option<&'static str>) {
    match utf16_unit(bytes, at) {
        Some(0xD800..=0xDBFF) if matches!(utf16_unit(bytes, at + 6), Some(0xDC00..=0xDFFF)) => {
            (12, None)
        }
        Some(0xD800..=0xDFFF) => (6, Some("\\ufffd")),
        _ => (2, None),
    }
}

fn utf16_unit(bytes: &[u8], at: usize) -> Option<u16> {
    let escape = bytes.get(at..at + 6)?;
    let digits = std::str::from_utf8(escape.strip_prefix(b"\\u")?).ok()?;
    u16::from_str_radix(digits, 16).ok()
}

/// `json.dumps(value, ensure_ascii=False)`, for sentences that people read.
pub(crate) fn dumps(value: &Value) -> String {
    let mut out = Vec::new();
    let mut serializer = Serializer::with_formatter(&mut out, Spaced);
    if value.serialize(&mut serializer).is_err() {
        return value.to_string();
    }
    String::from_utf8(out).unwrap_or_else(|_| value.to_string())
}

struct Spaced;

impl Spaced {
    fn separate(writer: &mut (impl io::Write + ?Sized), first: bool) -> io::Result<()> {
        if first {
            Ok(())
        } else {
            writer.write_all(b", ")
        }
    }
}

impl Formatter for Spaced {
    fn begin_array_value<W: ?Sized + io::Write>(
        &mut self,
        out: &mut W,
        first: bool,
    ) -> io::Result<()> {
        Self::separate(out, first)
    }

    fn begin_object_key<W: ?Sized + io::Write>(
        &mut self,
        out: &mut W,
        first: bool,
    ) -> io::Result<()> {
        Self::separate(out, first)
    }

    fn begin_object_value<W: ?Sized + io::Write>(&mut self, out: &mut W) -> io::Result<()> {
        out.write_all(b": ")
    }
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    #[test]
    fn what_only_python_accepts_is_read() {
        let text = r#"{"a":"x\ud83d","b":"\ud83d\ude42","c":[NaN,-Infinity,Infinity,-1],"d":"NaN \\ud83d \" NaN"}"#;
        let expected = json!({"a": "x\u{fffd}", "b": "🙂", "c": [null, null, null, -1],
                              "d": "NaN \\ud83d \" NaN"});
        assert_eq!(parse(text), Ok(expected));
        assert_eq!(parse("{broken"), Err(Unreadable::NotJson));
        assert_eq!(parse(r#"{"a":"\ud83d"#), Err(Unreadable::NotJson));
    }

    #[test]
    fn a_message_that_is_too_deep_still_says_what_it_answers() {
        let deep = "[".repeat(200_000) + &"]".repeat(200_000);
        let answer = format!(r#"{{"result":{{"n":NaN,"s":"\ud83d","d":{deep}}},"id":7}}"#);
        assert_eq!(parse(&answer), Err(Unreadable::TooDeep));
        assert_eq!(answered(&answer), Some(7));
        let request = format!(r#"{{"params":{deep},"id":7,"method":"ping"}}"#);
        assert_eq!(answered(&request), None);
    }

    #[test]
    fn numbers_keep_their_digits() {
        let text = r#"{"a":[123456789012345678901234567890123456789012345,1e400,0.10,-0]}"#;
        assert_eq!(
            parse(text).unwrap().to_string(),
            text.replace("1e400", "1e+400")
        );
    }

    #[test]
    fn an_integer_that_python_refuses_is_found() {
        let text =
            |digits: usize, end: &str| format!(r#"{{"id":7,"a":[-{}{end}]}}"#, "9".repeat(digits));
        assert!(parse(&text(4300, "")).is_ok());
        assert!(parse(&text(5000, ".5")).is_ok());
        assert_eq!(parse(&text(4301, "")), Err(Unreadable::LongNumber));
        assert_eq!(answered(&text(4301, "")), Some(7));
    }

    #[test]
    fn dumps_has_the_spaces_of_python() {
        let value = json!({"code": -32000, "data": [1, "é", {}], "message": "a\n"});
        let expected = r#"{"code": -32000, "data": [1, "é", {}], "message": "a\n"}"#;
        assert_eq!(dumps(&value), expected);
    }
}
