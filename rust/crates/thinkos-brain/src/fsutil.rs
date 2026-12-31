//! Where the file system calls of Rust and Python would not give the same thing.

use std::ffi::OsString;
use std::path::Path;

use crate::BrainError;

/// Windows takes paths of up to 259 characters. Rust opens longer ones, Python only where a system setting allows it, so
/// they are not answered here.
#[cfg(windows)]
const LONGEST_WINDOWS_PATH: usize = 259;
/// Python lists a folder by asking for `<folder>\\*.*`.
#[cfg(windows)]
const LISTING: usize = 4;

pub(crate) fn check_file(path: &Path) -> Result<(), BrainError> {
    check_length(path, 0)
}

/// For a folder that is going to be listed.
pub(crate) fn check_folder(path: &Path) -> Result<(), BrainError> {
    #[cfg(windows)]
    return check_length(path, LISTING);
    #[cfg(not(windows))]
    check_length(path, 0)
}

fn check_length(path: &Path, more: usize) -> Result<(), BrainError> {
    #[cfg(windows)]
    {
        use std::os::windows::ffi::OsStrExt;
        if path.as_os_str().encode_wide().count() + more > LONGEST_WINDOWS_PATH {
            return Err(BrainError::Unsupported("path too long for Windows"));
        }
    }
    #[cfg(not(windows))]
    let _ = (path, more);
    Ok(())
}

/// A link of Windows that was made for a folder, also when nothing is there.
pub(crate) fn is_folder_link(kind: &std::fs::FileType) -> bool {
    #[cfg(windows)]
    return std::os::windows::fs::FileTypeExt::is_symlink_dir(kind);
    #[cfg(not(windows))]
    {
        let _ = kind;
        false
    }
}

/// Whether `os.walk` goes into a folder that the system reports as a link: into a junction it does, into a symbolic link
/// it does not. Only Windows has junctions.
pub(crate) fn walks_into_link(path: &Path) -> bool {
    #[cfg(windows)]
    return junction::exists(path).unwrap_or(false);
    #[cfg(not(windows))]
    {
        let _ = path;
        false
    }
}

/// Python keeps names that are not Unicode and then fails to write them as JSON.
pub(crate) fn unicode_name(name: OsString) -> Result<String, BrainError> {
    name.into_string()
        .map_err(|_| BrainError::Unsupported("file name that is not Unicode"))
}

#[cfg(all(test, windows))]
mod tests {
    use super::*;

    #[test]
    fn paths_python_cannot_open_are_refused() {
        let path = |length: usize| format!("C:\\{}", "x".repeat(length - 3));
        assert!(check_file(path(259).as_ref()).is_ok());
        assert!(check_file(path(260).as_ref()).is_err());
        assert!(check_folder(path(255).as_ref()).is_ok());
        assert!(check_folder(path(256).as_ref()).is_err());
    }
}
