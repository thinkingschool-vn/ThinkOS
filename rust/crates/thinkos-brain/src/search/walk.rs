//! `os.walk` as `files_search` uses it: top down, in the order the system lists a folder,
//! without following directory links other than Windows junctions. It yields lazily, so a folder is only listed when
//! the search gets there.

use std::collections::VecDeque;
use std::fs;
use std::path::{Path, PathBuf};

use thinkos_types::plan::Cancel;

use crate::BrainError;
use crate::fsutil::{check_file, check_folder, is_folder_link, unicode_name, walks_into_link};

const SKIP_DIRS: [&str; 7] = [
    ".git",
    "node_modules",
    "__pycache__",
    ".obsidian",
    ".trash",
    ".venv",
    ".pytest_cache",
];

pub(crate) struct Candidate {
    pub path: PathBuf,
    /// Names below the searched folder, joined with `/`.
    pub rel: String,
    pub name: String,
    pub is_dir: bool,
}

struct Folder {
    path: PathBuf,
    rel: String,
    is_link: bool,
}

pub(crate) struct Walk {
    /// Junctions can make a loop that takes for ever, also in Python.
    cancel: Cancel,
    pending: Vec<Folder>,
    ready: VecDeque<Candidate>,
    /// Folder names are results too.
    dirs_too: bool,
    files_too: bool,
}

impl Walk {
    pub fn new(root: &Path, dirs_too: bool, files_too: bool, cancel: &Cancel) -> Self {
        let root = Folder {
            path: root.to_path_buf(),
            rel: String::new(),
            is_link: false,
        };
        Walk {
            cancel: cancel.clone(),
            pending: vec![root],
            ready: VecDeque::new(),
            dirs_too,
            files_too,
        }
    }

    pub fn next(&mut self) -> Result<Option<Candidate>, BrainError> {
        loop {
            if let Some(candidate) = self.ready.pop_front() {
                return Ok(Some(candidate));
            }
            if self.cancel.is_cancelled() {
                return Err(BrainError::Cancelled);
            }
            let Some(folder) = self.pending.pop() else {
                return Ok(None);
            };
            if folder.is_link && !walks_into_link(&folder.path) {
                continue;
            }
            self.list(&folder)?;
        }
    }

    fn list(&mut self, folder: &Folder) -> Result<(), BrainError> {
        check_folder(&folder.path)?;
        // As `os.walk`: a folder that cannot be listed to the end is left out whole.
        let Ok(entries) =
            fs::read_dir(&folder.path).and_then(Iterator::collect::<Result<Vec<_>, _>>)
        else {
            return Ok(());
        };
        let mut dirs = Vec::new();
        let mut files = Vec::new();
        for entry in entries {
            let kind = entry.file_type();
            let is_link = kind.as_ref().is_ok_and(fs::FileType::is_symlink);
            let is_dir = if is_link {
                match fs::metadata(entry.path()) {
                    Ok(meta) => meta.is_dir(),
                    // For Python a junction to nowhere is a folder and a symbolic link to nowhere a file. They cannot be
                    // told apart here.
                    Err(_) if kind.as_ref().is_ok_and(is_folder_link) => {
                        return Err(BrainError::Unsupported("folder link to nowhere"));
                    }
                    Err(_) => false,
                }
            } else {
                kind.is_ok_and(|k| k.is_dir())
            };
            let name = unicode_name(entry.file_name())?;
            if !is_dir {
                files.push(name);
            } else if !name.starts_with('.') && !SKIP_DIRS.contains(&name.as_str()) {
                dirs.push((name, is_link));
            }
        }
        self.queue(folder, &dirs, files)?;
        // Last in, first out: push backwards so the first folder is walked first.
        for (name, is_link) in dirs.into_iter().rev() {
            self.pending.push(Folder {
                path: folder.path.join(&name),
                rel: join(&folder.rel, &name),
                is_link,
            });
        }
        Ok(())
    }

    /// Matching folders first, then files, each sorted by name.
    fn queue(
        &mut self,
        folder: &Folder,
        dirs: &[(String, bool)],
        mut files: Vec<String>,
    ) -> Result<(), BrainError> {
        let candidate = |name: String, is_dir: bool| -> Result<Candidate, BrainError> {
            let path = folder.path.join(&name);
            check_file(&path)?;
            let rel = join(&folder.rel, &name);
            Ok(Candidate {
                path,
                rel,
                name,
                is_dir,
            })
        };
        if self.dirs_too {
            let mut names: Vec<&String> = dirs.iter().map(|(name, _)| name).collect();
            names.sort();
            for name in names {
                self.ready.push_back(candidate(name.clone(), true)?);
            }
        }
        if self.files_too {
            files.sort();
            for name in files {
                self.ready.push_back(candidate(name, false)?);
            }
        }
        Ok(())
    }
}

fn join(rel: &str, name: &str) -> String {
    if rel.is_empty() {
        name.to_owned()
    } else {
        format!("{rel}/{name}")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_walk_stops_between_folders_when_nobody_waits() {
        let dir = tempfile::tempdir().unwrap();
        for name in ["a", "b", "c"] {
            fs::create_dir(dir.path().join(name)).unwrap();
        }
        let cancel = Cancel::default();
        let mut walk = Walk::new(dir.path(), true, true, &cancel);
        assert!(walk.next().unwrap().is_some());
        cancel.cancel();
        let end = std::iter::from_fn(|| walk.next().transpose()).find_map(Result::err);
        assert!(matches!(end, Some(BrainError::Cancelled)));
    }
}
