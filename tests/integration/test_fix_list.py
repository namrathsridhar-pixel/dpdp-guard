"""Part F: which rows to fix. Primary keys only, encrypted, for 30 days, for people who fix data. Synthetic values."""

import csv
import io
import json
import random
import re
import sqlite3
import time

import pytest
from helpers import as_user, every_issue, member, whole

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


def save(storage, db, scan_id, mode="deep", scan_type="org", source=True):
    """One scan through the app's own worker; by default In-depth, of the organisation's saved source."""
    from dpdp_guard import app

    if source and not storage.list_sources():
        storage.save_source(None, "database", "Learners", "sqlite:///s.db", {"db_kind": "sqlite"}, "asha")
    sid = storage.list_sources()[0]["id"] if source else ""
    storage.create_scan(
        scan_id, "", "", "db", db_label="s.db", scan_mode=mode, scan_type=scan_type, source_id=sid, run_kind="run"
    )
    app._work(scan_id, "", "", "", db_url=f"sqlite:///{db}", mode=mode)
    assert storage.get_scan(scan_id)["status"] == "done"


def kept(storage):
    return [r["scan_id"] for r in storage.db().execute("SELECT scan_id FROM row_locators")]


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


@pytest.mark.slow  # prints the fix list in a browser
def test_stored_encrypted_shown_to_fixers_and_exported(env, source_db):
    _, _, storage = env
    member(storage, "asha", [])
    fixer = as_user(env, member(storage, "eng", ["engineering_manager"])["id"])
    save(storage, source_db, "f1")
    dump = "\n".join(storage.db().iterdump())
    assert PREFIX not in dump and "row_locators" in dump and "gmail.in" not in dump  # encrypted, and nowhere else
    html = whole(fixer, "f1")
    assert "Rows to fix (CSV)" in html and PREFIX not in html  # on the page of the issue, not on the list
    pages = every_issue(fixer, "f1")
    assert (
        "First 100 rows to fix" in re.sub(r"<[^>]+>", "", pages)
        and PREFIX + "0001" in pages
        and "Kept encrypted until" in pages
    )
    viewer = as_user(env, member(storage, "asha", [])["id"])
    assert "/issues/" in viewer.get("/scan/f1").text and PREFIX not in every_issue(viewer, "f1")
    res = fixer.get("/scan/f1/fix-list.csv")
    rows = list(csv.DictReader(io.StringIO(res.text.lstrip("\ufeff"))))
    assert list(rows[0]) == ["table", "primary_key", "column", "data_type", "problem", "check", "law"]
    assert len(rows) == 103 and res.headers["cache-control"] == "no-store"
    assert {x["check"] for x in rows} == {"DB-SEC-001", "DB-SEC-003", "DB-CON-001"} and all(x["law"] for x in rows)
    for url in ("report.json", "report.sarif", "findings.csv", "report.pdf"):
        assert PREFIX.encode() not in fixer.get(f"/scan/f1/{url}").content
    log = str(storage.audit_log(500))
    assert "fixlist.export" in log and PREFIX not in log


@pytest.mark.parametrize(
    "scan",
    [
        {"mode": "standard"},
        {"mode": "quick"},
        {"mode": "standard", "scan_type": "public", "source": False},
        {"mode": "deep", "scan_type": "public", "source": False},  # the app refuses this; it must still keep nothing
        {"mode": "deep", "scan_type": "public"},
        {"mode": "deep", "source": False},
    ],
    ids=["standard", "schema-only", "external", "external-deep", "external-of-a-source", "not-a-saved-source"],
)
def test_only_an_in_depth_scan_of_an_organisation_source_collects_rows(env, source_db, monkeypatch, scan):
    from dpdp_guard.scanners import rowlocators

    _, _, storage = env
    asked = []
    real = rowlocators.collect
    monkeypatch.setattr(rowlocators, "collect", lambda *a, **k: asked.append(1) or real(*a, **k))
    save(storage, source_db, "f1", **scan)
    assert asked == [] and kept(storage) == [] and storage.locators_get("f1") == ([], None)
    if scan["mode"] != "quick":  # the finding itself is still reported
        assert storage.get_scan("f1")["report"]["checks"]["DB-SEC-001"]["outcome"] == "Failed"
    save(storage, source_db, "f2")  # the same database, In-depth, as an organisation source
    assert asked == [1] and kept(storage) == ["f2"]


def test_a_reader_sees_no_rows(env, source_db):
    _, _, storage = env
    member(storage, "asha", [])
    save(storage, source_db, "f1")
    storage.set_shared("f1", True)
    for role in ("viewer", "admin"):
        c = as_user(env, member(storage, role[:3], [role])["id"])
        assert PREFIX not in whole(c, "f1") + every_issue(c, "f1") and "Rows to fix" not in whole(c, "f1")
        assert c.get("/scan/f1/fix-list.csv").status_code == 403


def test_replaced_by_the_next_scan_and_deleted_after_30_days(env, source_db):
    _, _, storage = env
    save(storage, source_db, "f1")
    save(storage, source_db, "f2")
    assert kept(storage) == ["f2"]
    save(storage, source_db, "f3", mode="standard")  # neither of these makes a list, or removes the one there is
    save(storage, source_db, "f4", mode="standard", scan_type="public", source=False)
    assert kept(storage) == ["f2"]
    rows, until = storage.locators_get("f2")
    assert rows and 29.9 < (until - time.time()) / 86400 <= 30
    storage._exec("UPDATE row_locators SET expires_at=?", (time.time() - 1,))
    assert storage.locators_get("f2") == ([], None)
    assert storage.db().execute("SELECT COUNT(*) FROM row_locators").fetchone()[0] == 0  # gone, not just hidden


def test_a_clean_in_depth_scan_removes_the_old_list(env, source_db):
    _, _, storage = env
    save(storage, source_db, "f1")
    assert kept(storage) == ["f1"]
    with sqlite3.connect(source_db) as c:
        for table in ("learners", "app_logs", "contacts", "consents", "notification_queue"):
            c.execute(f"DELETE FROM {table}")
    save(storage, source_db, "f2")
    assert kept(storage) == []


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
