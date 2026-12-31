//! `GET /files/search`: the same rows, order and limit as `files_search` of `server/main.py`.

mod hit;
mod walk;

use std::path::{Component, Path};

use serde::Serialize;
use thinkos_types::plan::{Cancel, FilesSearch, SearchMode};

use crate::{BrainError, parallel};
use hit::{Item, Query};
use walk::{Candidate, Walk};

const MAX_LIMIT: usize = 200;
/// Candidates checked at once. It grows, so a search that fills its limit early reads little more.
const FIRST_BATCH: usize = 16;
const LAST_BATCH: usize = 256;

#[derive(Serialize)]
struct Answer<'a> {
    items: Vec<Item>,
    q: &'a str,
    mode: &'static str,
}

/// The finished JSON body. Stops early, with an error, once `cancel` says so.
pub fn files_search(plan: &FilesSearch, cancel: &Cancel) -> Result<String, BrainError> {
    let query = Query::new(&plan.q, plan.mode).map_err(|error| match error {
        BrainError::Unsupported(reason) => BrainError::Question(reason),
        other => other,
    })?;
    let prefix = relative(Path::new(&plan.ceiling), Path::new(&plan.root))?;
    let dirs_too = (plan.include_dirs || plan.only_dirs) && plan.mode != SearchMode::Content;
    let walk = Walk::new(Path::new(&plan.root), dirs_too, !plan.only_dirs, cancel);
    let mut items = collect(walk, &query, plan.limit.clamp(1, MAX_LIMIT), cancel)?;
    for item in &mut items {
        if !prefix.is_empty() {
            item.path = format!("{prefix}/{}", item.path);
        }
        // `_files_rel` turns every backslash, also one that is part of a name on Linux.
        item.path = item.path.replace('\\', "/");
    }
    let mode = match plan.mode {
        SearchMode::Name => "name",
        SearchMode::Content => "content",
        SearchMode::All => "all",
    };
    Ok(serde_json::to_string(&Answer {
        items,
        q: &plan.q,
        mode,
    })?)
}

/// The first `limit` matches in walk order. Candidates are checked in parallel, and a
/// failure counts only when a sequential search would have reached it.
fn collect(
    mut walk: Walk,
    query: &Query,
    limit: usize,
    cancel: &Cancel,
) -> Result<Vec<Item>, BrainError> {
    let mut items = Vec::new();
    let mut size = FIRST_BATCH;
    loop {
        if cancel.is_cancelled() {
            return Err(BrainError::Cancelled);
        }
        let (batch, stopped) = take(&mut walk, size);
        let last = batch.len() < size;
        for checked in parallel::map(&batch, |candidate| query.check(candidate)) {
            if let Some(item) = checked? {
                items.push(item);
                if items.len() == limit {
                    return Ok(items);
                }
            }
        }
        if let Some(error) = stopped {
            return Err(error);
        }
        if last {
            return Ok(items);
        }
        size = (size * 2).min(LAST_BATCH);
    }
}

fn take(walk: &mut Walk, size: usize) -> (Vec<Candidate>, Option<BrainError>) {
    let mut batch = Vec::with_capacity(size);
    while batch.len() < size {
        match walk.next() {
            Ok(Some(candidate)) => batch.push(candidate),
            Ok(None) => break,
            Err(error) => return (batch, Some(error)),
        }
    }
    (batch, None)
}

/// `root` below `ceiling`, in the spelling of `root`, joined with `/`.
fn relative(ceiling: &Path, root: &Path) -> Result<String, BrainError> {
    let outside = BrainError::Unsupported("searched folder outside the ceiling");
    let same = |a: &Component<'_>, b: &Component<'_>| {
        let (a, b) = (a.as_os_str(), b.as_os_str());
        // Windows paths compare without case, as `pathlib` does.
        a == b
            || (cfg!(windows)
                && a.to_string_lossy().to_lowercase() == b.to_string_lossy().to_lowercase())
    };
    let mut rest = root.components();
    for above in ceiling.components() {
        if !rest.next().is_some_and(|c| same(&above, &c)) {
            return Err(outside);
        }
    }
    let names: Vec<_> = rest.map(|c| c.as_os_str().to_string_lossy()).collect();
    Ok(names.join("/"))
}
