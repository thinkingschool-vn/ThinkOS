# The Rust server of one ThinkOS folder. Sourced by install.sh and update.sh. Bash 3.2, the one of macOS.
#
#   thinkos_wants_rust ROOT               true when THINKOS_SERVER=rust, in the environment or else in .env
#   thinkos_rust_ready ROOT [AS...]       the program for this source is here, or could be downloaded
#   thinkos_rust_jobs ROOT [AS...]        how many compilers at once; says why and returns 1 when there is too little room
#   thinkos_rust_build ROOT [AS...]       compiles it; the program from before stays until the new one is complete
#   thinkos_rust_program ROOT [AS...]     ready, or else build
#   thinkos_rust_next ROOT COMMIT [AS...] the program of a commit that git has and that is not merged yet. ROOT keeps its
#                                         own files, apart from the new program in rust-bin/
#
# These keep this program and the one before it, and remove older ones.
#
# AS... is a command that runs the rest of its line as the account that owns the folder. Every function fails when it
# has nothing, and the caller goes on: without a fitting program server/launch.py starts Python.

THINKOS_RUST_MIN_MEMORY_MB=1000     # one compiler alone needs almost 600 MB, and a server may be running beside it
THINKOS_RUST_JOB_MB=700
THINKOS_RUST_MIN_DISK_MB=2000       # toolchain, libraries and output take about 1300 MB

thinkos_wants_rust() {
  # As server/launch.py decides it, with the library the server reads .env with.
  "$1/.venv/bin/python" -c '
import os, sys, dotenv
name = "THINKOS_SERVER"
value = os.environ.get(name, "").strip() or (dotenv.dotenv_values(sys.argv[1]).get(name) or "").strip()
sys.exit(0 if value.lower() == "rust" else 1)' "$1/.env" 2>/dev/null
}

# CODE ROOT AS...: runs CODE in Python with rust_binary loaded and `root` set.
thinkos_rust_python() {
  local code="$1" root="$2"
  shift 2
  "$@" env PYTHONDONTWRITEBYTECODE=1 "$root/.venv/bin/python" -c "
import pathlib, sys
root = pathlib.Path(sys.argv[1])
sys.path.insert(0, str(root / 'server'))
import rust_binary
$code" "$root"
}

thinkos_rust_ready() {
  thinkos_rust_python '
if not (rust_binary.find(root) or rust_binary.fetch(root)): sys.exit(1)
rust_binary.tidy(root)' "$@"
}

# Free memory and swap in MB, and not more than a container may still take. macOS makes room by itself, so there it is
# what the machine has.
thinkos_rust_memory_mb() {
  if [ ! -r /proc/meminfo ]; then
    echo $(( $(sysctl -n hw.memsize) / 1048576 ))
    return
  fi
  local free left
  free="$(awk '/^(MemAvailable|SwapFree):/ { kb += $2 } END { print int(kb / 1024) }' /proc/meminfo)"
  left="$(cd /sys/fs/cgroup 2>/dev/null && awk '
    FILENAME == "memory.max" { max = $1 }
    FILENAME == "memory.current" { used = $1 }
    $1 == "inactive_file" { used -= $2 }
    END { if (max ~ /^[0-9]+$/) print int((max - used) / 1048576) }' memory.max memory.current memory.stat 2>/dev/null)" || true
  if [ -n "$left" ] && [ "$left" -lt "$free" ]; then echo "$left"; else echo "$free"; fi
}

# Free space in MB where the output goes and where rustup and cargo keep their files, the smaller of the two.
thinkos_rust_disk_mb() {
  local root="$1"
  shift
  "$@" env sh -c 'df -Pk "$1" "$HOME"' sh "$root" 2>/dev/null \
    | awk 'NR > 1 && (least == "" || $4 < least) { least = $4 } END { print int(least / 1024) }'
}

thinkos_rust_jobs() {
  local memory disk cores jobs
  memory="$(thinkos_rust_memory_mb)"
  disk="$(thinkos_rust_disk_mb "$@")"
  if [ "${memory:-0}" -lt "$THINKOS_RUST_MIN_MEMORY_MB" ]; then
    echo "[!] Không biên dịch Rust: còn trống ${memory:-0} MB bộ nhớ (gồm swap), cần ít nhất $THINKOS_RUST_MIN_MEMORY_MB MB. Thêm swap hoặc RAM rồi chạy lại." >&2
    echo "[!] Rust is not compiled: ${memory:-0} MB of memory and swap are free, at least $THINKOS_RUST_MIN_MEMORY_MB MB are needed. Add swap or memory, then run again." >&2
    return 1
  fi
  if [ "${disk:-0}" -lt "$THINKOS_RUST_MIN_DISK_MB" ]; then
    echo "[!] Không biên dịch Rust: ổ đĩa còn trống ${disk:-0} MB, cần ít nhất $THINKOS_RUST_MIN_DISK_MB MB." >&2
    echo "[!] Rust is not compiled: ${disk:-0} MB of disk are free, at least $THINKOS_RUST_MIN_DISK_MB MB are needed." >&2
    return 1
  fi
  cores="$(nproc 2>/dev/null || getconf _NPROCESSORS_ONLN 2>/dev/null || echo 1)"
  jobs=$(( memory / THINKOS_RUST_JOB_MB ))
  if [ "$jobs" -gt "$cores" ]; then jobs="$cores"; fi
  if [ "$jobs" -lt 1 ]; then jobs=1; fi
  echo "$jobs"
}

# LOCK COMMAND...: becomes COMMAND, which holds LOCK until it and all it started have ended.
THINKOS_RUST_ALONE='
import fcntl, os, sys
os.makedirs(os.path.dirname(sys.argv[1]), exist_ok=True)
lock = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o644)
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    if os.environ.get("THINKOS_RUST_BACKGROUND"):
        sys.exit(1)
    print("==> Đang chờ một lượt biên dịch Rust khác xong... / Waiting for the other Rust build to end...", flush=True)
    fcntl.flock(lock, fcntl.LOCK_EX)
except OSError:
    pass    # a disk without locks
os.set_inheritable(lock, True)
os.execvp(sys.argv[2], sys.argv[2:])'

# Returns 2 when the source does not compile, 3 when something else ended a build that had begun, and 1 when none began.
# With THINKOS_RUST_BACKGROUND=1 it takes one compiler, and begins none while another build runs.
thinkos_rust_build() {
  local root="$1" jobs
  jobs="$(thinkos_rust_jobs "$@")" || return 1
  if [ -n "${THINKOS_RUST_BACKGROUND:-}" ]; then jobs=1; fi
  shift
  "$@" env nice -n 19 "$root/.venv/bin/python" -c "$THINKOS_RUST_ALONE" "$root/rust/target/thinkos-build.lock" \
    bash -c '. "$1"; thinkos_rust_compile "$2" "$3"' thinkos-rust-build "${BASH_SOURCE[0]}" "$root" "$jobs"
}

# ROOT JOBS: the work of thinkos_rust_build, in a bash of its own, as the owner of the folder and with nobody beside it.
thinkos_rust_compile() {
  set -eo pipefail
  local root="$1" jobs="$2" version build said log=target/thinkos-build.log
  THINKOS_RUST_RESULT=1
  trap 'exit "$THINKOS_RUST_RESULT"' EXIT
  # The server that runs goes first: when memory runs out all the same the kernel ends this.
  { echo 1000 > /proc/self/oom_score_adj; } 2>/dev/null || true
  if thinkos_rust_python 'sys.exit(not rust_binary.find(root))' "$root"; then     # by the build it waited for
    THINKOS_RUST_RESULT=0
    exit
  fi
  export PATH="$HOME/.cargo/bin:$PATH"
  cd "$root/rust"
  version="$(sed -n "s/^channel = \"\([0-9.]*\)\"$/\1/p" rust-toolchain.toml)"
  [ -n "$version" ]
  if ! command -v rustup >/dev/null 2>&1; then
    curl --proto "=https" --tlsv1.2 -fsSL https://sh.rustup.rs \
      | sh -s -- -y --profile minimal --default-toolchain none --no-modify-path
  fi
  # Named by this variable, the toolchain comes without the extra parts that rust-toolchain.toml lists for developers.
  export RUSTUP_TOOLCHAIN="$version"
  # By name: rustup before 1.28 needs it.
  rustup run "$version" cargo --version >/dev/null 2>&1 \
    || rustup toolchain install "$version" --profile minimal --no-self-update || { thinkos_rust_no_download; exit; }
  thinkos_rust_network || { thinkos_rust_no_download; exit; }
  build="$(thinkos_rust_source "$root")"
  [ -n "$build" ]

  THINKOS_RUST_RESULT=3
  # cargo takes a part as up to date by the dates of files, and those say nothing about source from git archive, after a
  # merge or when the clock was set back. So every part of ThinkOS is compiled anew. The libraries stay: cargo knows
  # them by version.
  mkdir -p target/release
  find target/release -depth \( -name "thinkos*" -o -name "libthinkos*" \) -exec rm -rf {} +
  if ! LC_ALL=C cargo build --release --locked -p thinkos-server --target-dir target --jobs "$jobs" 2>&1 | tee "$log"; then
    if [ "$(thinkos_rust_source "$root")" = "$build" ] && grep -q "could not compile .* due to" "$log" \
        && ! grep -Eqi "signal:? [0-9]|no space left|out of memory|cannot allocate|linker .* not found" "$log"; then
      THINKOS_RUST_RESULT=2
    elif ! grep -q "Compiling " "$log" && grep -Eq "failed to download|spurious network error|download of" "$log"; then
      THINKOS_RUST_RESULT=1
      thinkos_rust_no_download
    fi
    exit
  fi
  if [ "$(thinkos_rust_source "$root")" != "$build" ]; then
    rm -f target/release/thinkos-server
    echo "[!] Mã nguồn đã đổi trong lúc biên dịch nên không dùng chương trình vừa dựng." >&2
    echo "[!] The source changed while it was compiled, so the program is not used." >&2
    exit
  fi
  said="$(target/release/thinkos-server --version)"
  if [ "$said" != "thinkos-server $build" ]; then
    echo "the program that was built does not fit this source ($said, not $build)" >&2
    exit
  fi
  mkdir -p "../rust-bin/$build"
  cp target/release/thinkos-server "../rust-bin/$build/new"
  chmod 755 "../rust-bin/$build/new"
  mv -f "../rust-bin/$build/new" "../rust-bin/$build/thinkos-server"
  thinkos_rust_python 'rust_binary.tidy(root)' "$root"
  THINKOS_RUST_RESULT=0
}

# What a build needs from the network is here or can be had. cargo asks for each missing library in turn and tries each
# several times, so without network it would go on for very long. First it is asked for one.
thinkos_rust_network() {
  local host
  host="$(cargo -vV | sed -n 's/^host: //p')"
  cargo fetch --locked --offline --target "$host" >/dev/null 2>&1 && return 0
  ( cd / && CARGO_NET_RETRY=2 CARGO_HTTP_TIMEOUT=20 cargo info serde ) >/dev/null 2>&1
}

thinkos_rust_no_download() {
  echo "[!] Không tải được bộ biên dịch hoặc thư viện Rust nên chưa biên dịch. Hãy kiểm tra mạng." >&2
  echo "[!] The Rust compiler or its libraries could not be downloaded, so nothing was compiled. Check the network." >&2
}

# ROOT: the build id of the source that is there now.
thinkos_rust_source() { thinkos_rust_python 'print(rust_binary.build_id(root))' "$1"; }

thinkos_rust_program() {
  thinkos_rust_ready "$@" || thinkos_rust_build "$@"
}

thinkos_rust_next() {
  local root="$1" commit="$2" next="$1/rust-bin/next" status=0
  shift 2
  # A folder with only the source of that commit. The links lead to the Python, the programs and the cargo output of ROOT.
  "$@" env bash -c '
    set -eo pipefail
    cd "$1"
    rm -rf rust-bin/next
    mkdir -p rust/target rust-bin/next
    git archive "$2" rust server/rust_binary.py | tar -xf - -C rust-bin/next
    ln -s ../../.venv rust-bin/next/.venv
    ln -s .. rust-bin/next/rust-bin
    ln -s ../../../rust/target rust-bin/next/rust/target
  ' thinkos-rust-next "$root" "$commit" && thinkos_rust_program "$next" "$@" || status=1
  "$@" rm -rf "$next"
  return "$status"
}
