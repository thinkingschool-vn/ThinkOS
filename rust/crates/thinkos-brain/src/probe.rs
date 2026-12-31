//! The text rules on their own, for the comparison with Python (`examples/brain_probe.rs`).

use crate::{BrainError, graph, pytext};

pub fn apply(name: &str, text: &str) -> Result<String, BrainError> {
    Ok(match name {
        "lower" => pytext::lower(text)?,
        "fold" => pytext::fold_accents(text)?,
        "strip" => pytext::strip(text).to_owned(),
        "split" => pytext::split(text).collect::<Vec<_>>().join("\n"),
        "decimal" => text.chars().filter(|&c| pytext::is_decimal(c)).collect(),
        "suffix" => pytext::suffix(text).to_owned(),
        "links" => graph::links(text)?.join("\u{0}"),
        "category" => graph::category(text).to_owned(),
        _ => return Err(BrainError::Unsupported("unknown probe")),
    })
}

pub fn decode(bytes: Vec<u8>, ignore: bool) -> String {
    if ignore {
        pytext::decode_ignore(bytes)
    } else {
        pytext::decode_replace(bytes)
    }
}
