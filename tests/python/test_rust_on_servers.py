"""Docker, install.sh, update.sh and the systemd unit start ThinkOS through server/launch.py and know the Rust server.

    python tests/run.py rust_on_servers      (no network; the shell parts need a real bash, so not on Windows)

docs/dev/rust/dot-6-dac-ta.md, sections 2 and 3. Python stays the default: cargo runs only where THINKOS_SERVER=rust.
"""
from _paths import ROOT
import os
import re
import shutil
import stat
import subprocess
import sys
import tomllib

import pytest
import yaml

SWITCHES = ("THINKOS_SERVER", "THINKOS_RUST_ENGINE", "THINKOS_RUST_READS")
APP_FILES = ("docker-compose.yml", "docker-compose.build.yml", "docker-compose.hostinger.yml")
DIRECT = re.compile(r"-m uvicorn|main:app")


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def code(name):
    """Without comment lines."""
    return "\n".join(line for line in read(name).splitlines() if not line.lstrip().startswith("#"))


def app(name):
    return yaml.safe_load(read(name))["services"]["javis"]


needs_bash = pytest.mark.skipif(os.name == "nt", reason="bash on Windows is WSL")


# ---- Docker ----

def test_the_image_starts_the_launcher_behind_tini_and_the_entrypoint():
    docker = code("Dockerfile")
    assert 'ENTRYPOINT ["/usr/bin/tini", "--", "/app/docker/entrypoint.sh"]' in docker
    # No shell in between: the launcher becomes the server, and the signal of `docker stop` reaches it.
    assert 'CMD ["python", "server/launch.py"]' in docker
    assert not DIRECT.search(docker)
    assert re.search(r"THINKOS_PYTHON=/usr/local/bin/python\b", docker)


def test_the_rust_stage_uses_the_pinned_toolchain_and_nothing_newer_than_the_runtime():
    channel = tomllib.loads(read("rust/rust-toolchain.toml"))["toolchain"]["channel"]
    docker = code("Dockerfile")
    assert f"FROM rust:{channel}-slim-bookworm AS rust_program\n" in docker
    assert f"RUSTUP_TOOLCHAIN={channel}" in docker
    assert "cargo build --release --locked -p thinkos-server" in docker


def test_cargo_runs_only_for_an_image_that_wants_rust():
    docker = code("Dockerfile")
    assert "ARG NOT_RUST=${SERVER_KIND#rust}" in docker
    assert "FROM rust_program${NOT_RUST:+_none} AS rust_server" in docker
    assert "COPY --from=rust_server /rust-bin /app/rust-bin" in docker
    for name in APP_FILES:
        assert app(name)["build"]["args"]["THINKOS_SERVER"] == "${THINKOS_SERVER:-}", name


def test_the_switches_reach_the_container():
    for name in APP_FILES:
        service = app(name)
        if service.get("env_file"):                 # the whole .env
            continue
        for switch in SWITCHES:
            assert service["environment"][switch] == "${%s:-}" % switch, (name, switch)


def test_docker_waits_long_enough_for_a_clean_stop():
    for name in APP_FILES:
        assert app(name)["stop_grace_period"] == "30s", name


def test_hostinger_starts_the_launcher_too():
    command = app("docker-compose.hostinger.yml")["command"]
    assert command[:2] == ["sh", "-c"]
    assert command[2] == "JAVIS_DEPLOY_TARGET=hostinger exec python server/launch.py --host 0.0.0.0 --port 7787"


def test_the_image_compiles_with_the_same_care_as_a_native_install():
    docker = code("Dockerfile").replace("\\\n", " ")
    step = next(line for line in docker.splitlines() if "cargo build" in line)
    assert "COPY bin/rust-lib.sh /src/bin/" in docker
    for part in ("thinkos_rust_jobs /src", '--jobs "$jobs"', "nice -n 19 ", "oom_score_adj"):
        assert part in step, part


def test_the_value_for_rust_is_read_without_regard_to_case():
    docker = code("Dockerfile")
    for letter in "RUST":
        assert f"//{letter}/{letter.lower()}}}" in docker
    # The check at the end uses the same answer, not the word as it was written.
    assert re.search(r'^ARG NOT_RUST\nRUN \[ -n "\$NOT_RUST" \]', docker, re.M)


NO_LAUNCHER = ["python", "-m", "uvicorn", "main:app", "--app-dir", "server"]
LAUNCHER = ["python", "server/launch.py"]


@needs_bash
@pytest.mark.parametrize("server, command, said", [
    ("rust", NO_LAUNCHER, True), ("Rust", ["sh", "-c", "A=b exec " + " ".join(NO_LAUNCHER)], True),
    ("rust", LAUNCHER, False), ("", NO_LAUNCHER, False), ("python", NO_LAUNCHER, False), ("rust", ["claude"], False)])
def test_a_command_from_an_old_compose_file_is_named_as_the_reason_for_python(tmp_path, server, command, said):
    (tmp_path / "python").write_text("#!/bin/sh\necho started\n", encoding="utf-8")
    shutil.copy(tmp_path / "python", tmp_path / "claude")
    for name in ("python", "claude"):
        (tmp_path / name).chmod(0o755)
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "HOME": str(tmp_path / "home"), "JAVIS_AUTO_INSTALL_CLIS": "0",
           "JAVIS_HOME_PERSIST": str(tmp_path / "data"), "THINKOS_SERVER": server}
    done = subprocess.run(["sh", str(ROOT / "docker/entrypoint.sh"), *command], env=env, capture_output=True, text=True)
    assert done.stdout == "started\n"
    lines = [line for line in done.stderr.splitlines() if "THINKOS_SERVER=rust" in line]
    assert len(lines) == (1 if said else 0), done.stderr


def test_build_output_stays_out_of_the_image():
    ignored = code(".dockerignore").split()
    assert "rust/target/" in ignored
    assert "rust-bin/" in ignored


# ---- systemd, install.sh, update.sh ----

def test_both_units_start_the_launcher_and_give_it_time_to_stop():
    for name in ("javis.service", "install.sh"):
        unit = read(name)
        start = re.search(r"^ExecStart=(.*)$", unit, re.M).group(1)
        assert "/server/launch.py --host 127.0.0.1 --port " in start, name
        for line in ("TimeoutStopSec=30", "KillMode=mixed", "KillSignal=SIGTERM", "Restart=always"):
            assert re.search(f"^{line}$", unit, re.M), (name, line)


def test_no_script_starts_python_past_the_launcher():
    for name in ("install.sh", "update.sh", "javis.service"):
        assert not DIRECT.search(code(name)), name


def test_update_has_the_new_program_before_the_merge_and_the_restart():
    script = code("update.sh")
    program = script.index("thinkos_rust_next")
    assert script.index("git fetch") < program < script.index("git merge --ff-only")
    for restart in ('systemctl restart "$SERVICE"', "launchctl kickstart", "thinkos_stop "):
        assert program < script.index(restart), restart
    assert script.index("build javis") < script.index("up -d")


# ---- bin/rust-lib.sh with pretended tools ----

RUST_BINARY = '''
import pathlib
def _path(root): return pathlib.Path(root) / "rust-bin" / "0123456789ab" / "thinkos-server"
def find(root): return _path(root) if _path(root).is_file() else None
def fetch(root):
    pathlib.Path(root, "fetched").touch()
    if not pathlib.Path(root, "online").exists(): return None
    _path(root).parent.mkdir(parents=True); _path(root).touch(); return _path(root)
def tidy(root): pathlib.Path(root, "tidied").touch()
def build_id(root): return "fedcba987654" if pathlib.Path(root, "rust/changed").exists() else "0123456789ab"
'''
CARGO = '''#!/bin/sh
[ "$1" = build ] || { [ -z "$NO_NETWORK" ]; exit; }
echo "cargo $*" >> "$CALLS"
[ ! -e new.rs ] || echo "with new.rs" >> "$CALLS"
echo "toolchain $RUSTUP_TOOLCHAIN, priority $(nice), out of memory $(cat /proc/self/oom_score_adj 2>/dev/null)" >> "$CALLS"
find target/release -name "*ser*" -o -name "*thinkos*" 2>/dev/null | sort > "$CALLS.kept"
sleep "${CARGO_TAKES:-0}"
[ -z "$SOURCE_CHANGES" ] || touch changed
[ -z "$CARGO_SAYS" ] || echo "$CARGO_SAYS" >&2
[ -z "$CARGO_BREAKS" ] || exit 101
mkdir -p target/release
printf '#!/bin/sh\\necho thinkos-server 0123456789ab\\n' > target/release/thinkos-server
chmod +x target/release/thinkos-server
'''
# As rustup 1.26 (Ubuntu 24.04): `toolchain install` without a name is an error.
RUSTUP = '''#!/bin/sh
echo "rustup $*" >> "$CALLS"
case "$1" in
  run) [ -e "$HOME/installed" ];;
  toolchain) [ -z "$OFFLINE" ] || exit 1; case "$3" in [0-9]*) touch "$HOME/installed";; *) echo "<toolchain> was not provided" >&2; exit 1;; esac;;
esac
'''
ROOM = "thinkos_rust_memory_mb() { echo %s; }; thinkos_rust_disk_mb() { echo %s; }; nproc() { echo 4; }\n"


@pytest.fixture
def box(tmp_path):
    root, tools, home = tmp_path / "app folder", tmp_path / "tools", tmp_path / "home"
    for folder in (root / "server", root / "rust", root / ".venv/bin", tools, home):
        folder.mkdir(parents=True)
    (root / "server/rust_binary.py").write_text(RUST_BINARY, encoding="utf-8")
    (root / "rust/rust-toolchain.toml").write_text(read("rust/rust-toolchain.toml"), encoding="utf-8")
    shutil.copy(ROOT / "bin/rust-lib.sh", tools / "rust-lib.sh")
    calls = tmp_path / "calls"
    calls.touch()

    def tool(path, text):
        path.write_text(text, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)

    tool(root / ".venv/bin/python", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    tool(tools / "cargo", CARGO)
    tool(tools / "rustup", RUSTUP)

    def run(script, memory=9000, disk=9000, **env):
        full = {"PATH": f"{tools}:/usr/bin:/bin", "HOME": str(home), "CALLS": str(calls), **env}
        done = subprocess.run(["bash", "-euc", f'. "{tools}/rust-lib.sh"\n{ROOM % (memory, disk)}{script}', "x", str(root)], env=full,
                              capture_output=True, text=True, timeout=60)
        return done.returncode, done.stdout + done.stderr, calls.read_text()

    run.root = root
    return run


@needs_bash
@pytest.mark.parametrize("line, wanted", [
    ("", False), ("THINKOS_SERVER=", False), ("THINKOS_SERVER=python", False), ("#THINKOS_SERVER=rust", False),
    ("THINKOS_SERVER=rust", True), ("THINKOS_SERVER=Rust", True), ('THINKOS_SERVER="rust"  # try it', True), ("export THINKOS_SERVER='rust'", True),
])
def test_who_wants_rust(box, line, wanted):
    (box.root / ".env").write_text(line + "\n", encoding="utf-8")
    assert (box('thinkos_wants_rust "$1"')[0] == 0) is wanted
    assert box('thinkos_wants_rust "$1"', THINKOS_SERVER="rust")[0] == 0
    assert box('thinkos_wants_rust "$1"', THINKOS_SERVER="python")[0] != 0


@needs_bash
def test_a_program_that_is_there_is_not_built_again(box):
    (box.root / "rust-bin/0123456789ab").mkdir(parents=True)
    (box.root / "rust-bin/0123456789ab/thinkos-server").touch()
    status, _, calls = box('thinkos_rust_program "$1"')
    assert (status, calls) == (0, "")
    assert not (box.root / "fetched").exists()


@needs_bash
def test_a_published_program_is_fetched_before_anything_is_built(box):
    (box.root / "online").touch()
    status, _, calls = box('thinkos_rust_program "$1"')
    assert (status, calls) == (0, "")
    assert (box.root / "tidied").exists()


@needs_bash
def test_it_is_built_with_the_toolchain_of_the_repository_and_put_under_its_build_id(box):
    status, out, calls = box('thinkos_rust_program "$1"')
    assert status == 0, out
    channel = tomllib.loads(read("rust/rust-toolchain.toml"))["toolchain"]["channel"]
    assert calls.splitlines() == [
        f"rustup run {channel} cargo --version",
        f"rustup toolchain install {channel} --profile minimal --no-self-update",
        "cargo build --release --locked -p thinkos-server --target-dir target --jobs 4",
        # The variable keeps clippy and rustfmt away, and the server that runs is the last one to suffer.
        f"toolchain {channel}, priority 19, out of memory " + ("1000" if sys.platform == "linux" else "")]
    program = box.root / "rust-bin/0123456789ab/thinkos-server"
    assert os.access(program, os.X_OK)
    assert [p.name for p in program.parent.iterdir()] == ["thinkos-server"]


@needs_bash
def test_a_toolchain_that_is_there_is_not_asked_for_again(box):
    assert box('touch "$HOME/installed"; thinkos_rust_program "$1"')[0] == 0
    assert "toolchain install" not in box("true")[2]


@needs_bash
@pytest.mark.parametrize("memory, jobs", [(1000, 1), (1500, 2), (2800, 4), (64000, 4)])
def test_memory_limits_the_number_of_compilers(box, memory, jobs):
    status, out, calls = box('thinkos_rust_program "$1"', memory=memory)
    assert status == 0, out
    assert f"--jobs {jobs}\n" in calls


@needs_bash
@pytest.mark.parametrize("memory, disk, said", [(999, 9000, "999 MB of memory"), (9000, 1999, "1999 MB of disk")])
def test_with_too_little_room_nothing_is_downloaded_or_compiled(box, memory, disk, said):
    status, out, calls = box('thinkos_rust_program "$1" || echo "went on"', memory=memory, disk=disk)
    assert status == 0 and "went on" in out
    assert said in out and "Không biên dịch Rust" in out
    assert calls == ""


@needs_bash
def test_the_room_of_this_machine_can_be_measured(box):
    status, out, _ = box(f'. "{ROOT}/bin/rust-lib.sh"; echo "$(thinkos_rust_memory_mb) $(thinkos_rust_disk_mb "$1")"')
    assert status == 0 and re.fullmatch(r"[1-9]\d* [1-9]\d*\n", out), out


@needs_bash
@pytest.mark.parametrize("breaks", ["", "1"])
def test_the_program_of_a_commit_is_made_without_touching_the_files_here(box, breaks):
    def git(*args):
        return subprocess.run(["git", "-C", str(box.root), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                              check=True, capture_output=True, text=True).stdout.strip()
    (box.root / ".gitignore").write_text("/rust-bin/\n/rust/target/\n.venv\n*ed\n", encoding="utf-8")
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "old")
    old = git("rev-parse", "HEAD")
    (box.root / "rust/new.rs").write_text("new", encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "new")
    new = git("rev-parse", "HEAD")
    git("reset", "-q", "--hard", old)
    # The compiler has the new source, and ThinkOS still the old one.
    status, out, calls = box(f'thinkos_rust_next "$1" {new} && echo made || echo "went on"', CARGO_BREAKS=breaks)
    assert status == 0, out
    assert ("went on" if breaks else "made") in out
    assert "with new.rs" in calls
    assert not (box.root / "rust/new.rs").exists() and git("status", "--porcelain") == ""
    assert (box.root / "rust-bin/0123456789ab/thinkos-server").exists() is not bool(breaks)
    assert not (box.root / "rust-bin/next").exists()


@needs_bash
def test_a_failed_build_keeps_the_program_from_before_and_does_not_end_the_script(box):
    old = box.root / "rust-bin/ba9876543210/thinkos-server"
    old.parent.mkdir(parents=True)
    old.write_text("old", encoding="utf-8")
    status, out, _ = box('thinkos_rust_program "$1" || echo "went on"', CARGO_BREAKS="1")
    assert status == 0 and "went on" in out
    assert old.read_text() == "old"
    assert [p.name for p in (box.root / "rust-bin").iterdir()] == ["ba9876543210"]


@needs_bash
def test_nothing_that_was_compiled_from_other_source_is_used_again(box):
    """cargo goes by the dates of files, and git archive, a merge or a clock that was set back give any date."""
    release = box.root / "rust/target/release"
    ours = (".fingerprint/thinkos-server-1/dep", "build/thinkos-http/1/out/libthinkos_http.rlib",
            "build/thinkos-server-1/output", "deps/libthinkos_server-1.rlib",
            "deps/thinkos_server-1.d", "thinkos-server", "thinkos-server.d")
    libraries = (".fingerprint/serde-1/dep", "deps/libserde-1.rlib")
    for name in (*ours, *libraries):
        (release / name).parent.mkdir(parents=True, exist_ok=True)
        (release / name).touch()
    status, out, _ = box('thinkos_rust_build "$1"')
    assert status == 0, out
    left = (box.root.parent / "calls.kept").read_text().split()
    assert left == ["target/release/.fingerprint/serde-1", "target/release/deps/libserde-1.rlib"]


@needs_bash
def test_source_that_changes_while_it_is_compiled_gives_no_program(box):
    """An update or a rollback during a build in the background: the parts are then of two versions."""
    status, out, _ = box('thinkos_rust_build "$1"', SOURCE_CHANGES="1")
    assert status == 3 and "source changed" in out and "Mã nguồn" in out, out
    assert not list(box.root.glob("rust-bin/*/*")) and not (box.root / "rust/target/release/thinkos-server").exists()


@needs_bash
@pytest.mark.parametrize("says, status", [
    ("error: could not compile `thinkos-hub` (lib) due to 2 previous errors", 2),
    ("error: could not compile `syn` (lib)\n\nCaused by:\n  process (signal: 9, SIGKILL: kill)", 3),
    ("error: No space left on device (os error 28)\nerror: could not compile `syn` (lib) due to 1 previous error", 3),
    ("collect2: fatal error: ld terminated with signal 9\nerror: could not compile `a` (bin) due to 1 previous error", 3),
    ("error: failed to download from `https://index.crates.io/`", 1),
    ("   Compiling a v1\nerror: failed to download the clock (lib)", 3), ("", 3)])
def test_it_says_whether_the_source_or_the_machine_was_the_reason(box, says, status):
    assert box('thinkos_rust_build "$1"', CARGO_BREAKS="1", CARGO_SAYS=says)[0] == status


@needs_bash
def test_a_build_that_did_not_begin_says_so_too(box):
    assert box('thinkos_rust_build "$1"', memory=10)[0] == 1
    assert box('thinkos_rust_build "$1"', OFFLINE="1")[0] == 1


@needs_bash
def test_without_network_it_says_so_before_it_compiles_and_lets_the_next_one_go(box):
    """cargo itself asks for each library in turn, and holds the lock all that time."""
    status, out, calls = box('thinkos_rust_build "$1"', NO_NETWORK="1")
    assert status == 1 and "Không tải được" in out and "could not be downloaded" in out, out
    assert "cargo build" not in calls
    assert box('THINKOS_RUST_BACKGROUND=1 thinkos_rust_build "$1"')[0] == 0


@needs_bash
def test_two_builds_at_once_compile_once(box):
    status, out, calls = box('thinkos_rust_build "$1" & sleep 0.5; thinkos_rust_build "$1"; wait $!', CARGO_TAKES="2")
    assert status == 0 and "other" in out, out
    assert calls.count("cargo build") == 1


@needs_bash
def test_a_build_in_the_background_takes_one_compiler_and_does_not_wait_for_another(box):
    status, _, calls = box('thinkos_rust_build "$1" & sleep 0.5; code=0; THINKOS_RUST_BACKGROUND=1 thinkos_rust_build "$1" || '
                           'code=$?; [ $code = 1 ]; wait $!', CARGO_TAKES="2")
    assert status == 0 and calls.count("cargo build") == 1
    shutil.rmtree(box.root / "rust-bin")
    assert "--jobs 1\n" in box('THINKOS_RUST_BACKGROUND=1 thinkos_rust_build "$1"')[2]


@needs_bash
def test_everything_runs_as_the_account_that_owns_the_folder(box):
    status, out, _ = box('as_owner() { echo "as the owner"; "$@"; }\nthinkos_rust_program "$1" as_owner')
    assert status == 0, out
    assert out.count("as the owner") >= 2


@needs_bash
def test_the_scripts_are_valid_bash():
    for name in ("install.sh", "update.sh", "bin/rust-lib.sh"):
        assert subprocess.run(["bash", "-n", str(ROOT / name)]).returncode == 0, name


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
