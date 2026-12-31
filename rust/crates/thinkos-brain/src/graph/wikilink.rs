//! `doc_wikilink` of `server/graph_builder.py`, without a regex engine.

use crate::BrainError;
use crate::pytext;

/// Code blocks become one space: bash writes `[[ ... ]]`, which is not a link.
fn without_fences(text: &str) -> String {
    let bytes = text.as_bytes();
    let mut out = String::with_capacity(text.len());
    // A marker without a closing one stays unclosed for every later position.
    let mut unclosed = [false; 2];
    let (mut copied, mut at) = (0, 0);
    while at < bytes.len() {
        let marker = match bytes[at] {
            b'`' if bytes[at..].starts_with(b"```") => Some((0, "```")),
            b'~' if bytes[at..].starts_with(b"~~~") => Some((1, "~~~")),
            _ => None,
        };
        let close = marker
            .filter(|&(kind, _)| !unclosed[kind])
            .and_then(|(kind, m)| {
                let found = text[at + 3..].find(m);
                unclosed[kind] = found.is_none();
                found
            });
        match close {
            Some(found) => {
                out.push_str(&text[copied..at]);
                out.push(' ');
                at += 3 + found + 3;
                copied = at;
            }
            None => at += 1,
        }
    }
    out.push_str(&text[copied..]);
    out
}

/// `` `[^`\n]*` `` becomes one space.
fn without_inline_code(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    let mut rest = text;
    while let Some(open) = rest.find('`') {
        let after = &rest[open + 1..];
        match after.find(['`', '\n']) {
            Some(end) if after.as_bytes()[end] == b'`' => {
                out.push_str(&rest[..open]);
                out.push(' ');
                rest = &after[end + 1..];
            }
            _ => {
                out.push_str(&rest[..=open]);
                rest = after;
            }
        }
    }
    out.push_str(rest);
    out
}

/// The names between `[[` and `]]`, `|` or `#`, as the regex of Python captures them.
fn captures(text: &str) -> Vec<&str> {
    let bytes = text.as_bytes();
    let mut found = Vec::new();
    let mut at = 0;
    while let Some(open) = text[at..].find("[[").map(|i| at + i) {
        let start = open + 2;
        let Some(stop) = text[start..].find([']', '|', '#']).map(|i| start + i) else {
            break;
        };
        // Every later opening before `stop` meets the same end, so a failure skips to it.
        at = stop;
        if stop == start {
            continue;
        }
        let close = if bytes[stop] == b']' {
            stop
        } else {
            match text[stop + 1..].find(']') {
                Some(i) => stop + 1 + i,
                None => continue,
            }
        };
        if bytes.get(close + 1) == Some(&b']') {
            found.push(&text[start..stop]);
            at = close + 2;
        }
    }
    found
}

/// The linked names of one note, lower case, each once, in order of first appearance.
pub(crate) fn targets(text: &str) -> Result<Vec<String>, BrainError> {
    let plain = without_inline_code(&without_fences(text));
    let mut seen = std::collections::HashSet::new();
    let mut out = Vec::new();
    for name in captures(&plain) {
        let name = pytext::strip(name);
        let last = name.rsplit('/').next().unwrap_or(name);
        let lowered = pytext::lower(pytext::strip(last))?;
        if !lowered.is_empty() && seen.insert(lowered.clone()) {
            out.push(lowered);
        }
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::targets;

    #[test]
    fn links_are_names_without_folder_alias_or_heading() {
        let text = "[[A]] [[x/B|c]] [[C#h]] [[a]] [[\nD\n]] [[[e]] [[f|g] [[ ]]";
        assert_eq!(targets(text).unwrap(), ["a", "b", "c", "d", "[e"]);
    }

    #[test]
    fn code_is_not_searched_unless_the_fence_is_open() {
        let text = "```\n[[no]]\n```\n~~~[[no]]~~~ `[[no]]` ~~~ [[yes]] `[[also\n]]`";
        assert_eq!(targets(text).unwrap(), ["yes", "also"]);
    }

    #[test]
    fn many_openings_without_an_end_stay_quick() {
        let text = "[[".repeat(500_000) + "|";
        assert!(targets(&text).unwrap().is_empty());
    }
}
