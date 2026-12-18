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


MAJOR = ["WEB-SEC-001", "WEB-NOT-001", "WEB-NOT-002", "WEB-NOT-003", "WEB-NOT-004", "WEB-CON-001", "WEB-CON-002",
         "WEB-CON-003", "WEB-CON-004", "WEB-CON-005", "WEB-DPO-001"]          # 6 points each
MINOR = ["WEB-SEC-002", "WEB-NOT-005", "WEB-NOT-006", "WEB-CON-006", "WEB-GRV-001", "WEB-DPR-004"]  # 3 points each


def synth(outcomes=None, severity=None, run_state="complete"):
    """A website report where every scored check passed, except the outcomes given."""
    outcomes, severity = outcomes or {}, severity or {}
    rules = {rid: {"summary": {"outcome": outcomes.get(rid, "Passed"), **({"severity": severity[rid]} if rid in severity else {})},
                   "instances": []} for rid in MAJOR + MINOR}
    return {"meta": {"site_url": "https://acme.example/", "run_state": run_state},
            "website": {"rules": rules, "run_state": "Completed"},
            "obligations": [{"id": "C2", "status": "MANUAL", "summary": "Consent fields", "theme": "Consent"},
                            {"id": "G2", "status": "MANUAL", "summary": "Processor contracts", "theme": "Accountability"}]}


POSSIBLE = 6 * len(MAJOR) + 3 * len(MINOR)  # 84


def test_example_c_clean_site_is_the_only_way_to_100():
    p = points.compute(synth())
    assert (p["score"], p["level"], p["to_fix"], p["to_review"], p["gate"]) == (100, "Good", 0, 0, "Passes")
    assert p["name"] == "Compliance score" and p["possible"] == POSSIBLE


def test_example_a_critical_issue_caps_the_label_and_fails_the_release_check():
    r = synth({"WEB-SEC-001": "Failed", "WEB-SEC-002": "Failed", "WEB-CON-002": "Needs Review",
               "WEB-NOT-003": "Needs Review", "WEB-NOT-006": "Needs Review", "WEB-CON-004": "Not Tested"},
              severity={"WEB-SEC-001": "CRITICAL"})
    p = points.compute(r)
    assert (p["to_fix"], p["to_review"], p["not_checked"]) == (2, 3, 1)
    assert p["level"] == "Needs work" and p["capped"] and p["score"] >= 60
    assert p["gate"] == "Fails" and "1 Critical issue" in p["gate_reason"]
    assert p["todo"][0]["rule_id"] == "WEB-SEC-001" and p["todo"][0]["points"] == 10
    assert p["gain"] == 10 + 3 + 6 + 6 + 3


def test_example_b_fixing_and_reviewing_raise_the_score():
    before = points.compute(synth({"WEB-CON-002": "Needs Review", "WEB-SEC-002": "Failed"}))
    after = points.compute(synth({"WEB-CON-002": "Needs Review", "WEB-SEC-002": "Failed"}),
                           decisions={"WEB-CON-002": {"decision": "not_issue", "reason": "Strictly necessary", "by": "CM"}})
    assert after["score"] > before["score"] and after["to_review"] == 0 and after["to_fix"] == 1
    confirmed = points.compute(synth({"WEB-CON-002": "Needs Review"}),
                               decisions={"WEB-CON-002": {"decision": "confirmed", "reason": "", "by": "CM"}})
    assert confirmed["to_fix"] == 1 and confirmed["to_review"] == 0


def test_items_to_review_cost_points_so_little_checked_never_means_100():
    r = synth({rid: "Needs Review" for rid in MAJOR[2:] + MINOR})
    p = points.compute(r)
    assert p["score"] < 30 and p["to_review"] == len(MAJOR[2:] + MINOR)


def test_100_is_impossible_while_anything_is_open():
    many_minor = synth({"WEB-NOT-005": "Needs Review"})
    p = points.compute(many_minor)
    assert p["score"] < 100


def test_too_many_checks_not_run_gives_no_score():
    p = points.compute(synth({rid: "Not Tested" for rid in MAJOR[:5]}))  # 30 of 84 points
    assert p["score"] is None and "could not run" in p["reason"] and p["gate"] is None
    assert points.compute(synth({"WEB-SEC-002": "Not Tested"}))["score"] == 100  # a little left out is fine, and shown
    assert points.compute(synth(run_state="failed"))["score"] is None


def test_paperwork_is_a_checklist_and_never_changes_the_score():
    r = synth()
    base = points.compute(r)
    attested = points.compute(r, {"duties": {"C2": {"status": "Attested"}}})
    assert attested["score"] == base["score"] == 100
    assert (base["paperwork"]["done"], base["paperwork"]["total"]) == (0, 2)
    assert attested["paperwork"]["done"] == 1
    assert points.compute(r, {"duties": {"C2": {"status": "Not applicable"}}})["paperwork"]["total"] == 1
    assert points.compute(r, {"duties": {"C2": {"status": "Risk accepted"}}})["paperwork"]["done"] == 0
    assert points.compute(r, public=True)["paperwork"]["total"] == 0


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


def test_review_raises_the_score_and_paperwork_ticks_the_checklist(app, monkeypatch):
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
    p1 = app_mod._points(storage.get_scan("w1")["report"])
    assert s0 < p1["score"]
    c.post("/evidence/C2", data={"kind": "attestation", "note": "Consent purposes reviewed by legal", "back": "/scan/w1#review"})
    p2 = app_mod._points(storage.get_scan("w1")["report"])
    assert p2["score"] == p1["score"] and p2["paperwork"]["done"] == p1["paperwork"]["done"] + 1  # checklist, not score
    assert any(a["action"] == "website_decision" for a in storage.audit_log())
    page = c.get("/scan/w1").text
    assert "Compliance score" in page and "Findings" in page and "Paperwork checklist" in page
    assert "Readiness points" not in page and "Manual checks" not in page
    c.post("/scan/w1/decision", data={"rule_id": "WEB-SEC-002", "decision": "withdraw"})
    assert app_mod._points(storage.get_scan("w1")["report"])["score"] == s0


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


def test_no_notice_counts_dependent_checks_as_gaps():
    from dpdp_guard import points
    def r(o): return {"summary": {"outcome": o, "severity": "MAJOR"}, "instances": []}
    rules = {"WEB-NOT-001": r("Failed"), "WEB-NOT-003": r("Not Tested"), "WEB-NOT-004": r("Not Tested"),
             "WEB-GRV-001": r("Not Tested"), "WEB-SEC-001": r("Passed")}
    P = points.compute({"meta": {"scan_type": "public"}, "website": {"rules": rules}}, None, {}, None)
    assert P["score"] is not None and P["not_checked"] == 0 and P["to_fix"] >= 4
