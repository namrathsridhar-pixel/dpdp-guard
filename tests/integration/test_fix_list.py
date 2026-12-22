"""Part F: which rows to fix. Primary keys only, encrypted, for 30 days, for people who fix data. Synthetic values."""

import csv
import io
import json
import random
import sqlite3
import time

import pytest
from helpers import as_user, member

from bench.corpus import aadhaar, phone
from dpdp_guard import vault
from dpdp_guard.report import public_json, render_html, run_scan, to_sarif

R = random.Random(21)
PREFIX = "LRN-7731-"  # every primary key starts with this, so a leak is easy to look for


@pytest.fixture
def source_db(tmp_path):
    db = tmp_path / "s.db"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE learners (learner_code TEXT PRIMARY KEY, aadhaar_no TEXT, created_at TEXT)")
        c.executemany(
            "INSERT INTO learners VALUES (?,?,'')",
            [(f"{PREFIX}{i:04}", aadhaar(R) if i % 2 else None) for i in range(300)],
        )
        c.execute("CREATE TABLE app_logs (id INTEGER PRIMARY KEY, message TEXT, created_at TEXT)")
        c.executemany(
            "INSERT INTO app_logs VALUES (?,?,'')",
            [(900001 + i, f"OTP to {phone(R)}" if i in (3, 5) else "ok") for i in range(40)],
        )
        c.execute("CREATE TABLE contacts (email TEXT PRIMARY KEY, pan TEXT, created_at TEXT)")
        c.executemany(
            "INSERT INTO contacts VALUES (?,?,'')", [(f"learner{i}@gmail.in", f"ABCPE{1000 + i}F") for i in range(5)]
        )
        c.execute("CREATE TABLE consents (id INTEGER PRIMARY KEY, learner_id TEXT, purpose TEXT, withdrawn_at TEXT)")
        c.execute(
            "CREATE TABLE notification_queue (id INTEGER PRIMARY KEY, learner_id TEXT, purpose TEXT, sent_at TEXT)"
        )
        c.execute("INSERT INTO consents VALUES (1, 'x1', 'marketing', '2026-01-01')")
        c.executemany(
            "INSERT INTO notification_queue VALUES (?,?,?,?)",
            [(880001, "x1", "marketing", "2026-02-01"), (880002, "x1", "marketing", "2025-02-01")],
        )
    return db


def collect(db, **kw):
    got = []
    return run_scan(db_url=f"sqlite:///{db}", locate=got.extend, **kw), {f"{x['table']}.{x['column']}": x for x in got}


def save(storage, db, scan_id, **kw):
    from dpdp_guard import app

    storage.create_scan(scan_id, "", "", "db", db_label="s.db", scan_mode=kw.get("mode", "standard"))
    app._work(scan_id, "", "", "", db_url=f"sqlite:///{db}", mode=kw.get("mode", "standard"))
    assert storage.get_scan(scan_id)["status"] == "done"


def test_keys_of_the_problem_rows_only(source_db):
    r, by = collect(source_db)
    x = by["learners.aadhaar_no"]
    assert len(x["keys"]) == 100 and x["more"] and x["pk"] == ["learner_code"] and x["check"] == "DB-SEC-001"
    assert all(int(k[0][-4:]) % 2 for k in x["keys"])  # only rows that hold a number
    assert (
        by["app_logs.message"]["keys"] == [["900004"], ["900006"]] and by["app_logs.message"]["check"] == "DB-SEC-003"
    )
    assert by["notification_queue.sent_at"]["keys"] == [["880001"]]  # sent after the withdrawal, not before
    pan = by["contacts.pan"]
    assert pan["keys"] == [] and "itself personal data" in pan["note"]  # an email address is not a safe locator
    text = (
        json.dumps(r, default=str)
        + json.dumps(public_json(r), default=str)
        + json.dumps(to_sarif(r))
        + render_html(r, printable=True)
    )
    assert PREFIX not in text and "900004" not in text and "880001" not in text


def test_quick_mode_and_a_scan_without_a_callback_list_nothing(source_db):
    assert collect(source_db, mode="quick")[1] == {}
    assert run_scan(db_url=f"sqlite:///{source_db}")["checks"]["DB-SEC-001"]["outcome"] == "Failed"


def test_stored_encrypted_shown_to_fixers_and_exported(env, source_db):
    _, _, storage = env
    member(storage, "asha", [])
    fixer = as_user(env, member(storage, "eng", ["engineering_manager"])["id"])
    save(storage, source_db, "f1")
    dump = "\n".join(storage.db().iterdump())
    assert PREFIX not in dump and "row_locators" in dump and "gmail.in" not in dump  # encrypted, and nowhere else
    html = fixer.get("/scan/f1").text
    assert "First 100 rows to fix" in html and PREFIX + "0001" in html and "Export fix list (CSV)" in html
    res = fixer.get("/scan/f1/fix-list.csv")
    rows = list(csv.DictReader(io.StringIO(res.text.lstrip("\ufeff"))))
    assert list(rows[0]) == ["table", "primary_key", "column", "data_type", "problem", "check", "law"]
    assert len(rows) == 103 and res.headers["cache-control"] == "no-store"
    assert {x["check"] for x in rows} == {"DB-SEC-001", "DB-SEC-003", "DB-CON-001"} and all(x["law"] for x in rows)
    for url in ("report.json", "report.sarif", "findings.csv", "report.pdf"):
        assert PREFIX.encode() not in fixer.get(f"/scan/f1/{url}").content
    log = str(storage.audit_log(500))
    assert "fixlist.export" in log and PREFIX not in log


def test_a_reader_sees_no_rows(env, source_db):
    _, _, storage = env
    member(storage, "asha", [])
    save(storage, source_db, "f1")
    for role in ("viewer", "admin"):
        c = as_user(env, member(storage, role[:3], [role])["id"])
        assert PREFIX not in c.get("/scan/f1").text and c.get("/scan/f1/fix-list.csv").status_code == 403


def test_replaced_by_the_next_scan_and_deleted_after_30_days(env, source_db):
    _, _, storage = env
    save(storage, source_db, "f1")
    save(storage, source_db, "f2")
    assert storage.locators_get("f1") == ([], None)
    rows, until = storage.locators_get("f2")
    assert rows and 29.9 < (until - time.time()) / 86400 <= 30
    storage._exec("UPDATE row_locators SET expires_at=?", (time.time() - 1,))
    assert storage.locators_get("f2") == ([], None)
    assert storage.db().execute("SELECT COUNT(*) FROM row_locators").fetchone()[0] == 0  # gone, not just hidden


def test_the_off_switch_keeps_nothing_and_clears_what_was_kept(env, source_db, monkeypatch):
    _, _, storage = env
    save(storage, source_db, "f1")
    monkeypatch.setenv("DPDP_ROW_LOCATORS", "0")
    assert storage.locators_get("f1") == ([], None)
    save(storage, source_db, "f2")
    assert storage.db().execute("SELECT COUNT(*) FROM row_locators").fetchone()[0] == 0


def test_a_changed_key_file_means_no_list_not_an_error(env, source_db, monkeypatch):
    _, _, storage = env
    save(storage, source_db, "f1")
    monkeypatch.setenv("DPDP_SECRET_KEY", vault.Fernet.generate_key().decode())
    assert storage.locators_get("f1") == ([], None)
