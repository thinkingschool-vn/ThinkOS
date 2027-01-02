"""The mascot is off on a new install, and stays as it was on an install already in use.

    python tests/run.py pet_default      (no network)

Section 4 of docs/superpowers/specs/2027-01-01-dashboard-huong-b-design.md: the moment the setup wizard is finished for
the first time, the server stores "off". The default in pet.js is still "on", so an install that never chose keeps it.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-pet-new-")
for name in ("JAVIS_ADMIN_PASSWORD", "JAVIS_ADMIN_USER"):
    os.environ.pop(name, None)

from fastapi.testclient import TestClient   # noqa: E402
import config as c          # noqa: E402
import main                 # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)[:300]))
    if not cond:
        _fails.append(name)


here = TestClient(main.app, client=("127.0.0.1", 50000), base_url="http://localhost:7777")


def save(section, data):
    answer = here.post("/settings", data={"section": section, "data": json.dumps(data)}).json()
    assert answer.get("ok"), answer
    return c.read_settings()


def after_first_setup():
    made = here.post("/auth/setup", data={"username": "chu", "password": "chu-may-123", "onboarding": "1"}).json()
    assert made.get("ok"), made
    save("general", {"setup_step": 4})
    return save("general", {"setup_done": True})


def after_second_setup(enabled):
    save("dashboard", {"pet": {"enabled": enabled}})
    raw = c.read_settings()
    raw.update(setup_done=False, setup_step=4)
    c.write_settings(raw)
    return save("general", {"setup_done": True})


def existing_install_after_update(**more):
    raw = c.read_settings()
    raw["dashboard"] = {"graph_enabled": True}
    raw.pop("setup_step", None)
    raw.update(more)
    c.write_settings(raw)
    return save("general", {"workspace_name": "Shop"})


check("new install starts without the mascot", after_first_setup()["dashboard"]["pet"]["enabled"] is False)
check("the owner can switch it on", save("dashboard", {"pet": {"enabled": True}})["dashboard"]["pet"]["enabled"] is True)
check("finishing setup again keeps the owner's choice", after_second_setup(enabled=True)["dashboard"]["pet"]["enabled"] is True)
check("an old install that never chose keeps it", "pet" not in existing_install_after_update(setup_done=True)["dashboard"])
check("... also when it says once more that setup is done", "pet" not in save("general", {"setup_done": True})["dashboard"])
existing_install_after_update(setup_done=False)
check("... and when it dates from before the wizard and never finished one", "pet" not in save("general", {"setup_done": True})["dashboard"])
check("the default of pet.js is still on", "var MAC_DINH = { enabled: true" in (Path(ROOT) / "dashboard" / "pet.js").read_text(encoding="utf-8"))

print()
if _fails:
    print(f"FAILED {len(_fails)}: {_fails}")
    sys.exit(1)
print("ALL PASS")
