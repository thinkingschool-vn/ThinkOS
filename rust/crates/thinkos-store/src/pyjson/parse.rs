//! `json.loads` of Python: accepts NaN and huge integers, keeps the place of a repeated key.

use super::{Json, Object};

/// Deeper than this, Python may hit its recursion limit somewhere on the way out.
const MAX_DEPTH: usize = 200;
/// `int()` of Python refuses longer numbers.
const MAX_INT_DIGITS: usize = 4300;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum LoadError {
    /// Python raises `ValueError` as well.
    Invalid,
    /// Python may accept it, but the result cannot be copied.
    Unsupported,
}

pub(crate) fn loads(text: &str) -> Result<Json, LoadError> {
    let mut parser = Parser { text, at: 0 };
    parser.space();
    let value = parser.value(0)?;
    parser.space();
    if parser.at == text.len() {
        Ok(value)
    } else {
        Err(LoadError::Invalid)
    }
}

struct Parser<'a> {
    text: &'a str,
    at: usize,
}

impl Parser<'_> {
    fn peek(&self) -> Option<u8> {
        self.text.as_bytes().get(self.at).copied()
    }

    fn eat(&mut self, token: &str) -> bool {
        let found = self.text.as_bytes()[self.at..].starts_with(token.as_bytes());
        if found {
            self.at += token.len();
        }
        found
    }

    fn space(&mut self) {
        while matches!(self.peek(), Some(b' ' | b'\t' | b'\n' | b'\r')) {
            self.at += 1;
        }
    }

    fn value(&mut self, depth: usize) -> Result<Json, LoadError> {
        if depth > MAX_DEPTH {
            return Err(LoadError::Unsupported);
        }
        const WORDS: [(&str, Json); 6] = [
            ("null", Json::Null),
            ("true", Json::Bool(true)),
            ("false", Json::Bool(false)),
            ("NaN", Json::Float(f64::NAN)),
            ("Infinity", Json::Float(f64::INFINITY)),
            ("-Infinity", Json::Float(f64::NEG_INFINITY)),
        ];
        match self.peek() {
            Some(b'"') => self.string().map(Json::Str),
            Some(b'{') => self.object(depth + 1),
            Some(b'[') => self.array(depth + 1),
            _ => {
                for (word, value) in WORDS {
                    if self.eat(word) {
                        return Ok(value);
                    }
                }
                self.number()
            }
        }
    }

    fn object(&mut self, depth: usize) -> Result<Json, LoadError> {
        self.at += 1;
        let mut object = Object::new();
        self.space();
        if self.eat("}") {
            return Ok(Json::Object(object));
        }
        loop {
            if self.peek() != Some(b'"') {
                return Err(LoadError::Invalid);
            }
            let key = self.string()?;
            self.space();
            if !self.eat(":") {
                return Err(LoadError::Invalid);
            }
            self.space();
            let value = self.value(depth)?;
            // A repeated key keeps its first place and its last value, as in a dict.
            object.insert(key, value);
            self.space();
            if self.eat("}") {
                return Ok(Json::Object(object));
            }
            if !self.eat(",") {
                return Err(LoadError::Invalid);
            }
            self.space();
        }
    }

    fn array(&mut self, depth: usize) -> Result<Json, LoadError> {
        self.at += 1;
        let mut items = Vec::new();
        self.space();
        if self.eat("]") {
            return Ok(Json::Array(items));
        }
        loop {
            items.push(self.value(depth)?);
            self.space();
            if self.eat("]") {
                return Ok(Json::Array(items));
            }
            if !self.eat(",") {
                return Err(LoadError::Invalid);
            }
            self.space();
        }
    }

    fn string(&mut self) -> Result<String, LoadError> {
        self.at += 1;
        let mut out = String::new();
        loop {
            let rest = &self.text[self.at..];
            let stop = rest
                .bytes()
                .position(|b| b == b'"' || b == b'\\' || b < 0x20)
                .ok_or(LoadError::Invalid)?;
            out.push_str(&rest[..stop]);
            self.at += stop;
            if self.eat("\"") {
                return Ok(out);
            }
            if !self.eat("\\") {
                return Err(LoadError::Invalid);
            }
            out.push(self.escape()?);
        }
    }

    fn escape(&mut self) -> Result<char, LoadError> {
        let code = self.peek().ok_or(LoadError::Invalid)?;
        self.at += 1;
        Ok(match code {
            b'"' => '"',
            b'\\' => '\\',
            b'/' => '/',
            b'b' => '\u{8}',
            b'f' => '\u{c}',
            b'n' => '\n',
            b'r' => '\r',
            b't' => '\t',
            b'u' => self.unicode()?,
            _ => return Err(LoadError::Invalid),
        })
    }

    fn unicode(&mut self) -> Result<char, LoadError> {
        let mut code = self.hex4()?;
        if (0xD800..0xDC00).contains(&code) && self.eat("\\u") {
            let low = self.hex4()?;
            if !(0xDC00..0xE000).contains(&low) {
                return Err(LoadError::Unsupported);
            }
            code = 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00);
        }
        // What is left here as no `char` is a lone surrogate: Python cannot send it either.
        char::from_u32(code).ok_or(LoadError::Unsupported)
    }

    fn hex4(&mut self) -> Result<u32, LoadError> {
        let digits = self
            .text
            .get(self.at..self.at + 4)
            .filter(|d| d.bytes().all(|b| b.is_ascii_hexdigit()))
            .ok_or(LoadError::Invalid)?;
        self.at += 4;
        u32::from_str_radix(digits, 16).map_err(|_| LoadError::Invalid)
    }

    fn digits(&mut self) -> usize {
        let start = self.at;
        while self.peek().is_some_and(|b| b.is_ascii_digit()) {
            self.at += 1;
        }
        self.at - start
    }

    /// An optional part of a number: taken only when digits follow its marker.
    fn part(&mut self, markers: &[&str], signs: &[&str]) -> bool {
        let mark = self.at;
        if !markers.iter().any(|m| self.eat(m)) {
            return false;
        }
        let _signed = signs.iter().any(|s| self.eat(s));
        if self.digits() == 0 {
            self.at = mark;
            return false;
        }
        true
    }

    fn number(&mut self) -> Result<Json, LoadError> {
        let start = self.at;
        self.eat("-");
        let whole = if self.eat("0") { 1 } else { self.digits() };
        if whole == 0 {
            return Err(LoadError::Invalid);
        }
        let fraction = self.part(&["."], &[]);
        let exponent = self.part(&["e", "E"], &["+", "-"]);
        let text = &self.text[start..self.at];
        if fraction || exponent {
            return text
                .parse()
                .map(Json::Float)
                .map_err(|_| LoadError::Invalid);
        }
        if whole > MAX_INT_DIGITS {
            return Err(LoadError::Invalid);
        }
        Ok(text
            .parse()
            .map(Json::Int)
            .unwrap_or_else(|_| Json::BigInt(text.to_owned())))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn again(text: &str) -> String {
        loads(text).unwrap().to_body().unwrap()
    }

    #[test]
    fn stored_text_is_written_again_as_python_does() {
        assert_eq!(
            again(" {\"b\": 1, \"a\": [1.50, 1E2, -0, -0.0], \"b\": 2} "),
            r#"{"b":2,"a":[1.5,100.0,0,-0.0]}"#
        );
        assert_eq!(
            again("123456789012345678901234567890"),
            "123456789012345678901234567890"
        );
        assert_eq!(again(r#""\ud83d\ude00\/""#), "\"\u{1F600}/\"");
    }

    #[test]
    fn what_python_refuses_is_invalid() {
        for text in ["", "{", "[1,]", "01", "1.", "'a'", "\"\n\"", "\u{feff}1"] {
            assert_eq!(loads(text), Err(LoadError::Invalid), "{text:?}");
        }
    }

    #[test]
    fn what_cannot_be_copied_is_unsupported() {
        assert_eq!(loads(r#""\ud800""#), Err(LoadError::Unsupported));
        let deep = "[".repeat(100_000);
        assert_eq!(loads(&deep), Err(LoadError::Unsupported));
    }
}
