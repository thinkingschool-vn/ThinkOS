//! JSON as Python reads and Starlette writes it.

mod parse;

use indexmap::IndexMap;

use crate::StoreError;

pub(crate) use parse::{LoadError, loads};

pub(crate) type Object = IndexMap<String, Json>;

#[derive(Debug, Clone, PartialEq)]
pub(crate) enum Json {
    Null,
    Bool(bool),
    Int(i64),
    /// An integer beyond 64 bits, kept as its digits: Python has no limit.
    BigInt(String),
    Float(f64),
    Str(String),
    Array(Vec<Json>),
    Object(Object),
}

impl Json {
    /// `bool(value)` of Python.
    pub(crate) fn truthy(&self) -> bool {
        match self {
            Json::Null => false,
            Json::Bool(b) => *b,
            Json::Int(n) => *n != 0,
            Json::BigInt(_) => true,
            Json::Float(f) => *f != 0.0,
            Json::Str(s) => !s.is_empty(),
            Json::Array(a) => !a.is_empty(),
            Json::Object(o) => !o.is_empty(),
        }
    }

    /// The compact text of `JSONResponse(jsonable_encoder(value))`.
    pub(crate) fn to_body(&self) -> Result<String, StoreError> {
        let mut out = String::new();
        self.write(&mut out)?;
        Ok(out)
    }

    fn write(&self, out: &mut String) -> Result<(), StoreError> {
        match self {
            Json::Null => out.push_str("null"),
            Json::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
            Json::Int(n) => out.push_str(&n.to_string()),
            Json::BigInt(digits) => out.push_str(digits),
            Json::Float(f) => write_float(out, *f)?,
            Json::Str(s) => write_str(out, s),
            Json::Array(items) => {
                out.push('[');
                for (i, item) in items.iter().enumerate() {
                    if i > 0 {
                        out.push(',');
                    }
                    item.write(out)?;
                }
                out.push(']');
            }
            Json::Object(object) => write_object(out, object)?,
        }
        Ok(())
    }
}

/// FastAPI's `jsonable_encoder` drops every key that starts with `_sa`, at any depth.
fn write_object(out: &mut String, object: &Object) -> Result<(), StoreError> {
    out.push('{');
    let kept = object.iter().filter(|(key, _)| !key.starts_with("_sa"));
    for (i, (key, value)) in kept.enumerate() {
        if i > 0 {
            out.push(',');
        }
        write_str(out, key);
        out.push(':');
        value.write(out)?;
    }
    out.push('}');
    Ok(())
}

/// Non-ASCII stays as it is.
fn write_str(out: &mut String, text: &str) {
    out.push('"');
    for c in text.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{8}' => out.push_str("\\b"),
            '\u{c}' => out.push_str("\\f"),
            c if c < ' ' => out.push_str(&format!("\\u{:04x}", u32::from(c))),
            c => out.push(c),
        }
    }
    out.push('"');
}

/// `float.__repr__`: shortest digits, an exponent below 1e-4 and from 1e16.
fn write_float(out: &mut String, value: f64) -> Result<(), StoreError> {
    const NOT_FINITE: StoreError = StoreError::Unsupported("a number that is not finite");
    if !value.is_finite() {
        return Err(NOT_FINITE);
    }
    let scientific = nearest_shortest(value);
    let (mantissa, exponent) = scientific.split_once('e').ok_or(NOT_FINITE)?;
    let exponent: i32 = exponent.parse().map_err(|_| NOT_FINITE)?;
    if !(-4..16).contains(&exponent) {
        let sign = if exponent < 0 { '-' } else { '+' };
        out.push_str(&format!("{mantissa}e{sign}{:02}", exponent.abs()));
        return Ok(());
    }
    write_plain(out, mantissa, exponent);
    Ok(())
}

/// `d.ddde<exp>`. Of two shortest forms equally near the value, Python takes the even one;
/// `{:e}` alone rounds it up, rounding to the same number of digits does not.
fn nearest_shortest(value: f64) -> String {
    let shortest = format!("{value:e}");
    let digits = shortest
        .bytes()
        .take_while(|b| *b != b'e')
        .filter(u8::is_ascii_digit)
        .count();
    let nearest = format!("{value:.*e}", digits.saturating_sub(1));
    if nearest.parse() == Ok(value) {
        nearest
    } else {
        shortest
    }
}

/// The digits of `mantissa` with the point moved `exponent` places, at least one digit on each side.
fn write_plain(out: &mut String, mantissa: &str, exponent: i32) {
    if mantissa.starts_with('-') {
        out.push('-');
    }
    let digits: String = mantissa.chars().filter(char::is_ascii_digit).collect();
    if exponent < 0 {
        out.push_str("0.");
        out.extend(std::iter::repeat_n(
            '0',
            exponent.unsigned_abs() as usize - 1,
        ));
        out.push_str(&digits);
        return;
    }
    let whole = exponent.unsigned_abs() as usize + 1;
    let zeros = whole.saturating_sub(digits.len());
    out.push_str(&digits[..whole.min(digits.len())]);
    out.extend(std::iter::repeat_n('0', zeros));
    out.push('.');
    match digits.get(whole..) {
        Some(rest) if !rest.is_empty() => out.push_str(rest),
        _ => out.push('0'),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn body(value: Json) -> String {
        value.to_body().unwrap()
    }

    #[test]
    fn floats_are_written_as_python_repr() {
        let cases = [
            (1.0, "1.0"),
            (-0.0, "-0.0"),
            (0.1, "0.1"),
            (1e15, "1000000000000000.0"),
            (1e16, "1e+16"),
            (1.5e300, "1.5e+300"),
            (0.0001, "0.0001"),
            (0.00001, "1e-05"),
            (1_798_732_800.123_456_7, "1798732800.1234567"),
            (5e-324, "5e-324"),
            (-123.5, "-123.5"),
            // Halfway between two shortest forms: the even digit wins.
            (1_446_858_940_081_471.2, "1446858940081471.2"),
        ];
        for (value, text) in cases {
            assert_eq!(body(Json::Float(value)), text);
        }
        assert!(Json::Float(f64::INFINITY).to_body().is_err());
        assert!(Json::Float(f64::NAN).to_body().is_err());
    }

    #[test]
    fn text_is_escaped_as_python_does_without_ascii_only() {
        let text = "a\"\\\n\u{1}\u{7f}\u{2028}ệ";
        assert_eq!(
            body(Json::Str(text.into())),
            "\"a\\\"\\\\\\n\\u0001\u{7f}\u{2028}ệ\""
        );
    }

    #[test]
    fn keys_starting_with_sa_are_left_out_at_any_depth() {
        let value = loads(r#"{"_sa_x":1,"a":[{"_sa":2,"b":3}]}"#).unwrap();
        assert_eq!(body(value), r#"{"a":[{"b":3}]}"#);
    }
}
