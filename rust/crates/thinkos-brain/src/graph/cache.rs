//! What is known of each note, per root, so that only new or changed files are read again.

use std::collections::HashMap;
use std::fs;
use std::sync::{Arc, Mutex, MutexGuard, PoisonError};

use super::scan::{self, Found, Stamp};
use super::wikilink;
use crate::{BrainError, parallel, pytext};

/// Rough bytes of all roots kept. A brain of 50,000 notes takes about 10 MB.
const MAX_BYTES: usize = 64 * 1024 * 1024;
const ENTRY_BYTES: usize = 128;

#[derive(Clone)]
pub(crate) struct Note {
    pub rel: String,
    pub stamp: Stamp,
    pub targets: Arc<Vec<String>>,
    /// The file could not be read: it counts as empty and is tried again next time.
    pub unread: bool,
}

type Notes = HashMap<String, Note>;

struct Kept {
    notes: Arc<Notes>,
    bytes: usize,
    used: u64,
}

#[derive(Default)]
struct Store {
    roots: HashMap<String, Kept>,
    bytes: usize,
    clock: u64,
}

impl Store {
    fn get(&mut self, root: &str) -> Arc<Notes> {
        self.clock += 1;
        let Some(kept) = self.roots.get_mut(root) else {
            return Arc::default();
        };
        kept.used = self.clock;
        Arc::clone(&kept.notes)
    }

    fn put(&mut self, root: &str, notes: Notes, max: usize) {
        self.clock += 1;
        if let Some(old) = self.roots.remove(root) {
            self.bytes -= old.bytes;
        }
        let bytes: usize = notes.values().map(size_of_note).sum();
        if bytes > max {
            return;
        }
        while self.bytes + bytes > max {
            let oldest = self.roots.iter().min_by_key(|(_, kept)| kept.used);
            let Some(oldest) = oldest.map(|(name, _)| name.clone()) else {
                break;
            };
            if let Some(old) = self.roots.remove(&oldest) {
                self.bytes -= old.bytes;
            }
        }
        self.bytes += bytes;
        let kept = Kept {
            notes: Arc::new(notes),
            bytes,
            used: self.clock,
        };
        self.roots.insert(root.to_owned(), kept);
    }
}

fn size_of_note(note: &Note) -> usize {
    let links: usize = note.targets.iter().map(|t| t.len() + 32).sum();
    ENTRY_BYTES + 2 * note.rel.len() + links
}

pub(crate) struct Notebook {
    store: Mutex<Store>,
    /// One reader of a root at a time: who waits finds the work done.
    root_locks: Mutex<HashMap<String, Arc<Mutex<()>>>>,
    max_bytes: usize,
}

impl Default for Notebook {
    fn default() -> Self {
        Notebook {
            store: Mutex::default(),
            root_locks: Mutex::default(),
            max_bytes: MAX_BYTES,
        }
    }
}

/// A panic elsewhere leaves a cache that is still usable.
pub(crate) fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(PoisonError::into_inner)
}

impl Notebook {
    /// The first `budget` notes of a root, in scan order.
    pub fn collect(&self, root: &str, budget: usize) -> Result<Vec<Note>, BrainError> {
        let root_lock = Arc::clone(lock(&self.root_locks).entry(root.to_owned()).or_default());
        let _one = lock(&root_lock);
        let mut found = scan::scan(root)?;
        found.truncate(budget);
        let old = lock(&self.store).get(root);
        let known = |file: &Found| {
            old.get(&file.rel).filter(|note| {
                !note.unread
                    && note.stamp.mtime_ns == file.stamp.mtime_ns
                    && note.stamp.size == file.stamp.size
            })
        };
        let changed: Vec<&Found> = found.iter().filter(|f| known(f).is_none()).collect();
        let mut read = parallel::map(&changed, |file| parse(file)).into_iter();
        let mut notes = Vec::with_capacity(found.len());
        for file in &found {
            notes.push(match known(file) {
                Some(note) => note.clone(),
                None => read
                    .next()
                    .ok_or(BrainError::Unsupported("note lost while reading"))??,
            });
        }
        if !changed.is_empty() || old.len() != notes.len() {
            let map = notes.iter().map(|n| (n.rel.clone(), n.clone())).collect();
            lock(&self.store).put(root, map, self.max_bytes);
        }
        Ok(notes)
    }
}

fn parse(file: &Found) -> Result<Note, BrainError> {
    let (targets, unread) = match fs::read(&file.path) {
        Ok(bytes) => (wikilink::targets(&pytext::decode_replace(bytes))?, false),
        Err(_) => (Vec::new(), true),
    };
    Ok(Note {
        rel: file.rel.clone(),
        stamp: file.stamp,
        targets: Arc::new(targets),
        unread,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_oldest_root_leaves_when_the_cache_is_full() {
        let dir = tempfile::tempdir().unwrap();
        let roots: Vec<String> = ["a", "b"]
            .iter()
            .map(|name| {
                let root = dir.path().join(name);
                fs::create_dir(&root).unwrap();
                fs::write(root.join("n.md"), "[[x]]").unwrap();
                root.to_string_lossy().into_owned()
            })
            .collect();
        let book = Notebook {
            max_bytes: 200,
            ..Notebook::default()
        };
        book.collect(&roots[0], 10).unwrap();
        book.collect(&roots[1], 10).unwrap();
        let store = lock(&book.store);
        assert!(!store.roots.contains_key(&roots[0]));
        assert!(store.roots.contains_key(&roots[1]) && store.bytes <= 200);
    }
}
