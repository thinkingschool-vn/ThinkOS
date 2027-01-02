//! The build id: which sources a program was made from. `server/rust_binary.py` computes the same in Python, see
//! `docs/dev/rust/dot-6-dac-ta.md`, section 3. Part of `build.rs`, and of the test that compares both.

use std::{
    fs, io,
    path::{Path, PathBuf},
};

use sha2::{Digest, Sha256};

/// The files beside `crates` that count: also the settings of cargo, which change what the same source is compiled to.
pub const TOP_FILES: [&str; 4] = [
    ".cargo/config.toml",
    "Cargo.toml",
    "Cargo.lock",
    "rust-toolchain.toml",
];

/// The first 12 hex digits of the hash over the sources in `rust`, the folder with the workspace.
pub fn build_id(rust: &Path) -> io::Result<String> {
    let mut hash = Sha256::new();
    for (name, path) in sources(rust)? {
        hash.update(name.as_bytes());
        hash.update([0]);
        hash.update(with_unix_lines(&fs::read(path)?));
        hash.update([0]);
    }
    let hex: String = hash
        .finalize()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect();
    Ok(hex[..12].to_owned())
}

/// The files that count, with their paths from `rust` and in the order of those.
fn sources(rust: &Path) -> io::Result<Vec<(String, PathBuf)>> {
    let mut paths = TOP_FILES.map(|name| rust.join(name)).to_vec();
    for entry in fs::read_dir(rust.join("crates"))? {
        let krate = entry?.path();
        paths.extend(["Cargo.toml", "build.rs"].map(|name| krate.join(name)));
        add_files_below(&krate.join("src"), &mut paths)?;
    }
    let mut named = Vec::new();
    for path in paths.into_iter().filter(|path| path.is_file()) {
        let below = path.strip_prefix(rust).map_err(io::Error::other)?;
        let parts: Option<Vec<_>> = below.iter().map(|part| part.to_str()).collect();
        let parts = parts.ok_or_else(|| io::Error::other("a file name that is not Unicode"))?;
        named.push((parts.join("/"), path));
    }
    named.sort();
    Ok(named)
}

fn add_files_below(folder: &Path, paths: &mut Vec<PathBuf>) -> io::Result<()> {
    if !folder.is_dir() {
        return Ok(());
    }
    for entry in fs::read_dir(folder)? {
        let path = entry?.path();
        if path.is_dir() {
            add_files_below(&path, paths)?;
        } else {
            paths.push(path);
        }
    }
    Ok(())
}

/// Git may check text files out with CRLF.
fn with_unix_lines(content: &[u8]) -> Vec<u8> {
    let next = content.iter().skip(1).map(Some).chain([None]);
    let pairs = content.iter().zip(next);
    let kept = pairs.filter(|(byte, next)| !(**byte == b'\r' && *next == Some(&b'\n')));
    kept.map(|(byte, _)| *byte).collect()
}
