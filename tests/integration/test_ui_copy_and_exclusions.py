"""v1.6 UI redesign: copy layer, confirmed steps, rule exclusion, issue counts."""

import importlib
import json
from pathlib import Path

from dpdp_guard import rulepack
from dpdp_guard.report import UI_COPY, render_html, run_scan, to_sarif, ui_rule, ui_step

ROOT = Path(__file__).resolve().parents[2]
DEMO = str(ROOT / "demo/sample-app")


def test_copy_covers_every_rule_and_manual_duty():
    rp = rulepack.load()
    assert set(rp["rules"]) <= set(UI_COPY["rules"])
    manual = {o["id"] for o in rp["obligations"] if o.get("check") == "manual"}
    assert manual <= set(UI_COPY["manual_review"])


def test_copy_changes_screen_only():
    r = run_scan(repo_url=DEMO, allow_local=True)
    rid = r["findings"][0]["rule_id"]
    engine_title = rulepack.load()["rules"][rid]["title"]
    assert r["findings"][0]["title"] == engine_title  # JSON keeps engine title
    sarif = json.dumps(to_sarif(r))
    assert engine_title in sarif or rid in sarif
    html = render_html(r, scan_id="x")
    assert ui_rule(rid, "title", engine_title) in html.replace("&#39;", "'").replace("&amp;", "&")
    assert ui_step("Downloading repository", "heading", repo="a/b") == "Downloading a/b"


def test_outcomes_only_for_confirmed_steps(tmp_path):
    log = {}
    run_scan(repo_url=DEMO, allow_local=True, outcome=lambda s, st: log.__setitem__(s, st))
    assert log["Downloading repository"] == "done" and log["Applying DPDP rules"] == "done"
    log = {}
    run_scan(repo_url=str(tmp_path / "missing"), allow_local=True, outcome=lambda s, st: log.__setitem__(s, st))
    assert log["Downloading repository"] == "failed"


def test_issue_badge_matches_severity_counts():
    r = run_scan(repo_url=DEMO, allow_local=True)
    html = render_html(r, scan_id="x")
    groups = {
        f["rule_id"] for f in r["findings"] if f["severity"] != "INFO" and f["target"] != "website"
    }  # every code/DB match, confirmed or to review
    assert all(f'id="f-{rid}"' in html for rid in groups) and "p-review" not in html.split("<script>")[0]
    assert 'type="checkbox"' not in html  # manual review is read-only
    for h in ("#findings", "#process"):  # old anchors still mapped
        assert h.strip("#") in html


def test_rule_exclusion_requires_reason_and_persists(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.delenv("DPDP_PASSWORD", raising=False)
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    r = run_scan(repo_url=DEMO, allow_local=True)
    storage.create_scan("s1", DEMO, "", "demo")
    storage.update_scan("s1", status="done", report=r)
    from fastapi.testclient import TestClient

    c = TestClient(app_mod.app)
    f = next(f for f in r["findings"] if f["severity"] != "INFO")
    assert (
        c.post("/scan/s1/exclude", data={"rule_id": f["rule_id"], "reason": ""}, follow_redirects=False).status_code
        == 400
    )
    assert (
        c.post(
            "/scan/s1/exclude", data={"rule_id": f["rule_id"], "reason": "Test fixtures only"}, follow_redirects=False
        ).status_code
        == 303
    )
    again = run_scan(repo_url=DEMO, allow_local=True, suppressed=storage.suppressions())
    assert f["rule_id"] not in {x["rule_id"] for x in again["findings"]}
    assert any(x["suppression_scope"] == "rule" for x in again["suppressed"])
    assert c.get("/scan/s1/status").json()["steps"] == {}


# ---------------- Step 17: database scanning ----------------
import subprocess
import sys
import threading


def _shop(tmp_path):
    db = tmp_path / "shop.sqlite"
    subprocess.run([sys.executable, str(ROOT / "demo/sample-db/make_db.py"), str(db)], check=True, capture_output=True)
    return f"sqlite:///{db}"


def test_database_findings_and_masking(tmp_path):
    url = _shop(tmp_path)
    r = run_scan(db_url=url)
    assert r["meta"]["run_state"] == "complete" and r["meta"]["db_label"] == "sqlite:///shop.sqlite"
    ids = {(f["rule_id"], f["evidence"].get("table")) for f in r["findings"]}
    assert ("DB-SEC-001", "customers") in ids and ("DB-SEC-003", "app_logs") in ids
    assert ("DB-RET-001", "customers") in ids and ("DB-CHD-001", "students") in ids
    assert not any(t == "users" and rid != "DB-INV-001" for rid, t in ids)  # hashed password, has created_at
    assert not any(t == "products" for _, t in ids)
    blob = json.dumps(r, default=list) + render_html(r, scan_id="x")
    for raw in ("4987 5632 1010", "ABCPE1234F", "98765 43210"):
        assert raw not in blob


def test_database_is_read_only(tmp_path):
    from sqlalchemy import text

    from dpdp_guard.scanners.database import _engine

    eng, _ = _engine(_shop(tmp_path))
    with eng.connect() as c:
        try:
            c.execute(text("DELETE FROM products"))
            c.commit()
            assert False, "write was allowed"
        except Exception as e:
            assert "readonly" in str(e).lower() or "read-only" in str(e).lower()


def test_database_stop_and_errors_hide_password(tmp_path):
    ev = threading.Event()
    ev.set()
    r = run_scan(db_url=_shop(tmp_path), stop=ev)
    assert r["meta"]["run_state"] == "partial" and r["score"] is None
    bad = run_scan(db_url="postgresql://admin:Sup3rSecret@127.0.0.1:1/x")
    assert bad["meta"]["run_state"] == "failed"
    assert "Sup3rSecret" not in json.dumps(bad, default=list) and "admin" not in json.dumps(bad["errors"])


def test_web_refuses_db_unless_allowed(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.delenv("DPDP_PASSWORD", raising=False)
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from fastapi.testclient import TestClient

    c = TestClient(app_mod.app)
    r = c.post("/scan", data={"mode": "database", "db_url": "postgresql://u:p@db.internal/x"}, follow_redirects=False)
    assert r.status_code == 400
    monkeypatch.setattr(app_mod, "DB_ALLOWED_HOSTS", {"db.internal"})
    assert (
        c.post(
            "/scan", data={"mode": "database", "db_url": "sqlite:////etc/passwd"}, follow_redirects=False
        ).status_code
        == 400
    )
    assert (
        c.post(
            "/scan", data={"mode": "database", "db_url": "postgresql://u:p@evil.example/x"}, follow_redirects=False
        ).status_code
        == 400
    )
