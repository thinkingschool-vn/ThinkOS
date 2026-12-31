//! Finds and reads one file below `dashboard/`, and never anything outside it.

use std::{
    fs::{self, File},
    io::Read,
    path::Path,
    time::SystemTime,
};

use bytes::Bytes;

/// Answers are held in memory. Dashboard files are far smaller, and Python streams anything bigger.
const MAX_SIZE: u64 = 8 * 1024 * 1024;

pub(super) struct FoundFile {
    file: File,
    pub size: u64,
    pub modified: SystemTime,
}

impl FoundFile {
    /// Opens `relative`, whose segments `request` has checked. `None` when it is not a regular file, when its name on
    /// disk differs in letter case, or when a link stands anywhere below `dashboard`.
    pub fn open(dashboard: &Path, relative: &str) -> Option<Self> {
        let root = fs::canonicalize(dashboard).ok()?;
        let expected = relative
            .split('/')
            .fold(root, |path, segment| path.join(segment));
        // The real path has the real letter case, long names, and every link resolved: anything unusual differs.
        let real = fs::canonicalize(&expected).ok()?;
        // Compared as text: `Path` equality is not exact on every system.
        if real.as_os_str() != expected.as_os_str() {
            return None;
        }
        // Before opening: opening a pipe would wait for its writer.
        if !fs::symlink_metadata(&real).ok()?.is_file() {
            return None;
        }
        let file = File::open(&real).ok()?;
        // From the open handle, so size and time belong to the bytes that are read.
        let metadata = file.metadata().ok()?;
        if !metadata.is_file() || metadata.len() > MAX_SIZE {
            return None;
        }
        Some(Self {
            file,
            size: metadata.len(),
            modified: metadata.modified().ok()?,
        })
    }

    /// The content, or `None` when the file changed size while it was read.
    pub fn read(&mut self) -> Option<Bytes> {
        let mut body = Vec::with_capacity(usize::try_from(self.size).ok()? + 1);
        (&mut self.file)
            .take(self.size + 1)
            .read_to_end(&mut body)
            .ok()?;
        (body.len() as u64 == self.size).then(|| Bytes::from(body))
    }
}
