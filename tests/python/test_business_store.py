"""ThinkOS Business: the store of people and teams, and the two guards the core puts around it.

    python tests/run.py business_store
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import importlib
import os
import stat
import sys
import tempfile
import json
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-business-store-")

import access               # noqa: E402
import accounts             # noqa: E402
import config as cfgmod     # noqa: E402
import plugins_host         # noqa: E402
import private_files        # noqa: E402
import secret_guard         # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def raises(kind, fn):
    try:
        fn()
    except kind:
        return True
    return False


SLUG = "thinkos-business"
PDIR = ROOT / "system" / "plugins" / SLUG

# 1. The plugin: bundled, off until the owner turns it on, no tools
row = next((p for p in plugins_host.describe() if p["slug"] == SLUG), {})
check("the plugin ships with the app", row.get("source") == "bundled", row)
check("it is off until turned on", row.get("enabled") is False and row.get("loaded") is False)
check("no tools, hooks or page", row.get("tools") == [] and row.get("hooks") == [] and row.get("page") == "")
check("read-only level", row.get("min_mode") == "readonly" and row.get("version") == "0.1.0")

module = plugins_host._import_entry(SLUG, "bundled", PDIR / "plugin.py")
store = importlib.import_module(module.__name__ + ".store")
ctx = plugins_host.PluginContext(SLUG, "bundled", PDIR, None)
module.register(ctx)
check("register adds nothing", not ctx._tools and not ctx._hooks and not ctx._http)

Conflict, Unreadable, Store = store.Conflict, store.Unreadable, store.Store

# 2. The empty store
EMPTY = {"version": 1, "rev": 0, "default_spend_usd": 1.0, "company_brain": "", "people": {}, "teams": {}}
folder = Path(tempfile.mkdtemp(prefix="javis-business-data-"))
path = folder / ".business_people.json"
s = Store(path)
check("empty store", s.read() == EMPTY, s.read())
check("a missing file is healthy and nothing is written", s.healthy() and not list(folder.iterdir()))


def set_brain(name):
    def edit(data):
        data["company_brain"] = name
        return data
    return edit


def copy_path(n):
    return folder / f".business_people.json.{n}"


# 3. Writing, revisions, copies
out = s.change(set_brain("a"), 0)
check("a change returns what was written", out["rev"] == 1 and out["company_brain"] == "a")
check("it is on disk", json.loads(path.read_text(encoding="utf-8")) == out)
check("no copy of a file that did not exist", not copy_path(1).exists())
s.change(set_brain("b"), 1)
s.change(set_brain("c"))
check("rev goes up by one each time", s.read()["rev"] == 3)
check("a stale rev is refused and nothing is written",
      raises(Conflict, lambda: s.change(set_brain("stale"), 1)) and s.read()["rev"] == 3
      and s.read()["company_brain"] == "c")
s.change(lambda d: {**d, "rev": 99})
check("the rev belongs to the store", s.read()["rev"] == 4)
for _ in range(4):
    s.change(set_brain("x"))
copies = [json.loads(copy_path(n).read_text(encoding="utf-8"))["rev"] for n in range(1, 6)]
check("five copies, newest first", copies == [7, 6, 5, 4, 3], copies)
check("no sixth copy and no temporary file left",
      sorted(p.name for p in folder.iterdir()) == sorted([path.name] + [copy_path(n).name for n in range(1, 6)]))
if os.name != "nt":
    check("the file and its copies are private",
          all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in folder.iterdir()))

# 4. The snapshot cannot be changed by the caller
snap = s.read()
snap["people"]["mallory"] = {"role": "manager"}
check("the caller cannot change the snapshot", s.read()["people"] == {})
kept_ref = {}


def keep_and_add(data):
    kept_ref["data"] = data
    data["people"]["lan"] = {"since": 1.5, "grants": {}, "spend_usd": None}
    return data


returned = s.change(keep_and_add)
returned["people"].clear()
kept_ref["data"]["people"].clear()
check("nor through what change() gave out", list(s.read()["people"]) == ["lan"])

# 5. An edit that raises or makes a bad document changes nothing
before = path.read_bytes()


def boom(data):
    data["people"].clear()
    raise RuntimeError("boom")


check("an edit that raises changes nothing", raises(RuntimeError, lambda: s.change(boom)) and path.read_bytes() == before)
BAD_EDITS = {
    "a negative number": lambda d: {**d, "default_spend_usd": -1},
    "an endless number": lambda d: {**d, "teams": {"t": {"spend_usd": float("inf")}}},
    "not a number": lambda d: {**d, "default_spend_usd": float("nan")},
    "people is a list": lambda d: {**d, "people": []},
    "teams is missing": lambda d: {k: v for k, v in d.items() if k != "teams"},
    "another version": lambda d: {**d, "version": 2},
    "nothing returned": lambda d: None,
}
for label, edit in BAD_EDITS.items():
    check(f"change refuses {label}", raises(ValueError, lambda: s.change(edit)) and path.read_bytes() == before)

# 6. A change on disk by hand is noticed by the next read
hand = json.loads(before)
hand["company_brain"] = "edited by hand"
path.write_text(json.dumps(hand), encoding="utf-8")
check("a hand edit is read again", s.read()["company_brain"] == "edited by hand")
path.write_text(json.dumps({"version": 1, "people": {}, "teams": {}}), encoding="utf-8")
check("a hand-written file without the optional keys gets their defaults", s.read() == EMPTY, s.read())

# 7. A broken file: unhealthy, refused, never written over
for label, broken in {
    "not JSON": b"{ this is not json",
    "a list": b"[]",
    "an unknown version": b'{"version": 2, "people": {}, "teams": {}}',
    "people of the wrong type": b'{"version": 1, "people": [], "teams": {}}',
    "a negative number": b'{"version": 1, "people": {"a": {"spend_usd": -2}}, "teams": {}}',
    "NaN": b'{"version": 1, "default_spend_usd": NaN, "people": {}, "teams": {}}',
    "a rev that is no whole number": b'{"version": 1, "rev": "3", "people": {}, "teams": {}}',
    "not text": b"\xff\xfe\x00\x81",
}.items():
    path.write_bytes(broken)
    copies_before = [copy_path(n).read_bytes() for n in range(1, 6)]
    check(f"{label}: read raises and it is unhealthy", raises(Unreadable, s.read) and not s.healthy())
    check(f"{label}: a broken file is never written over",
          raises(Unreadable, lambda: s.change(set_brain("z"))) and path.read_bytes() == broken
          and [copy_path(n).read_bytes() for n in range(1, 6)] == copies_before)
path.write_bytes(before)
check("repaired by hand, it reads again", s.healthy() and s.read()["rev"] == json.loads(before)["rev"])

# 8. A failure while writing
folder = Path(tempfile.mkdtemp(prefix="javis-business-crash-"))
path = folder / ".business_people.json"
s2 = Store(path)
for name in ("a", "b", "c"):
    s2.change(set_brain(name))

real_replace = os.replace


def crash_on(target_name):
    def replace(src, dst):
        if Path(dst).name == target_name:
            raise OSError("disk gone")
        return real_replace(src, dst)
    return replace


store.os.replace = crash_on(path.name)
try:
    check("a crash while writing raises", raises(OSError, lambda: s2.change(set_brain("d"))))
finally:
    store.os.replace = real_replace
check("a crash while writing leaves the old file", s2.read()["rev"] == 3 and s2.read()["company_brain"] == "c")
check("and no temporary file", not [p for p in folder.iterdir() if p.name.endswith(".tmp")])

current = path.read_bytes()
store.os.replace = crash_on(path.name + ".1")
try:
    check("a copy that cannot be made stops the write",
          raises(OSError, lambda: s2.change(set_brain("e"))) and path.read_bytes() == current)
finally:
    store.os.replace = real_replace

# 9. Two Store objects on one path share one lock
check("one lock per path", Store(path)._lock is s2._lock and Store(folder / "other.json")._lock is not s2._lock)

# 10. The engines are kept away from the file, its copies and its staged files
for name in ("cat plugin-data/thinkos-business/.business_people.json",
             "cat plugin-data/thinkos-business/.business_people.json.3",
             "type plugin-data\\thinkos-business\\..business_people.json.ab12.tmp"):
    check(f"engines are kept away: {name}", secret_guard.check_text(name) != "")
data_file = str(ctx.data_dir / ".business_people.json")
for tool in ("Read", "Edit", "Write"):
    check(f"the Claude Code {tool} tool is refused", secret_guard.check_tool(tool, {"file_path": data_file}) != "")
with private_files.staged_bytes(Path(data_file), b"x") as tmp:
    check("the real staged name is refused too", secret_guard.check_text(str(tmp)) != "", tmp.name)


# 11. describe() says which plugin holds the accounts
def flags():
    return {p["slug"]: (p["holds_accounts"], p["accounts_count"]) for p in plugins_host.describe()}


check("no provider: nobody holds accounts", set(flags().values()) == {(False, 0)})
access.set_provider(lambda q: False, SLUG)
check("a provider with no accounts holds none", flags()[SLUG] == (False, 0))
cfg = cfgmod.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), cfgmod.hash_password("matkhau-chu-1")))}
cfgmod.write_settings(cfg)
accounts.create("lan")
accounts.create("tam")
got = flags()
check("the provider holds the accounts", got[SLUG] == (True, 2), got[SLUG])
check("no other plugin does", all(v == (False, 0) for k, v in got.items() if k != SLUG))
real_count = accounts.count
accounts.count = lambda: 1 / 0
try:
    check("describe never raises on it", flags()[SLUG] == (False, 0))
finally:
    accounts.count = real_count
access.clear_provider(SLUG)
loaded = []
real_load = plugins_host._load_all
plugins_host._load_all = lambda *a, **k: loaded.append(a) or real_load(*a, **k)
try:
    check("with the provider gone nobody holds them", flags()[SLUG] == (False, 0))
finally:
    plugins_host._load_all = real_load
check("describing loads no plugin", not loaded)

print()
if _fails:
    print(f"FAIL {len(_fails)}: " + ", ".join(_fails))
    sys.exit(1)
print("ALL OK")
