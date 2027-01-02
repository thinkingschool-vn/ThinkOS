"""tools/rust_prebuilt.py writes the list server/rust_binary.py downloads from.

    python tests/run.py rust_prebuilt      (no network)
"""
from _paths import ROOT
import hashlib
import sys

import pytest

sys.path.insert(0, str(ROOT / "tools"))
import rust_prebuilt  # noqa: E402


def files(folder, skip=()):
    for platform in rust_prebuilt.PLATFORMS:
        if platform not in skip:
            (folder / rust_prebuilt.file_name(platform)).write_bytes(platform.encode())
    return folder


def test_every_platform_has_its_address_and_hash(tmp_path):
    made = rust_prebuilt.listing(files(tmp_path), "https://example.test/v/", "0123456789ab")
    assert made["build"] == "0123456789ab"
    assert set(made["files"]) == {"windows-x64", "linux-x64", "linux-arm64", "macos-arm64", "macos-x64"}
    assert made["files"]["windows-x64"] == {"url": "https://example.test/v/thinkos-server-windows-x64.exe",
                                            "sha256": hashlib.sha256(b"windows-x64").hexdigest()}
    assert made["files"]["linux-arm64"]["url"] == "https://example.test/v/thinkos-server-linux-arm64"


def test_a_list_with_a_hole_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="thinkos-server-macos-x64"):
        rust_prebuilt.listing(files(tmp_path, skip=["macos-x64"]), "https://example.test", "0123456789ab")


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
