"""The program thinkos-server of this source: which build it is, where it lies, and how it gets here
(docs/dev/rust/dot-6-dac-ta.md, section 3).

    rust-bin/<build id>/thinkos-server[.exe]      downloaded, or put there by an installer
    rust/target/release/thinkos-server[.exe]      built on this machine

The build id is a hash of the Rust source, so a program is never used with other source than its own: after an update or
a rollback the right one is picked, or none. Standard library only, and importing it does nothing.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

NAME = "thinkos-server.exe" if os.name == "nt" else "thinkos-server"
FOLDER = "rust-bin"
TRY_S = 10                       # a program that says nothing for this long does not run here
READ_S = 30                      # no byte for this long ends a download
DOWNLOAD_S = 15 * 60
MAX_BYTES = 200 * 1024 * 1024
AGAIN_AFTER_S = 60 * 60          # a build that the machine ended is not tried again before
CUT_OFF_AFTER_S = 60 * 60        # a .part file this old belongs to a download that was ended

NOT_BEGUN, DOES_NOT_COMPILE = 1, 2      # of thinkos_rust_build in bin/rust-lib.sh
LATER = "later"

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_SYSTEMS = {"windows": "windows", "linux": "linux", "darwin": "macos"}
_MACHINES = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}


def build_id(root) -> str:
    """Twelve hex digits for the Rust source in `root`, "" without source. rust/crates/thinkos-server/build.rs computes
    the same: each file as its path from rust/, a zero byte, the content with LF line ends, a zero byte."""
    rust = Path(root) / "rust"
    files = {path.relative_to(rust).as_posix().encode("utf-8"): path for path in _sources(rust) if path.is_file()}
    if not files:
        return ""
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name + b"\0" + files[name].read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()[:12]


def _sources(rust: Path):
    yield from (rust / name for name in (".cargo/config.toml", "Cargo.toml", "Cargo.lock", "rust-toolchain.toml"))
    for pattern in ("crates/*/Cargo.toml", "crates/*/build.rs", "crates/*/src/**/*"):
        yield from rust.glob(pattern)


def platform_key() -> str:
    """The name of this machine in prebuilt.json, "" for one without a program."""
    system = _SYSTEMS.get(platform.system().lower(), "")
    machine = _MACHINES.get(platform.machine().lower(), "")
    if system == "windows" and machine:
        machine = "x64"   # Windows on ARM runs x64 programs, and ThinkOS uses an x64 Python there as well
    key = f"{system}-{machine}"
    return key if key in ("windows-x64", "linux-x64", "linux-arm64", "macos-arm64", "macos-x64") else ""


def read_prebuilt(root) -> dict:
    """rust/prebuilt.json. One that is missing or not usable counts as empty."""
    try:
        listed = json.loads((Path(root) / "rust" / "prebuilt.json").read_text("utf-8"))
        if isinstance(listed["build"], str) and isinstance(listed["files"], dict):
            return {"build": listed["build"], "files": listed["files"]}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {"build": "", "files": {}}


# ---- find ----

def find(root) -> Path | None:
    """The program of this source that runs on this machine."""
    return look(root)[0]


def look(root) -> tuple:
    """(path, "") or (None, why there is none), the reason in both languages."""
    build = build_id(root)
    if not build:
        return None, "thiếu mã nguồn Rust / the Rust source is missing"
    reasons = []
    for path in (_home(root, build), Path(root) / "rust" / "target" / "release" / NAME):
        if not path.is_file():
            continue
        why = _check(path, build)
        if not why:
            return path, ""
        reasons.append(why)
    return None, reasons[0] if reasons else f"chưa có bản {build} trên máy này / build {build} is not here"


def _home(root, build: str) -> Path:
    return Path(root) / FOLDER / build / NAME


def _check(path: Path, build: str) -> str:
    """"" when the program runs and is this build. --version needs no settings and no install around it."""
    try:
        done = subprocess.run([str(path), "--version"], stdin=subprocess.DEVNULL, capture_output=True, timeout=TRY_S,
                              creationflags=_NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"{path} không chạy được / does not run ({exc})"
    if done.returncode != 0:
        return f"{path} không chạy được / does not run (exit code {done.returncode})"
    said = done.stdout.decode("utf-8", "replace").strip()
    if said != f"thinkos-server {build}":
        return f"{path} là bản khác / is another build ({said[:60]!r}, not {build})"
    return ""


# ---- fetch ----

def fetch(root) -> Path | None:
    """Download the program of this source unless it is here, and give what `find` gives. Never raises: a start goes on
    without it."""
    try:
        path, why = look(root)
        if path:
            return path
        offer = _offer(root)
        if not offer:
            _say(f"chưa có bản dựng sẵn cho máy này / there is no ready-made program for this machine ({platform_key()})")
            return None
        if _download(offer, _home(root, build_id(root))):
            path, why = look(root)
        if path is None:
            _say(why)
        return path
    except Exception as exc:   # whatever it is, ThinkOS still runs in Python
        _say(f"tải không được / the download failed ({type(exc).__name__}: {exc})")
        return None


def can_compile(root) -> bool:
    """This install compiled the program of an earlier version, and its tools are still here. bin/rust-lib.sh needs bash, so
    not on Windows."""
    root, home = Path(root), Path.home()
    return (os.name != "nt" and (root / "rust" / "target" / "release").is_dir()
            and (root / "bin" / "rust-lib.sh").is_file() and bool(shutil.which("cc"))
            and bool(shutil.which("cargo") or (home / ".cargo" / "bin" / "cargo").is_file())
            and not _failed(root))


def compile_again(root) -> Path | None:
    """Compile the program of this source beside a running server: one job at a time and after everything else. A source
    that did not compile is left to update.sh. A build that never began, for lack of room or of a download, costs little
    and is tried at the next start."""
    if not can_compile(root):
        return None
    build = build_id(root)
    _say(f"đang dựng bản {build} ở nền / compiling build {build} in the background")
    nice = [shutil.which("nice"), "-n", "19"] if shutil.which("nice") else []
    try:
        done = subprocess.run([*nice, "bash", "-c", '. "$1/bin/rust-lib.sh" && thinkos_rust_build "$1"', "compile", str(root)],
                              stdin=subprocess.DEVNULL, env={**os.environ, "THINKOS_RUST_BACKGROUND": "1"},
                              creationflags=_NO_WINDOW)
        path, why = look(root)
        if path is None:
            _say(why)
            if done.returncode != NOT_BEGUN:
                said = build if done.returncode == DOES_NOT_COMPILE else f"{build} {LATER}"
                _failed_mark(root).write_text(said, "utf-8")
        return path
    except OSError as exc:
        _say(f"không dựng được / could not compile ({exc})")
        return None


def _failed(root) -> bool:
    """The last build of this source failed, and it is too early to try again."""
    mark = _failed_mark(root)
    build, _, later = _read_line(mark).partition(" ")
    if build != build_id(root):
        return False
    return later != LATER or abs(time.time() - mark.stat().st_mtime) < AGAIN_AFTER_S


def _failed_mark(root) -> Path:
    return Path(root) / "rust" / "target" / "thinkos-failed-build"


def _read_line(path: Path) -> str:
    try:
        return path.read_text("utf-8").strip()
    except OSError:
        return ""


def how_to_get(root) -> str:
    """For the owner of a machine that wants the program and has none that fits, in both languages."""
    if can_compile(root):
        return ("ThinkOS dựng chương trình này ở nền và dùng nó từ lần mở sau. / ThinkOS compiles it in the background and "
                "uses it from the next start.")
    if os.name == "nt":
        return ("Khi bản dựng sẵn cho Windows được công bố, ThinkOS tự tải và dùng nó từ lần mở sau. / Once the ready-made "
                "program for Windows is published, ThinkOS downloads it and uses it from the next start.")
    return ("Chạy ./update.sh trong thư mục cài ThinkOS để dựng nó, có thể mất nhiều phút. / Run ./update.sh in the folder of "
            "ThinkOS to compile it, which can take many minutes.")


def _offer(root) -> dict | None:
    """Address and SHA-256 of the program of this source for this machine, from prebuilt.json."""
    build, listed = build_id(root), read_prebuilt(root)
    offer = listed["files"].get(platform_key()) if build and listed["build"] == build else None
    return offer if isinstance(offer, dict) and offer.get("url") and offer.get("sha256") else None


def _download(offer: dict, path: Path) -> bool:
    """True when a new program is in its place, False when this very file was there already."""
    wanted = str(offer["sha256"]).lower()
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == wanted:
        return False   # complete, and it does not run here: the same bytes would not either
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{NAME}.{os.getpid()}.part")
    try:
        got = _save(str(offer["url"]), part)
        if got != wanted:
            raise ValueError(f"SHA-256 {got}, not {wanted}")
        part.chmod(0o755)
        os.replace(part, path)   # never written in place: macOS and Windows refuse that for a program that runs
    finally:
        part.unlink(missing_ok=True)
    return True


def _save(url: str, part: Path) -> str:
    """Write the file to `part` and give its SHA-256."""
    digest, size, deadline = hashlib.sha256(), 0, time.monotonic() + DOWNLOAD_S
    with urllib.request.urlopen(url, timeout=READ_S) as answer, open(part, "wb") as out:
        while block := answer.read(1 << 16):
            size += len(block)
            if size > MAX_BYTES or time.monotonic() > deadline:
                raise ValueError("too large or too slow")
            digest.update(block)
            out.write(block)
    return digest.hexdigest()


# ---- tidy ----

def mark_used(path: Path) -> None:
    """Remember that this program was started: `tidy` keeps the one used last."""
    try:
        os.utime(path.parent)
    except OSError:
        pass


def tidy(root) -> None:
    """Keep the program of this source and the one used before it, so that a rollback needs no download."""
    home, build = Path(root) / FOLDER, build_id(root)
    try:
        builds = [p for p in home.iterdir() if re.fullmatch(r"[0-9a-f]{12}", p.name) and p.is_dir()]
        others = sorted((p for p in builds if p.name != build), key=lambda p: p.stat().st_mtime, reverse=True)
        for folder in others[1:]:
            shutil.rmtree(folder, ignore_errors=True)
        for part in home.glob("*/*.part"):
            if time.time() - part.stat().st_mtime > CUT_OFF_AFTER_S:
                part.unlink()
    except OSError:
        pass   # no folder yet, or a file in use: the next start tries again


def _say(text: str) -> None:
    print(f"[rust-binary] thinkos-server: {text}", file=sys.stderr, flush=True)
