"""The compose files build ThinkOS on the machine that runs it and never pull an image for it.

    python tests/run.py compose_builds_locally

Replaces test_watchtower_image.py: ThinkOS ships no Watchtower, because there is no published image to pull. A
Watchtower beside an image named like the upstream one would replace ThinkOS with upstream code.
"""
from _paths import ROOT  # noqa: E402,F401
import sys

import yaml

FAIL = []


def check(label, ok, extra=""):
    print(("PASS" if ok else "FAIL") + ": " + label + (f"  [{extra}]" if extra and not ok else ""))
    if not ok:
        FAIL.append(label)


NEVER_PULLS = {"docker-compose.yml": "never", "docker-compose.build.yml": "never",
               "docker-compose.hostinger.yml": "build"}
for name, policy in NEVER_PULLS.items():
    services = yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))["services"]
    app = services["javis"]
    check(f"{name}: the app image is built", bool((app.get("build") or {}).get("context")), app.get("build"))
    check(f"{name}: the app image has a local name", app["image"] == "thinkos:local", app["image"])
    check(f"{name}: pull_policy never asks a registry for it", app.get("pull_policy") == policy, app.get("pull_policy"))
    check(f"{name}: no Watchtower in any service",
          not any("watchtower" in s or "watchtower" in str(c.get("image")) for s, c in services.items()))
    check(f"{name}: no WATCHTOWER_TOKEN, so the app does not look for one",
          "WATCHTOWER_TOKEN" not in (app.get("environment") or {}))

if FAIL:
    print("\nFAILED:", ", ".join(FAIL))
    sys.exit(1)
print("\nOK - test_compose_builds_locally")
