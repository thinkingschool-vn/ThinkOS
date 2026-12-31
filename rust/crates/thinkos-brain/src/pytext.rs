//! The text rules of Python where they differ from the ones of Rust.

use std::borrow::Cow;

use unicode_normalization::UnicodeNormalization;
use unicode_normalization::char::canonical_combining_class;

use crate::BrainError;

/// Blocks with letters or marks that are newer than Unicode 15 (Python 3.12). Rust knows them,
/// the Python that runs beside it may not, so their case and accent rules are not ours to pick.
const NEWER_THAN_PYTHON: &[(u32, u32)] = &[
    (0x05C8, 0x05CF),
    (0x0897, 0x0897),
    (0x1ACF, 0x1AFF),
    (0x1C89, 0x1C8A),
    (0xA7CB, 0xA7CF),
    (0xA7D2, 0xA7D2),
    (0xA7D4, 0xA7D4),
    (0xA7DA, 0xA7F1),
    (0xAB6C, 0xAB6F),
    (0x105C0, 0x105FF),
    (0x10D40, 0x10D8F),
    (0x10EC0, 0x10EFF),
    (0x11380, 0x113FF),
    (0x11B60, 0x11B7F),
    (0x16100, 0x1613F),
    (0x16D40, 0x16D7F),
    (0x16EA0, 0x16EFF),
    (0x1D127, 0x1D128),
    (0x1D250, 0x1D28F),
    (0x1DF2B, 0x1DFFF),
    (0x1E5D0, 0x1E5FF),
    (0x1E6C0, 0x1E6FF),
];

fn known_to_python(text: &str) -> Result<(), BrainError> {
    let newer = |c: char| {
        let code = u32::from(c);
        code >= NEWER_THAN_PYTHON[0].0
            && NEWER_THAN_PYTHON
                .iter()
                .any(|&(a, b)| code >= a && code <= b)
    };
    if !text.is_ascii() && text.chars().any(newer) {
        return Err(BrainError::Unsupported("characters newer than Unicode 15"));
    }
    Ok(())
}

/// Characters that count as part of a word for the final sigma in only one of the two languages. Found by trying all of
/// them with `parity/compare.py`.
const OTHER_NEXT_TO_SIGMA: &[(u32, u32)] = &[
    (0x0295, 0x0295),
    (0x0558, 0x0558),
    (0x058B, 0x058C),
    (0x0B53, 0x0B54),
    (0x208F, 0x208F),
    (0x209D, 0x209F),
    (0x107BB, 0x107BF),
    (0x1171E, 0x1171E),
    (0x11DD9, 0x11DD9),
    (0x11DF0, 0x11DF0),
    (0x11F5A, 0x11F5A),
    (0x16FF2, 0x16FF3),
    (0x1D6A6, 0x1D6A6),
    (0x1DF1F, 0x1DF24),
];

fn sigma_is_plain(text: &str) -> Result<(), BrainError> {
    let odd = |c: char| {
        let code = u32::from(c);
        OTHER_NEXT_TO_SIGMA
            .iter()
            .any(|&(a, b)| (a..=b).contains(&code))
    };
    if text.contains('Σ') && text.chars().any(odd) {
        return Err(BrainError::Unsupported("a sigma next to a rare character"));
    }
    Ok(())
}

/// `str.lower`: full mappings, with the final sigma rule.
pub fn lower(text: &str) -> Result<String, BrainError> {
    known_to_python(text)?;
    sigma_is_plain(text)?;
    Ok(text.to_lowercase())
}

/// `_fold_accents` of `server/main.py`.
pub fn fold_accents(text: &str) -> Result<String, BrainError> {
    known_to_python(text)?;
    let plain: String = text
        .nfd()
        .filter(|&c| canonical_combining_class(c) == 0)
        .map(|c| match c {
            'đ' => 'd',
            'Đ' => 'D',
            other => other,
        })
        .collect();
    sigma_is_plain(&plain)?;
    Ok(plain.to_lowercase())
}

/// `str.isspace`: the white space of Unicode and the four information separators.
pub fn is_space(c: char) -> bool {
    c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)
}

pub fn strip(text: &str) -> &str {
    text.trim_matches(is_space)
}

/// `str.split()` without an argument.
pub fn split(text: &str) -> impl Iterator<Item = &str> {
    text.split(is_space).filter(|word| !word.is_empty())
}

/// The zero of every run of ten decimal digits (Unicode category Nd), for `\d`.
const DIGIT_ZEROS: &[u32] = &[
    0x30, 0x660, 0x6F0, 0x7C0, 0x966, 0x9E6, 0xA66, 0xAE6, 0xB66, 0xBE6, 0xC66, 0xCE6, 0xD66,
    0xDE6, 0xE50, 0xED0, 0xF20, 0x1040, 0x1090, 0x17E0, 0x1810, 0x1946, 0x19D0, 0x1A80, 0x1A90,
    0x1B50, 0x1BB0, 0x1C40, 0x1C50, 0xA620, 0xA8D0, 0xA900, 0xA9D0, 0xA9F0, 0xAA50, 0xABF0, 0xFF10,
    0x104A0, 0x10D30, 0x11066, 0x110F0, 0x11136, 0x111D0, 0x112F0, 0x11450, 0x114D0, 0x11650,
    0x116C0, 0x11730, 0x118E0, 0x11950, 0x11C50, 0x11D50, 0x11DA0, 0x11F50, 0x16A60, 0x16AC0,
    0x16B50, 0x1D7CE, 0x1D7D8, 0x1D7E2, 0x1D7EC, 0x1D7F6, 0x1E140, 0x1E2F0, 0x1E4F0, 0x1E950,
    0x1FBF0,
];

pub fn is_decimal(c: char) -> bool {
    let code = u32::from(c);
    let after = DIGIT_ZEROS.partition_point(|&zero| zero <= code);
    after > 0 && code - DIGIT_ZEROS[after - 1] < 10
}

/// Text mode reading: CRLF and a lone CR become LF.
pub fn universal_newlines(text: String) -> String {
    if !text.contains('\r') {
        return text;
    }
    text.replace("\r\n", "\n").replace('\r', "\n")
}

/// `read_text(encoding="utf-8", errors="ignore")`: what does not decode is dropped.
pub fn decode_ignore(bytes: Vec<u8>) -> String {
    let text = String::from_utf8(bytes).unwrap_or_else(|bad| {
        bad.as_bytes()
            .utf8_chunks()
            .map(|chunk| chunk.valid())
            .collect()
    });
    universal_newlines(text)
}

/// `open(encoding="utf-8", errors="replace")`.
pub fn decode_replace(bytes: Vec<u8>) -> String {
    let text = String::from_utf8(bytes).unwrap_or_else(|bad| {
        match String::from_utf8_lossy(bad.as_bytes()) {
            Cow::Borrowed(same) => same.to_owned(),
            Cow::Owned(replaced) => replaced,
        }
    });
    universal_newlines(text)
}

/// `Path.suffix` of a file name: the last dot and what follows, unless the dot
/// is the first or the last character.
pub fn suffix(name: &str) -> &str {
    match name.rfind('.') {
        Some(dot) if dot > 0 && dot + 1 < name.len() => &name[dot..],
        _ => "",
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lower_follows_python_for_sigma_and_dotted_i() {
        assert_eq!(lower("ΟΔΟΣ İ").unwrap(), "οδος i\u{307}");
    }

    #[test]
    fn folding_removes_vietnamese_marks() {
        assert_eq!(fold_accents("Bảng Giá Đỏ").unwrap(), "bang gia do");
        assert_eq!(fold_accents("İ").unwrap(), "i");
    }

    #[test]
    fn information_separators_are_white_space() {
        assert_eq!(strip("\u{1f} a \u{1c}"), "a");
        assert_eq!(split("a\u{1d}b c").collect::<Vec<_>>(), ["a", "b", "c"]);
    }

    #[test]
    fn suffix_ignores_leading_and_trailing_dots() {
        for (name, want) in [
            (".env", ""),
            ("a.", ""),
            ("..md", ".md"),
            ("a.tar.GZ", ".GZ"),
        ] {
            assert_eq!(suffix(name), want, "{name}");
        }
    }

    #[test]
    fn decoding_drops_or_replaces_and_unifies_line_ends() {
        let bytes = b"a\r\xff\nb\rc\xed\xa0\x80".to_vec();
        assert_eq!(decode_ignore(bytes.clone()), "a\nb\nc");
        assert_eq!(
            decode_replace(bytes),
            "a\n\u{fffd}\nb\nc\u{fffd}\u{fffd}\u{fffd}"
        );
    }

    #[test]
    fn decimal_digits_are_category_nd_only() {
        assert!(is_decimal('7') && is_decimal('\u{663}') && is_decimal('\u{ff19}'));
        assert!(!is_decimal('\u{b2}') && !is_decimal('\u{2167}') && !is_decimal('a'));
    }

    #[test]
    fn newer_letters_are_left_to_python() {
        assert!(lower("\u{1c89}").is_err());
    }

    #[test]
    fn a_sigma_next_to_a_character_seen_otherwise_is_left_to_python() {
        assert!(lower("\u{295}Σ").is_err());
        assert!(fold_accents("Σ\u{1171e}").is_err());
        assert_eq!(lower("ΑΣ").unwrap(), "ας");
        assert_eq!(lower("\u{295}").unwrap(), "\u{295}");
    }
}
