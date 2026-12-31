//! Whether one file or folder matches, and the row it becomes.

use std::fs::{self, File};
use std::io::Read;
use std::path::Path;

use serde::Serialize;
use thinkos_types::plan::SearchMode;

use super::walk::Candidate;
use crate::BrainError;
use crate::pytext;

/// `_TEXT_EXTS` of `server/main.py`.
const TEXT_EXTS: [&str; 19] = [
    ".md", ".txt", ".json", ".yaml", ".yml", ".csv", ".js", ".ts", ".py", ".html", ".css", ".toml",
    ".ini", ".log", ".sh", ".bat", ".xml", ".svg", ".env",
];
const MAX_CONTENT_BYTES: u64 = 1_000_000;
/// A file that reports a small size and never ends (a link to a device) is not read whole.
const MAX_READ_BYTES: u64 = 16 * MAX_CONTENT_BYTES;
/// Characters of the snippet before and from the match.
const BEFORE: usize = 40;
const AFTER: usize = 80;

#[derive(Debug, Serialize)]
pub(crate) struct Item {
    pub path: String,
    name: String,
    #[serde(rename = "type", skip_serializing_if = "Option::is_none")]
    kind: Option<&'static str>,
    ext: String,
    snippet: String,
    line: usize,
    #[serde(rename = "match")]
    matched: &'static str,
}

pub(crate) struct Query {
    lower: String,
    folded: String,
    /// The folded words, when there are several.
    words: Vec<String>,
    mode: SearchMode,
}

struct Snippet {
    text: String,
    line: usize,
}

impl Query {
    pub fn new(q: &str, mode: SearchMode) -> Result<Self, BrainError> {
        let folded = pytext::fold_accents(q)?;
        let mut words: Vec<String> = pytext::split(&folded).map(str::to_owned).collect();
        if words.len() < 2 {
            words.clear();
        }
        Ok(Query {
            lower: pytext::lower(q)?,
            folded,
            words,
            mode,
        })
    }

    fn name_hit(&self, name: &str) -> Result<bool, BrainError> {
        if pytext::lower(name)?.contains(&self.lower) {
            return Ok(true);
        }
        let folded = pytext::fold_accents(name)?;
        Ok(folded.contains(&self.folded)
            || (!self.words.is_empty() && self.words.iter().all(|w| folded.contains(w))))
    }

    /// The row of a candidate that matches. `path` is relative to the searched folder.
    pub fn check(&self, candidate: &Candidate) -> Result<Option<Item>, BrainError> {
        let by_name = matches!(self.mode, SearchMode::Name | SearchMode::All);
        let name_hit = by_name && self.name_hit(&candidate.name)?;
        let row = |kind, ext, found: Option<Snippet>, matched| {
            let found = found.unwrap_or(Snippet {
                text: String::new(),
                line: 0,
            });
            Item {
                path: candidate.rel.clone(),
                name: candidate.name.clone(),
                kind,
                ext,
                snippet: found.text,
                line: found.line,
                matched,
            }
        };
        if candidate.is_dir {
            return Ok(name_hit.then(|| row(Some("dir"), String::new(), None, "name")));
        }
        let ext = pytext::lower(pytext::suffix(&candidate.name))?;
        let is_text = TEXT_EXTS.contains(&ext.as_str());
        let found = if is_text && matches!(self.mode, SearchMode::Content | SearchMode::All) {
            self.content_hit(&candidate.path)?
        } else {
            None
        };
        if !name_hit && found.is_none() {
            return Ok(None);
        }
        let matched = if self.mode == SearchMode::Content || found.is_some() {
            "content"
        } else {
            "name"
        };
        Ok(Some(row(None, ext, found, matched)))
    }

    fn content_hit(&self, path: &Path) -> Result<Option<Snippet>, BrainError> {
        let Some(bytes) = read_small(path)? else {
            return Ok(None);
        };
        let text = pytext::decode_ignore(bytes);
        let lowered = pytext::lower(&text)?;
        let Some(at) = lowered.find(&self.lower) else {
            return Ok(None);
        };
        // Python takes the position in the lowered text (counted in characters) and cuts
        // the original there. The two differ after a character that lowers to two.
        let index = lowered[..at].chars().count();
        let start = index.saturating_sub(BEFORE);
        let cut: String = text
            .chars()
            .skip(start)
            .take(index + AFTER - start)
            .map(|c| if c == '\n' { ' ' } else { c })
            .collect();
        Ok(Some(Snippet {
            text: pytext::strip(&cut).to_owned(),
            line: text.chars().take(index).filter(|&c| c == '\n').count() + 1,
        }))
    }
}

/// The bytes of a regular file of at most 1 MB; `None` for anything else or unreadable.
fn read_small(path: &Path) -> Result<Option<Vec<u8>>, BrainError> {
    let Ok(meta) = fs::metadata(path) else {
        return Ok(None);
    };
    if !meta.is_file() || meta.len() > MAX_CONTENT_BYTES {
        return Ok(None);
    }
    let mut bytes = Vec::new();
    let read = File::open(path).and_then(|f| f.take(MAX_READ_BYTES + 1).read_to_end(&mut bytes));
    if read.is_err() {
        return Ok(None);
    }
    if bytes.len() as u64 > MAX_READ_BYTES {
        return Err(BrainError::Unsupported("file without an end"));
    }
    Ok(Some(bytes))
}
