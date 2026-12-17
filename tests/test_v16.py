"""v1.6 UI redesign: copy layer, confirmed steps, rule exclusion, issue counts."""
import importlib
import json
from pathlib import Path

from dpdp_guard import engine, rulepack
from dpdp_guard.report import UI_COPY, render_html, run_scan, ui_rule, ui_step, to_sarif

ROOT = Path(__file__).resolve().parents[1]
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
    groups = {f["rule_id"] for f in r["findings"] if f["severity"] != "INFO"}
    assert f'Issues<span class="count">{len(groups)}</span>' in html
    assert 'type="checkbox"' not in html  # manual review is read-only
    for h in ("#findings", "#process"):  # old anchors still mapped
        assert h.strip("#") in html


def test_rule_exclusion_requires_reason_and_persists(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.delenv("DPDP_PASSWORD", raising=False)
    import dpdp_guard.storage as storage, dpdp_guard.app as app_mod
    importlib.reload(storage)
    importlib.reload(app_mod)
    r = run_scan(repo_url=DEMO, allow_local=True)
    storage.create_scan("s1", DEMO, "", "demo")
    storage.update_scan("s1", status="done", report=r)
    from fastapi.testclient import TestClient
    c = TestClient(app_mod.app)
    f = next(f for f in r["findings"] if f["severity"] != "INFO")
    assert c.post("/scan/s1/exclude", data={"rule_id": f["rule_id"], "reason": ""}, follow_redirects=False).status_code == 400
    assert c.post("/scan/s1/exclude", data={"rule_id": f["rule_id"], "reason": "Test fixtures only"},
                  follow_redirects=False).status_code == 303
    again = run_scan(repo_url=DEMO, allow_local=True, suppressed=storage.suppressions())
    assert f["rule_id"] not in {x["rule_id"] for x in again["findings"]}
    assert any(x["suppression_scope"] == "rule" for x in again["suppressed"])
    assert c.get("/scan/s1/status").json()["steps"] == {}
