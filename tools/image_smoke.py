"""Start a built ThinkOS image both ways (Python, and Rust in front of it) and check what a server needs from it.

    python tools/image_smoke.py --build thinkos:check      build it from this folder first, with the Rust server
    python tools/image_smoke.py thinkos:check              an image that is there already

For each kind: /health answers, the right program runs as the account without rights, /app cannot be written, `docker
stop` ends it cleanly in time, and a new container on the same volumes has the data. Only its own containers and
volumes are touched, and they are removed at the end. The port is a free one on 127.0.0.1.
"""
from __future__ import annotations

import argparse
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
START_S = 240
STOP_S = 30
VOLUMES = ("/data", "/brains")
MARKS = ("/data/state/image-smoke.txt", "/brains/image-smoke.txt")
PROGRAM = {"python": "main:app", "rust": "/thinkos-server"}


def docker(*args: str, check: bool = True) -> str:
    done = subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and done.returncode:
        raise SystemExit(f"docker {' '.join(args)}: {done.stderr.strip()}")
    return (done.stdout + done.stderr if args[0] == "logs" else done.stdout).strip()


def expect(what: str, good: bool) -> None:
    print(("ok    " if good else "FAIL  ") + what, flush=True)
    if not good:
        raise SystemExit(1)


def start(image: str, name: str, kind: str) -> str:
    docker("run", "-d", "--name", name, "--stop-timeout", str(STOP_S), "-p", "127.0.0.1::7787",
           *(part for i, path in enumerate(VOLUMES) for part in ("-v", f"{name}-{i}:{path}")),
           "-e", f"THINKOS_SERVER={kind}", "-e", "JAVIS_AUTO_INSTALL_CLIS=0", "-e", "JAVIS_INSTALL_PING_URL=",
           "-e", "JAVIS_REQUIRE_SETUP_CODE=1", image)
    return "http://" + docker("port", name, "7787").splitlines()[0]


def wait_health(name: str, url: str) -> float:
    begin = time.monotonic()
    while time.monotonic() - begin < START_S:
        if docker("inspect", "-f", "{{.State.Running}}", name) != "true":
            break
        try:
            with urllib.request.urlopen(url + "/health", timeout=4) as answer:
                if answer.status == 200:
                    return time.monotonic() - begin
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(1)
    print(docker("logs", "--tail", "60", name))
    raise SystemExit(f"{name}: /health did not answer")


def inside(name: str, script: str) -> str:
    return docker("exec", name, "sh", "-c", script, check=False)


def check(image: str, name: str, kind: str) -> None:
    url = start(image, name, kind)
    print(f"ok    {kind}: /health after {wait_health(name, url):.0f} s", flush=True)
    processes = inside(name, "for p in /proc/[0-9]*; do tr '\\0' ' ' < $p/cmdline; echo; done")
    expect(f"{kind}: {PROGRAM[kind]} is running", PROGRAM[kind] in processes)
    expect(f"{kind}: the Rust server runs only when asked for", ("/thinkos-server" in processes) == (kind == "rust"))
    expect(f"{kind}: no process runs as root",
           inside(name, "cat /proc/[0-9]*/status 2>/dev/null | sed -n 's/^Uid:[[:space:]]*//p' | cut -f1,2 | sort -u")
           == "10001\t10001")
    expect(f"{kind}: /app cannot be written",
           inside(name, "touch /app/x /app/server/x /app/rust-bin/x 2>/dev/null; ls /app/x /app/*/x 2>/dev/null") == "")
    inside(name, f"echo kept | tee {' '.join(MARKS)}")
    begin = time.monotonic()
    docker("stop", name)                                        # the time the container was created with
    took = time.monotonic() - begin
    state = docker("inspect", "-f", "{{.State.ExitCode}} {{.State.OOMKilled}}", name)
    expect(f"{kind}: stopped after {took:.1f} s, exit code {state.split()[0]}", took < STOP_S and "137" not in state)
    docker("rm", "-v", name)                                    # -v: volumes without a name only
    wait_health(name, start(image, name, kind))
    expect(f"{kind}: a new container has the data", inside(name, f"cat {' '.join(MARKS)}").split() == ["kept"] * 2)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("image")
    parser.add_argument("--build", action="store_true", help="build IMAGE from this folder first")
    parser.add_argument("--kinds", default="python,rust", help="comma separated (default: %(default)s)")
    parser.add_argument("--prefix", default="thinkos-smoke-", help="of container and volume names")
    args = parser.parse_args()
    if args.build:
        command = ["docker", "build", "--build-arg", "THINKOS_SERVER=rust", "-t", args.image, str(ROOT)]
        if subprocess.run(command).returncode:                  # its output is the log of the build
            raise SystemExit("the image could not be built")
    for kind in args.kinds.split(","):
        name = f"{args.prefix}{kind}-{secrets.token_hex(4)}"
        try:
            check(args.image, name, kind)
        finally:
            docker("rm", "-f", "-v", name, check=False)
            docker("volume", "rm", *(f"{name}-{i}" for i in range(len(VOLUMES))), check=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
