"""Compares thinkos-brain with the Python functions it replaces, on generated hard cases.

    cargo build --release -p thinkos-brain --example brain_probe
    python rust/crates/thinkos-brain/parity/compare.py --probe <brain_probe> [--sample <brain folder>]

The Python side is the code of `server/`, called directly: `graph_builder.py` is imported,
`files_search` is cut out of `server/main.py` so that the server itself is never started.
Everything is written to a temporary folder. Exit code 1 on any difference.
"""
import argparse
import ast
import asyncio
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

SERVER = Path(__file__).resolve().parents[4] / "server"
WINDOWS = os.name == "nt"
# One loop for all cases: a new one each time opens a loopback socket pair on Windows.
LOOP = asyncio.new_event_loop()


class Probe:
    def __init__(self, path):
        self.process = subprocess.Popen([str(Path(path).resolve())], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def ask(self, **request):
        self.process.stdin.write(json.dumps(request).encode() + b"\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise SystemExit("the probe stopped")
        return json.loads(line)

    def close(self):
        self.process.stdin.close()
        self.process.wait()


class Tally:
    def __init__(self):
        self.cases, self.left, self.differences = {}, {}, []

    def check(self, kind, label, want, got):
        self.cases[kind] = self.cases.get(kind, 0) + 1
        if want != got:
            self.differences.append((kind, label, want, got))

    def leave(self, kind, reason):
        key = f"{kind}: {reason}"
        self.left[key] = self.left.get(key, 0) + 1


def compact(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def load_search():
    """`files_search` and what it calls, compiled from main.py without importing it."""
    source = (SERVER / "main.py").read_text(encoding="utf-8")
    wanted = {"files_search", "_fold_accents", "_files_rel", "_TEXT_EXTS"}
    body = []
    for node in ast.parse(source).body:
        names = [t.id for t in getattr(node, "targets", []) if isinstance(t, ast.Name)]
        if getattr(node, "name", None) in wanted or wanted.intersection(names):
            if hasattr(node, "decorator_list"):
                node.decorator_list = []
            body.append(node)
    assert len(body) == len(wanted), "server/main.py changed: files_search was not found"
    import thinkos_plans
    from starlette.requests import Request
    space = {"os": os, "Path": Path, "Query": lambda value=None, **_: value, "Request": Request,
             "thinkos_plans": thinkos_plans}
    exec(compile(ast.Module(body=body, type_ignores=[]), "main.py", "exec"), space)
    return space


def python_search(space, plan):
    space["_files_root"] = lambda _brain: Path(plan["ceiling"])
    space["_brain_root"] = lambda _brain: plan["root"]
    return compact(LOOP.run_until_complete(space["files_search"](
        brain="brain", q=plan["q"], limit=plan["limit"], mode=plan["mode"],
        include_dirs=plan["include_dirs"], only_dirs=plan["only_dirs"])))


# ---------------------------------------------------------------- text rules

WIKI_TOKENS = ["[[", "]]", "[", "]", "|", "#", "/", "\n", "`", "``", "```", "~~~", "~", " ", "\t",
               "a", "B", "Đ", "İ", "Σ", "é", "note", "\x1f", "\x1c", "\u3000", "\u00a0", "\ufeff", "."]
SIGMA_TOKENS = ["Σ", "σ", "ς", "A", "a", " ", ".", "'", ":", "\u0301", "\u00ad", "1", "-", "_",
                "İ", "ǅ", "ʰ", "\u0345", "Ⓐ", "ﬁ", "^", "`", "\u2019", "\u200d"]
NAME_TOKENS = [".", "..", "a", "B", "md", "MD", "env", " ", "-", "_", "0", "7", "\u0663", "\uff19", "²",
               "Ⅷ", "\u00a0", "\x1d", "Wiki", "đ"]


def soup(rng, tokens, longest):
    return "".join(rng.choice(tokens) for _ in range(rng.randrange(longest)))


def python_text(space):
    import re
    from graph_builder import doc_wikilink
    return {
        "lower": str.lower,
        "fold": space["_fold_accents"],
        "strip": str.strip,
        "split": lambda s: "\n".join(s.split()),
        "decimal": lambda s: "".join(re.findall(r"\d", s)),
        "suffix": lambda s: Path("x/" + s).suffix if s not in ("", ".", "..") else None,
        "links": lambda s: "\0".join(dict.fromkeys(doc_wikilink(s))),
        "category": lambda s: re.sub(r"^\d+\s*[-_.]\s*", "", s).strip(),
    }


def compare_texts(probe, tally, rng, space):
    every = [chr(c) for c in range(0x110000) if not 0xD800 <= c <= 0xDFFF]
    groups = {
        "lower": every + [form.format(c) for form in ("{}Σ", "AΣ{}", "AΣ{}b") for c in every]
        + [soup(rng, SIGMA_TOKENS, 9) for _ in range(20000)],
        "fold": every + [soup(rng, SIGMA_TOKENS, 9) for _ in range(5000)],
        "strip": [c + "a" + c for c in every],
        "split": ["a" + c + "b" for c in every],
        "decimal": every,
        "suffix": [s for s in (soup(rng, NAME_TOKENS, 6) for _ in range(4000)) if s not in ("", ".", "..")],
        "links": [soup(rng, WIKI_TOKENS, 40) for _ in range(30000)],
        "category": [soup(rng, NAME_TOKENS, 8) for _ in range(10000)],
    }
    functions = python_text(space)
    for name, items in groups.items():
        for start in range(0, len(items), 5000):
            chunk = items[start:start + 5000]
            results = probe.ask(op="text", name=name, items=chunk)["results"]
            for item, got in zip(chunk, results):
                if got is None:
                    tally.leave(name, "characters newer than Unicode 15")
                else:
                    tally.check(f"text {name}", ascii(item), functions[name](item), got)
    pieces = [b"a", b"\r", b"\n", b"\xc3\xa9", b"\xff", b"\xc3", b"\xed\xa0\x80", b"\xf0\x9f\x98\x80",
              b"\xf0\x9f", b"\x80", b"\xef\xbb\xbf", b"\xc0\xaf", b"\xf4\x90\x80\x80"]
    for _ in range(3000):
        raw = b"".join(rng.choice(pieces) for _ in range(rng.randrange(12)))
        for errors in ("ignore", "replace"):
            want = raw.decode("utf-8", errors).replace("\r\n", "\n").replace("\r", "\n")
            got = probe.ask(op="decode", bytes=list(raw), ignore=errors == "ignore")["body"]
            tally.check("text decode", raw, want, got)


# ---------------------------------------------------------------- corpora

WORDS = ["bảng", "giá", "Bảng", "Đỏ", "đo", "dich", "vụ", "İstanbul", "ΟΔΟΣ", "straße", "note", "Note",
         "a", "A", "x y", "  ", "😀", "ﬁle", "e\u0301", "é", "-", "_", "#tag", "\ufeff", "\x1c"]
STEMS = ["bang-gia-dich-vu", "Bảng giá", unicodedata.normalize("NFD", "Bảng giá"), "Đỏ", "do", "İz", "iz",
         "ΟΔΟΣ", "Note", "note2", "a b", "a.b", "..x", "x.", "😀 note", "giá vé", "gia", "straße", "Z", "_z",
         "0 first", "readme"]
EXTS = [".md", ".md", ".md", ".MD", ".txt", ".json", ".env", ".yaml", ".bin", "", ".", ".Md", ".tar.md"]
DIRS = ["Bảng", "giá vé", "07 - Wiki", "brain", "Wiki", "00-inbox", "node_modules", ".git", ".obsidian",
        ".trash", "__pycache__", ".venv", ".pytest_cache", ".hidden", "Node_Modules", "x.md", "sub", "Đ",
        "12. Sổ tay", "- misc", "3."]


def content(rng, stems):
    lines = []
    for _ in range(rng.randrange(8)):
        kind = rng.randrange(8)
        if kind == 0:
            lines.append(f"[[{rng.choice(stems)}]] and [[{rng.choice(DIRS)}/{rng.choice(stems).upper()}|alias]]")
        elif kind == 1:
            lines.append(f"[[ {rng.choice(stems)}#part ]] [[\n{rng.choice(stems)}\n]]")
        elif kind == 2:
            lines.append(f"```\n[[{rng.choice(stems)}]]\n" + ("```" if rng.random() < 0.7 else ""))
        elif kind == 3:
            lines.append(f"`[[{rng.choice(stems)}]]` ~~~[[{rng.choice(stems)}]]~~~")
        else:
            lines.append(" ".join(rng.choice(WORDS) for _ in range(rng.randrange(1, 30))))
    text = rng.choice(["\n", "\r\n", "\r", "\n\n"]).join(lines)
    raw = text.encode("utf-8")
    if rng.random() < 0.15:
        cut = rng.randrange(len(raw) + 1)
        raw = raw[:cut] + rng.choice([b"\xff", b"\xc3", b"\xed\xa0\x80", b"\x80\x80"]) + raw[cut:]
    if rng.random() < 0.1:
        raw = b"\xef\xbb\xbf" + raw
    return raw


def put(path, data):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    except OSError:
        pass  # a name this system does not allow, or a file where a folder is wanted


def corpus(rng, root, size):
    stems = rng.sample(STEMS, rng.randrange(3, len(STEMS)))
    folders = [""]
    for _ in range(rng.randrange(1, 9)):
        parent = rng.choice(folders)
        name = rng.choice(DIRS)
        folders.append(f"{parent}/{name}" if parent else name)
    root.mkdir(parents=True)
    for folder in folders[1:]:
        (root / folder).mkdir(parents=True, exist_ok=True)
    for _ in range(size):
        folder = rng.choice(folders)
        put(root / folder / (rng.choice(stems) + rng.choice(EXTS)), content(rng, stems))
    # Equal and odd modification times, for ties and for the float rounding of `t`.
    times = [1_000_000_000_999_999_999, 1_500_000_000_000_000_000, 1_600_000_000_123_456_700]
    for path in root.rglob("*"):
        if path.is_file() and rng.random() < 0.6:
            stamp = rng.choice(times)
            os.utime(path, ns=(stamp, stamp))
    return stems


def directory_link(link, target):
    """A junction on Windows, a symbolic link elsewhere."""
    try:
        if WINDOWS:
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
        else:
            os.symlink(target, link, target_is_directory=True)
        return True
    except OSError:
        return False


def big_files(root):
    put(root / "exact.md", b"x" * 999_990 + b"\n[[note]]zz")
    put(root / "over.md", b"x" * 1_000_000 + b"needle")
    put(root / "dotted.txt", "İ".encode() * 60 + b"\n\nneedle\n" + b"y" * 200)


# ---------------------------------------------------------------- files search

QUERIES = ["bang gia", "giá", "gia ve", "Đỏ", "do", "İ", "i", "ΟΔΟΣ", "οδος", "straße", "note", "NOTE",
           "a b", "b a", "😀", "ﬁ", "é", "e", "needle", "x.", ".md", "md", "[[", "#tag", "wiki", "sub",
           "node", "\ufeff", "```", "a\x1cb", "  x y".strip(), "nothing at all"]


def search_plan(rng, root, ceiling):
    return {
        "kind": "files.search", "root": str(root), "ceiling": str(ceiling),
        "q": rng.choice(QUERIES).strip(), "limit": rng.choice([1, 2, 3, 5, 17, 50, 200]),
        "mode": rng.choice(["name", "content", "all", "all"]),
        "include_dirs": rng.random() < 0.3, "only_dirs": rng.random() < 0.12,
    }


def run_search(probe, tally, space, plan):
    reply = probe.ask(op="search", plan=plan)
    if "error" in reply:
        tally.leave("files.search", reply["error"])
        return
    tally.check("files.search", compact(plan), python_search(space, plan), reply["body"])


def compare_search(probe, tally, rng, space, work, corpora):
    for index in range(corpora):
        base = work / f"s{index}"
        root = base / "Brain" / "kho"
        corpus(rng, root, rng.choice([5, 30, 120, 400]))
        if index % 10 == 0:
            big_files(root)
        for _ in range(100):
            ceiling = rng.choice([root, root.parent, base, Path(root.anchor)])
            run_search(probe, tally, space, search_plan(rng, root, ceiling))
    # A directory link: not followed on Unix; on Windows Python follows a junction, so Rust declines.
    root = work / "linked" / "kho"
    corpus(rng, root, 40)
    put(work / "linked" / "outside" / "needle note.md", b"needle")
    if directory_link(root / "zz-link", work / "linked" / "outside"):
        for _ in range(100):
            run_search(probe, tally, space, search_plan(rng, root, root))
    run_search(probe, tally, space, search_plan(rng, work / "missing", work))


# ---------------------------------------------------------------- graph

def python_graph(plan):
    import graph_builder
    graph_builder._file_cache.clear()
    graph_builder._result_cache.clear()
    shutil.rmtree(graph_builder._cache_dir(), ignore_errors=True)
    _, data = graph_builder.graph_with_etag(plan["roots"], max_files=plan["max_files"],
                                            include_orphans=plan["orphans"], max_nodes=plan["max_nodes"])
    return compact(data)


def graph_plan(roots, orphans=False, max_files=50_000, max_nodes=2_000):
    return {"kind": "graph", "roots": [str(r) for r in roots], "orphans": orphans,
            "max_files": max_files, "max_nodes": max_nodes}


def run_graph(probe, tally, plan, fresh=False):
    reply = probe.ask(op="graph", plan=plan, fresh=fresh)
    if "error" in reply:
        tally.leave("graph", reply["error"])
        return None
    tally.check("graph", compact(plan), python_graph(plan), reply["body"])
    return reply


def edit(rng, root, stems):
    notes = sorted(p for p in root.rglob("*.md") if p.is_file())
    for path in rng.sample(notes, min(len(notes), 4)):
        if rng.random() < 0.3:
            path.unlink(missing_ok=True)   # one note can be listed twice, through a link
        else:
            path.write_bytes(content(rng, stems) + b" [[note]]")
    put(root / f"new{rng.randrange(99)}.md", content(rng, stems))


def compare_graph(probe, tally, rng, work, corpora):
    for index in range(corpora):
        base = work / f"g{index}"
        root, second = base / "Brain", base / "Vault 07"
        stems = corpus(rng, root, rng.choice([4, 20, 80, 250]))
        corpus(rng, second, rng.choice([0, 3, 30]))
        if index % 6 == 0:
            # Followed by both, and a loop back up that both must walk once.
            directory_link(root / "linked", second)
            directory_link(root / "zz-loop", base)
        choices = [[root], [root, second], [second, root], [root, root], [root, base / "none"], [base / "none"]]
        for round_ in range(3):
            for _ in range(10):
                plan = graph_plan(rng.choice(choices), rng.random() < 0.5, rng.choice([50_000, 50_000, 0, 1, 7, 60]),
                                  rng.choice([2_000, 2_000, 0, 1, 3, 10]))
                run_graph(probe, tally, plan)  # the cache of the probe lives on between these
            edit(rng, root, stems)
    # More notes than are drawn.
    many = work / "many"
    for i in range(2600):
        links = " ".join(f"[[n{rng.randrange(2700)}]]" for _ in range(rng.randrange(3)))
        put(many / f"{i % 13:02d} - f" / f"n{i}.md", links.encode())
    for orphans in (False, True):
        for max_nodes in (2000, 100):
            run_graph(probe, tally, graph_plan([many], orphans, max_nodes=max_nodes))


def check_etag(probe, tally, work):
    root = work / "etag"
    put(root / "a.md", b"[[b]]")
    put(root / "b.md", b"x")
    plan = graph_plan([root])
    first = probe.ask(op="graph", plan=plan, fresh=True)["etag"]
    tally.check("etag", "same files", first, probe.ask(op="graph", plan=plan)["etag"])
    tally.check("etag", "a new cache", first, probe.ask(op="graph", plan=plan, fresh=True)["etag"])
    (root / "b.md").write_bytes(b"[[a]] changed")
    second = probe.ask(op="graph", plan=plan)["etag"]
    tally.check("etag", "an edit", True, first != second)


# ---------------------------------------------------------------- timings

def timed(call):
    started = time.perf_counter()
    call()
    return (time.perf_counter() - started) * 1000


def timings(probe, tally, space, work, sample):
    import graph_builder
    brain = work / "sample"
    shutil.copytree(sample, brain)
    plan = graph_plan([brain])
    reply = run_graph(probe, tally, plan, fresh=True)
    if reply is None:
        return
    print(f"sample: {len(list(brain.rglob('*.md')))} notes, graph body {len(reply['body'])} characters")

    def python_cold():
        graph_builder._file_cache.clear()
        graph_builder._result_cache.clear()
        shutil.rmtree(graph_builder._cache_dir(), ignore_errors=True)
        _, data = graph_builder.graph_with_etag(plan["roots"])
        compact(data)

    def python_warm():
        compact(graph_builder.graph_with_etag(plan["roots"])[1])

    def report(label, python_ms, rust_ms):
        print(f"{label:34} python {statistics.median(python_ms):9.1f} ms   rust {statistics.median(rust_ms):8.1f} ms")

    cold = [timed(python_cold) for _ in range(3)]
    report("graph, cold", cold, [probe.ask(op="graph", plan=plan, fresh=True)["ms"] for _ in range(5)])
    python_warm()
    warm = [timed(python_warm) for _ in range(15)]
    report("graph, warm", warm, [probe.ask(op="graph", plan=plan)["ms"] for _ in range(15)])
    for label, q, mode in [("search name", "note", "name"), ("search name, no hit", "zzqq", "name"),
                           ("search content, no hit", "zzqq", "content"), ("search all, common", "a", "all")]:
        request = {"kind": "files.search", "root": str(brain), "ceiling": str(brain), "q": q, "limit": 50,
                   "mode": mode, "include_dirs": False, "only_dirs": False}
        run_search(probe, tally, space, request)
        report(label, [timed(lambda: python_search(space, request)) for _ in range(5)],
               [probe.ask(op="search", plan=request)["ms"] for _ in range(5)])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--probe", required=True)
    parser.add_argument("--sample", help="a brain folder to time both on (it is copied first)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--corpora", type=int, default=60)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    work = Path(tempfile.mkdtemp(prefix="brain-parity-")).resolve()
    os.environ["JAVIS_STATE_DIR"] = str(work / "state")
    sys.path.insert(0, str(SERVER))
    rng, tally, probe = random.Random(args.seed), Tally(), Probe(args.probe)
    try:
        space = load_search()
        compare_texts(probe, tally, rng, space)
        compare_search(probe, tally, rng, space, work, args.corpora)
        compare_graph(probe, tally, rng, work, args.corpora)
        check_etag(probe, tally, work)
        if args.sample:
            timings(probe, tally, space, work, Path(args.sample))
    finally:
        probe.close()
        remove(work)
    for kind, count in sorted(tally.cases.items()):
        print(f"{kind:18} {count:8} cases")
    for reason, count in sorted(tally.left.items()):
        print(f"left to Python  {count:8}  {reason}")
    print(f"total {sum(tally.cases.values())} cases, {len(tally.differences)} differences")
    for kind, label, want, got in tally.differences[:15]:
        print(f"--- {kind} {str(label)[:300]}\n python {ascii(want)[:700]}\n rust   {ascii(got)[:700]}")
    return 1 if tally.differences else 0


def remove(work):
    """Links first, so that removing the folder never follows one."""
    for folder, names, _ in os.walk(work):
        for name in list(names):
            path = os.path.join(folder, name)
            if os.path.islink(path) or getattr(os.path, "isjunction", lambda _: False)(path):
                names.remove(name)
                if WINDOWS:
                    os.rmdir(path)
                else:
                    os.unlink(path)
    shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
