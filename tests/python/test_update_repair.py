"""Files between two versions, after a merge or a reset that stopped halfway (server/update_steps.py), with real git."""
import os
import subprocess
import sys
import tempfile

from _paths import ROOT, SERVER  # noqa: F401

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="thinkos-repair-test-")
os.environ["THINKOS_UPDATE_REPO"] = "acme/thinkos"

import pytest  # noqa: E402

import update_steps  # noqa: E402
import update_state as us  # noqa: E402
import updater  # noqa: E402


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A folder at version one. `tree.stuck` are the files that cannot be written: git says so and changes nothing else."""
    monkeypatch.setattr(update_steps, "REPAIR_WAIT_S", 0)
    monkeypatch.setattr(update_steps, "RETRY_S", 0)

    class Tree:
        root, stuck, said = tmp_path, {}, []

        def run(self, command):
            done = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, encoding="utf-8")
            if command[:3] == ["git", "reset", "--hard"]:
                for name, text in self.stuck.items():
                    wanted = self.run(["git", "show", f"{command[3]}:{name}"]).stdout
                    (tmp_path / name).write_text(text, "utf-8", newline="\n")
                    if wanted != text:
                        return subprocess.CompletedProcess(command, 128, "", f"error: unable to unlink old '{name}'\nfatal: no")
            return done

        def git(self, *args):
            done = self.run(["git", *args])
            assert done.returncode == 0, done.stderr
            return done.stdout.strip()

        def version(self, **content):
            for name, text in content.items():
                (tmp_path / "docs").mkdir(exist_ok=True)
                (tmp_path / name.replace("__", "/")).write_text(text, "utf-8", newline="\n")
            self.git("add", "-A")
            self.git("commit", "-qm", "a version")
            return self.git("rev-parse", "HEAD")

        def text(self, name):
            path = tmp_path / name
            return path.read_text("utf-8") if path.exists() else None

    made = Tree()
    made.git("init", "-q", "-b", "main")
    for name, value in (("user.name", "Test"), ("user.email", "test@example.invalid"), ("core.autocrlf", "false")):
        made.git("config", name, value)
    made.old = made.version(a="one", b="one")
    made.new = made.version(a="two", b="two", docs__new="two", docs__other="two")
    made.git("reset", "-q", "--hard", made.old)
    return made


def write(tree, **content):
    for name, text in content.items():
        path = tree.root / name.replace("__", "/")
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, "utf-8", newline="\n")


def test_the_files_of_the_half_merge_go_and_those_of_the_owner_stay(tree):
    write(tree, a="two", docs__new="two", docs__other="of the owner", mine="mine")
    assert update_steps.make_whole(tree.run, tree.root, tree.old, tree.new, tree.said.append) == ""
    assert (tree.text("a"), tree.text("docs/new"), tree.text("docs/other"), tree.text("mine")) == ("one", None, None, "mine")
    assert tree.text("docs/other.before-update") == "of the owner" and "before-update" in tree.said[-1]


def test_an_empty_folder_of_the_half_merge_goes_too(tree):
    write(tree, docs__new="two", docs__other="")
    assert update_steps.make_whole(tree.run, tree.root, tree.old, tree.new, tree.said.append) == ""
    assert not (tree.root / "docs").exists()


def repair(tree):
    return update_steps.undo_or_finish_merge(tree.run, tree.root, tree.old, tree.new, tree.said.append)


def test_first_the_old_version_then_the_new_one(tree):
    tree.stuck = {"b": "one"}
    write(tree, a="two")
    assert repair(tree) == (tree.old, "") and tree.text("a") == "one"
    tree.stuck = {"a": "two"}           # written before another program opened it
    assert repair(tree) == (tree.new, "") and tree.text("b") == tree.text("docs/new") == "two"
    assert tree.git("rev-parse", "HEAD") == tree.new


def test_neither_is_possible(tree):
    tree.stuck = {"a": "two", "b": "one"}
    at, why = repair(tree)
    assert at == "" and "unable to unlink" in why and "fatal" not in why


def test_commits_of_the_owner_are_never_left_behind_for_the_new_version(tree):
    mine = tree.version(c="mine")
    tree.stuck = {"a": "two"}
    assert update_steps.undo_or_finish_merge(tree.run, tree.root, mine, tree.new, tree.said.append)[0] == ""
    assert tree.git("rev-parse", "HEAD") == mine


@pytest.fixture
def updating(monkeypatch, tree):
    """The updater around a merge that stopped halfway. Gives what it started."""
    started = []

    def half_merge():
        us.write_state({"merging": tree.new})
        write(tree, a="two", docs__new="two")
        return subprocess.CompletedProcess(["git", "merge"], 1, "", "error: unable to unlink old 'b'"), False
    for name, value in {"ROOT": tree.root, "run": tree.run, "service_mode": lambda: "nohup", "merge_release": half_merge,
                        "back_up": lambda version: ("", []), "stop_server": lambda *a: True,
                        "start_server": lambda *a: started.append(tree.text("a")), "poll_health": lambda *a: True,
                        "pip_install": lambda: subprocess.CompletedProcess([], 0), "mark_server_logs": dict,
                        "read_current_version": lambda: "1"}.items():
        monkeypatch.setattr(updater, name, value)
    monkeypatch.setattr(updater.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(sys, "argv", ["updater.py", "--old-sha", tree.old, "--old-version", "1"])
    us.STATE_FILE.unlink(missing_ok=True)
    return started


def test_nothing_is_started_on_mixed_files_and_the_next_run_knows(tree, updating):
    write(tree, b="my edit")
    tree.stuck = {"a": "two", "b": "one"}
    assert updater.main() == 1 and updating == []
    state = us.read_state()
    assert state["merging"] == tree.new and state["stash"][:12] in state["error"] and "--rollback" in state["error"]
    assert us.rollback_target(state, tree.old) == (tree.old, "1")
    tree.stuck = {}             # the program is closed: the next press goes through the same merge
    assert updater.main() == 1 and updating == ["one"]
    state = us.read_state()
    assert (tree.text("b"), tree.text("docs/new")) == ("my edit", None) and not state["merging"] and not state["stash"]
    assert "unable to unlink" in state["error"]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
