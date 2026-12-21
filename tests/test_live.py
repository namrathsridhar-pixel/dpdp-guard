"""Live findings while scanning (brief §11): masked previews, counters, and the status feed."""

import sqlite3
from pathlib import Path

from test_rbac import as_user, env, member  # noqa: F401  (fixture reuse)

from dpdp_guard.report import run_scan

ROOT = Path(__file__).resolve().parents[1]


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
    c.executescript("CREATE TABLE customers (id INTEGER, mobile TEXT, created_at TEXT);")
    c.executemany("INSERT INTO customers VALUES (?,?,?)", [(i, f"98765{i:05d}", "2026-01-01") for i in range(20)])
    c.commit()
    seen.clear()
    run_scan(db_url=f"sqlite:///{db}", found=seen.append)
    assert any(i["rule_id"] == "DB-SEC-001" and i["where"].startswith("customers.mobile") for i in seen)
    assert "98765" not in repr(seen)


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
