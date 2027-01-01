"""Shared setup of the ThinkOS Business tests: a throwaway install with the bundled plugin turned on.

    from _paths import ROOT, SERVER    # first, as everywhere
    import _business
    env = _business.boot()

Not a test itself: the underscore keeps the runner from running it.
"""
from _paths import ROOT, SERVER  # noqa: F401
import importlib
import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace

SLUG = "thinkos-business"
PLUGIN_DIR = ROOT / "system" / "plugins" / SLUG
OWNER, OWNER_PASSWORD = "admin", "matkhau-chu-1"
LOCAL = {"Host": "127.0.0.1:7777"}


def part(name: str):
    """One module of the plugin ("grants", "store"...), the very one a registered plugin uses. Registers nothing."""
    import plugins_host
    import sys
    package = f"javis_plugin_bundled_{SLUG.replace('-', '_')}"
    if package not in sys.modules:
        plugins_host._import_entry(SLUG, "bundled", PLUGIN_DIR / "plugin.py")
    return importlib.import_module(f"{package}.{name}")


def turn(on: bool) -> None:
    """Turn the plugin on or off, as the Plugins page does."""
    import plugins_host
    done = plugins_host.set_enabled(SLUG, on)
    assert done.get("ok"), done


def boot(owner: bool = True) -> SimpleNamespace:
    """A new state folder with the plugin turned on in plugins.json, as after a restart: nothing has asked a permission
    question yet, so the plugin is not loaded. `owner`: the owner has a password (accounts can be made only then).

    Gives main, access, accounts, config, `store` (the one the plugin uses), `brains` (the folder of the brains),
    `client(user_id)` (a browser signed in as that account, "" for the owner, None for nobody)."""
    state = Path(tempfile.mkdtemp(prefix="javis-business-"))
    brains = state / "brains"
    brains.mkdir()
    os.environ.update(JAVIS_STATE_DIR=str(state), BRAINS_DIR=str(brains), JAVIS_REQUIRE_LOGIN="1")
    (state / "plugins.json").write_text(json.dumps({"enabled": [SLUG]}), encoding="utf-8")

    import config
    if owner:
        settings = config.read_settings()
        settings["auth"] = {"username": OWNER,
                            **dict(zip(("password_hash", "salt"), config.hash_password(OWNER_PASSWORD)))}
        config.write_settings(settings)

    import access
    import accounts
    import main
    import plugins_host
    from fastapi.testclient import TestClient

    context = plugins_host.PluginContext(SLUG, "bundled", PLUGIN_DIR, None)

    def client(user_id=None):
        browser = TestClient(main.app, headers=LOCAL)
        if user_id is not None:
            browser.cookies.set("javis_session", config.new_session("", "", **({"user": user_id} if user_id else {})))
        return browser

    return SimpleNamespace(main=main, access=access, accounts=accounts, config=config, state=state, brains=brains,
                           store=part("live").of(context).store, client=client)
