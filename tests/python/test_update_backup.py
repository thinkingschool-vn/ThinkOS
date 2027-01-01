"""The copy of the data that the updater makes before it touches anything (server/update_backup.py)."""
import json
import os
import sqlite3
import stat
import sys
import tempfile

from _paths import ROOT, SERVER  # noqa: F401

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="thinkos-backup-test-")

import pytest  # noqa: E402

import update_backup as backup  # noqa: E402


@pytest.fixture
def data(tmp_path):
    state, brains = tmp_path / "state", tmp_path / "brains"
    (state / "packs-state").mkdir(parents=True)
    (state / "tools" / "node_modules").mkdir(parents=True)
    (state / "settings.json").write_text('{"workspace_name": "một"}', "utf-8")
    (state / ".accounts.json").write_text("{}", "utf-8")
    (state / ".secret_key").write_bytes(b"key")
    (state / "packs-state" / "one.json").write_text("{}", "utf-8")
    (state / "tools" / "node_modules" / "package.json").write_text("{}", "utf-8")
    (state / "javis.log").write_text("x" * 1000, "utf-8")
    for brain in ("Brain Default", "Hai"):
        (brains / brain / "Javis").mkdir(parents=True)
        (brains / brain / "Javis" / "reminders.json").write_text(json.dumps({"brain": brain}), "utf-8")
    (brains / "Hai" / "Javis" / "loop-state.json").write_text("{}", "utf-8")
    (brains / "Hai" / "note.md").write_text("a note", "utf-8")
    return state, brains


def files(folder):
    return {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()}


def test_what_is_copied(data):
    made = backup.make(*data, "0.817.0")
    assert made.parent == data[0] / "backup" and made.name.startswith("0.817.0-")
    assert files(made) == {
        "state/settings.json", "state/.accounts.json", "state/.secret_key", "state/packs-state/one.json",
        "brains/Brain Default/reminders.json", "brains/Hai/reminders.json", "brains/Hai/loop-state.json"}
    assert (made / "state" / "settings.json").read_bytes() == (data[0] / "settings.json").read_bytes()


def test_an_install_with_two_data_folders(data, tmp_path):
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "conversations.json").write_text("{}", "utf-8")
    assert "state-2/conversations.json" in files(backup.make(*data, "1", tmp_path / "other"))
    assert not any(name.startswith("state-2") for name in files(backup.make(*data, "1", data[0])))


def test_a_database_in_use_is_copied_whole(data):
    """Its newest rows are only in the -wal file while a server has it open."""
    source = sqlite3.connect(data[0] / "firings.sqlite3")
    source.execute("PRAGMA journal_mode=WAL")
    source.execute("CREATE TABLE t (n)")
    source.executemany("INSERT INTO t VALUES (?)", [(n,) for n in range(500)])
    source.commit()
    assert (data[0] / "firings.sqlite3-wal").stat().st_size
    made = backup.make(*data, "1")
    source.execute("INSERT INTO t VALUES (1)")      # the source is still usable
    source.close()
    copy = sqlite3.connect(made / "state" / "firings.sqlite3")
    assert copy.execute("SELECT count(*) FROM t").fetchone() == (500,)
    assert copy.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    copy.close()


def test_a_damaged_database_does_not_stop_updates_for_ever(data):
    (data[0] / "broken.db").write_bytes(b"not a database" * 100)
    (data[0] / "broken.db-wal").write_bytes(b"rest")
    made = backup.make(*data, "1")
    assert (made / "state" / "broken.db").read_bytes() == b"not a database" * 100
    assert (made / "state" / "broken.db-wal").read_bytes() == b"rest"


class Busy:
    """Another program has the file open and shares it with nobody."""
    def __init__(self, monkeypatch, path):
        real = open

        def refuse(file, *args, **how):
            if os.fspath(file) == os.fspath(path):
                raise PermissionError(13, "in use", os.fspath(file))
            return real(file, *args, **how)
        monkeypatch.setattr(backup, "open", refuse, raising=False)
        monkeypatch.setattr(backup.time, "sleep", lambda seconds: None)


@pytest.mark.parametrize("name", ["plugin-data/shop/index.json", "packs-store-cache.json", "codex_log_janitor.json"])
def test_a_file_that_does_not_matter_much_is_left_out_and_named(data, monkeypatch, name):
    path = data[0] / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}", "utf-8")
    Busy(monkeypatch, path)
    skipped = []
    made = backup.make(*data, "1", skipped=skipped)
    assert skipped == [str(path)] and f"state/{name}" not in files(made) and "state/settings.json" in files(made)


@pytest.mark.parametrize("name", ["settings.json", ".secret_key", ".accounts.json", "packs-state/one.json"])
def test_a_file_that_matters_stops_the_update(data, monkeypatch, name):
    Busy(monkeypatch, data[0] / name)
    with pytest.raises(backup.BackupError) as error:
        backup.make(*data, "1")
    assert str(data[0] / name) in str(error.value)


def test_a_database_that_a_cut_off_server_left_in_the_middle(data, tmp_path):
    """Its -journal is there, and only a program that may write can put it right."""
    live = tmp_path / "live.db"
    source = sqlite3.connect(live)
    source.execute("PRAGMA cache_size=1")
    source.execute("CREATE TABLE t (n, filler)")
    source.executemany("INSERT INTO t VALUES (1, ?)", [("x" * 900,) for _ in range(200)])
    source.commit()
    source.execute("UPDATE t SET n = 2")
    for end in ("", "-journal"):
        (data[0] / f"kanban.sqlite3{end}").write_bytes((tmp_path / f"live.db{end}").read_bytes())
    source.close()
    made = backup.make(*data, "1")
    copy = sqlite3.connect(made / "state" / "kanban.sqlite3")
    assert copy.execute("SELECT count(*), max(n) FROM t").fetchone() == (200, 1)
    assert copy.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    copy.close()


def test_brains_kept_elsewhere_are_copied_too(data, tmp_path):
    other = tmp_path / "elsewhere" / "Work"
    (other / "Javis").mkdir(parents=True)
    (other / "Javis" / "reminders.json").write_text("{}", "utf-8")
    listed = {"version": 1, "brains": ["Hai"], "outside": [str(tmp_path / "gone"), str(other)]}
    (data[0] / "accepted_brains.json").write_text(json.dumps(listed), "utf-8")
    assert "brains/outside/2-Work/reminders.json" in files(backup.make(*data, "1"))


@pytest.mark.skipif(os.name != "nt", reason="names of Windows")
@pytest.mark.parametrize("path, address", [
    (r"C:\My data\50% #1?.db", "file:///C:/My%20data/50%25%20%231%3F.db"),
    ("\\\\box\\share\\a b.db", "file:////box/share/a%20b.db")])
def test_the_address_of_a_database(path, address):
    """SQLite takes no name of a computer after the two slashes of an address."""
    assert backup._address(path) == address


def test_a_database_that_stays_locked_stops_the_update(data, monkeypatch):
    monkeypatch.setattr(backup, "LOCK_WAIT_S", 0.2)
    busy = sqlite3.connect(data[0] / "team.sqlite3")
    busy.execute("CREATE TABLE t (n)")
    busy.commit()
    busy.execute("BEGIN EXCLUSIVE")
    with pytest.raises(backup.BackupError) as error:
        backup.make(*data, "1")
    busy.close()
    assert "team.sqlite3" in str(error.value)
    assert not [path for path in (data[0] / "backup").iterdir() if path.is_dir()]


def test_three_are_kept_and_only_ours_are_removed(data, monkeypatch):
    (data[0] / "backup" / "mine").mkdir(parents=True)
    (data[0] / "backup" / ".half.part").mkdir()
    made = []
    for n in range(5):
        monkeypatch.setattr(backup, "_stamp", lambda n=n: f"20270101-00000{n}")
        made.append(backup.make(*data, "0.9").name)
    assert {path.name for path in (data[0] / "backup").iterdir()} == {"mine", ".gitignore", *made[2:]}


def test_two_in_one_second(data, monkeypatch):
    monkeypatch.setattr(backup, "_stamp", lambda: "20270101-000000")
    assert backup.make(*data, "1") != backup.make(*data, "1")


def test_too_little_room_is_said_before_anything_is_written(data, monkeypatch):
    monkeypatch.setattr(backup, "_free", lambda folder: 1000)
    with pytest.raises(backup.BackupError) as error:
        backup.make(*data, "1")
    assert "MB" in str(error.value) and str(data[0] / "backup") in str(error.value)
    assert not list((data[0] / "backup").glob("1-*"))


def test_a_version_with_odd_characters_stays_in_the_folder(data):
    assert backup.make(*data, "../../x").parent == data[0] / "backup"
    assert backup.make(*data, "").parent == data[0] / "backup"


def test_no_brains_folder_and_no_data(data, tmp_path):
    assert files(backup.make(data[0], tmp_path / "none", "1"))
    (tmp_path / "empty").mkdir()
    assert backup.make(tmp_path / "empty", tmp_path / "none", "1").is_dir()


def test_git_never_sees_it(data):
    """Also in an older version, whose .gitignore does not name the folder."""
    backup.make(*data, "1")
    assert (data[0] / "backup" / ".gitignore").read_text("utf-8").strip() == "*"
    assert "\nserver/backup/\n" in (ROOT / ".gitignore").read_text("utf-8")


@pytest.mark.skipif(os.name == "nt", reason="Windows takes over the rights of the state folder")
def test_only_the_owner_can_read_it(data):
    (data[0] / "a.db").touch()
    sqlite3.connect(data[0] / "b.db").execute("CREATE TABLE t (n)").connection.close()
    made = backup.make(*data, "1")
    for path in (made, *made.rglob("*")):
        assert stat.S_IMODE(path.stat().st_mode) == (0o700 if path.is_dir() else 0o600), path
    assert stat.S_IMODE(made.parent.stat().st_mode) == 0o700


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
