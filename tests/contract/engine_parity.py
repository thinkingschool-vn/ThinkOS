"""Plays the same turns against Python's tool loops twice, the second time through Rust, and compares.

    python tests/contract/engine_parity.py                        # Python with itself: is the comparison steady?
    python tests/contract/engine_parity.py --with variants        # engines that are wrong on purpose must be noticed
    THINKOS_CONTRACT_SERVER_CMD="... --port {port}" \\
    python tests/contract/engine_parity.py --with rust --random 2000 --seed 7
    ... --only "random 7/123"                                     # one case again, by its name

Compared for each turn: the events, every request the provider got, every tool call, their order, what stays remembered
after the turn, the reports for the usage ledger, and the pauses. Prints one line for each case that differs.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import standstill  # noqa: E402
from engine_named_cases import named_cases  # noqa: E402
from engine_random_cases import random_case  # noqa: E402
from harness import build_env, free_port, temp_root  # noqa: E402

INSIDE = "THINKOS_PARITY_INSIDE"
# Rust has to read this, in test builds or always: how long its pauses last compared with Python's. Without it they take
# their full time, and a run takes minutes longer.
SCALE = "THINKOS_TEST_PAUSE_SCALE"
DEFAULT_RANDOM, DEFAULT_SEED = 60, 1
# Windows keeps the port of a closed connection for two minutes and has 16384 of them, for all programs together. So a
# long run goes slower after the first connections, and everybody moves to a new address after every BATCH turns.
BATCH, FREE_CONNECTIONS, CONNECTIONS_PER_S = 40, 5000, 80
LINE_BROKEN = "the line breaks while a tool is asked for"


def _options(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--with", dest="other", choices=("python", "variants", "rust"), default="python")
    parser.add_argument("--random", type=int, default=None, help="random turns, besides the named ones")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--only", default="", help="regular expression over the names of the cases")
    parser.add_argument("--report", default="", help="write the result as JSON to this file")
    return parser.parse_args(argv)


def chosen_cases(options) -> list:
    exact = re.fullmatch(r"random (\d+)/(\d+).*", options.only)
    if exact:
        return [random_case(int(exact[1]), int(exact[2]))]
    count = DEFAULT_RANDOM if options.random is None else options.random
    cases = [*named_cases(), *(random_case(options.seed, number) for number in range(count))]
    return [case for case in cases if re.search(options.only, case.name)]


# ---- inside the process that loads server/

class Comparison:
    def __init__(self, provider, relay=None):
        self.provider, self.relay = provider, relay
        self.scale, self.connections = float(os.environ.get(SCALE) or 1), 0

    def check(self, case) -> dict:
        """{"case", "differences", "key_order"}"""
        import engine_compare as compare
        from engine_runner import play
        theirs = play(case, self.provider)
        before = self.relay.connections if self.relay else 0
        ours = play(case, self.provider) if self.relay is None else play_in_rust(case, self.provider, self.relay)
        self.connections += len(ours.requests) + len(theirs.requests) + (2 if self.relay else 0)
        found = compare.differences(ours, theirs)
        if case.known:
            end = compare.unexpected_end(ours, case.known) if self.relay else None
            found = [end] if end else []
        if self.relay:
            found += [] if case.known else compare.wrong_pauses(ours, theirs, self.scale)
            if theirs.requests and self.relay.connections == before:
                found.append("the turn never went over the line to Rust")
        return {"case": case.name, "differences": found, "key_order": compare.key_order(ours, theirs)}


def play_in_rust(case, provider, relay):
    from engine_runner import play
    relay.use(True)
    try:
        return play(case, provider)
    finally:
        relay.use(False)


def _check_variants(provider) -> list:
    import engine
    from engine_variants import VARIANTS, applied
    cases, out = named_cases(), []
    for name, variant in VARIANTS.items():
        picked = [case for case in cases if re.search(variant.cases, case.name)]
        noticed = _noticed(provider, name, picked, lambda: applied(engine, name))
        out.append({"case": name, "differences": [] if noticed else [f"nobody noticed, of {len(picked)} cases"],
                    "noticed": noticed})
    return out


def _noticed(provider, name: str, cases: list, change) -> list:
    import engine_compare as compare
    from engine_runner import play
    found = []
    for case in cases:
        theirs = play(case, provider)
        with change():
            ours = play(case, provider)
        found += compare.differences(ours, theirs)[:1]
    return found


def _check_broken_line(provider, relay) -> dict:
    """The line ends in the middle of a turn: one error that does not invite another try, and nothing more is sent."""
    case = next(case for case in named_cases() if case.name == "openai-compat: one tool")
    relay.cut_at = b'"call"'
    try:
        ours = play_in_rust(case, provider, relay)
    finally:
        relay.cut_at = None
    errors = [event for event in ours.events if event["type"] == "error"]
    wrong = []
    if len(errors) != 1 or errors[0].get("tam_thoi") or ours.events[-1] is not errors[0]:
        wrong.append(f"expected one last error without tam_thoi: {ours.events}")
    if len(ours.requests) != 1 or ours.calls:
        wrong.append(f"{len(ours.requests)} requests and {len(ours.calls)} tool calls, expected 1 and 0")
    return {"case": LINE_BROKEN, "differences": wrong, "key_order": None}


@contextmanager
def _a_provider():
    from engine_runner import point_engine_at
    from fake_provider import FakeProvider
    with FakeProvider() as provider:
        point_engine_at(provider.url)
        yield provider


def _check_all(cases: list, relay=None) -> list:
    results, connections, started = [], 0, time.monotonic()
    for start in range(0, len(cases), BATCH):
        if os.name == "nt":
            time.sleep(max(0.0, (connections - FREE_CONNECTIONS) / CONNECTIONS_PER_S - (time.monotonic() - started)))
        if relay:
            relay.listen_anew()
        with _a_provider() as provider:
            comparison = Comparison(provider, relay)
            results += [comparison.check(case) for case in cases[start:start + BATCH]]
            connections += comparison.connections
    return results


def _inside(options) -> dict:
    standstill.watch()
    started = time.monotonic()
    if options.other == "variants":
        with _a_provider() as provider:
            results = _check_variants(provider)
    else:
        results = _through_rust(options) if options.other == "rust" else _check_all(chosen_cases(options))
    return {"with": options.other, "seconds": round(time.monotonic() - started, 1), "results": results}


def _through_rust(options) -> list:
    from engine_line import LineMissing, RustLine
    command = os.environ.get("THINKOS_CONTRACT_SERVER_CMD", "").strip()
    if not command:
        sys.exit("--with rust needs THINKOS_CONTRACT_SERVER_CMD")
    try:
        with RustLine(command) as relay:
            results = _check_all(chosen_cases(options), relay)
            with _a_provider() as provider:
                return [*results, _check_broken_line(provider, relay)]
    except LineMissing as problem:
        sys.exit(f"no line: {problem}")


# ---- outside: a process of its own, with no key and no folder of this machine

def run(*arguments) -> dict:
    """The report of a run with these arguments. Used by test_engine_parity.py."""
    root = temp_root()
    report = root / "report.json"
    try:
        env = build_env(root, free_port())
        env.update({name: value for name, value in os.environ.items() if name.startswith("THINKOS_")})
        env[INSIDE] = "1"
        done = subprocess.run([sys.executable, str(Path(__file__).resolve()), *arguments, "--report", str(report)], env=env,
                              cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, encoding="utf-8", errors="replace")
        if not report.exists():
            raise RuntimeError(f"engine_parity.py ended with {done.returncode}:\n{done.stderr[-20000:]}")
        return json.loads(report.read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _print(report: dict) -> int:
    wrong = 0
    for result in report["results"]:
        lines = result["differences"] + ([f"key order: {result['key_order']}"] if result.get("key_order") else [])
        wrong += bool(lines)
        for line in lines:
            print(f"{result['case']}\n    {line}")
    print(f"{len(report['results'])} compared with {report['with']}, {wrong} differ, {report['seconds']} s")
    return 1 if wrong else 0


if __name__ == "__main__":
    chosen = _options()
    if os.environ.get(INSIDE):
        Path(chosen.report).write_text(json.dumps(_inside(chosen), ensure_ascii=False), encoding="utf-8")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.exit(_print(run(*(argument for argument in sys.argv[1:]))))
