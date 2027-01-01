"""Two real servers that share a state folder, or only their brains. Python alone, and behind the Rust server when
THINKOS_CONTRACT_SERVER_CMD names one. Needs servers of its own, so nothing here runs against THINKOS_CONTRACT_BASE_URL."""
import os
import sqlite3
import subprocess
import sys
import time
from contextlib import closing

import httpx
import pytest

from harness import SERVER_DIR, ServerProcess, build_env, free_port, python_command, remove_root, server_command, temp_root

LOCK, BACKGROUND_LOCK, EXIT_CODE = "server.lock", ".thinkos-background.lock", 75
# `uvicorn main:app` that gives up after two seconds and not after sixty.
IMPATIENT = ("import sys; sys.path.insert(0, sys.argv.pop(1)); import server_lock, uvicorn.main\n"
             "server_lock.WAIT_S = 2; sys.argv[0] = 'uvicorn'; uvicorn.main.main()")
QUICK_RETRY = ("import sys; sys.path.insert(0, sys.argv[1]); import background_lock, uvicorn\n"
               "background_lock.RETRY_S = 1; port = int(sys.argv[2]); sys.argv = ['uvicorn', 'main:app']\n"
               "uvicorn.run('main:app', host='127.0.0.1', port=port, log_level='warning')")
# A job that was running when its server died: argv is the server folder, the state folder and the brain.
CUT_JOB = ("import sys; sys.path.insert(0, sys.argv[1]); import task_store\n"
           "store = task_store.TaskStore(sys.argv[2] + '/kanban.sqlite3')\n"
           "store.claim(store.enqueue(sys.argv[3], 'cut', 'cut', status='ready'), 'dead', 3600); store.close()")

pytestmark = pytest.mark.skipif(bool(os.environ.get("THINKOS_CONTRACT_BASE_URL")), reason="starts its own servers")


@pytest.fixture
def servers():
    """Makes servers, and removes them and their folders at the end."""
    started, folders = [], []

    def make(root=None, **how):
        if root is None:
            root = temp_root()
            folders.append(root)
        process = ServerProcess(root=root, **how)
        started.append(process)
        return process

    yield make
    for process in started:
        process.stop()
    for folder in folders:
        remove_root(folder)


def launch(process):
    """Start without waiting for it to get ready."""
    port = free_port()
    process._spawn(port, {**build_env(process.root, port), **process._extra})
    return process._process, port


def schedules(server) -> dict:
    with server.client() as client:
        return client.get("/schedules/this-machine").json()


def job_status(process) -> str:
    with closing(sqlite3.connect(process.root / "state" / "kanban.sqlite3")) as store:
        return store.execute("SELECT status FROM tasks").fetchone()[0]


def eventually(check, seconds=20):
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline
        time.sleep(0.3)


def test_a_second_server_on_the_same_state_folder_ends_and_harms_nothing(servers):
    running = servers(command=python_command)
    first, root = running.start(), running.root
    holder = int((root / "state" / LOCK).read_text("ascii"))
    second = servers(root, command=lambda port: [sys.executable, "-c", IMPATIENT, str(SERVER_DIR), "main:app",
                                                 "--host", "127.0.0.1", "--port", str(port)])
    process, port = launch(second)
    assert process.wait(timeout=60) == EXIT_CODE
    lines = [line for line in second.log_tail().splitlines() if "[server-lock]" in line]
    assert len(lines) == 1 and f"PID {holder}" in lines[0]
    assert int((root / "state" / LOCK).read_text("ascii")) == holder
    with pytest.raises(httpx.TransportError):
        httpx.get(f"http://127.0.0.1:{port}/health", trust_env=False, timeout=5)
    with first.client() as client:
        assert client.get("/health").status_code == 200


@pytest.mark.parametrize("command", [python_command, server_command], ids=["python", "under_test"])
def test_the_next_server_takes_over_from_one_that_was_killed(servers, command):
    first = servers(command=command)
    first.start()
    second = servers(first.root, command=command)
    process, port = launch(second)
    time.sleep(6)   # long enough to reach the lock
    assert process.poll() is None
    first.stop()
    assert second._wait_ready(f"http://127.0.0.1:{port}")


@pytest.fixture
def pair(servers):
    """Two servers with a state folder each and the same brains, the first one up first."""
    first = servers(command=python_command)
    one, brains = first.start(), first.root / "brains"
    second = servers(extra={"BRAINS_DIR": str(brains)},
                     command=lambda port: [sys.executable, "-c", QUICK_RETRY, str(SERVER_DIR), str(port)])
    (second.root / "state").mkdir()
    subprocess.run([sys.executable, "-c", CUT_JOB, str(SERVER_DIR), str(second.root / "state"),
                    str(brains / "Brain Default")], env=build_env(second.root, 1), check=True, timeout=60)
    return first, one, second, second.start()


def switch(server, on: bool) -> dict:
    with server.client() as client:
        return client.post("/schedules/this-machine", data={"runs": "1" if on else "0"}).json()


RUNS, OFF = {"ok": True, "runs": True}, {"ok": True, "runs": False}


def test_two_state_folders_with_the_same_brains(pair):
    first, one, second, two = pair
    assert schedules(one) == RUNS
    refused = schedules(two)
    assert refused["runs"] is False and refused["why"]
    eventually(lambda: job_status(second) == "ready")     # its own jobs do not wait for the other server
    assert (first.root / "brains" / BACKGROUND_LOCK).read_text("ascii").strip().isdigit()
    first.stop()
    eventually(lambda: schedules(two) == RUNS)


def test_the_server_with_schedules_switched_off_leaves_them_to_the_other(pair):
    first, one, _second, two = pair
    assert switch(one, False) == OFF                      # its owner knows why: nothing to explain
    eventually(lambda: schedules(two) == RUNS)
    waits = switch(one, True)
    assert waits["runs"] is False and waits["why"]
    assert switch(two, False) == OFF
    eventually(lambda: schedules(one) == RUNS, 40)        # this one looks every 30 s


def test_a_server_that_starts_with_schedules_switched_off_takes_no_lock(pair):
    first, one, _second, two = pair
    switch(one, False)
    eventually(lambda: schedules(two) == RUNS)
    first.stop()
    one = first.start()
    assert schedules(one) == OFF and schedules(two) == RUNS
