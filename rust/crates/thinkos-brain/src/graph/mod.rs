//! `GET /graph`: the answer of `graph_with_etag` of `server/graph_builder.py`.

mod build;
mod cache;
mod scan;
mod wikilink;

use std::collections::VecDeque;
use std::path::Path;
use std::sync::{Arc, Mutex};

use bytes::Bytes;
use sha1::{Digest, Sha1};
use thinkos_types::plan::Graph;

use crate::BrainError;
use build::Options;
pub(crate) use build::category_name as category;
use cache::{Note, Notebook, lock};
pub(crate) use wikilink::targets as links;

/// Answers kept, and the largest one worth keeping.
const MAX_ANSWERS: usize = 16;
const MAX_ANSWER_BYTES: usize = 4 * 1024 * 1024;
/// Never a tag of the Python server: a browser must not be told "unchanged" across the two.
const TAG_VERSION: &str = "rust-1";

#[derive(Debug, Clone)]
pub struct GraphAnswer {
    /// The full quoted header value.
    pub etag: String,
    pub body: Bytes,
}

#[derive(PartialEq)]
struct Key {
    roots: Vec<String>,
    orphans: bool,
    max_files: usize,
    max_nodes: usize,
}

type Slot = Arc<Mutex<Option<GraphAnswer>>>;

#[derive(Default)]
struct Shared {
    notes: Notebook,
    answers: Mutex<VecDeque<(Key, Slot)>>,
}

/// Shared by all requests; a clone is the same cache.
#[derive(Clone, Default)]
pub struct GraphCache {
    shared: Arc<Shared>,
}

impl GraphCache {
    pub fn new() -> GraphCache {
        GraphCache::default()
    }

    pub fn graph(&self, plan: &Graph) -> Result<GraphAnswer, BrainError> {
        let slot = self.slot(plan);
        // Held while working: the same question asked at once is answered once.
        let mut kept = lock(&slot);
        let (roots, capped) = self.collect(plan)?;
        let etag = etag(plan, &roots);
        if let Some(answer) = kept.as_ref().filter(|a| a.etag == etag) {
            return Ok(answer.clone());
        }
        let options = Options {
            orphans: plan.orphans,
            max_nodes: plan.max_nodes,
            scan_capped: capped,
        };
        let answer = GraphAnswer {
            etag,
            body: build::body(&roots, &options)?.into(),
        };
        *kept = (answer.body.len() <= MAX_ANSWER_BYTES).then(|| answer.clone());
        Ok(answer)
    }

    fn slot(&self, plan: &Graph) -> Slot {
        let key = Key {
            roots: plan.roots.clone(),
            orphans: plan.orphans,
            max_files: plan.max_files,
            max_nodes: plan.max_nodes,
        };
        let mut answers = lock(&self.shared.answers);
        if let Some((_, slot)) = answers.iter().find(|(k, _)| *k == key) {
            return Arc::clone(slot);
        }
        if answers.len() >= MAX_ANSWERS {
            answers.pop_front();
        }
        let slot = Slot::default();
        answers.push_back((key, Arc::clone(&slot)));
        slot
    }

    /// The notes of each root that is a folder, and whether the scan limit was reached.
    #[allow(clippy::type_complexity)]
    fn collect<'a>(
        &self,
        plan: &'a Graph,
    ) -> Result<(Vec<(&'a str, Vec<Note>)>, bool), BrainError> {
        let mut roots = Vec::new();
        let mut left = plan.max_files;
        for root in &plan.roots {
            if root.is_empty() || left == 0 || !Path::new(root).is_dir() {
                continue;
            }
            let notes = self.shared.notes.collect(root, left)?;
            left -= notes.len();
            roots.push((root.as_str(), notes));
        }
        Ok((roots, left == 0))
    }
}

/// Changes when, and only when, something the answer is made of changes.
fn etag(plan: &Graph, roots: &[(&str, Vec<Note>)]) -> String {
    let mut hash = Sha1::new();
    hash.update(format!(
        "{TAG_VERSION}|{}|{}|{}",
        plan.max_files, plan.orphans, plan.max_nodes
    ));
    for (root, notes) in roots {
        hash.update(b"\0R");
        hash.update(root);
        for note in notes {
            let stamp = note.stamp;
            hash.update(b"\0");
            hash.update(&note.rel);
            hash.update(format!(
                "\x01{}\x01{}\x01{}\x01{}",
                stamp.mtime_ns,
                stamp.size,
                stamp.born,
                u8::from(note.unread)
            ));
        }
    }
    let hex: String = hash
        .finalize()
        .iter()
        .take(12)
        .map(|byte| format!("{byte:02x}"))
        .collect();
    format!("\"g-{hex}\"")
}
