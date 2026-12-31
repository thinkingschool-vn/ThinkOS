//! `_scan_root` of `server/graph_builder.py`: every `.md` under a root, in a fixed order.

use std::collections::HashSet;
use std::fs::{self, Metadata};
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use crate::BrainError;
use crate::fsutil::{check_file, check_folder, unicode_name};

/// What `stat` says about a note.
#[derive(Debug, Clone, Copy, PartialEq)]
pub(crate) struct Stamp {
    pub mtime_ns: i128,
    pub size: u64,
    /// Seconds: `int(min(birth or change time, mtime))`.
    pub born: i64,
}

pub(crate) struct Found {
    /// Names below the root, joined with `/`.
    pub rel: String,
    pub path: PathBuf,
    pub stamp: Stamp,
}

struct Folder {
    path: PathBuf,
    rel: String,
    /// The path with links resolved, to stop at loops.
    real: PathBuf,
}

const NANOS: i128 = 1_000_000_000;

fn since_epoch(time: SystemTime) -> i128 {
    match time.duration_since(UNIX_EPOCH) {
        Ok(after) => after.as_nanos() as i128,
        Err(before) => -(before.duration().as_nanos() as i128),
    }
}

/// A time as the float that `os.stat` gives, rounding included.
fn seconds(ns: i128) -> f64 {
    ns.div_euclid(NANOS) as f64 + 1e-9 * ns.rem_euclid(NANOS) as f64
}

/// Python 3.12: the birth time on Windows and macOS, the change time on Linux.
#[cfg(any(target_os = "linux", target_os = "android"))]
fn created_ns(meta: &Metadata) -> std::io::Result<i128> {
    use std::os::unix::fs::MetadataExt;
    Ok(i128::from(meta.ctime()) * NANOS + i128::from(meta.ctime_nsec()))
}

#[cfg(not(any(target_os = "linux", target_os = "android")))]
fn created_ns(meta: &Metadata) -> std::io::Result<i128> {
    meta.created().map(since_epoch)
}

fn stamp(meta: &Metadata) -> std::io::Result<Stamp> {
    let mtime_ns = since_epoch(meta.modified()?);
    let born = seconds(created_ns(meta)?).min(seconds(mtime_ns));
    Ok(Stamp {
        mtime_ns,
        size: meta.len(),
        born: born as i64,
    })
}

/// Depth first, the files of a folder before its subfolders, names sorted. Hidden entries
/// are left out and directory links are followed, once per real folder.
pub(crate) fn scan(root: &str) -> Result<Vec<Found>, BrainError> {
    let root = Path::new(root);
    // A root that Python can list and this server cannot would give an empty graph.
    fs::read_dir(root)?;
    let mut found = Vec::new();
    let mut seen = HashSet::new();
    let mut pending = vec![Folder {
        path: root.to_path_buf(),
        rel: String::new(),
        real: fs::canonicalize(root).unwrap_or_else(|_| root.to_path_buf()),
    }];
    while let Some(folder) = pending.pop() {
        check_folder(&folder.path)?;
        if !seen.insert(folder.real.clone()) {
            continue;
        }
        let Ok(mut entries) =
            fs::read_dir(&folder.path).and_then(Iterator::collect::<Result<Vec<_>, _>>)
        else {
            continue;
        };
        entries.sort_by_key(fs::DirEntry::file_name);
        let mut below = Vec::new();
        for entry in entries {
            let name = unicode_name(entry.file_name())?;
            if name.starts_with('.') {
                continue;
            }
            visit(&folder, &entry, name, &mut below, &mut found)?;
        }
        pending.extend(below.into_iter().rev());
    }
    Ok(found)
}

fn visit(
    folder: &Folder,
    entry: &fs::DirEntry,
    name: String,
    below: &mut Vec<Folder>,
    found: &mut Vec<Found>,
) -> Result<(), BrainError> {
    let Ok(kind) = entry.file_type() else {
        return Ok(());
    };
    let path = folder.path.join(&name);
    // A link is what it points to. Anything else keeps what the listing says.
    let target = kind.is_symlink().then(|| fs::metadata(&path));
    let (is_dir, is_file) = match &target {
        Some(Ok(meta)) => (meta.is_dir(), meta.is_file()),
        Some(Err(_)) => (false, false),
        None => (kind.is_dir(), kind.is_file()),
    };
    let rel = if folder.rel.is_empty() {
        name.clone()
    } else {
        format!("{}/{name}", folder.rel)
    };
    if is_dir {
        let real = if kind.is_symlink() {
            fs::canonicalize(&path).unwrap_or_else(|_| path.clone())
        } else {
            folder.real.join(&name)
        };
        below.push(Folder { path, rel, real });
    } else if is_file && name.ends_with(".md") {
        check_file(&path)?;
        let meta = match target {
            Some(meta) => meta,
            None => entry.metadata(),
        };
        // As Python: a file that cannot be asked about is left out.
        if let Ok(stamp) = meta.and_then(|m| stamp(&m)) {
            found.push(Found { rel, path, stamp });
        }
    }
    Ok(())
}
