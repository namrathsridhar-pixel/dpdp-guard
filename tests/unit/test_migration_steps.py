def test_quick_checks_that_are_there_get_30_days_from_the_update(tmp_path):
    import sqlite3
    import time

    from dpdp_guard import migrations

    c = sqlite3.connect(tmp_path / "old.db")
    c.execute("CREATE TABLE scans(id TEXT, scan_type TEXT, created_at REAL)")
    c.executemany("INSERT INTO scans VALUES(?,?,?)", [("old", "public", 1.0), ("ours", "org", 1.0)])
    migrations._quick_checks(c)
    kept = dict(c.execute("SELECT id, keep_until FROM scans").fetchall())
    assert abs(kept["old"] - time.time() - 30 * 86400) < 60 and kept["ours"] is None
