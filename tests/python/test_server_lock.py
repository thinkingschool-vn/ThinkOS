"""Who takes the locks of a server, when, and what goes on without them (server_lock.py, background_lock.py)."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="thinkos-lock-"))

import pytest

from _paths import ROOT, SERVER

import background_lock
import file_lock
import git_brain
import server_lock
import task_store

SERVER_ARGV = ["uvicorn", "main:app"]


def run(code, state, **how):
    return subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1])\n" + code, str(SERVER)],
                          env={**os.environ, "JAVIS_STATE_DIR": str(state), "PYTHONUTF8": "1"}, capture_output=True,
                          text=True, encoding="utf-8", timeout=60, **how)


@pytest.fixture
def holder(tmp_path):
    """Another process that holds the lock on `tmp_path / name`."""
    started = []

    def hold(name):
        process = subprocess.Popen([sys.executable, "-c", "import sys, time; sys.path.insert(0, sys.argv[1])\n"
                                    "import file_lock; print(file_lock.take(sys.argv[2]).state, flush=True)\n"
                                    "time.sleep(120)", str(SERVER), str(tmp_path / name)],
                                   stdout=subprocess.PIPE, text=True)
        started.append(process)
        assert process.stdout.readline().strip() == file_lock.TAKEN
        return process

    yield hold
    for process in started:
        process.kill()
        process.wait()
        process.stdout.close()


def test_importing_main_from_a_test_or_a_tool_takes_no_lock(tmp_path):
    done = run("import server_lock; server_lock.claim(['tests/python/test_x.py']); print(server_lock.is_server())", tmp_path)
    assert done.stdout.strip() == "False", done.stderr
    assert not (tmp_path / server_lock.NAME).exists()


def test_a_server_start_takes_the_lock_of_its_state_folder(tmp_path):
    done = run(f"import server_lock; server_lock.claim({SERVER_ARGV}); server_lock.claim({SERVER_ARGV})\n"
               "print(server_lock.is_server(), 'config' in sys.modules)\n"
               "import config; print(config.STATE_DIR == server_lock.state_dir())", tmp_path)
    assert done.stdout.split() == ["True", "False", "True"], done.stderr
    assert (tmp_path / server_lock.NAME).exists()


def test_a_second_server_ends_with_one_line_and_its_own_code(tmp_path, holder):
    other = holder(server_lock.NAME)
    started = time.monotonic()
    done = run(f"import server_lock; server_lock.WAIT_S = 1; server_lock.claim({SERVER_ARGV}); print('went on')", tmp_path)
    assert time.monotonic() - started >= 1
    assert done.returncode == server_lock.EXIT_CODE not in (0, 1, 2, 3) and "went on" not in done.stdout
    lines = done.stderr.strip().splitlines()
    assert len(lines) == 1 and str(tmp_path) in lines[0], done.stderr
    assert str(file_lock.holder(tmp_path / server_lock.NAME)) in lines[0]
    assert "đang dùng" in lines[0] and "already" in lines[0]
    assert other.poll() is None


def test_the_wait_ends_when_the_old_server_does(tmp_path, holder):
    old = holder(server_lock.NAME)
    code = f"import server_lock; print('up', flush=True); server_lock.claim({SERVER_ARGV}); print(server_lock.is_server())"
    new = subprocess.Popen([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1])\n" + code, str(SERVER)],
                           env={**os.environ, "JAVIS_STATE_DIR": str(tmp_path)}, stdout=subprocess.PIPE, text=True)
    try:
        assert new.stdout.readline().strip() == "up"
        time.sleep(0.5)
        assert new.poll() is None
        old.kill()
        assert new.communicate(timeout=20)[0].strip() == "True"
    finally:
        new.kill()


def test_a_server_told_to_stop_while_it_waits_ends_quietly(tmp_path, holder):
    holder(server_lock.NAME)
    done = run("import server_lock; server_lock.hold(stop=lambda: True); print('went on')", tmp_path)
    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def test_a_state_folder_without_locks_only_warns(tmp_path):
    (tmp_path / server_lock.NAME).mkdir()   # cannot be opened as a file
    done = run(f"import server_lock; server_lock.claim({SERVER_ARGV}); print(server_lock.is_server())", tmp_path)
    assert done.stdout.strip() == "True" and done.stderr.count("\n") == 1, done.stderr


@pytest.mark.parametrize("fails_for, code, said", [(0.5, 0, 0), (60, server_lock.EXIT_CODE, 1)])
def test_a_lock_file_that_cannot_be_opened_is_tried_again_and_never_ignored(tmp_path, fails_for, code, said):
    done = run(f"""import errno, file_lock, server_lock, time
server_lock.WAIT_S, until, real = 2, time.monotonic() + {fails_for}, file_lock._open
def busy_disk(path):
    if time.monotonic() < until: raise OSError(errno.EMFILE, 'too many open files')
    return real(path)
file_lock._open = busy_disk
server_lock.claim({SERVER_ARGV}); print('went on')""", tmp_path)
    assert (done.returncode, done.stderr.count("\n")) == (code, said), done.stderr
    assert ("went on" in done.stdout) == (code == 0)
    assert code == 0 or ("Không mở được" in done.stderr and "Cannot open" in done.stderr)


def test_main_and_the_bridge_take_it_before_the_app():
    head = (SERVER / "main.py").read_text("utf-8").split("import brain_seed_i18n")[0]
    assert head.rstrip().endswith("server_lock.claim()") and "port_guard.claim_port()" in head
    load = (SERVER / "thinkos_bridge.py").read_text("utf-8").split("def _load_main", 1)[1]
    assert load.index("server_lock.hold(") < load.index("import main")


# ---- the lock of the brains ----

def background(tmp_path, code):
    return run(f"import background_lock, server_lock\nbrains = {str(tmp_path)!r}\n" + code, tmp_path / "state")


def test_without_a_server_schedules_need_no_lock(tmp_path):
    done = background(tmp_path, "print(background_lock.follow(brains, lambda: True), background_lock.may_run(), "
                                "background_lock.why())")
    assert done.stdout.split() == ["True", "True"], done.stderr
    assert not (tmp_path / background_lock.NAME).exists()


SERVER_CODE = """
(server_lock.state_dir()).mkdir(exist_ok=True)
server_lock.hold()
wanted, busy = True, False
def show():
    print(background_lock.follow(brains, lambda: wanted, lambda: busy), background_lock.may_run(),
          bool(background_lock.why()), flush=True)
show()
for line in sys.stdin:
    exec(line)
    show()
"""


@pytest.fixture
def server(tmp_path):
    """A process that is a server of `tmp_path`. `ask(code)` runs a line there and gives (follow, may_run, why)."""
    started = []

    def start(name="state"):
        process = subprocess.Popen(
            [sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1])\n"
             f"import background_lock, server_lock, file_lock\nbrains = {str(tmp_path)!r}\n{SERVER_CODE}", str(SERVER)],
            env={**os.environ, "JAVIS_STATE_DIR": str(tmp_path / name), "PYTHONUTF8": "1"}, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, text=True, encoding="utf-8")
        started.append(process)

        def read():
            return tuple(word == "True" for word in process.stdout.readline().split())

        def ask(code="pass"):
            process.stdin.write(code + "\n")
            process.stdin.flush()
            return read()
        return read(), ask

    yield start
    for process in started:
        process.kill()
        process.communicate()


RUNS, WAITS, OFF = (True, True, False), (False, False, True), (False, False, False)


def soon(ask, wanted, seconds=15):
    """The python of a virtual environment on Windows is a launcher: the process that holds the lock is its child and
    ends a moment later than the one that was killed."""
    deadline = time.monotonic() + seconds
    while (seen := ask()) != wanted and time.monotonic() < deadline:
        time.sleep(0.05)
    return seen


def test_schedules_wait_for_the_other_server_and_then_start(holder, server):
    other = holder(background_lock.NAME)
    first, ask = server()
    assert first == WAITS
    other.kill()
    other.wait()
    assert soon(ask, RUNS) == RUNS


def test_a_server_whose_schedules_are_off_leaves_the_lock_to_the_other(server):
    """One that is switched off and came first used to keep the lock, and then nobody ran the schedules."""
    (one, ask_one), (two, ask_two) = server("one"), server("two")
    assert (one, two) == (RUNS, WAITS)
    assert ask_one("wanted = False; busy = True") == RUNS        # what runs there ends first
    assert ask_two() == WAITS
    assert ask_one("busy = False") == OFF                        # switched off by its owner: nothing to explain
    assert ask_two() == RUNS
    assert ask_one("wanted = True") == WAITS                     # switched on again: now it is the one that waits
    assert ask_two("wanted = False") == OFF
    assert ask_one() == RUNS


@pytest.mark.parametrize("error", ["file_lock._open = fail", "file_lock._lock = fail"])
def test_an_error_while_it_waits_does_not_start_schedules_beside_the_holder(holder, server, error):
    holder(background_lock.NAME)
    first, ask = server()
    assert first == WAITS
    ask("import errno; number = errno.EMFILE")
    ask("exec('def fail(_path):\\n    raise OSError(number, \"x\")')")
    assert ask(error) == WAITS
    for name in ("EIO", "ENOLCK", "EINVAL"):     # the last two mean "no locks here", but there was a holder
        assert ask(f"number = errno.{name}") == WAITS


def brains_state(tmp_path, brains, code=""):
    return run(f"import background_lock, server_lock, file_lock, errno\nbrains = {str(brains)!r}\n{code}\n"
               "server_lock._server = True\n"
               "print(background_lock.follow(brains, lambda: True), bool(background_lock.why()))", tmp_path / "state")


def test_a_brains_folder_that_is_not_there_yet_is_waited_for(tmp_path):
    """A drive that is mounted late. Before, this server never looked again and ran beside another one."""
    done = brains_state(tmp_path, tmp_path / "brains")
    assert done.stdout.split() == ["False", "True"], done.stderr
    assert done.stderr.count("\n") == 1, done.stderr


NO_LOCKS = "def no(_): raise OSError(errno.ENOLCK, 'no locks')\nfile_lock._lock = no"


@pytest.mark.parametrize("make, code", [(lambda p: p.mkdir(), ""), (lambda p: None, NO_LOCKS)])
def test_brains_that_cannot_hold_a_lock_run_as_before(tmp_path, make, code):
    brains = tmp_path / "brains"
    brains.mkdir()
    make(brains / background_lock.NAME)
    done = brains_state(tmp_path, brains, code)
    assert done.stdout.split() == ["True", "False"], done.stderr
    assert done.stderr.count("\n") == 1, done.stderr


def test_the_brain_backup_leaves_the_lock_file_out_and_does_not_count_it(tmp_path):
    brains, mirror = tmp_path / "brains", tmp_path / "mirror"
    (brains / "One").mkdir(parents=True)
    mirror.mkdir()
    (brains / "One" / "note.md").write_text("x", "utf-8")
    (brains / background_lock.NAME).write_text("1", "ascii")
    done = git_brain._sync_mirror(str(brains), str(mirror))
    assert done["media_bo_qua"] == 0
    assert [p.name for p in mirror.rglob("*") if p.is_file()] == ["note.md"]


def test_the_lock_of_the_default_state_folder_stays_out_of_git_and_images():
    for name in (".gitignore", ".dockerignore"):
        assert f"server/{server_lock.NAME}" in (ROOT / name).read_text("utf-8").splitlines()


# ---- Kanban and team jobs live in the state folder: server.lock protects them, not the lock of the brains ----

def test_a_start_takes_up_every_job_that_was_cut(tmp_path):
    store, root = task_store.TaskStore(tmp_path / "k.sqlite3"), str(tmp_path)
    try:
        jobs = [store.enqueue(root, name, name, status="ready") for name in ("one", "two")]
        assert all(store.claim(job, "old") for job in jobs)
        assert store.reclaim_boot(root) == 2
        assert [store.get_task(job)["status"] for job in jobs] == ["ready", "ready"]
    finally:
        store.close()


def test_a_team_starts_its_jobs_while_another_server_has_the_brains(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    import team_api
    monkeypatch.setattr(server_lock, "_server", True)
    monkeypatch.setattr(background_lock, "_state", file_lock.BUSY)
    started = []

    async def dispatch(wait):
        started.append(wait)
    runner = SimpleNamespace(_on_loop=lambda fn: fn(), dispatch_once=dispatch)
    api = team_api.TeamApi.__new__(team_api.TeamApi)
    api.deps = SimpleNamespace(judge=None)
    api.runner, api._spawn = lambda: runner, asyncio.ensure_future

    async def scenario():
        api.kick()
        await asyncio.sleep(0)
        assert started == [False]
    assert not background_lock.may_run()
    asyncio.run(scenario())


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
