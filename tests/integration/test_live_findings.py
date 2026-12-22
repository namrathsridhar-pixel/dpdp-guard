"""Live findings while scanning (brief §11): masked previews, counters, and the status feed."""

import sqlite3
from pathlib import Path

from helpers import as_user, member

from dpdp_guard.report import run_scan

ROOT = Path(__file__).resolve().parents[2]


def test_scanners_emit_masked_previews(tmp_path):
    seen = []
    run_scan(repo_url=str(ROOT / "demo/sample-app"), allow_local=True, found=seen.append)
    assert any(
        i["rule_id"] == "CODE-SEC-001" and i["where"].startswith("app/main.py:") and i["result"] == "Failed"
        for i in seen
    )
    assert "4987" not in repr(seen)  # where and title only, never the value
    db = tmp_path / "d.db"
    c = sqlite3.connect(db)
    c.executescript("""CREATE TABLE customers (id INTEGER, pan_number TEXT, mobile TEXT, created_at TEXT);
                       CREATE TABLE app_logs (id INTEGER, message TEXT, created_at TEXT);""")
    rows = [(i, f"ABCPE{1000 + i}F", f"98765{i:05d}", "2026-01-01") for i in range(20)]
    c.executemany("INSERT INTO customers VALUES (?,?,?,?)", rows)
    c.executemany("INSERT INTO app_logs VALUES (?,?,?)", [(i, f"called 98765{i:05d}", "2026-01-01") for i in range(20)])
    c.commit()
    seen.clear()
    run_scan(db_url=f"sqlite:///{db}", found=seen.append)
    assert any(i["rule_id"] == "DB-SEC-001" and i["where"].startswith("customers.pan_number") for i in seen)
    assert any(i["rule_id"] == "DB-SEC-003" and i["where"].startswith("app_logs.message") for i in seen)
    assert not any("customers.mobile" in i["where"] for i in seen)  # readable phone in an application table: allowed
    assert "98765" not in repr(seen) and "ABCPE" not in repr(seen)


def test_status_feed_streams_new_findings_only(env):
    _, _, storage = env
    admin = member(storage, "asha", [])
    storage.create_scan("live1", "https://github.com/a/b", "", "a/b")
    for k in range(3):
        storage.live_add(
            "live1",
            {
                "rule_id": "CODE-SEC-002",
                "title": "Logs",
                "severity": "CRITICAL",
                "result": "Needs review",
                "where": f"app/x.py:{k}",
                "source": "code",
            },
        )
    storage.live_add(
        "live1",
        {
            "rule_id": "CODE-SEC-002",
            "title": "Logs",
            "severity": "CRITICAL",
            "result": "Needs review",
            "where": "app/x.py:0",
            "source": "code",
        },
    )  # duplicate
    c = as_user(env, admin["id"])
    j = c.get("/scan/live1/status").json()
    assert [f["n"] for f in j["findings"]] == [1, 2, 3] and j["counts"] == {"found": 3, "failed": 0, "review": 3}
    assert [f["n"] for f in c.get("/scan/live1/status?after=2").json()["findings"]] == [3]
    html = c.get("/scan/live1").text
    assert "Found so far" in html and "You can leave this page" in html and "DPDPWatch.add" in html
