"""Finding, checking, fetching and clearing thinkos-server (rust_binary.py; docs/dev/rust/dot-6-dac-ta.md, section 3)."""
import hashlib
import http.server
import os
import sys
import threading

import pytest

from _fake_rust import EXE, Install, program, put
from _paths import ROOT

import rust_binary


@pytest.fixture
def install(tmp_path):
    return Install(tmp_path / "my app")


@pytest.fixture
def site():
    """A web server on this machine. `site(content)` gives the address of a file with that content."""
    pages = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            status, body, length = pages[self.path]
            self.send_response(status)
            self.send_header("content-length", str(length))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def publish(body, status=200, length=None):
        path = f"/{len(pages)}"
        pages[path] = (status, body, len(body) if length is None else length)
        return f"http://127.0.0.1:{server.server_address[1]}{path}"

    yield publish
    server.shutdown()
    server.server_close()


def offer(install, url, sha256, build=None):
    install.prebuilt(build or rust_binary.build_id(install.root), {rust_binary.platform_key(): {"url": url, "sha256": sha256}})


def leftovers(install):
    return [p for p in (install.root / "rust-bin").rglob("*") if p.is_file()]


# ---- the build id ----

def test_the_build_id_is_the_hash_that_the_spec_describes(tmp_path):
    files = {".cargo/config.toml": b"[target]\r\n", "Cargo.toml": b"a\r\nb\n", "Cargo.lock": b"lock", "rust-toolchain.toml": b"t", "crates/b/Cargo.toml": b"B",
             "crates/b/build.rs": b"build", "crates/b/src/deep/x.rs": b"x\r\n", "crates/b/src/a.txt": b"data",
             "crates/B-2/src/lib.rs": b"l"}
    for name, content in files.items():
        put(tmp_path / "rust" / name, content)
    for other in ("README.md", "prebuilt.json", "clippy.toml", ".cargo/notes.txt", "crates/b/tests/t.rs", "crates/b/examples/e.rs",
                  "target/release/junk"):
        put(tmp_path / "rust" / other, b"not part of it")
    digest = hashlib.sha256()
    for name in sorted(files, key=lambda name: name.encode()):
        digest.update(name.encode() + b"\0" + files[name].replace(b"\r\n", b"\n") + b"\0")
    assert rust_binary.build_id(tmp_path) == digest.hexdigest()[:12]


def test_without_the_source_there_is_no_build_id(tmp_path):
    assert rust_binary.build_id(tmp_path) == "" and rust_binary.find(tmp_path) is None
    assert rust_binary.fetch(tmp_path) is None


def test_the_list_in_the_repository_is_one_that_can_be_read():
    listed = rust_binary.read_prebuilt(ROOT)
    assert set(listed) == {"build", "files"} and isinstance(listed["files"], dict)
    assert set(listed["files"]) <= {"windows-x64", "linux-x64", "linux-arm64", "macos-arm64", "macos-x64"}


@pytest.mark.parametrize("system, machine, key", [
    ("Windows", "AMD64", "windows-x64"), ("Windows", "ARM64", "windows-x64"),   # Windows on ARM runs x64 programs
    ("Linux", "x86_64", "linux-x64"), ("Linux", "aarch64", "linux-arm64"), ("Linux", "armv7l", ""),
    ("Darwin", "arm64", "macos-arm64"), ("Darwin", "x86_64", "macos-x64"), ("FreeBSD", "amd64", "")])
def test_the_name_of_the_platform(monkeypatch, system, machine, key):
    monkeypatch.setattr(rust_binary.platform, "system", lambda: system)
    monkeypatch.setattr(rust_binary.platform, "machine", lambda: machine)
    assert rust_binary.platform_key() == key


# ---- find ----

def test_it_finds_the_program_of_this_source(install):
    build = rust_binary.build_id(install.root)
    path = put(install.binary(build), program(install.seen, build))
    assert rust_binary.find(install.root) == path
    assert not install.seen.exists()


def test_it_finds_the_program_that_was_built_here(install):
    build = rust_binary.build_id(install.root)
    built = put(install.root / "rust" / "target" / "release" / f"thinkos-server{EXE}", program(install.seen, build))
    assert rust_binary.find(install.root) == built
    put(install.root / "rust" / "crates" / "a" / "src" / "main.rs", b"changed")
    assert rust_binary.find(install.root) is None


@pytest.mark.parametrize("content, said", [
    (None, "not here"),
    (b"", "does not run"),
    (b"this is no program", "does not run"),
    ("other build", "another build"),
    ("no --version", "does not run"),
])
def test_a_program_that_is_missing_broken_or_of_another_build_is_not_used(install, content, said):
    build = rust_binary.build_id(install.root)
    if isinstance(content, str):
        content = program(install.seen, "0" * 12 if content == "other build" else None)
    if content is not None:
        put(install.binary(build), content)
    path, why = rust_binary.look(install.root)
    assert path is None and said in why, why


def test_a_program_that_hangs_is_not_waited_for(install, monkeypatch):
    build = rust_binary.build_id(install.root)
    put(install.binary(build), program(install.seen, build, pause=5))
    monkeypatch.setattr(rust_binary, "TRY_S", 0.5)
    assert rust_binary.find(install.root) is None


# ---- fetch ----

def test_it_downloads_checks_and_then_uses_the_program(install, site):
    build = rust_binary.build_id(install.root)
    content = program(install.seen, build)
    offer(install, site(content), hashlib.sha256(content).hexdigest())
    path = rust_binary.fetch(install.root)
    assert path == install.binary(build) == rust_binary.find(install.root)
    assert leftovers(install) == [path]


def test_a_second_fetch_downloads_nothing(install, site):
    build = rust_binary.build_id(install.root)
    content = program(install.seen, build)
    offer(install, site(content), hashlib.sha256(content).hexdigest())
    assert rust_binary.fetch(install.root)
    offer(install, "http://127.0.0.1:1/gone", hashlib.sha256(content).hexdigest())
    assert rust_binary.fetch(install.root) == install.binary(build)


def test_a_good_download_that_cannot_run_here_is_not_downloaded_again(install, site, capsys):
    content = b"blocked on this machine"
    offer(install, site(content), hashlib.sha256(content).hexdigest())
    assert rust_binary.fetch(install.root) is None
    offer(install, "http://127.0.0.1:1/gone", hashlib.sha256(content).hexdigest())
    capsys.readouterr()
    assert rust_binary.fetch(install.root) is None
    assert "does not run" in capsys.readouterr().err


@pytest.mark.parametrize("case", ["wrong hash", "cut short", "status 404", "nobody there", "too large"])
def test_a_download_that_goes_wrong_leaves_nothing_behind(install, site, monkeypatch, capsys, case):
    build = rust_binary.build_id(install.root)
    content = program(install.seen, build)
    sha256 = hashlib.sha256(content).hexdigest()
    url = {"wrong hash": lambda: site(content + b"x"), "cut short": lambda: site(content[:-9], length=len(content)),
           "status 404": lambda: site(content, status=404), "nobody there": lambda: "http://127.0.0.1:1/x",
           "too large": lambda: site(content)}[case]()
    if case == "too large":
        monkeypatch.setattr(rust_binary, "MAX_BYTES", 100)
    offer(install, url, sha256)
    assert rust_binary.fetch(install.root) is None
    assert leftovers(install) == []
    assert capsys.readouterr().err.count("\n") == 1


def test_a_damaged_program_is_replaced(install, site):
    build = rust_binary.build_id(install.root)
    content = program(install.seen, build)
    put(install.binary(build), content[:100])
    offer(install, site(content), hashlib.sha256(content).hexdigest())
    assert rust_binary.fetch(install.root) == install.binary(build)


@pytest.mark.parametrize("listed", [None, b"", b"[]", b"{\"build\": 1}", b'{"build": "", "files": {}}',
                                    b'{"build": "other", "files": {}}'])
def test_without_a_program_for_this_source_nothing_is_downloaded(install, listed):
    if listed is not None:
        put(install.root / "rust" / "prebuilt.json", listed)
    assert rust_binary.fetch(install.root) is None
    assert not (install.root / "rust-bin").exists()


def test_a_list_without_this_platform_or_with_a_broken_entry_downloads_nothing(install):
    build = rust_binary.build_id(install.root)
    for files in ({}, {rust_binary.platform_key(): "x"}, {rust_binary.platform_key(): {"url": "http://127.0.0.1:1/"}}):
        install.prebuilt(build, files)
        assert rust_binary.fetch(install.root) is None


# ---- tidy ----

def aged(install, build, age):
    path = put(install.binary(build), b"x")
    now = path.stat().st_mtime
    os.utime(path.parent, (now - age, now - age))
    return path


def test_it_keeps_the_current_program_and_the_one_used_last(install):
    build = rust_binary.build_id(install.root)
    current, last, older = aged(install, build, 900), aged(install, "a" * 12, 10), aged(install, "b" * 12, 500)
    other = put(install.root / "rust-bin" / "notes" / "mine.txt", b"x")
    rust_binary.tidy(install.root)
    assert current.exists() and last.exists() and other.exists() and not older.parent.exists()


def test_the_program_used_last_is_not_the_one_downloaded_last(install):
    rolled_back_to, newer = aged(install, "a" * 12, 500), aged(install, "b" * 12, 10)
    aged(install, rust_binary.build_id(install.root), 0)
    rust_binary.mark_used(rolled_back_to)
    rust_binary.tidy(install.root)
    assert rolled_back_to.exists() and not newer.exists()


def test_it_clears_downloads_that_were_cut_off_long_ago(install):
    build = rust_binary.build_id(install.root)
    old, new = (put(install.binary(build).with_name(name), b"x") for name in ("one.part", "two.part"))
    os.utime(old, (0, 0))
    rust_binary.tidy(install.root)
    assert new.exists() and not old.exists()


def test_tidy_without_a_folder_does_nothing(install):
    rust_binary.tidy(install.root)
    assert not (install.root / "rust-bin").exists()


def test_the_programs_stay_out_of_git():
    assert "/rust-bin/" in (ROOT / ".gitignore").read_text("utf-8").splitlines()


# ---- compiled here ----

@pytest.fixture
def compiler(install, tmp_path, monkeypatch):
    """An install that compiled an earlier version, with pretended tools. `compiler()` is how often cargo ran."""
    put(install.root / "rust/rust-toolchain.toml", b'[toolchain]\nchannel = "1.0.0"\n')
    tools, calls, build = tmp_path / "tools", tmp_path / "calls", rust_binary.build_id(install.root)
    put(tools / "program", program(install.seen, build))
    put(tools / "cargo", f"""#!/bin/sh
case "$1" in build) ;; *) exit 0 ;; esac
echo x >> "{calls}"
[ ! -e "{tools}/broken" ] || {{ cat "{tools}/broken" >&2; exit 101; }}
mkdir -p target/release
cp "{tools}/program" target/release/thinkos-server
""".encode())
    for name in ("rustup", "cc"):
        put(tools / name, b"#!/bin/sh\nexit 0\n")
    put(install.root / ".venv/bin/python", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n'.encode())
    put(install.root / "bin/rust-lib.sh", (ROOT / "bin/rust-lib.sh").read_bytes())
    put(install.root / "rust/target/release/thinkos-server", program(install.seen, "0" * 12))
    monkeypatch.setenv("PATH", f"{tools}:{os.environ['PATH']}")
    monkeypatch.setenv("HOME", str(tmp_path))

    def ran():
        return len(calls.read_text()) // 2 if calls.exists() else 0
    ran.tools = tools
    return ran


@pytest.mark.skipif(os.name == "nt", reason="bin/rust-lib.sh is not for Windows")
def test_an_install_that_compiled_before_compiles_the_new_version(install, compiler):
    assert "background" in rust_binary.how_to_get(install.root)
    path = rust_binary.compile_again(install.root)
    assert path == install.binary(rust_binary.build_id(install.root)) and rust_binary.find(install.root) == path
    assert compiler() == 1


@pytest.mark.skipif(os.name == "nt", reason="bin/rust-lib.sh is not for Windows")
def test_a_source_that_does_not_compile_is_tried_once(install, compiler):
    (compiler.tools / "broken").write_text("error: could not compile `a` (lib) due to 1 previous error")
    assert rust_binary.compile_again(install.root) is None and rust_binary.compile_again(install.root) is None
    assert compiler() == 1 and "update.sh" in rust_binary.how_to_get(install.root)
    put(install.root / "rust" / "Cargo.lock", b"the next version")
    assert rust_binary.can_compile(install.root)


@pytest.mark.skipif(os.name == "nt", reason="bin/rust-lib.sh is not for Windows")
def test_a_machine_without_room_is_asked_again_at_the_next_start(install, compiler):
    full = put(compiler.tools / "df", b"#!/bin/sh\necho 'a b c free\n/ 9 9 1000 1% /'\n")
    assert rust_binary.compile_again(install.root) is None and compiler() == 0
    full.unlink()
    assert rust_binary.compile_again(install.root) and compiler() == 1


@pytest.mark.skipif(os.name == "nt", reason="bin/rust-lib.sh is not for Windows")
@pytest.mark.parametrize("clock", [-2, 2])
def test_a_build_that_the_machine_ended_is_tried_again_later(install, compiler, clock):
    """Not at every start: one that does not stay up would compile without end. A clock that was set back does not
    make it wait for ever."""
    broken = compiler.tools / "broken"
    broken.write_text("error: could not compile `syn` (lib)\nprocess (signal: 9, SIGKILL: kill)")
    assert rust_binary.compile_again(install.root) is None and rust_binary.compile_again(install.root) is None
    assert compiler() == 1
    broken.unlink()
    mark = install.root / "rust/target/thinkos-failed-build"
    then = mark.stat().st_mtime + clock * rust_binary.AGAIN_AFTER_S
    os.utime(mark, (then, then))
    assert rust_binary.compile_again(install.root) and compiler() == 2


def test_an_install_that_never_compiled_does_not_start_to(install):
    assert not rust_binary.can_compile(install.root) and rust_binary.compile_again(install.root) is None
    assert rust_binary.how_to_get(install.root).count(" / ") == 1


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
