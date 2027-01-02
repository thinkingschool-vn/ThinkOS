"""Write the list of published Rust servers, rust/prebuilt.json, from the files of one build.

    python tools/rust_prebuilt.py FOLDER BASE_URL > rust/prebuilt.json

FOLDER holds thinkos-server-<platform> for every platform (.exe on Windows); BASE_URL is where they can be downloaded
once the release is public. Run by .github/workflows/rust-binaries.yml; the list is then committed by hand.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLATFORMS = ("windows-x64", "linux-x64", "linux-arm64", "macos-arm64", "macos-x64")


def file_name(platform: str) -> str:
    return f"thinkos-server-{platform}" + (".exe" if platform.startswith("windows") else "")


def listing(folder: Path, base_url: str, build: str) -> dict:
    """Every platform or none: a list with a hole would leave those machines without a program unnoticed."""
    missing = [file_name(p) for p in PLATFORMS if not (folder / file_name(p)).is_file()]
    if missing:
        raise SystemExit("missing: " + ", ".join(missing))
    return {"build": build, "files": {
        platform: {"url": f"{base_url.rstrip('/')}/{file_name(platform)}",
                   "sha256": hashlib.sha256((folder / file_name(platform)).read_bytes()).hexdigest()}
        for platform in PLATFORMS}}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    sys.path.insert(0, str(ROOT / "server"))
    import rust_binary
    print(json.dumps(listing(Path(argv[0]), argv[1], rust_binary.build_id(ROOT)), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
