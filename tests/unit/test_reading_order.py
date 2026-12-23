"""The most personal tables are read first, so a sample limit never hides the riskiest one."""

import random
import sqlite3

from dpdp_guard import datatypes, modes, scenarios
from dpdp_guard.scanners import database


def _db(path, catalogues=60):
    rng = random.Random(1)
    c = sqlite3.connect(path)
    cols = ", ".join(f"attr{j} TEXT" for j in range(9))
    for i in range(catalogues):
        c.execute(f"CREATE TABLE a{i:02d}_catalog(id INTEGER PRIMARY KEY, {cols})")
        c.executemany(
            f"INSERT INTO a{i:02d}_catalog VALUES({','.join('?' * 10)})", [(n, *["blue"] * 9) for n in range(120)]
        )
    c.execute("CREATE TABLE z_people(id INTEGER PRIMARY KEY, info TEXT)")
    c.executemany("INSERT INTO z_people VALUES(?,?)", [(n, scenarios.aadhaar_like(rng)) for n in range(120)])
    c.commit()
    c.close()
    return f"sqlite:///{path}"


def test_order():
    cols = {
        (None, "a_colours"): [("shade", "TEXT")],
        (None, "b_tickets"): [("remarks", "TEXT")],
        (None, "c_audit_log"): [("line", "TEXT")],
        (None, "d_mail"): [("email", "TEXT")],
        (None, "e_docs"): [("aadhaar_number", "TEXT")],
        (None, "f_logins"): [("password", "TEXT")],
    }
    got = [t for _, t in database.reading_order(list(cols), cols, datatypes.ColumnClassifier([]))]
    assert got[:4] == ["e_docs", "d_mail", "c_audit_log", "b_tickets"]


def test_the_sample_limit_does_not_hide_the_last_table(tmp_path):
    r = database.scan_database(_db(tmp_path / "big.db", 160), max_cells=modes.MODES["standard"]["db_cells"])
    assert r["stats"]["cells_capped"] and r["stats"]["tables_unsampled"] > 0
    assert any(s["rule_id"] == "DB-SEC-001" for s in r["signals"])


def test_the_table_limit_keeps_tables_about_people(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "MAX_TABLES", 5)
    r = database.scan_database(_db(tmp_path / "many.db", 12))
    assert any(s["rule_id"] == "DB-SEC-001" for s in r["signals"])


def test_in_depth_may_use_its_full_time():
    assert database.TIME_BUDGET_S >= modes.MODES["deep"]["db_seconds"]
