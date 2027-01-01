"""ThinkOS Business: the store of people and teams, and the two guards the core puts around it.

    python tests/run.py business_store
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import contextlib
import importlib
import os
import stat
import sys
import tempfile
import threading
import time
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
check("full level: it really makes and removes accounts", row.get("min_mode") == "full" and row.get("version") == "0.2.0")

module = plugins_host._import_entry(SLUG, "bundled", PDIR / "plugin.py")
store = importlib.import_module(module.__name__ + ".store")
ctx = plugins_host.PluginContext(SLUG, "bundled", PDIR, None)
module.register(ctx)
check("register adds no tool and no hook, and no route is public", not ctx._tools and not ctx._hooks
      and ctx._http and not any(r["public"] or r["no_cookie"] for r in ctx._http))
access.clear_provider(SLUG)    # the answers have their own test, business_provider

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


def put(target, key, value):
    target[key] = value


check("the caller cannot change the snapshot",
      raises(TypeError, lambda: put(snap["people"], "mallory", {})) and raises(TypeError, lambda: put(snap, "rev", 0))
      and s.read()["people"] == {})
check("reading again gives the very same view", s.read() is snap)
kept_ref = {}


def keep_and_add(data):
    kept_ref["data"] = data
    data["people"]["lan"] = {"since": 1.5, "grants": {}, "spend_usd": None}
    return data


returned = s.change(keep_and_add)
returned["people"].clear()
kept_ref["data"]["people"].clear()
check("nor through what change() gave out", list(s.read()["people"]) == ["lan"])


def add_team(data):
    data["teams"]["sales"] = {"managers": ["lan"], "grants": {"channels": ["telegram"]}}
    return data


s.change(add_team)
view = s.read()
team = view["teams"]["sales"]
check("the view is read-only all the way down",
      raises(TypeError, lambda: put(team["grants"], "x", 1)) and team["managers"] == ("lan",)
      and team["grants"]["channels"] == ("telegram",))
data = store.plain(view)
data["teams"]["sales"]["managers"].append("tam")
check("plain() gives data of one's own, for JSON", json.loads(json.dumps(store.plain(view)))["rev"] == view["rev"]
      and s.read()["teams"]["sales"]["managers"] == ("lan",))
seen = []
s.change(lambda d: seen.append(type(d["teams"]["sales"]["managers"])) or d)
check("an edit gets plain, mutable data", seen == [list])

# 4b. What change() returns, what read() gives and what the file holds are one document
dropped = s.change(lambda d: {k: v for k, v in d.items() if k not in ("default_spend_usd", "company_brain")})
on_file = json.loads(path.read_text(encoding="utf-8"))
check("a dropped optional key comes back with its default, everywhere",
      dropped == store.plain(s.read()) == on_file and on_file["default_spend_usd"] == 1.0 and on_file["company_brain"] == "",
      (dropped, on_file))
check("no spending limit is a valid default", s.change(lambda d: {**d, "default_spend_usd": "unlimited"})
      ["default_spend_usd"] == "unlimited" and s.healthy())

# 4c. change() inside an edit would lose a write
for label, inner in (("the same store", s), ("another store on the path", Store(path))):
    before_nested = path.read_bytes()
    check(f"change() inside an edit is refused: {label}",
          raises(RuntimeError, lambda: s.change(lambda d: inner.change(set_brain("inner")) and d))
          and path.read_bytes() == before_nested)
check("and the next change works", s.change(set_brain("after"))["company_brain"] == "after")

# 5. An edit that raises or makes a bad document changes nothing
before = path.read_bytes()


def boom(data):
    data["people"].clear()
    raise RuntimeError("boom")


check("an edit that raises changes nothing", raises(RuntimeError, lambda: s.change(boom)) and path.read_bytes() == before)
def nested(depth):
    value = {}
    for _ in range(depth):
        value = {"x": value}
    return value


def doc(**over):
    return json.dumps({"version": 1, "people": {}, "teams": {}, **over}).encode()


BAD_EDITS = {
    "a negative number": lambda d: {**d, "default_spend_usd": -1},
    "an endless number": lambda d: {**d, "teams": {"t": {"spend_usd": float("inf")}}},
    "not a number": lambda d: {**d, "default_spend_usd": float("nan")},
    "people is a list": lambda d: {**d, "people": []},
    "teams is missing": lambda d: {k: v for k, v in d.items() if k != "teams"},
    "another version": lambda d: {**d, "version": 2},
    "nothing returned": lambda d: None,
    "no default spend": lambda d: {**d, "default_spend_usd": None},
    "a default spend in text": lambda d: {**d, "default_spend_usd": "99"},
    "a default spend of true": lambda d: {**d, "default_spend_usd": True},
    "a company brain that is no text": lambda d: {**d, "company_brain": 5},
    "a person that is no object": lambda d: {**d, "people": {"a": "x"}},
    "a team that is no object": lambda d: {**d, "teams": {"t": None}},
    "an empty person id": lambda d: {**d, "people": {"": {}}},
    "a team id that is no text": lambda d: {**d, "teams": {5: {}}},
    "data nested without end": lambda d: {**d, "people": {"a": nested(5000)}},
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
    "no default spend": doc(default_spend_usd=None),
    "a default spend in text": doc(default_spend_usd="99"),
    "a default spend of true": doc(default_spend_usd=True),
    "a company brain that is no text": doc(company_brain=5),
    "a person that is no object": doc(people={"a": "x"}),
    "a team that is no object": doc(teams={"t": None}),
    "an empty person id": doc(people={"": {}}),
    "an empty team id": doc(teams={"": {}}),
    "a negative rev": doc(rev=-1),
    "a rev of true": doc(rev=True),
    "a version of true": doc(version=True),
    "nested too deep": b'{"version": 1, "teams": {}, "people": {"a": ' + b'{"x": ' * 700 + b"1" + b"}" * 700 + b"}}",
    "nested far too deep": b"[" * 200000 + b"]" * 200000,
}.items():
    path.write_bytes(broken)
    copies_before = [copy_path(n).read_bytes() for n in range(1, 6)]
    check(f"{label}: read raises and it is unhealthy", raises(Unreadable, s.read) and not s.healthy())
    check(f"{label}: a broken file is never written over",
          raises(Unreadable, lambda: s.change(set_brain("z"))) and path.read_bytes() == broken
          and [copy_path(n).read_bytes() for n in range(1, 6)] == copies_before)
path.write_bytes(before)
check("repaired by hand, it reads again", s.healthy() and s.read()["rev"] == json.loads(before)["rev"])

# 7b. A broken file is parsed once, not on every question
path.write_bytes(b"{ broken")
real_parse, parsed = store._parse, []
store._parse = lambda raw: parsed.append(1) or real_parse(raw)
try:
    failures = [raises(Unreadable, s.read) for _ in range(5)]
    check("a broken file is parsed once", all(failures) and not s.healthy() and len(parsed) == 1, len(parsed))
    path.write_bytes(doc())
    check("and again once it changes", s.healthy() and len(parsed) == 2, len(parsed))
finally:
    store._parse = real_parse

path.write_bytes(doc(company_brain="once"))
locked = Store(path)


def cannot_open():
    raise Unreadable("held by another program") from PermissionError()


locked._load = cannot_open
first = raises(Unreadable, locked.read)
del locked._load
check("a file that could not be opened is tried again", first and locked.read()["company_brain"] == "once")

# 7c. A file replaced by one of the same size and the same timestamp is still noticed
path.write_bytes(doc(company_brain="aaaa"))
check("before the swap", s.read()["company_brain"] == "aaaa")
old_stat = path.stat()
other = path.with_name("other")
other.write_bytes(doc(company_brain="bbbb"))
os.utime(other, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
os.replace(other, path)
new_stat = path.stat()
check("same size and timestamp", (new_stat.st_size, new_stat.st_mtime_ns) == (old_stat.st_size, old_stat.st_mtime_ns))
check("a swapped file is read again", s.read()["company_brain"] == "bbbb", (old_stat.st_ino, new_stat.st_ino))


# 8. A failure while writing
def fresh(writes):
    where = Path(tempfile.mkdtemp(prefix="javis-business-crash-"))
    made = Store(where / ".business_people.json")
    for n in range(writes):
        made.change(set_brain(f"v{n + 1}"))
    return made


def revs(made):
    out = []
    for n in range(1, 6):
        copy_n = made.path.with_name(f"{made.path.name}.{n}")
        out.append(json.loads(copy_n.read_text(encoding="utf-8"))["rev"] if copy_n.exists() else None)
    return out


def no_tmp(made):
    return not [p for p in made.path.parent.iterdir() if p.name.endswith(".tmp")]


real_replace = os.replace
attempts = []


def failing(target_name, times=10 ** 9, error=OSError):
    left = [times]

    def replace(src, dst):
        if Path(dst).name == target_name and left[0] > 0:
            left[0] -= 1
            attempts.append(1)
            raise error("held by another program")
        return real_replace(src, dst)
    return replace


def with_replace(replace, fn):
    store.os.replace = replace
    try:
        return fn()
    finally:
        store.os.replace = real_replace


s2 = fresh(8)
check("before the failures", revs(s2) == [7, 6, 5, 4, 3], revs(s2))
results = with_replace(failing(s2.path.name, error=PermissionError),
                       lambda: [raises(PermissionError, lambda: s2.change(set_brain("d"))) for _ in range(6)])
check("a write that keeps failing raises each time", all(results))
check("and leaves the old file", s2.read()["rev"] == 8 and s2.read()["company_brain"] == "v8")
check("six failed writes rotate the copies once at most", revs(s2) == [8, 7, 6, 5, 4], revs(s2))
check("the replace is tried again before giving up", len(attempts) > 6, len(attempts))
check("and no temporary file", no_tmp(s2))
s2.change(set_brain("ok"))
check("then a good write, and still one rotation in all", revs(s2) == [8, 7, 6, 5, 4] and s2.read()["rev"] == 9, revs(s2))
s2.change(set_brain("ok2"))
check("the write after that rotates again", revs(s2) == [9, 8, 7, 6, 5], revs(s2))

attempts.clear()
started = time.monotonic()
with_replace(failing(s2.path.name, times=2, error=PermissionError), lambda: s2.change(set_brain("later")))
check("a file held for a moment is written on a retry",
      s2.read()["company_brain"] == "later" and len(attempts) == 2 and time.monotonic() - started < 1)
attempts.clear()
started = time.monotonic()
with_replace(failing(s2.path.name, error=PermissionError),
             lambda: raises(PermissionError, lambda: s2.change(set_brain("never"))))
check("giving up takes under a second", len(attempts) > 1 and time.monotonic() - started < 1)

if os.name == "nt":
    s3 = fresh(8)
    with open(s3.path, "rb"):
        held = [raises(PermissionError, lambda: s3.change(set_brain("d"))) for _ in range(5)]
    check("a real open handle on Windows: the copies survive",
          all(held) and revs(s3) == [8, 7, 6, 5, 4] and s3.read()["rev"] == 8, (held, revs(s3)))

s4 = fresh(8)
with_replace(failing(s4.path.name + ".2"),
             lambda: [raises(OSError, lambda: s4.change(set_brain("d"))) for _ in range(6)])
check("a copy that cannot be moved costs the oldest copy at most", [r for r in revs(s4) if r] == [7, 6, 5, 4],
      revs(s4))
s4.change(set_brain("ok"))
check("and the copies fill up again", revs(s4) == [8, 7, 6, 5, 4], revs(s4))

s5 = fresh(3)
current = s5.path.read_bytes()
with_replace(failing(s5.path.name + ".1"),
             lambda: check("a copy that cannot be made stops the write",
                           raises(OSError, lambda: s5.change(set_brain("e"))) and s5.path.read_bytes() == current))
check("and leaves no temporary file", no_tmp(s5))

# 9. Two Store objects on one path share one lock
check("one lock per path", Store(s2.path)._lock is s2._lock and Store(folder / "other.json")._lock is not s2._lock)

# 9b. Nobody who reads waits for a write
slow = fresh(3)
entered, go_on = threading.Event(), threading.Event()
real_staged, before_write = store.staged_bytes, slow.read()


@contextlib.contextmanager
def slow_disk(*args, **kw):
    with real_staged(*args, **kw) as tmp:
        entered.set()
        go_on.wait(10)
        yield tmp


def ask_now(fn):
    """What fn gives, and the seconds it took; None when it had to wait for the write."""
    got = []
    t = threading.Thread(target=lambda: got.append(fn()), daemon=True)
    started = time.monotonic()
    t.start()
    t.join(2)
    return (got[0] if got else None), time.monotonic() - started


store.staged_bytes = slow_disk
writer = threading.Thread(target=lambda: slow.change(set_brain("new")))
writer.start()
entered.wait(10)
seen, took = ask_now(slow.read)
check("a read during a write answers at once, from the old document", seen == before_write and took < 1, took)
ask_now(lambda: slow.hold(lambda doc: {**doc, "default_spend_usd": 0.25}))
seen, took = ask_now(slow.read)
check("an edit held during a write is seen at once", seen is not None and seen["default_spend_usd"] == 0.25
      and seen["company_brain"] == before_write["company_brain"] and took < 1, seen)
go_on.set()
writer.join(20)
store.staged_bytes = real_staged
after_write = slow.read()
check("after it: the new document, and the held edit still", after_write["company_brain"] == "new"
      and after_write["default_spend_usd"] == 0.25 and after_write["rev"] == before_write["rev"] + 1, after_write)
check("which the write did not take", json.loads(slow.path.read_bytes())["default_spend_usd"] == 1.0)
slow.change(set_brain("next"))
check("the next one does", json.loads(slow.path.read_bytes())["default_spend_usd"] == 0.25)
mixed, stop = [], threading.Event()


def look():
    while not stop.is_set():
        doc = slow.read()
        if doc["company_brain"] not in ("next", f"n{doc['rev']}"):
            mixed.append(dict(doc))


readers = [threading.Thread(target=look) for _ in range(4)]
for t in readers:
    t.start()
try:
    for _ in range(15):
        slow.change(lambda doc: {**doc, "company_brain": f"n{doc['rev'] + 1}"})
finally:
    stop.set()
    for t in readers:
        t.join()
check("readers see whole documents only", not mixed, mixed[:1])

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
