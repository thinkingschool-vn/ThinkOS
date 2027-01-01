"""The lock one process keeps on a file (file_lock.py): tried with real processes."""
import errno
import os
import subprocess
import sys
import time

import pytest

from _paths import SERVER

import file_lock

HOLD = ("import sys, time; sys.path.insert(0, sys.argv[1]); import file_lock\n"
        "print(file_lock.take(sys.argv[2]).state, flush=True)\n")
WAIT = "time.sleep(120)\n"
# A child that keeps every handle it is given, like a program the server started and left behind.
WITH_CHILD = ("import subprocess\n"
              "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], close_fds=False)\n"
              "print(child.pid, flush=True)\n" + WAIT)
WITH_FORK = ("import os\nchild = os.fork()\nif child == 0:\n    time.sleep(120)\n    os._exit(0)\n"
             "print(child, flush=True)\n" + WAIT)


@pytest.fixture
def start(tmp_path):
    started = []

    def run(body=WAIT, path=tmp_path / "x.lock"):
        process = subprocess.Popen([sys.executable, "-c", HOLD + body, str(SERVER), str(path)],
                                   stdout=subprocess.PIPE, text=True)
        started.append(process)
        return process, process.stdout.readline().strip()

    yield run
    for process in started:
        process.kill()
        process.wait()
        process.stdout.close()


def state_within(path, wanted, seconds=10):
    deadline = time.monotonic() + seconds
    while True:
        state = subprocess.run([sys.executable, "-c", HOLD, str(SERVER), str(path)], capture_output=True, text=True,
                               timeout=30).stdout.strip()
        if state == wanted or time.monotonic() > deadline:
            return state
        time.sleep(0.1)


def test_one_holder_and_the_next_after_it_was_killed(start, tmp_path):
    first, state = start()
    assert state == file_lock.TAKEN
    assert start()[1] == file_lock.BUSY
    first.kill()
    first.wait()
    assert state_within(tmp_path / "x.lock", file_lock.TAKEN) == file_lock.TAKEN


def test_the_pid_can_be_read_while_the_lock_is_held(start, tmp_path):
    start()
    text = (tmp_path / "x.lock").read_text("ascii")
    assert text.strip().isdigit() and file_lock.holder(tmp_path / "x.lock") == int(text)
    # Whoever did not get the lock leaves the number alone.
    assert start()[1] == file_lock.BUSY
    assert (tmp_path / "x.lock").read_text("ascii") == text


def test_the_pid_of_a_former_holder_is_replaced_whole(start, tmp_path):
    (tmp_path / "x.lock").write_text("99999999999999999999\n", "ascii")
    assert start()[1] == file_lock.TAKEN
    assert file_lock.holder(tmp_path / "x.lock") < 2 ** 32


def test_twice_in_one_process(start, tmp_path):
    process, state = start("print(file_lock.take(sys.argv[2]).state, flush=True)\n" + WAIT)
    assert (state, process.stdout.readline().strip()) == (file_lock.TAKEN, file_lock.TAKEN)
    assert start()[1] == file_lock.BUSY   # the second call did not let go of the first


@pytest.mark.parametrize("body", [WITH_CHILD, pytest.param(WITH_FORK, marks=pytest.mark.skipif(
    not hasattr(os, "fork"), reason="needs fork"))])
def test_a_child_does_not_keep_the_lock(start, tmp_path, body):
    import psutil
    holder, state = start(body)
    assert state == file_lock.TAKEN
    child = psutil.Process(int(holder.stdout.readline()))
    try:
        holder.kill()
        holder.wait()
        assert state_within(tmp_path / "x.lock", file_lock.TAKEN) == file_lock.TAKEN
        assert child.is_running()
    finally:
        child.kill()


def test_a_released_lock_can_be_taken_by_another_and_again(start, tmp_path):
    path = tmp_path / "x.lock"
    file_lock.release(path)                      # never taken: nothing happens
    assert file_lock.take(path).state == file_lock.TAKEN
    assert start()[1] == file_lock.BUSY
    file_lock.release(path)
    assert start()[1] == file_lock.TAKEN
    assert file_lock.take(path).state == file_lock.BUSY
    assert path.exists()


def test_a_folder_that_is_missing_is_an_error_and_not_a_disk_without_locks(tmp_path):
    got = file_lock.take(tmp_path / "missing" / "x.lock")
    assert got.state == file_lock.FAILED and got.why


def test_a_name_that_cannot_be_a_lock_file_is_told_apart(tmp_path):
    (tmp_path / "x.lock").mkdir()
    got = file_lock.take(tmp_path / "x.lock")
    assert got.state == file_lock.UNSUPPORTED and got.why


def _raises(number):
    def fail(*_args):
        raise OSError(number, "x")
    return fail


def test_a_read_only_folder_without_the_file_holds_no_lock(tmp_path, monkeypatch):
    def read_only(_path, flags, *_mode):
        raise OSError(errno.EROFS if flags & os.O_CREAT else errno.ENOENT, "x")
    monkeypatch.setattr(file_lock.os, "open", read_only)
    assert file_lock.take(tmp_path / "x.lock").state == file_lock.UNSUPPORTED


@pytest.mark.parametrize("call, number, state", [
    ("_open", errno.EMFILE, file_lock.FAILED), ("_open", errno.EIO, file_lock.FAILED),
    ("_lock", errno.EIO, file_lock.FAILED), ("_lock", errno.EINTR, file_lock.FAILED),
    ("_lock", errno.ENOLCK, file_lock.UNSUPPORTED), ("_lock", errno.EINVAL, file_lock.UNSUPPORTED),
    ("_lock", errno.ENOTSUP, file_lock.UNSUPPORTED), ("_lock", errno.EBADF, file_lock.UNSUPPORTED)])
def test_only_the_answer_of_the_lock_call_says_that_there_are_no_locks(tmp_path, monkeypatch, call, number, state):
    monkeypatch.setattr(file_lock, call, _raises(number))
    assert file_lock.take(tmp_path / "x.lock").state == state


def test_a_lock_that_had_a_holder_is_never_called_unsupported(start, tmp_path, monkeypatch):
    start()
    assert file_lock.take(tmp_path / "x.lock").state == file_lock.BUSY
    monkeypatch.setattr(file_lock, "_lock", _raises(errno.ENOLCK))
    assert file_lock.take(tmp_path / "x.lock").state == file_lock.FAILED


def test_no_number_when_there_is_none(tmp_path):
    assert file_lock.holder(tmp_path / "x.lock") is None
    (tmp_path / "x.lock").write_text("not a number", "ascii")
    assert file_lock.holder(tmp_path / "x.lock") is None


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
