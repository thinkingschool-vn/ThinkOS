"""Whole updates with the real updater, git and stop scripts, in folders of their own (docs/dev/rust/dot-6-dac-ta.md, 7).

The release channel is a folder. The server is a small program that holds server.lock and answers /health; with Rust in
front it is two, the front one starting the other again when it ends. Free ports, a data folder of its own, no network.

A play takes long because the stop script of Windows does, so they run four at a time and each test waits for its own."""
import json
import shutil
from concurrent.futures import ThreadPoolExecutor

import pytest

from _update_world import WINDOWS, Held, Play, git, wait

pytestmark = pytest.mark.skipif(not WINDOWS and not (shutil.which("bash") and shutil.which("lsof")), reason="needs lsof")
PLAYS = []
SLOW_PIP = """import pathlib, time
pathlib.Path({runs!r}).touch()
while not pathlib.Path({go_on!r}).exists(): time.sleep(0.05)
"""


def scene(*fronts, then=(None,)):
    """A play for each way ThinkOS runs, and for each value of `then`."""
    def add(act):
        PLAYS.extend(pytest.param(act, front, one, id="-".join(filter(None, (act.__name__, front, one))))
                     for front in fronts for one in then)
        return act
    return add


def perform(base, act, front, then):
    play = Play(base, front)
    play.front = front
    try:
        play.start()
        assert play.health() == ("1.0.0", front)
        act(play, *([then] if then else []))
    finally:
        play.quit()
        if not wait(lambda: play.health() is None, 5):
            play.stop()
        assert wait(lambda: play.health() is None, 10)


@pytest.fixture(scope="module")
def running(request, tmp_path_factory):
    chosen = [item.callspec.params for item in request.session.items if item.originalname == "test_play"]
    with ThreadPoolExecutor(4) as pool:
        yield {(one["act"], one["front"], one["then"]): pool.submit(
            perform, tmp_path_factory.mktemp("play"), one["act"], one["front"], one["then"]) for one in chosen}


@scene("python", "rust")
def an_update_and_back_by_hand(play):
    first = play.head()
    play.release("2.0.0")
    code, state, said = play.finish(play.update())
    assert code == 0 and state["result"] == "success", said
    assert play.health() == ("2.0.0", play.front), said
    kept = [path.name for path in (play.state / "backup").iterdir() if path.is_dir()]
    assert len(kept) == 1 and kept[0].startswith("1.0.0-")
    (play.root / "requirements.txt").write_text("# mine\n", "utf-8")
    code, state, said = play.finish(play.updater("--rollback"))
    assert code == 0 and state["result"] == "rolled_back" and "1.0.0" in said, said
    assert play.health() == ("1.0.0", play.front) and play.head() == first
    assert (play.root / "requirements.txt").read_text("utf-8") == "# mine\n"
    assert play.hashes() == play.data
    code, _, said = play.finish(play.updater("--rollback"))      # there is only one step back
    assert code == 1 and play.health() == ("1.0.0", play.front), said


@scene("python", "rust")
def a_version_that_does_not_start_is_undone(play):
    first = play.head()
    play.release("2.0.0")
    assert play.finish(play.update())[0] == 0
    good = play.head()
    play.release("3.0.0", broken=True)
    code, state, said = play.finish(play.update())
    assert state["result"] == "rolled_back" and "does not start" in state["cause"], said
    assert play.health() == ("2.0.0", play.front) and play.head() == good and play.hashes() == play.data
    assert first != good
    code, state, said = play.finish(play.updater("--rollback"))         # the version before the good one is still known
    assert code == 0 and state["result"] == "rolled_back" and play.health() == ("1.0.0", play.front), said
    assert play.head() == first and play.hashes() == play.data


@scene("python", "rust")
def the_power_goes_while_libraries_are_installed(play):
    """The new code is there, the server is down, and nobody has said how the update ended."""
    first = play.head()
    play.release("2.0.0", broken=True)
    pip, runs, go_on = play.root / "pip.py", play.state / "pip-runs", play.state / "pip-goes-on"
    pip.write_text(SLOW_PIP.format(runs=str(runs), go_on=str(go_on)), "utf-8")      # `python -m pip` looks here first
    cut = play.update()
    assert wait(runs.exists), cut.kill() or cut.communicate()[0]
    assert play.said()["phase"] == "installing"
    cut.kill()
    cut.communicate()
    go_on.touch()
    pip.unlink()
    play.stop()
    assert play.said().get("result") is None and play.version() == "2.0.0"
    code, state, said = play.finish(play.updater("--rollback"))
    assert code == 0 and play.head() == first and play.health() == ("1.0.0", play.front), said
    assert play.hashes() == play.data


@scene("python", "rust", then=("update", "rollback"))
def the_power_goes_while_git_writes_the_files(play, then):
    """git leaves its lock and a new file it never noted, which the next merge would refuse to overwrite. The owner's own
    change is in the stash."""
    first = play.head()
    (play.root / "requirements.txt").write_text("# mine\n", "utf-8")
    git(play.root, "stash", "push", "-q")
    stash = git(play.root, "rev-parse", "refs/stash")
    play.release("2.0.0", server__new="new")
    git(play.root, "fetch", "-q", str(play.remote), "main")
    (play.root / "server" / "new.txt").write_text("new", "utf-8", newline="\n")
    (play.root / "VERSION").write_text("2.0.0\n", "utf-8", newline="\n")
    (play.root / ".git" / "index.lock").touch()
    (play.state / "update_state.json").write_text(json.dumps({
        "phase": "pulling", "locked": True, "merging": git(play.root, "rev-parse", "FETCH_HEAD"), "stash": stash,
        "stashed": True, "old_sha": first, "old_version": "1.0.0", "port": str(play.port)}), "utf-8")
    code, _, said = play.finish(play.updater("--rollback") if then == "rollback" else play.updater(
        "--old-sha", first, "--old-version", "1.0.0", "--port", str(play.port)))
    assert code == 0, said
    assert play.health() == ("1.0.0" if then == "rollback" else "2.0.0", play.front), said
    assert (play.root / "server" / "new.txt").exists() == (then == "update"), said
    assert (play.root / "requirements.txt").read_text("utf-8") == "# mine\n", said
    assert play.hashes() == play.data


@scene("python", "rust")
def no_backup_no_update(play):
    (play.state / "backup").write_text("in the way", "utf-8")
    play.release("2.0.0")
    first = play.head()
    code, state, said = play.finish(play.update())
    assert code == 1 and state["result"] == "error" and state["error"], said
    assert play.health() == ("1.0.0", play.front) and play.head() == first


def release_with_documents(play):
    """Version 1.0.0 with a document, which 2.0.0 changes among files around it."""
    for name in ("a_old", "docs/guide", "z_old"):
        (play.remote / name).parent.mkdir(exist_ok=True)
    play.release("1.0.0", **{"a_old": "one", "docs__guide": "one", "z_old": "one"})
    git(play.root, "pull", "-q", str(play.remote), "main")
    play.release("2.0.0", **{"a_old": "two", "aa_new": "two", "docs__guide": "two", "z_old": "two", "zz_new": "two"})


@scene("python", "rust")
def a_file_in_use_during_the_merge(play):
    """The server comes back on the whole old version, with the owner's own change, and the next press works."""
    release_with_documents(play)
    (play.root / "requirements.txt").write_text("# mine\n", "utf-8")
    first = play.head()
    with Held(play.root / "docs" / "guide.txt"):
        code, state, said = play.finish(play.update())
    assert code == 1 and state["result"] == "pull_failed" and "docs/guide.txt" in state["error"], said
    assert play.health() == ("1.0.0", play.front) and (play.head(), play.version()) == (first, "1.0.0"), said
    assert git(play.root, "status", "--porcelain") == "M requirements.txt", said       # and no file of 2.0.0 is left
    assert git(play.root, "stash", "list") == "" and not state["merging"] and not state["stash"], said
    code, state, said = play.finish(play.update())
    assert code == 0 and play.health() == ("2.0.0", play.front), said
    assert (play.root / "requirements.txt").read_text("utf-8") == "# mine\n" and play.hashes() == play.data


@scene("python", then=("update", "rollback"))
def files_between_two_versions(play, then):
    """What an updater leaves that gave up: HEAD is the old version, some files are of the new one."""
    release_with_documents(play)
    first = play.head()
    git(play.root, "fetch", "-q", str(play.remote), "main")
    new = git(play.root, "rev-parse", "FETCH_HEAD")
    for name in ("aa_new.txt", "a_old.txt"):
        (play.root / name).write_text("two", "utf-8")
    (play.root / "zz_new.txt").write_text("tw", "utf-8")        # cut off in the middle
    (play.root / "VERSION").write_text("2.0.0\n", "utf-8", newline="\n")
    (play.state / "update_state.json").write_text(json.dumps({
        "phase": "error", "result": "pull_failed", "old_sha": first, "old_version": "1.0.0",
        **({"merging": new} if then == "update" else {})}), "utf-8")
    code, _, said = play.finish(play.updater("--rollback") if then == "rollback" else play.updater(
        "--old-sha", first, "--old-version", "1.0.0", "--port", str(play.port)))
    assert code == 0, said
    assert play.health() == ("1.0.0" if then == "rollback" else "2.0.0", play.front), said
    assert (play.root / "a_old.txt").read_text("utf-8") == ("one" if then == "rollback" else "two"), said
    assert (play.root / "aa_new.txt").exists() == (then == "update"), said
    assert (play.root / "zz_new.txt.before-update").read_text("utf-8") == "tw"


@scene("python")
def a_rollback_follows_the_env_file_and_not_the_last_start(play):
    play.release("2.0.0")
    assert play.finish(play.update())[0] == 0
    state = {**play.said(), "host": "127.0.0.2", "port": "1"}
    (play.state / "update_state.json").write_text(json.dumps(state), "utf-8")
    code, state, said = play.finish(play.updater("--rollback"))
    assert code == 0 and state["result"] == "rolled_back" and play.health() == ("1.0.0", play.front), said


@scene("python")
def an_update_without_a_backup_is_the_owners_choice(play):
    (play.state / "backup").write_text("in the way", "utf-8")
    play.release("2.0.0")
    code, state, said = play.finish(play.update())
    assert code == 1 and state["backup_failed"] is True and "--no-backup" in state["error"], said
    code, state, said = play.finish(play.updater("--no-backup"))        # typed in a terminal, without the rest
    assert code == 0 and not state["backup_failed"] and play.health() == ("2.0.0", play.front), said


@scene("python")
def an_error_in_the_updater_itself_leaves_a_server(play):
    play.release("2.0.0")
    path = play.root / "server" / "updater.py"
    path.write_text(path.read_text("utf-8").replace('def pip_install():\n', 'def pip_install():\n    raise OSError("no pip")\n'), "utf-8")
    git(play.root, "update-index", "--assume-unchanged", "server/updater.py")
    code, state, said = play.finish(play.update())
    assert code == 1 and "no pip" in state["error"] and play.health() == ("2.0.0", play.front), said


@pytest.mark.parametrize("act, front, then", PLAYS)
def test_play(running, act, front, then):
    running[act, front, then].result()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
