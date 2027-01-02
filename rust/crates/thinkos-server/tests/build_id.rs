//! The build id of `--version`, and the same computed by Python from the words of the specification
//! (`docs/dev/rust/dot-6-dac-ta.md`, section 3).
#![allow(clippy::unwrap_used, reason = "tests")]

use std::{fs, path::Path, process::Command};

#[path = "../src/build_id.rs"]
mod build_id;

const IN_PYTHON: &str = r#"
import hashlib, sys
from pathlib import Path

def build_id(rust):
    files = [rust / ".cargo/config.toml", rust / "Cargo.toml", rust / "Cargo.lock", rust / "rust-toolchain.toml"]
    for pattern in ("crates/*/Cargo.toml", "crates/*/build.rs", "crates/*/src/**/*"):
        files += rust.glob(pattern)
    named = {path.relative_to(rust).as_posix().encode(): path for path in files if path.is_file()}
    digest = hashlib.sha256()
    for name in sorted(named):
        digest.update(name + b"\0" + named[name].read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()[:12]

print(build_id(Path(sys.argv[1])))
"#;

/// Python is there wherever ThinkOS is developed. On Windows `python3` can be a door to the store that does nothing.
fn by_python(rust: &Path) -> String {
    let given = std::env::var("THINKOS_PYTHON").ok();
    let names = given
        .as_deref()
        .into_iter()
        .chain(["python3", "python", "py"]);
    for name in names {
        let run = Command::new(name)
            .args(["-c", IN_PYTHON])
            .arg(rust)
            .output();
        if let Ok(output) = run
            && output.status.success()
        {
            return String::from_utf8(output.stdout).unwrap().trim().to_owned();
        }
    }
    panic!("no Python found: set THINKOS_PYTHON");
}

#[test]
fn the_program_names_the_sources_it_was_made_from() {
    let output = Command::new(env!("CARGO_BIN_EXE_thinkos-server"))
        .arg("--version")
        .output()
        .unwrap();
    assert!(output.status.success());
    let said = String::from_utf8(output.stdout).unwrap();
    let rust = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let expected = by_python(&rust.canonicalize().unwrap());
    assert_eq!(expected.len(), 12);
    assert_eq!(said, format!("thinkos-server {expected}\n"));
}

#[test]
fn line_ends_and_other_files_do_not_matter() {
    let folder = tempfile::tempdir().unwrap();
    let rust = folder.path();
    let write = |name: &str, content: &str| {
        let path = rust.join(name);
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(path, content).unwrap();
    };
    write("Cargo.toml", "a\nb\n");
    write("Cargo.lock", "");
    write("crates/b/src/a.rs", "x\r\r\ny\r");
    write("crates/b/src/a/z.txt", "deep");
    write("crates/b-c/Cargo.toml", "c");
    write("crates/b-c/build.rs", "d");
    write("crates/b-c/src/Upper.rs", "e");
    let id = || build_id::build_id(rust).unwrap();
    let first = id();
    assert_eq!(first, by_python(rust));

    write("Cargo.toml", "a\r\nb\r\n");
    write("README.md", "not a source");
    write("crates/b/tests/t.rs", "not in the program");
    assert_eq!(id(), first);
    assert_eq!(by_python(rust), first);

    write("crates/b/src/a/z.txt", "deeper");
    let second = id();
    assert_ne!(second, first);
    assert_eq!(by_python(rust), second);

    // The settings of cargo change what the same source is compiled to.
    write(".cargo/config.toml", "[build]\n");
    assert_ne!(id(), second);
    assert_eq!(by_python(rust), id());
}

/// The folder of an update is gone after the build, and cargo may run the same build script for the next one.
#[test]
fn the_build_script_does_not_remember_its_folder() {
    let script = include_str!("../build.rs");
    assert!(script.contains("env::var_os(\"CARGO_MANIFEST_DIR\")"));
    assert!(!script.contains("env!(\"CARGO"));
}

/// A clean Windows has no C library of Visual C++.
#[cfg(windows)]
#[test]
fn the_program_brings_its_c_library_along() {
    let program = fs::read(env!("CARGO_BIN_EXE_thinkos-server")).unwrap();
    let needed = |name: &[u8]| {
        let mut places = program.windows(name.len());
        places.any(|part| part.eq_ignore_ascii_case(name))
    };
    assert!(needed(b"kernel32.dll"));
    assert!(!needed(b"vcruntime140.dll"));
}
