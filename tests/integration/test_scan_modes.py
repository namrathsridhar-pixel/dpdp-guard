"""Quick, Standard and Deep (spec §5, T10, T21) on local fixtures only."""

import sqlite3
from pathlib import Path

from dpdp_guard import modes, points, report

ROOT = Path(__file__).resolve().parents[2]


def test_standard_is_default_and_limits_follow_the_spec_table():
    assert modes.normalise(None) == modes.normalise("bogus") == "standard"
    q, s, d = (modes.MODES[k] for k in ("quick", "standard", "deep"))
    assert (q["web_pages"], s["web_pages"], d["web_pages"]) == (10, 50, 250)
    assert (q["repo_files"], s["repo_files"], d["repo_files"]) == (500, 10_000, 100_000)
    assert (q["db_values"], s["db_values"], d["db_values"]) == (0, 100, 1000)
    assert (q["db_cells"], s["db_cells"], d["db_cells"]) == (0, 25_000, 250_000)
    assert "accept" not in q["journeys"]


def test_mode_never_widens_an_installation_cap_and_accept_needs_approval():
    w = modes.website("deep", cap_pages=40, accept=False, preferences=True)
    assert w["page_limit"] == 40 and not w["accept_journey"]
    assert not modes.website("quick", 100, accept=True, preferences=True)["accept_journey"]
    assert modes.website("standard", 100, accept=True, preferences=True)["accept_journey"]


def test_plan_says_what_is_read_skipped_and_kept():
    p = modes.plan("quick", ["database"])
    assert "no row values" in " ".join(p["read"]) and not p["gate"]
    p = modes.plan("standard", ["website"], public=True)
    assert p["who"].startswith("Only you") and "discarded" in p["credentials"]
    assert any("Form submissions" in x for x in p["skip"])


def test_quick_database_reads_no_values_and_cannot_pass_sample_checks(tmp_path):
    db = tmp_path / "shop.db"
    with sqlite3.connect(db) as c:
        # a PAN must be protected wherever it is stored; a phone number may be readable in an application table (tier C)
        c.execute("CREATE TABLE customers (id INTEGER, pan_number TEXT, created_at TEXT)")
        c.execute("INSERT INTO customers VALUES (1, 'ABCPE1234F', '2026-01-01')")
    q = report.run_scan(db_url=f"sqlite:///{db}", mode="quick")
    assert q["meta"]["scan_mode"] == "quick" and q["stats"]["database"]["values_sampled"] == 0
    assert q["rule_status"]["DB-SEC-001"] == "NOT_EVALUATED"  # no value read: no pass, no fail
    assert "ABCPE1234F" not in str(q)
    s = report.run_scan(db_url=f"sqlite:///{db}", mode="standard")
    assert s["stats"]["database"]["values_sampled"] >= 1 and s["rule_status"]["DB-SEC-001"] == "FAIL"
    assert "ABCPE1234F" not in str(s)  # only masked examples are kept
    assert points.compute(q)["gate"]["status"] != "Pass"


def test_repository_file_cap_turns_absence_rules_into_not_tested(tmp_path, monkeypatch):
    monkeypatch.setattr("dpdp_guard.scanners.repo.run_gitleaks", lambda root, **_: [])
    for i in range(12):
        (tmp_path / f"m{i:02}.py").write_text(f"class User{i}:\n    email = ''\n    phone = ''\n")
    from dpdp_guard.scanners.repo import scan_path

    full = scan_path(tmp_path)
    capped = scan_path(tmp_path, max_files=3)
    assert capped["stats"]["files_scanned"] == 3 and capped["stats"]["files_over_limit"] == 9
    absent = {"CODE-CON-001", "CODE-RET-001", "CODE-SEC-006"}
    fired = {s["rule_id"] for s in full["signals"]} & absent
    assert fired and not ({s["rule_id"] for s in capped["signals"]} & absent)  # never "not found" from part of the code
    assert fired <= capped["skipped"] and "CODE-SEC-001" not in capped["executed"]


def test_web_scan_form_enforces_deep_rules(tmp_path, monkeypatch):

    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    import importlib

    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    monkeypatch.setattr(app_mod.POOL, "submit", lambda *a, **k: None)
    from fastapi.testclient import TestClient

    c = TestClient(app_mod.app)
    base = {"mode": "website", "site_url": "example.in"}
    assert (
        c.post("/scan", data={**base, "scan_type": "public", "scan_mode": "deep", "confirm_deep": "on"}).status_code
        == 400
    )
    assert c.post("/scan", data={**base, "scan_type": "org", "scan_mode": "deep"}).status_code == 400
    r = c.post(
        "/scan",
        data={**base, "scan_type": "org", "scan_mode": "deep", "confirm_deep": "on", "idem": "k1"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    sid = r.headers["location"].rsplit("/", 1)[1]
    assert storage.get_scan(sid)["scan_mode"] == "deep"
    again = c.post(
        "/scan",
        data={**base, "scan_type": "org", "scan_mode": "deep", "confirm_deep": "on", "idem": "k1"},
        follow_redirects=False,
    )
    assert again.headers["location"].endswith(sid) and len(storage.list_scans()) == 1  # T04: one job per submission
    q = c.post(
        "/scan", data={**base, "scan_type": "public", "scan_mode": "quick", "idem": "k2"}, follow_redirects=False
    )
    assert storage.get_scan(q.headers["location"].rsplit("/", 1)[1])["scan_mode"] == "quick"
    assert (
        ">Depth</legend>" in c.get("/systems/new").text
    )  # v3 wording; deep is still accepted from the API, with confirmation


def test_python_logging_check_uses_the_syntax_tree(tmp_path, monkeypatch):
    """T08: comments, plain strings and masking helpers never become a logging finding."""
    monkeypatch.setattr("dpdp_guard.scanners.repo.run_gitleaks", lambda root, **_: [])
    (tmp_path / "svc.py").write_text(
        "import logging\nlogger = logging.getLogger(__name__)\n"
        "def a(user):\n"
        "    # logger.info(user.email)\n"
        "    logger.info('user email updated')\n"
        "    logger.info('sent to %s', mask_email(user.email))\n"
        "    logger.info('sent to %s', user.email)\n"
    )
    (tmp_path / "broken.py").write_text("def x(:\n    logger.info(user.phone)\n")
    from dpdp_guard.scanners.repo import scan_path

    r = scan_path(tmp_path)
    logs = [s["evidence"] for s in r["signals"] if s["rule_id"] == "CODE-SEC-002"]
    assert [(e["file"], e["line"]) for e in logs if e["file"] == "svc.py"] == [("svc.py", 7)]
    assert (
        r["stats"]["python_parsed"] == 1 and r["stats"]["python_parse_failed"] == 1
    )  # a parse failure falls back to patterns


def test_database_never_samples_credential_columns(tmp_path, monkeypatch):
    db = tmp_path / "auth.db"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE users (id INTEGER, email TEXT, password TEXT, api_token TEXT, created_at TEXT)")
        c.execute(
            "INSERT INTO users VALUES (1, 'asha@example.in', 'asha@example.in', 'sk_live_SENTINEL', '2026-01-01')"
        )
    seen = []
    import sqlalchemy

    real = sqlalchemy.engine.Connection.execute

    def spy(self, stmt, *a, **k):
        seen.append(str(stmt))
        return real(self, stmt, *a, **k)

    monkeypatch.setattr(sqlalchemy.engine.Connection, "execute", spy)
    r = report.run_scan(db_url=f"sqlite:///{db}", mode="standard")
    selects = [q for q in seen if q.upper().startswith("SELECT") and "users" in q]
    assert selects and not any("password" in q or "api_token" in q for q in selects)
    assert "SENTINEL" not in str(r)


def test_deep_rescan_does_not_join_standard(tmp_path, monkeypatch):
    import importlib

    from fastapi.testclient import TestClient

    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    monkeypatch.setenv("DPDP_DB", str(tmp_path / "test.db"))
    importlib.reload(storage)
    importlib.reload(app_mod)
    monkeypatch.setattr(app_mod.POOL, "submit", lambda *a, **k: None)
    c = TestClient(app_mod.app)
    base = {"mode": "repo", "repo_url": "https://github.com/acme/demo", "scan_type": "org"}  # ours: In-depth allowed
    prior = c.post("/scan", data={**base, "scan_mode": "deep", "confirm_deep": "on"}, follow_redirects=False)
    sid = prior.headers["location"].split("/")[-1]
    storage.update_scan(sid, status="done")
    active = c.post("/scan", data={**base, "scan_mode": "standard"}, follow_redirects=False)
    again = c.post(f"/scan/{sid}/rescan", follow_redirects=False)
    assert again.headers["location"] != active.headers["location"]
    assert storage.get_scan(again.headers["location"].split("/")[-1])["scan_mode"] == "deep"
