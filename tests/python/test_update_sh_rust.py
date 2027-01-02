"""update.sh with the Rust server switched on: the new program is made while the files of the old version are still in
place (docs/dev/rust/dot-6-dac-ta.md, section 4).

    python tests/run.py update_sh_rust      (no network; needs a real bash, so not on Windows)

A small install and a small release, both git folders in a temporary place. `github.com` is turned into that place by a
git setting, and cargo, rustup, npm, systemctl and docker are pretended.
"""
from _paths import ROOT
import os
import shutil
import subprocess
import sys
import time

import pytest

pytestmark = pytest.mark.skipif(os.name == "nt", reason="bash on Windows is WSL")

CARGO = '''#!/bin/sh
[ "$1" = build ] || exit 0
echo "compile: source $(cat crates/a/src/main.rs), install $(cat "$INSTALL/VERSION")" >> "$CALLS"
[ -z "$CARGO_BREAKS" ] || exit 101
id="$(cd "$INSTALL" && .venv/bin/python -c "
import sys; sys.path.insert(0, 'server')
import rust_binary; print(rust_binary.build_id('rust-bin/next'))")"
mkdir -p target/release
printf '#!/bin/sh\\necho thinkos-server %s\\n' "$id" > target/release/thinkos-server
chmod +x target/release/thinkos-server
'''
LAUNCH = '''import os, pathlib, rust_binary
root = pathlib.Path(__file__).resolve().parent.parent
with open(os.environ["CALLS"], "a") as out:
    out.write(f"start: {(root / 'VERSION').read_text().strip()}, rust {bool(rust_binary.find(root))}\\n")
'''


@pytest.fixture
def play(tmp_path):
    release, install, tools = tmp_path / "github/some/one.git", tmp_path / "install", tmp_path / "tools"
    calls = tmp_path / "calls"
    env = {"PATH": f"{tools}:/usr/bin:/bin", "HOME": str(tmp_path), "CALLS": str(calls), "INSTALL": str(install),
           "THINKOS_UPDATE_REPO": "some/one", "THINKOS_SERVER": "Rust", "JAVIS_PORT": "1", "GIT_CONFIG_NOSYSTEM": "1"}

    def git(folder, *args):
        return subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True, env=env).stdout

    def put(path, text, mode=0o644):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(mode)

    (tmp_path / ".gitconfig").write_text(
        f'[user]\nname = t\nemail = t@t\n[init]\ndefaultBranch = main\n[url "{tmp_path}/github/"]\n'
        'insteadOf = https://github.com/\n', encoding="utf-8")
    for name in ("update.sh", "bin/rust-lib.sh", "server/rust_binary.py", "rust/rust-toolchain.toml"):
        put(release / name, (ROOT / name).read_text(encoding="utf-8"), 0o755)
    put(release / "bin/stop-lib.sh", "thinkos_stop() { echo stop >> \"$CALLS\"; }\n")
    put(release / "server/launch.py", LAUNCH)
    put(release / "VERSION", "old\n")
    put(release / "rust/crates/a/src/main.rs", "old\n")
    put(release / ".gitignore", ".venv\n/rust-bin/\n/rust/target/\nserver/javis.log\n__pycache__\n")
    git(tmp_path, "init", "-q", str(release))
    git(release, "add", ".")
    git(release, "commit", "-qm", "old")
    git(tmp_path, "clone", "-q", str(release), str(install))
    put(release / "VERSION", "new\n")
    put(release / "rust/crates/a/src/main.rs", "new\n")
    git(release, "commit", "-qam", "new")

    put(install / ".venv/bin/python", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', 0o755)
    put(install / ".venv/bin/pip", '#!/bin/sh\necho "pip: $(cat "$INSTALL/VERSION")" >> "$CALLS"\n', 0o755)
    put(tools / "cargo", CARGO, 0o755)
    for name in ("rustup", "npm"):
        put(tools / name, "#!/bin/sh\n", 0o755)
    for name in ("systemctl", "docker", "launchctl"):
        put(tools / name, "#!/bin/sh\nexit 1\n", 0o755)

    def update(**more):
        done = subprocess.run(["bash", str(install / "update.sh")], env={**env, **more}, capture_output=True, text=True,
                              timeout=120)
        for _ in range(100 if done.returncode == 0 else 0):      # the server is started in the background
            if "start:" in calls.read_text():
                break
            time.sleep(0.1)
        return done, calls.read_text().splitlines()

    calls.touch()
    update.install, update.git = install, git
    return update


def test_it_compiles_the_new_source_beside_the_old_version_and_then_switches(play):
    done, calls = play()
    assert done.returncode == 0, done.stdout + done.stderr
    assert calls == ["compile: source new, install old", "pip: new", "stop", "start: new, rust True"]
    assert play.git(play.install, "status", "--porcelain") == ""
    assert not (play.install / "rust-bin/next").exists()


def test_a_build_that_fails_still_updates_and_starts_python(play):
    done, calls = play(CARGO_BREAKS="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "ThinkOS starts with Python" in done.stdout
    assert calls == ["compile: source new, install old", "pip: new", "stop", "start: new, rust False"]


def test_a_version_that_cannot_be_merged_is_not_compiled(play):
    play.git(play.install, "commit", "-q", "--allow-empty", "-m", "a commit of their own")
    done, calls = play()
    assert done.returncode != 0
    assert calls == []


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
