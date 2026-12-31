"""How fast the read routes are: Python alone next to the server THINKOS_CONTRACT_SERVER_CMD names. Not a test.

    THINKOS_CONTRACT_SERVER_CMD="<release build> --port {port} ..." python tests/contract/bench_reads.py

Both servers run at the same time, each on its own copy of a made-up state and brain (500 chats, 18400 messages, 3000
notes), and are asked in turn, so that whatever else the machine does slows down both. `--sample <folder>` keeps the
made-up data there and uses it again. `--rounds` is the most requests per route, `--seconds` the longest time per route.
"""
from __future__ import annotations

import argparse
import os
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

import golden_data
import harness
from parity import Ask, Peer

CHATS, LONG_CHAT, SHORT_CHAT, NOTES, FOLDERS = 500, 200, 30, 3000, 12
WORDS = ("đơn hàng doanh thu tháng khách tồn kho báo cáo tiếng Việt học viên lớp kế hoạch quảng cáo chi phí lịch hẹn note "
         "plan sales review team export").split()
WARM_UP_S = 3
MAKE = "--make-sample"


def chat_id(number: int) -> str:
    return f"b{number:031x}"


def make_sample(folder: Path) -> None:
    """In a process of its own: the chats are written by the real store."""
    os.environ["JAVIS_STATE_DIR"] = str(folder / "state")
    sys.path.insert(0, str(harness.SERVER_DIR))
    import sessions

    rng = random.Random(7)

    def text(words: int) -> str:
        return " ".join(rng.choice(WORDS) for _ in range(words))

    (folder / "state").mkdir(parents=True)
    store = sessions.SessionStore(folder / "state" / "conversations.db")
    for number in range(CHATS):
        chat = store.create_session("brain", session_id=chat_id(number))
        for turn in range(LONG_CHAT if number % 50 == 0 else SHORT_CHAT):
            tools = [{"name": "Read", "input": {"path": "a.md"}}] if turn % 7 == 1 else None
            store.append_message(chat, "assistant" if turn % 2 else "user", text(rng.randint(10, 120)), tool_calls=tools)
    store.close()
    for number in range(NOTES):
        parent = folder / "brain" / f"{number % FOLDERS:02d} - Thư mục {number % FOLDERS}" / f"nhóm {number % 40}"
        parent.mkdir(parents=True, exist_ok=True)
        links = "\n".join(f"- [[ghi chú {rng.randrange(NOTES)}]]" for _ in range(4))
        (parent / f"ghi chú {number}.md").write_text(
            f"---\ntype: note\ntags: [a, b]\n---\n# Ghi chú {number}\n{text(300)}\n{links}\n", encoding="utf-8")


def routes() -> dict:
    long_chat = f"/sessions/{chat_id(0)}"
    return {
        "Python only: /model/fast-state": "/model/fast-state",
        "sessions.list": "/sessions?brain=brain",
        "sessions.list, 500 chats": "/sessions?brain=brain&limit=500",
        "sessions.search": f"/sessions/search?q={quote('doanh thu')}",
        "sessions.get, 200 messages": long_chat,
        "sessions.get, last 30": f"{long_chat}?limit=30&tools=0",
        "files.search by name": f"/files/search?brain=brain&mode=name&q={quote('ghi chu 29')}",
        "files.search in content": f"/files/search?brain=brain&mode=content&q={quote('lịch hẹn note plan')}",
        "graph": "/graph?source=brain",
        "graph, with orphans": "/graph?source=brain&orphans=1",
    }


def prepare(sample: Path):
    def install(state: Path, brains: Path) -> None:
        golden_data.install(state, brains)
        shutil.copyfile(sample / "state" / "conversations.db", state / "conversations.db")
        shutil.copytree(sample / "brain", brains / golden_data.DEFAULT_BRAIN, dirs_exist_ok=True)
    return install


def sign_in(server: harness.Server) -> Peer:
    with server.client() as client:
        client.post("/auth/login", data=golden_data.load_expected()["login"]).raise_for_status()
        cookie = {"Cookie": f"javis_session={client.cookies['javis_session']}", "Accept-Encoding": "gzip"}
    return Peer(server.base_url, {"owner": cookie})


def measure(peers: list, target: str, rounds: int, seconds: float) -> list:
    """The times in ms, one list for each server. Who goes first changes every round."""
    times, bodies, end = [[] for _ in peers], [None for _ in peers], time.monotonic() + seconds
    for number in range(rounds):
        if number > 2 and time.monotonic() > end:
            break
        for at in sorted(range(len(peers)), reverse=number % 2 == 1):
            start = time.perf_counter()
            answer = peers[at].ask(Ask(target))
            times[at].append((time.perf_counter() - start) * 1000)
            assert answer.status == 200, (target, answer.status)
            bodies[at] = answer.plain
    if len({len(body) for body in bodies}) > 1:
        print(f"  the answers differ in size: {[len(body) for body in bodies]}")
    return times


def row(name: str, times: list) -> str:
    cells = [f"{name:32s}"]
    medians = [statistics.median(each[1:]) for each in times]      # the first request fills caches: shown apart
    for each, median in zip(times, medians):
        ordered = sorted(each[1:])
        cells.append(f"{each[0]:9.1f}{median:9.2f}{ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))]:9.2f}")
    ratio = f"{medians[0] / medians[1]:7.2f}x" if len(medians) > 1 else ""
    return " |".join(cells) + f" | {ratio}  n={len(times[0])}"


def run(sample: Path, rounds: int, seconds: float) -> None:
    commands = {"python alone": harness.python_command}
    if os.environ.get("THINKOS_CONTRACT_SERVER_CMD", "").strip():
        commands["other server"] = harness.server_command
    processes, peers = [], []
    try:
        for command in commands.values():
            processes.append(harness.ServerProcess(prepare=prepare(sample), command=command))
            peers.append(sign_in(processes[-1].start()))
        time.sleep(WARM_UP_S)
        print(f"{'milliseconds':32s} |" + " |".join(f"{name:>27s}" for name in commands))
        print(f"{'':32s} |" + " |".join(f"{'first':>9s}{'median':>9s}{'p95':>9s}" for _ in commands) + " | python / other")
        for name, target in routes().items():
            print(row(name, measure(peers, target, rounds, seconds)), flush=True)
    finally:
        for peer in peers:
            peer.close()
        for process in processes:
            process.stop()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sample", type=Path, help="folder to keep the made-up data in")
    parser.add_argument("--rounds", type=int, default=60)
    parser.add_argument("--seconds", type=float, default=6)
    parser.add_argument(MAKE, type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.make_sample:
        make_sample(args.make_sample)
        return
    with tempfile.TemporaryDirectory(prefix="thinkos-bench-", ignore_cleanup_errors=True) as folder:
        sample = args.sample or Path(folder) / "sample"
        if not (sample / "brain").is_dir():
            subprocess.run([sys.executable, __file__, MAKE, str(sample.resolve())], check=True)
        run(sample, max(3, args.rounds), args.seconds)


if __name__ == "__main__":
    main()
