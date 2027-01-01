"""The audit log (SPEC 4, C5, and M6 of the review): numbered, sealed, and in one save with the change that it tells."""

import ast
import json
import sqlite3
import time
import zipfile
from io import BytesIO
from pathlib import Path

import pytest
from helpers import as_user, member

from dpdp_guard import auditlog, vault


@pytest.fixture
def log(env):
    """An organisation with a few lines in its log."""
    _, _, storage = env
    asha = member(storage, "asha", [])
    for n in range(8):
        storage.audit("Asha", "test.line", f"t{n}", "a made-up detail")
    assert storage.audit_check() == {**storage.audit_check(), "ok": True, "problems": [], "lines": 9, "other_key": 0}
    return storage, asha


def outside(storage, *sql):
    """Somebody with the file of the database and nothing else."""
    c = sqlite3.connect(storage.DB_PATH)
    for what in ("update", "delete"):
        c.execute(f"DROP TRIGGER IF EXISTS audit_no_{what}")
    for s in sql:
        c.execute(s)
    c.commit()
    c.close()
    return storage.audit_check()["problems"]


@pytest.mark.parametrize("sql, said", [
    (["UPDATE audit SET detail='other' WHERE no=4"], ["Line 4 was changed"]),
    (["UPDATE audit SET actor='Ravi' WHERE no=4"], ["Line 4 was changed"]),
    (["UPDATE audit SET at=at-86400 WHERE no=4"], ["Line 4 was changed"]),
    (["UPDATE audit SET action='login' WHERE no=9"], ["Line 9 was changed"]),
    (["DELETE FROM audit WHERE no=4"], ["Line 4 is missing"]),
    (["DELETE FROM audit WHERE no IN (4,5,6)"], ["Lines 4 to 6 are missing"]),
    (["DELETE FROM audit WHERE no=1"], ["Line 1 is missing"]),
    (["DELETE FROM audit WHERE no=9"], ["The last line is missing"]),
    (["DELETE FROM audit WHERE no>7"], ["The last 2 lines are missing"]),
    (["DELETE FROM audit WHERE no>7", "UPDATE audit_head SET no=7"], ["The end of the log does not fit"]),
    (["DELETE FROM audit_head"], ["The end of the log does not fit"]),
    (["INSERT INTO audit(at, actor, action, target, detail, org_id) VALUES(1,'x','login','','','default')"], ["A line without a number was added"]),
    (["DELETE FROM audit WHERE no=4", "UPDATE audit SET no=no-1 WHERE no>4", "UPDATE audit_head SET no=8"], ["Line 4 was changed"]),
    (["UPDATE audit SET detail=(SELECT detail FROM audit WHERE no=5), target=(SELECT target FROM audit WHERE no=5), seal=(SELECT seal FROM audit WHERE no=5) WHERE no=4"], ["Line 4 was changed"]),
])  # fmt: skip
def test_what_somebody_does_to_the_database_shows(log, sql, said):
    storage, asha = log
    problems = outside(storage, *sql)
    assert problems[: len(said)] == said


def test_the_page_says_it(env, log):
    storage, asha = log
    c = as_user(env, asha["id"])
    assert "9 lines, none changed and none missing" in c.get("/audit").text
    outside(storage, "UPDATE audit SET detail='other' WHERE no=4")
    page = c.get("/audit").text
    assert "This log is not as it was written" in page and "Line 4 was changed" in page


def test_our_own_program_cannot_change_a_line(log):
    storage, _ = log
    for sql in ("UPDATE audit SET detail='x' WHERE no=3", "DELETE FROM audit WHERE no=3", "DELETE FROM audit"):
        with pytest.raises(sqlite3.IntegrityError, match="only added to"):
            storage._exec(sql)
    assert storage.audit_check()["ok"]


def test_a_new_server_key_is_no_false_alarm(log, monkeypatch):
    from cryptography.fernet import Fernet

    storage, _ = log
    monkeypatch.setenv("DPDP_SECRET_KEY", Fernet.generate_key().decode())
    storage.audit("Asha", "test.line", "after")
    r = storage.audit_check()
    assert r["ok"] and r["other_key"] == 9 and r["lines"] == 10
    assert outside(storage, "UPDATE audit SET detail='x' WHERE no=10") == ["Line 10 was changed"]


def test_no_change_without_its_line_and_no_line_without_its_change(log, monkeypatch):
    storage, asha = log
    ravi = member(storage, "ravi", ["viewer"])
    before = storage.audit_check()["lines"]

    def broken(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(auditlog, "_seal", broken)
    for change in (
        lambda: storage.set_answer("children", "Yes", "", "Asha"),
        lambda: storage.add_db_host("db.internal", "", "Asha"),
        lambda: storage.work_save("t", "g", "Ravi", "2027-02-01", "Asha"),
        lambda: storage.add_evidence({"obligation_id": "G2", "kind": "document", "title": "x", "status": "submitted"}, "Asha"),
        lambda: storage.set_user_roles(ravi["id"], ["admin"], asha),
        lambda: storage.set_user_status(ravi["id"], "removed", asha),
        lambda: storage.invite("new@x.in", ["viewer"], asha),
    ):  # fmt: skip
        with pytest.raises(OSError):
            change()
    monkeypatch.undo()
    monkeypatch.setenv("DPDP_DB", str(storage.DB_PATH))
    storage.audit("Asha", "test.line", "next")  # the next save must not bring a half one with it
    assert not storage.get_profile() and not storage.list_db_hosts() and not storage.work_list("t")
    assert not storage.list_evidence() and not storage.list_invitations()
    assert storage.get_user(ravi["id"])["roles"] == ["viewer"] and storage.get_user(ravi["id"])["status"] == "active"
    assert storage.audit_check()["ok"] and storage.audit_check()["lines"] == before + 1


def test_every_save_in_storage_has_its_line_in_the_same_save():
    """audit() is for what is saved nowhere else. A function of storage.py that changes something uses audit_put or said=."""
    import dpdp_guard.storage as storage

    tree = ast.parse(Path(storage.__file__).read_text(encoding="utf-8"))
    wrong = [
        f.name
        for f in tree.body
        if isinstance(f, ast.FunctionDef)
        for c in ast.walk(f)
        if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == "audit"
    ]
    assert wrong == []
    assert "INSERT INTO audit VALUES" not in Path(storage.__file__).read_text(encoding="utf-8")


def test_two_programs_write_at_the_same_time(log):
    """The command line beside the app. No number twice, and the chain holds."""
    import subprocess
    import sys

    from dpdp_guard import childenv

    storage, _ = log
    code = "from dpdp_guard import storage\nfor i in range(40): storage.audit('B', 'test.line', str(i))"
    env = childenv.python() | {"DPDP_DB": str(storage.DB_PATH)}
    other = [subprocess.Popen([sys.executable, "-c", code], env=env) for _ in range(2)]
    for i in range(40):
        storage.audit("A", "test.line", str(i))
    assert [p.wait(60) for p in other] == [0, 0]
    r = storage.audit_check()
    assert r["ok"] and r["lines"] == 9 + 120


def test_the_evidence_pack_names_the_last_line(env, log, tmp_path):
    import safety_net

    storage, asha = log
    report = json.loads(json.dumps(safety_net.scan("files", tmp_path / "f"), default=list))
    storage.create_scan("s1", "", "https://example.in", "Made up", initiated_by=asha["id"], scan_type="org")
    storage.update_scan("s1", status="done", report=report)
    last = storage.audit_check()
    r = as_user(env, asha["id"]).get("/scan/s1/pack.zip")
    assert r.status_code == 200, r.text[:300]
    with zipfile.ZipFile(BytesIO(r.content)) as z:
        manifest = json.loads(z.read("manifest.json"))
        lines = json.loads(z.read("audit.json"))
    assert manifest["audit_last"] == {"last": last["last"], "seal": last["seal"], "ok": True}
    assert lines[0]["no"] == last["last"] and lines[0]["seal"] == last["seal"]


def test_a_long_log_is_checked_quickly(log):
    storage, _ = log
    with storage.together() as conn:
        for i in range(5000):
            auditlog.put(conn, "Asha", "test.line", str(i))
    t = time.time()
    assert storage.audit_check()["ok"] and time.time() - t < 3


def test_the_seal_gives_nothing_of_the_key_away(log):
    storage, _ = log
    key = vault.key().decode()
    text = json.dumps(storage.audit_log(), default=str)
    assert key not in text and auditlog._name(b"a") != auditlog._name(b"b")
