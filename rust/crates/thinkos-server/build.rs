//! Gives the program its build id.

use std::{env, fs, io, path::PathBuf};

#[path = "src/build_id.rs"]
mod build_id;

fn main() -> io::Result<()> {
    // Asked when it runs: env! would keep the folder in which this script was compiled, which may be gone.
    let here = env::var_os("CARGO_MANIFEST_DIR").ok_or_else(|| io::Error::other("run by cargo"))?;
    let rust = PathBuf::from(here).join("../..");
    let mut sources = build_id::TOP_FILES.map(|name| rust.join(name)).to_vec();
    for entry in fs::read_dir(rust.join("crates"))? {
        let krate = entry?.path();
        sources.extend(["Cargo.toml", "build.rs", "src"].map(|name| krate.join(name)));
    }
    // A path that does not exist would run this again on every build.
    for source in sources.iter().filter(|source| source.exists()) {
        println!("cargo::rerun-if-changed={}", source.display());
    }
    let id = build_id::build_id(&rust)?;
    println!("cargo::rustc-env=THINKOS_BUILD_ID={id}");
    Ok(())
}
