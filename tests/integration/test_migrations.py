"""The app's own database over several versions (migrations.py, backup.py; SPEC 4, A1). The database of before the numbered
steps was made with version 887c8c5 of main and holds made-up data of every kind."""

import sqlite3
import subprocess
import sys
import zipfile
from contextlib import closing
from pathlib import Path

import pytest

from dpdp_guard import backup, migrations, storage

OLD = Path(__file__).parents[1] / "fixtures" / "database_before_numbers.sql"


@pytest.fixture
def old(tmp_path, monkeypatch):
    path = tmp_path / "data" / "dpdp-guard.db"
    path.parent.mkdir()
    with closing(sqlite3.connect(path)) as c:
        c.executescript(OLD.read_text(encoding="utf-8"))
    monkeypatch.setattr(storage, "DB_PATH", path)
    monkeypatch.setattr(storage, "_db", None)
    yield path
    if storage._db is not None:
        storage._db.close()


def _rows(path) -> dict:
    with closing(sqlite3.connect(path)) as c:
        names = [
            r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        ]
        return {n: sorted(map(repr, c.execute(f"SELECT * FROM {n}").fetchall())) for n in names}


def test_a_database_of_before_opens_is_copied_first_and_loses_nothing(old):
    before = _rows(old)
    assert sum(map(len, before.values())) > 15
    c = storage.db()
    assert migrations.version(c) == migrations.latest()
    added = {  # the columns that the steps add to a table with rows
        "scans": ["keep_until"],
        "users": ["ends_on"],
        "invitations": ["ends_on"],
        "evidence": ["created_by_id", "reviewed_by_id", "alone"],
        "outbox": ["requested_by_id", "approved_by_id", "alone"],
    }
    for what in ("update", "delete"):
        c.execute(f"DROP TRIGGER audit_no_{what}")
    c.execute("DROP INDEX audit_no")
    c.execute("DELETE FROM audit WHERE action='audit.sealed'")  # the line that says what the update did
    added["audit"] = ["no", "seal", "key"]
    for table, columns in added.items():
        for column in columns:
            c.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
    c.commit()
    after = _rows(old)
    assert {t: rows for t, rows in after.items() if t in before} == before
    (copy,) = migrations.copies(old)
    assert _rows(copy) == before and "before-update" in copy.name


def test_everything_of_the_old_database_is_on_the_pages_functions(old):
    from dpdp_guard import issues

    assert {u["name"] for u in storage.list_users()} == {"Asha", "Priya"}
    assert len(storage.register_rows()) == 4 and storage.policy_get()["consent"]
    assert len(storage.list_evidence()) == 1 and len(storage.list_cases()) == 1
    found = [i for i in issues.every() if i["kind"] == "database" and i["result"] == "fix"]
    assert [(i["place"], i["result"], i["owner"], i["due"]) for i in found] == [
        ("buyers.aadhaar_number", "fix", "Ravi", "2027-01-20")
    ]


def test_it_is_copied_once_and_not_at_every_start(old):
    for _ in range(3):
        storage.db().close()
        storage._db = None
    storage.db()
    assert len(migrations.copies(old)) == 1


def test_a_new_database_needs_no_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "new.db")
    monkeypatch.setattr(storage, "_db", None)
    c = storage.db()
    assert migrations.version(c) == migrations.latest() and not migrations.copies(tmp_path / "new.db")
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    c.close()


def test_a_database_of_a_newer_version_is_left_alone(old):
    with closing(sqlite3.connect(old)) as c:
        c.execute(f"PRAGMA user_version={migrations.latest() + 1}")
        c.commit()
    before = _rows(old)
    with pytest.raises(migrations.NotOpened, match="newer version"):
        storage.db()
    assert _rows(old) == before and not migrations.copies(old)


def test_a_step_that_fails_changes_nothing(old, monkeypatch):
    def half(c):
        c.execute("CREATE TABLE half_done(x)")
        c.execute("INSERT INTO half_done VALUES(1)")
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(migrations, "STEPS", [*migrations.STEPS, ("A step that fails", half)])
    with pytest.raises(sqlite3.OperationalError):
        storage.db()
    monkeypatch.undo()
    with closing(sqlite3.connect(old)) as c:
        assert not c.execute("SELECT 1 FROM sqlite_master WHERE name='half_done'").fetchone()
        assert migrations.version(c) == migrations.latest()


def test_without_a_copy_nothing_is_changed(old):
    (old.parent / "copies").write_text("a file stands where the folder should be")
    before = _rows(old)
    with pytest.raises(migrations.NotOpened, match="nothing was changed"):
        storage.db()
    assert _rows(old) == before


def test_only_the_last_three_copies_are_kept(old):
    c = storage.db()
    made = [migrations.copy(c, old, f"n{n}") for n in range(5)]
    assert migrations.copies(old) == made[-3:]


# ---------------------------------------------------------------- backup and restore
def _run(path, *words):
    code = "import sys; from dpdp_guard.cli import main; sys.argv = ['dpdp-guard', *sys.argv[1:]]; main()"
    import os

    env = {**os.environ, "DPDP_DB": str(path)}
    return subprocess.run([sys.executable, "-c", code, *words], env=env, capture_output=True, text=True, timeout=60)


def test_backup_and_restore_bring_everything_back(old, tmp_path):
    storage.db()
    file = tmp_path / "my backup.zip"
    r = _run(old, "backup", "--to", str(file))  # while this program has it open, as the app would
    assert r.returncode == 0 and file.is_file(), r.stdout + r.stderr
    before = _rows(old)
    storage.audit("Asha", "changed.later", "x")
    storage.db().close()
    storage._db = None
    r = _run(old, "restore", str(file))
    assert r.returncode == 0 and "Restored" in r.stdout, r.stdout + r.stderr
    assert _rows(old) == before
    last = migrations.copies(old)[-1]
    assert "before-restore" in last.name and any("changed.later" in x for x in _rows(last)["audit"])


def test_restore_refuses_while_the_app_runs(old, tmp_path):
    file = backup.backup(old, tmp_path / "b.zip")
    storage.db()  # the app has it open
    before = _rows(old)
    r = _run(old, "restore", str(file))
    assert r.returncode == 1 and "Stop it first" in r.stdout
    assert _rows(old) == before


def test_restore_into_an_empty_folder(old, tmp_path):
    file = backup.backup(old, tmp_path / "b.zip")
    new = tmp_path / "other computer" / "dpdp-guard.db"
    backup.restore(new, file)
    assert _rows(new) == _rows(old)


def test_a_damaged_or_foreign_file_changes_nothing(old, tmp_path):
    before = _rows(old)
    good = backup.backup(old, tmp_path / "b.zip")
    other = tmp_path / "text.zip"
    other.write_text("no zip")
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(good) as a, zipfile.ZipFile(bad, "w") as b:
        b.writestr("about.json", a.read("about.json"))
        b.writestr("dpdp-guard.db", a.read("dpdp-guard.db")[:-10] + b"0123456789")
    for file in (other, bad, tmp_path / "missing.zip"):
        with pytest.raises(backup.Refused):
            backup.restore(old, file)
    assert _rows(old) == before


def test_the_key_to_saved_passwords_is_only_in_a_backup_that_was_asked_for_it(old, tmp_path):
    (old.parent / "secret-key").write_bytes(b"made-up-key")
    assert "secret-key" not in zipfile.ZipFile(backup.backup(old, tmp_path / "a.zip")).namelist()
    with_key = backup.backup(old, tmp_path / "b.zip", with_key=True)
    new = tmp_path / "n" / "dpdp-guard.db"
    backup.restore(new, with_key)
    assert (new.parent / "secret-key").read_bytes() == b"made-up-key"


def test_a_backup_never_replaces_a_file(old, tmp_path):
    (tmp_path / "a.zip").write_text("mine")
    with pytest.raises(backup.Refused):
        backup.backup(old, tmp_path / "a.zip")
    assert (tmp_path / "a.zip").read_text() == "mine"


def test_the_app_says_in_words_that_the_database_is_newer(old):
    with closing(sqlite3.connect(old)) as c:
        c.execute("PRAGMA user_version=999")
        c.commit()
    r = _run(old, "web", "--port", "1")
    assert r.returncode == 1 and "newer version" in r.stdout and "Traceback" not in r.stderr


def test_every_step_can_run_again_on_a_database_that_has_it(tmp_path):
    """A database can say version 0 although its tables are new, for example after a restore by hand."""
    with closing(sqlite3.connect(tmp_path / "again.db")) as c:
        c.row_factory = sqlite3.Row
        storage.tables(c)
        for _ in range(2):
            for _words, step in migrations.STEPS:
                step(c)
