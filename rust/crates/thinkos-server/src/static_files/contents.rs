//! What files hold, plain or compressed: read once per version of a file, so that everybody who is being sent the same
//! file shares the same bytes.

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
    packed: bool,
    size: u64,
    modified: SystemTime,
    body: Bytes,
}

/// Oldest entry first. Few files are ever sent from here, so a linear search is enough.
#[derive(Default)]
pub(super) struct Contents {
    entries: Mutex<VecDeque<Entry>>,
    /// One file at a time: many callers that ask for the same one at once wait for the first.
    reading: Mutex<()>,
}

impl Contents {
    /// `packed`: compressed with gzip.
    pub fn get(&self, path: &str, packed: bool, file: &mut FoundFile) -> Option<Bytes> {
        if let Some(body) = self.find(path, packed, file.size, file.modified) {
            return Some(body);
        }
        let _reading = self.reading.lock().unwrap_or_else(PoisonError::into_inner);
        if let Some(body) = self.find(path, packed, file.size, file.modified) {
            return Some(body);
        }
        let plain = file.read()?;
        let body = if packed { gzip(&plain)? } else { plain };
        self.put(Entry {
            path: path.to_owned(),
            packed,
            size: file.size,
            modified: file.modified,
            body: body.clone(),
        });
        Some(body)
    }

    fn find(&self, path: &str, packed: bool, size: u64, modified: SystemTime) -> Option<Bytes> {
        let wanted = (path, packed, size, modified);
        self.lock()
            .iter()
            .find(|entry| (&*entry.path, entry.packed, entry.size, entry.modified) == wanted)
            .map(|entry| entry.body.clone())
    }

    fn put(&self, entry: Entry) {
        let mut entries = self.lock();
        entries.retain(|old| (&old.path, old.packed) != (&entry.path, entry.packed));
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
            packed: true,
            size: 1,
            modified: SystemTime::UNIX_EPOCH,
            body: Bytes::from(vec![0; bytes]),
        }
    }

    fn holds(cache: &Contents, path: &str) -> bool {
        cache.find(path, true, 1, SystemTime::UNIX_EPOCH).is_some()
    }

    #[test]
    fn the_oldest_entries_leave_when_the_cache_is_full() {
        let cache = Contents::default();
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
        let cache = Contents::default();
        cache.put(entry("a", 1));
        cache.put(Entry {
            size: 2,
            ..entry("a", 1)
        });
        assert!(!holds(&cache, "a"));
        assert_eq!(cache.lock().len(), 1);
    }
}
