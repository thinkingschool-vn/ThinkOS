"""A default ThinkOS install never contacts, updates from or advertises the upstream author's services.

    python tests/run.py no_upstream_contact

ThinkOS is a fork of Javis OS. Two guards:

1. Behaviour: with the default configuration, everything that used to call the upstream (install count, release check,
   Update button, updater, pack store, paid packs, purchase sign-in, star invitation, plan names) runs here with the
   network and git watched. Not one connection may leave the machine and no git command may run.
2. Source: the files that ship and run are scanned for the upstream hosts. What is left is in ALLOWED, each with the
   reason. Adding a line there is a decision, not a fix: first ask whether the address is contacted without a user.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import ast
import asyncio
import fnmatch
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="thinkos-no-upstream-"))
os.environ["JAVIS_STATE_DIR"] = str(_TMP / "state")
os.environ["BRAINS_DIR"] = str(_TMP / "brains")
(_TMP / "state").mkdir()
(_TMP / "brains").mkdir()
# The shipped defaults, not the test runner's safety overrides.
for name in ("THINKOS_UPDATE_REPO", "JAVIS_INSTALL_PING_URL", "JAVIS_RELEASE_FEED_URL", "JAVIS_PLAN_NAMES_URL",
             "JAVIS_IMAGE_SOURCE", "WATCHTOWER_TOKEN"):
    os.environ.pop(name, None)

FAILS = []


def check(name, ok, extra=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  [{str(extra)[:400]}]" if extra and not ok else ""))
    if not ok:
        FAILS.append(name)


# ---- the watch: every address looked up or connected to, every child process started ----
OUTSIDE, CHILDREN = [], []
_LOCAL = ("127.0.0.1", "::1", "localhost", "", None)
_getaddrinfo, _connect, _popen = socket.getaddrinfo, socket.socket.connect, subprocess.Popen


def _watched_lookup(host, *a, **k):
    name = host.decode() if isinstance(host, bytes) else host
    if name not in _LOCAL:
        OUTSIDE.append(name)
        raise socket.gaierror(f"test: {name} refused")
    return _getaddrinfo(host, *a, **k)


def _watched_connect(self, address):
    if isinstance(address, tuple) and address[0] not in _LOCAL:
        OUTSIDE.append(address[0])
        raise OSError(f"test: {address} refused")
    return _connect(self, address)


class _WatchedPopen(_popen):
    def __init__(self, args, *a, **k):
        CHILDREN.append(args if isinstance(args, str) else " ".join(str(x) for x in args))
        super().__init__(args, *a, **k)


socket.getaddrinfo, socket.socket.connect, subprocess.Popen = _watched_lookup, _watched_connect, _WatchedPopen


def quiet(name):
    """Nothing left the machine since the last call, and the store fetcher was asked for our own store's files only."""
    check(f"{name}: no connection leaves the machine", OUTSIDE == [], OUTSIDE)
    check(f"{name}: no store file but our own", all(u.startswith(OUR_STORE) for u in STORE_ASKED), STORE_ASKED)
    OUTSIDE.clear()
    STORE_ASKED.clear()


# ---- the one address a default install does read: the ThinkOS Store. Its fetcher records instead of connecting. ----
import config  # noqa: E402
import packs_fetch  # noqa: E402

OUR_STORE = "https://raw.githubusercontent.com/thinkingschool-vn/thinkos-store/main/"
STORE_ASKED = []


async def _recorded_fetch(url, **_k):
    STORE_ASKED.append(str(url))
    raise packs_fetch.LoiTai("test: not fetched")


packs_fetch._fetch_once = _recorded_fetch

# ---- 1. install count ----
import install_ping  # noqa: E402

check("no counting server is built in and the switch is off", install_ping.url() == "" and not install_ping.enabled())
check("the count is not sent by default", install_ping.poke("start") is False and install_ping.send_now() is False)
config.update_settings({"install_ping": True})
install_ping.forget()
check("nor with the switch on but no address set", install_ping.poke("start") is False and install_ping.send_now() is False)
check("install_id() and app_version() still work for their callers",
      re.fullmatch(r"[0-9a-f]{32}", install_ping.install_id()) and install_ping.install_id() == install_ping.install_id()
      and install_ping.app_version() == (ROOT / "VERSION").read_text(encoding="utf-8").strip())
quiet("install count")

# ---- 2. updates ----
import deploy_info  # noqa: E402
import release_channel  # noqa: E402
import release_feed  # noqa: E402
import updater  # noqa: E402

check("no release channel by default", not release_channel.configured() and release_channel.git_url() == ""
      and release_channel.raw_base() == "" and updater.release_source() == ("", ""))
for bad in ("blogminhquy/javis-os", "BlogMinhQuy/javis-os", "https://git.javisos.com/javis-os.git", "just-a-name",
            "a/b/c", "-x/y", "a/..", "a/b.git", "a/b c", "https://github.com/a/b"):
    os.environ[release_channel.ENV_REPO] = bad
    check(f"refused as a channel: {bad!r}", release_channel.repo() == "" and updater.release_source() == ("", ""))
os.environ[release_channel.ENV_REPO] = "acme/thinkos"
check("one setting names the channel for the check, the updater and the source repository",
      updater.release_source() == ("https://github.com/acme/thinkos.git", "main")
      and release_feed.base_url() == "https://raw.githubusercontent.com/acme/thinkos/main"
      and __import__("self_upgrade").source_repo() == "acme/thinkos")
os.environ["JAVIS_RELEASE_FEED_URL"] = "https://git.javisos.com/javis-os/raw"
check("an upstream address is refused as a release feed too", release_feed.base_url() == "")
del os.environ[release_channel.ENV_REPO], os.environ["JAVIS_RELEASE_FEED_URL"]
for address, want in (("git.javisos.com/javis-os:latest", True), ("ghcr.io/blogminhquy/javis-os", True),
                      ("git@github.com:blogminhquy/javis-os.git", True), ("https://api.javisos.com/x", True),
                      ("https://notjavisos.com/x", False), ("acme/blogminhquy-notes", False), ("", False)):
    check(f"is_upstream({address!r}) is {want}", release_channel.is_upstream(address) is want)

# A clone of the old project carries a release its last check kept on disk. It must not be offered as an update.
release_feed.folder().mkdir(parents=True, exist_ok=True)
(release_feed.folder() / "state.json").write_text(json.dumps(
    {"base": "https://git.javisos.com/javis-os/raw", "version": "99.0.0", "files_for": "99.0.0", "files": {}}), encoding="utf-8")
(release_feed.folder() / "CHANGELOG.md").write_text("## [99.0.0] - 2030-01-01\n### Added\n- upstream\n", encoding="utf-8")
release_feed.forget()
for reason in ("boot", "timer", "manual"):
    check(f"a {reason} release check asks nothing", asyncio.run(release_feed.check(reason, "1.0.0", ["CHANGELOG.md"])) is False)
asyncio.run(asyncio.wait_for(release_feed.run_forever(lambda: "1.0.0", lambda: []), 5))
quiet("release check")

stopped, ran = [], []
updater.stop_server = lambda *a, **k: stopped.append(a)
updater.start_server = lambda *a, **k: stopped.append(a)
updater.run = lambda cmd: ran.append(cmd) or subprocess.CompletedProcess(cmd, 1, "", "")
CHILDREN.clear()
sys.argv = ["updater.py", "--old-sha", "0" * 40, "--old-version", "1.0.0", "--target", "2.0.0"]
check("the updater started by hand refuses", updater.main() == 1)
check("it stops no server, runs no command and starts no child", stopped == [] and ran == [] and CHILDREN == [], (stopped, ran, CHILDREN))
result, safe = updater.merge_release()
check("nor can its merge step run alone", result.returncode == 1 and safe and ran == [])

import main  # noqa: E402
import localefmt  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

VI, EN = "Chưa cấu hình kênh cập nhật", "No update channel configured"
client = TestClient(main.app, base_url="http://127.0.0.1:8080")
before = main._read_update_state()
for lang, words in (("vi", VI), ("en", EN)):
    client.cookies.set("javis_lang", lang)
    for mode in ("native", "windows", "docker"):
        main._deploy_mode = lambda m=mode: m
        CHILDREN.clear()
        v = client.get("/version").json()
        check(f"/version, {mode}, {lang}: says there is no channel and offers no update",
              v["update_channel"] is False and v["can_self_update"] is False and v["update_available"] is False
              and v["latest"] is None and v["self_update_off"] == "no_channel" and words in v["error"], v)
        r = client.post("/update", content='{"accept_packs": true}')
        check(f"POST /update, {mode}, {lang}: refused in words", r.status_code == 409 and r.json()["no_channel"] is True
              and words in r.json()["error"], r.text)
        check(f"POST /update, {mode}, {lang}: no git, no other process, no state written",
              CHILDREN == [] and main._read_update_state() == before, CHILDREN)
listed = client.get("/changelog?refresh=1").json()
check("Check again lists no release from the old upstream copy", "99.0.0" not in json.dumps(listed))
quiet("update endpoints")

for image in ("git.javisos.com/javis-os", "ghcr.io/blogminhquy/javis-os"):
    os.environ["JAVIS_IMAGE_SOURCE"] = image
    check(f"an upstream image is no update source: {image}", deploy_info.image_source() == "")
del os.environ["JAVIS_IMAGE_SOURCE"]
check("no official image is named", deploy_info.OFFICIAL_IMAGE == "")

import full_clone  # noqa: E402

repo = _TMP / "old-clone"
subprocess.run(["git", "init", "-q", str(repo)], check=True)
for remote, url in (("origin", "https://git.javisos.com/javis-os.git"), ("own", "https://example.com/acme/thinkos.git")):
    subprocess.run(["git", "-C", str(repo), "remote", "add", remote, url], check=True)
    subprocess.run(["git", "-C", str(repo), "config", f"remote.{remote}.partialclonefilter", "blob:none"], check=True)
check("the background history download skips an upstream remote", full_clone.filtered_remotes(repo) == ["own"])

# update.sh, with a git that records being called
bash = shutil.which("bash")
if bash and subprocess.run([bash, "-c", "exit 0"], capture_output=True).returncode == 0:
    place = _TMP / "sh"
    (place / "bin").mkdir(parents=True)
    shutil.copy(ROOT / "update.sh", place / "update.sh")
    for tool in ("git", "docker", "npm"):
        (place / "bin" / tool).write_bytes(f"#!/bin/sh\necho {tool} >> called.txt\nexit 1\n".encode())
        os.chmod(place / "bin" / tool, 0o755)
    script = 'export PATH="$PWD/bin:$PATH"; exec bash ./update.sh'
    env = {k: v for k, v in os.environ.items() if k != release_channel.ENV_REPO}
    for label, dotenv in (("no setting", ""), ("an upstream repository", "THINKOS_UPDATE_REPO=blogminhquy/javis-os\n")):
        (place / ".env").write_bytes(dotenv.encode())
        r = subprocess.run([bash, "-c", script], cwd=place, env=env, capture_output=True, text=True, encoding="utf-8")
        check(f"update.sh, {label}: refuses in both languages before any git or docker call", r.returncode == 1
              and VI in r.stdout and EN in r.stdout and not (place / "called.txt").exists(), (r.stdout, r.stderr))
    (place / ".env").write_bytes(b'THINKOS_UPDATE_REPO="acme/thinkos"\r\n')
    r = subprocess.run([bash, "-c", script], cwd=place, env=env, capture_output=True, text=True, encoding="utf-8")
    check("update.sh, a channel in .env: goes on to that repository", "github.com/acme/thinkos" in r.stdout
          and (place / "called.txt").exists(), (r.stdout, r.stderr))
else:
    print("skip update.sh: no working bash here")

# ---- 3. pack store, paid packs, sign-in, locked items, stars ----
import license_signin  # noqa: E402
import locked_slots  # noqa: E402
import pack_updates  # noqa: E402
import packs_store  # noqa: E402
import paid_packs  # noqa: E402
import plan_names  # noqa: E402
import star_nudge  # noqa: E402

SHIPPED_STORE = packs_store.STORE_MAC_DINH
for saved in ("", "https://git.javisos.com/javis-store/raw/index.json",
              "https://raw.githubusercontent.com/blogminhquy/javis-store/main/index.json"):
    config.update_settings({"packs": {"store_url": saved}})
    asyncio.run(packs_store.lay(lam_moi=True))
    check(f"our own store, not the upstream one, with store_url={saved!r}", packs_store.url_kho() == SHIPPED_STORE
          and STORE_ASKED[-1:] == [OUR_STORE + "index.json"] and not release_channel.is_upstream(SHIPPED_STORE), STORE_ASKED)
config.update_settings({"packs": {"store_url": "https://store.example.com/index.json"}})
check("a store the operator sets is used", packs_store.url_kho() == "https://store.example.com/index.json")
config.update_settings({"packs": {"store_url": ""}})
check("the plan names come from the same store", plan_names.url_danh_ba() == SHIPPED_STORE.replace("index.json", "plan-names.json"))
packs_store.STORE_MAC_DINH = ""     # from here on, an install with no store at all
check("without a store the plan name catalog has no address either", plan_names.url_danh_ba() == "" and plan_names.lam_moi() is False)
check("no second home for a store file", packs_fetch.store_alternates("https://git.javisos.com/javis-store/raw/a.zip") == [])
check("nothing is for sale", paid_packs.CATALOG == {} and asyncio.run(paid_packs.merge([], refresh=True)) == []
      and not paid_packs.is_api_url("") and not packs_fetch.is_cloud("") and packs_fetch.cloud_code() == ""
      and packs_store._paid({"product": "x", "buy_url": "https://my.javisos.com/buy"}) == {})
for step in license_signin.ACTIONS:
    check(f"purchase sign-in is off: {step}", asyncio.run(license_signin.call(step, {})) == {"ok": False, "kind": "disabled"})
check("no locked paid item in the menu", locked_slots.locked([], packs=[{"id": "javis.business"}]) == []
      and locked_slots.on_catalog([{"id": "javis.business"}]) == [])
asyncio.run(pack_updates.check())
check("no star invitation, not even when asked by hand", not star_nudge.enabled() and all(
    client.post("/star-nudge/check", json={"reason": r}).json() == {"ok": True, "show": False} for r in star_nudge.LY_DO))
page = client.get("/packs/store?refresh=1").json()
check("the Store page answers without a store", page.get("no_store") is True or page.get("need_password") is True, page)
quiet("pack store, paid packs, stars")
js = (ROOT / "dashboard" / "star-nudge.js").read_text(encoding="utf-8")
check("the dashboard neither draws the star button nor asks the server", 'var REPO = "";' in js
      and re.search(r"function batDau\(\) \{\s+if \(!REPO\) return;", js) and re.search(r"function theUngHo\(\) \{\s+if \(!REPO\) return", js)
      and re.search(r"function moment\(lyDo\) \{\s+if \(!REPO \|\|", js))
check("the dashboard knows no shop", 'const SHOP_HOST = "";' in (ROOT / "dashboard" / "packs.js").read_text(encoding="utf-8"))

# ---- 4. the sources ----
UPSTREAM = re.compile(r"javisos\.com|javisos\\\.com|blogminhquy", re.I)
SCANNED = ("server/*", "dashboard/*", "system/*", "cli/*", "docker/*", "bin/*", "packaging/*", "docker-compose*.yml",
           "Dockerfile", "*.sh", "*.ps1", "*.bat", "*.vbs", "*.command", "javis.service", "env.example",
           "ANNOUNCEMENTS.json", "DEPLOY.md", "DEPLOY.en.md")
TEXT = (".py", ".js", ".mjs", ".html", ".css", ".json", ".yaml", ".yml", ".sh", ".ps1", ".bat", ".vbs", ".command",
        ".toml", ".txt", ".iss", ".service", ".example", ".webmanifest", ".md", "")
# (files, what may be there, why). Docstrings and comments of .py files are not scanned: they contact nobody.
ALLOWED = (
    ("*", r"https://git\.javisos\.com/javis-os/blob/[^\s\"'`<]*",
     "links to the upstream documentation, opened by a click; to be pointed at ThinkOS's own docs"),
    ("system/mcp-catalog.json", r"[^\"\s]*(javisos\.com|blogminhquy)/javis-zalo[^\"\s]*",
     "pinned Zalo CLI, downloaded only for a Zalo connection the user makes"),
    ("server/zalo_*.py", r"https://git\.javisos\.com/javis-zalo/archive/[^\s\"']*", "the same pinned Zalo CLI"),
    ("server/mcp_orphans.py", r"git\\\.javisos\\\.com", "recognises that Zalo CLI in a process list"),
    ("server/source_address.py", r".*", "rewrites addresses inside connections the user already has"),
    ("server/release_channel.py", r"blogminhquy|javisos\.com", "names the upstream in order to refuse it"),
    ("update.sh", r"\^blogminhquy/", "names the upstream in order to refuse it"),
    ("server/discord_bot.py", r"DiscordBot \(https://git\.javisos\.com/javis-os", "User-Agent text, not contacted"),
    ("server/web_watch.py", r"\+https://git\.javisos\.com/javis-os", "User-Agent text, not contacted"),
    ("server/image_gen.py", r"https://javisos\.com", "author text written into PNG files (rebranding work)"),
    ("dashboard/index.html", r'<a class="rf-author" href="https://javisos\.com"', "author credit (rebranding work)"),
    ("dashboard/docs/substack.html", r"@blogminhquy", "example in an input placeholder"),
    ("dashboard/i18n/*.json", r'"(store\.(paid|signin|unchecked)\.[a-z_.]+|settings\.c2pa_desc)": .*',
     "texts of the switched off paid store, never shown, and the PNG author note (rebranding work)"),
    ("cli/pyproject.toml", r"https://git\.javisos\.com/javis-os\b", "package metadata (rebranding work)"),
    ("system/pack-index.json", r".*", "frozen sample catalog, read by a test only"),
)


def python_strings(text):
    """The string constants of a module, docstrings left out, with their line numbers."""
    tree = ast.parse(text)
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body
            and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    return [(n.lineno, n.value) for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


def findings(rel, text):
    rows = python_strings(text) if rel.endswith(".py") else list(enumerate(text.splitlines(), 1))
    out = []
    for number, line in rows:
        for files, pattern, _why in ALLOWED:
            if UPSTREAM.search(line) and fnmatch.fnmatch(rel, files):
                line = re.sub(pattern, "", line)
        if UPSTREAM.search(line):
            out.append(f"{rel}:{number}: {line.strip()[:120]}")
    return out


tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                         capture_output=True).stdout.decode("utf-8").split("\0")
files = [f for f in tracked if f and any(fnmatch.fnmatch(f, p) and ("/" in p or "/" not in f) for p in SCANNED)
         and Path(f).suffix.lower() in TEXT and (ROOT / f).is_file()]
left = []
for f in files:
    try:
        left += findings(f, (ROOT / f).read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError:
        pass
check("the scan sees the runtime files", len(files) > 500 and "server/main.py" in files and "docker-compose.yml" in files, len(files))
check("no upstream address outside the allow list", left == [], "\n".join(left[:20]))
check("the scan would catch one", findings("server/x.py", 'URL = "https://api.javisos.com/x"\n') != []
      and findings("docker-compose.yml", "    image: git.javisos.com/javis-os:latest") != []
      and findings("server/x.py", '"""See https://api.javisos.com."""\n') == [])

print()
if FAILS:
    print(f"FAIL - test_no_upstream_contact: {len(FAILS)}: {FAILS}")
    raise SystemExit(1)
print("OK - test_no_upstream_contact")
