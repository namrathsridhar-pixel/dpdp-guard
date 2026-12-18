"""ATS-style readiness points: checks earn points; fixes, reviewer decisions and manual evidence add them."""
import copy
import importlib
import json
from pathlib import Path

import pytest

from dpdp_guard import points
from dpdp_guard.scanners.website import build_result

OBS = json.loads((Path(__file__).parent / "fixtures/website/obs_good.json").read_text())


def web_report(mutate=lambda o: None, run_state="complete"):
    o = copy.deepcopy(OBS)
    mutate(o)
    res = build_result(o, "t")
    return {"meta": {"site_url": "https://acme.example/", "run_state": run_state}, "website": res["website"],
            "obligations": [{"id": "C2", "status": "MANUAL", "summary": "Consent fields", "theme": "Consent"},
                            {"id": "G2", "status": "MANUAL", "summary": "Processor contracts", "theme": "Accountability"}],
            "rule_status": {}, "findings": []}


def test_clean_site_earns_all_website_points():
    p = points.compute(web_report())
    web = next(s for s in p["sections"] if s["key"] == "website")
    assert web["earned"] == web["total"] > 0 and web["open"] == 0
    assert p["total"] == web["total"] + 2 * points.MANUAL_PTS  # manual checks are available but not earned
    assert p["score"] == round(100 * web["total"] / p["total"])


def test_failed_check_costs_its_points_and_fix_is_first():
    def bad(o):
        o["journeys"]["before_choice"]["services"] = [{"name": "Google Analytics", "host": "www.google-analytics.com",
                                                       "category": "analytics", "phase": "before_choice",
                                                       "page": "https://acme.example/", "completed": True}]
    p = points.compute(web_report(bad))
    top = p["todo"][0]
    assert top["rule_id"] == "WEB-CON-001" and top["state"] == "fix" and top["points"] == points.PTS["MAJOR"]
    assert top not in p["done"]


def test_not_an_issue_decision_earns_points():
    def bad(o):
        o["pages"][0]["headers"] = {}
    r = web_report(bad)
    before = points.compute(r)
    after = points.compute(r, decisions={"WEB-SEC-002": {"decision": "not_issue", "reason": "CDN sets them", "by": "CM"}})
    assert after["earned"] == before["earned"] + points.PTS["MINOR"] and after["score"] > before["score"]
    confirmed = points.compute(r, decisions={"WEB-SEC-002": {"decision": "confirmed", "reason": "", "by": "CM"}})
    assert confirmed["earned"] == before["earned"]


def test_manual_check_earns_points_only_with_accepted_evidence():
    r = web_report()
    base = points.compute(r)
    for status, gained in (("Attested", True), ("Proved (document)", True), ("Risk accepted", False), ("Needs evidence", False)):
        a = {"duties": {"C2": {"status": status, "pending_review": 0}}}
        assert (points.compute(r, a)["earned"] > base["earned"]) is gained, status
    na = points.compute(r, {"duties": {"C2": {"status": "Not applicable"}}})
    assert na["total"] == base["total"] - points.MANUAL_PTS  # not applicable leaves the total


def test_untested_checks_are_not_counted_and_failed_runs_have_no_score():
    def no_reject(o):
        o["journeys"]["reject"] = {"state": "error", "reason": "timeout"}
    p = points.compute(web_report(no_reject))
    assert p["untested_points"] > 0 and any(i["state"] == "untested" for i in p["todo"])
    assert points.compute(web_report(run_state="failed"))["score"] is None


def _noheaders():
    o = copy.deepcopy(OBS)
    o["pages"][0]["headers"] = {}
    return o


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    from fastapi.testclient import TestClient
    import dpdp_guard.storage as storage, dpdp_guard.app as app_mod
    importlib.reload(storage)
    importlib.reload(app_mod)
    return TestClient(app_mod.app), storage, app_mod


def test_decision_and_attestation_raise_the_score_end_to_end(app, monkeypatch):
    c, storage, app_mod = app
    import dpdp_guard.report as report
    monkeypatch.setattr(report, "scan_website", lambda url, detail, settings: build_result(_noheaders(), "t"))
    r = report.run_scan(site_url="https://acme.example/")
    storage.create_scan("w1", "", "https://acme.example/", "acme.example")
    storage.update_scan("w1", status="done", report=r)
    s0 = app_mod._points(storage.get_scan("w1")["report"])["score"]
    assert c.post("/scan/w1/decision", data={"rule_id": "WEB-SEC-002", "decision": "not_issue", "reason": "short"}).status_code == 400
    ok = c.post("/scan/w1/decision", data={"rule_id": "WEB-SEC-002", "decision": "not_issue",
                                          "reason": "Headers are set by our CDN edge"}, follow_redirects=False)
    assert ok.status_code == 303
    s1 = app_mod._points(storage.get_scan("w1")["report"])["score"]
    c.post("/evidence/C2", data={"kind": "attestation", "note": "Consent purposes reviewed by legal", "back": "/scan/w1#review"})
    s2 = app_mod._points(storage.get_scan("w1")["report"])["score"]
    assert s0 < s1 < s2
    assert any(a["action"] == "website_decision" for a in storage.audit_log())
    page = c.get("/scan/w1").text
    assert "Readiness points" in page and "Earn more points" in page and "Manual checks" in page
    c.post("/scan/w1/decision", data={"rule_id": "WEB-SEC-002", "decision": "withdraw"})
    assert app_mod._points(storage.get_scan("w1")["report"])["score"] < s2


def test_viewer_cannot_decide(app, monkeypatch):
    c, storage, app_mod = app
    storage.create_scan("w1", "", "https://acme.example/", "acme.example")
    storage.update_scan("w1", status="done", report=web_report())
    monkeypatch.setattr(app_mod.auth, "local_user", lambda name="local": app_mod.auth.persona_user("viewer"))
    assert c.post("/scan/w1/decision", data={"rule_id": "WEB-SEC-002", "decision": "not_issue",
                                            "reason": "Headers are set by our CDN"}).status_code == 403


def test_local_login_role_picker(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_LOCAL_LOGIN", "1")
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    from fastapi.testclient import TestClient
    import dpdp_guard.storage as storage, dpdp_guard.app as app_mod
    importlib.reload(storage)
    importlib.reload(app_mod)
    c = TestClient(app_mod.app)
    r = c.get("/", headers={"accept": "text/html"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert "Choose a role" in c.get("/login").text
    c.post("/login/local", data={"role": "viewer"})
    home = c.get("/").text
    assert 'id="scanform"' not in home and "Viewer" in home
    assert c.post("/scan", data={"mode": "website", "site_url": "example.in"}).status_code == 403
    c.get("/logout")
    c.post("/login/local", data={"role": "admin"})
    assert 'id="scanform"' in c.get("/").text
    assert c.post("/login/local", data={"role": "superuser"}, follow_redirects=False).headers["location"] == "/login"
