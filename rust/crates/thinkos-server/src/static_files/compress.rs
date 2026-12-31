//! Compressed bodies, made once per version of a file.

use std::{
    collections::VecDeque,
    io::Write,
    sync::{Mutex, PoisonError},
    time::SystemTime,
};

use bytes::Bytes;
use flate2::{Compression, write::GzEncoder};

use super::file::FoundFile;

const MAX_ENTRIES: usize = 256;
const MAX_BYTES: usize = 16 * 1024 * 1024;

struct Entry {
    path: String,
    size: u64,
    modified: SystemTime,
    body: Bytes,
}

/// Oldest entry first. Few files are ever compressed here, so a linear search is enough.
#[derive(Default)]
pub(super) struct GzipCache {
    entries: Mutex<VecDeque<Entry>>,
}

impl GzipCache {
    pub fn get_or_compress(&self, path: &str, file: &mut FoundFile) -> Option<Bytes> {
        if let Some(body) = self.get(path, file.size, file.modified) {
            return Some(body);
        }
        // Outside the lock: other files must not wait for this one.
        let body = gzip(&file.read()?)?;
        self.put(Entry {
            path: path.to_owned(),
            size: file.size,
            modified: file.modified,
            body: body.clone(),
        });
        Some(body)
    }

    fn get(&self, path: &str, size: u64, modified: SystemTime) -> Option<Bytes> {
        self.lock()
            .iter()
            .find(|entry| entry.path == path && entry.size == size && entry.modified == modified)
            .map(|entry| entry.body.clone())
    }

    fn put(&self, entry: Entry) {
        let mut entries = self.lock();
        entries.retain(|old| old.path != entry.path);
        entries.push_back(entry);
        let mut bytes: usize = entries.iter().map(|entry| entry.body.len()).sum();
        while entries.len() > MAX_ENTRIES || bytes > MAX_BYTES {
            let Some(oldest) = entries.pop_front() else {
                break;
            };
            bytes -= oldest.body.len();
        }
    }

    fn lock(&self) -> std::sync::MutexGuard<'_, VecDeque<Entry>> {
        // A panic elsewhere cannot leave a half-written entry behind.
        self.entries.lock().unwrap_or_else(PoisonError::into_inner)
    }
}

/// Level 9, as Starlette's middleware.
fn gzip(plain: &[u8]) -> Option<Bytes> {
    let mut encoder = GzEncoder::new(Vec::new(), Compression::best());
    encoder.write_all(plain).ok()?;
    encoder.finish().ok().map(Bytes::from)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn entry(path: &str, bytes: usize) -> Entry {
        Entry {
            path: path.to_owned(),
            size: 1,
            modified: SystemTime::UNIX_EPOCH,
            body: Bytes::from(vec![0; bytes]),
        }
    }

    fn holds(cache: &GzipCache, path: &str) -> bool {
        cache.get(path, 1, SystemTime::UNIX_EPOCH).is_some()
    }

    #[test]
    fn the_oldest_entries_leave_when_the_cache_is_full() {
        let cache = GzipCache::default();
        for number in 0..=MAX_ENTRIES {
            cache.put(entry(&number.to_string(), 1));
        }
        assert!(!holds(&cache, "0"));
        assert!(holds(&cache, "1"));
        cache.put(entry("large", MAX_BYTES));
        assert!(holds(&cache, "large"));
        assert_eq!(cache.lock().len(), 1);
        cache.put(entry("too large", MAX_BYTES + 1));
        assert_eq!(cache.lock().len(), 0);
    }

    #[test]
    fn a_new_version_replaces_the_old_one() {
        let cache = GzipCache::default();
        cache.put(entry("a", 1));
        cache.put(Entry {
            size: 2,
            ..entry("a", 1)
        });
        assert!(!holds(&cache, "a"));
        assert_eq!(cache.lock().len(), 1);
    }
}
