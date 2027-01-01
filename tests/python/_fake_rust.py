"""A stand-in for thinkos-server and a small install around it, for the tests of the launcher.

The stand-in is a program that the system starts by itself, as it does the real one: a script on Linux and macOS, an .exe
made of the script launcher that comes with Python on Windows."""
import io
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path

from _paths import SERVER

EXE = ".exe" if os.name == "nt" else ""

_SCRIPT = """
import json, os, sys, time
build, seen, code, pause = {build!r}, {seen!r}, {code!r}, {pause!r}
if sys.argv[1:] == ["--version"]:
    time.sleep(pause)
    if build is None:
        sys.exit("unknown argument --version")
    print("thinkos-server " + build)
    sys.exit(0)
with open(seen + ".starts", "a") as out:
    out.write("x")
with open(seen, "w", encoding="utf-8") as out:
    json.dump({{"kind": "rust", "argv": sys.argv[1:], "cwd": os.getcwd(), "env": dict(os.environ)}}, out)
sys.exit(code)
"""

# What `python server/main.py` and `python -m uvicorn` find in the small install.
_PYTHON = """
import json, os, sys
with open({seen!r}, "w", encoding="utf-8") as out:
    json.dump({{"kind": "python", "argv": sys.orig_argv[1:], "cwd": os.getcwd(), "env": dict(os.environ)}}, out)
sys.exit({code!r})
"""


def program(seen, build, code=0, pause=0) -> bytes:
    """The bytes of a server that says `build` for --version (None: it does not know --version)."""
    script = _SCRIPT.format(build=build, seen=str(seen), code=code, pause=pause)
    if os.name != "nt":
        return f"#!{sys.executable}\n{script}".encode("utf-8")
    import ensurepip
    wheel = next((Path(ensurepip.__file__).parent / "_bundled").glob("pip-*.whl"))
    with zipfile.ZipFile(wheel) as pip:
        launcher = pip.read("pip/_vendor/distlib/t64.exe")
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        archive.writestr("__main__.py", script)
    return launcher + f'#!"{sys.executable}"\n'.encode("utf-8") + packed.getvalue()


def put(path: Path, content: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    path.chmod(0o755)
    return path


class Install:
    """A folder with the launcher, a little Rust source and a fake main.py."""

    def __init__(self, root: Path, python_code=0):
        self.root, self.seen = root, root / "seen.json"
        server = root / "server"
        server.mkdir(parents=True)
        for name in ("launch.py", "rust_binary.py", "state_folder.py", "env_file.py"):
            shutil.copy(SERVER / name, server / name)
        for name in ("main.py", "uvicorn.py"):
            (server / name).write_text(_PYTHON.format(seen=str(self.seen), code=python_code), "utf-8")
        for name in ("Cargo.toml", "Cargo.lock", "rust-toolchain.toml", "crates/a/Cargo.toml", "crates/a/src/main.rs"):
            put(root / "rust" / name, f"# {name}\n".encode())

    def binary(self, build: str) -> Path:
        return self.root / "rust-bin" / build / f"thinkos-server{EXE}"

    def prebuilt(self, build: str, files: dict) -> None:
        (self.root / "rust" / "prebuilt.json").write_text(json.dumps({"build": build, "files": files}), "utf-8")

    def rust_starts(self) -> int:
        note = Path(f"{self.seen}.starts")
        return len(note.read_text()) if note.exists() else 0

    def started(self) -> dict:
        return json.loads(self.seen.read_text("utf-8"))
