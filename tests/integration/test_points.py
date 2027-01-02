"""Readiness, scope, decisions, and evidence on local fixtures."""

import copy
import importlib
import json
from pathlib import Path

import pytest

from dpdp_guard import points
from dpdp_guard.scanners.website import build_result

OBS = json.loads((Path(__file__).resolve().parents[1] / "fixtures/website/obs_good.json").read_text(encoding="utf-8"))


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    from fastapi.testclient import TestClient

    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    return TestClient(app_mod.app), storage, app_mod


def test_viewer_cannot_decide(app, monkeypatch, scan):
    c, storage, app_mod = app
    storage.create_scan("w1", "", "https://acme.example/", "acme.example")
    storage.update_scan("w1", status="done", report=scan())
    monkeypatch.setattr(app_mod.auth, "local_user", lambda name="local": app_mod.auth.persona_user("viewer"))
    assert (
        c.post(
            "/scan/w1/decision",
            data={"rule_id": "WEB-SEC-002", "decision": "not_issue", "reason": "Headers are set by our CDN"},
        ).status_code
        == 403
    )


def test_local_login_role_picker(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_SINGLE_USER", "0")  # the role picker returns only with single-user mode off
    monkeypatch.setenv("DPDP_LOCAL_LOGIN", "1")
    monkeypatch.setenv("DPDP_DEMO_ROLES", "1")
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    from fastapi.testclient import TestClient

    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    c = TestClient(app_mod.app)
    r = c.get("/systems/new", headers={"accept": "text/html"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert "Choose a role" in c.get("/login").text
    c.post("/login/local", data={"role": "team_member"})
    home = c.get("/systems/new").text
    assert 'id="scanform"' not in home and "Team member" in home
    for form in (
        {"mode": "website", "site_url": "example.in"},
        {"mode": "repo", "repo_url": "https://github.com/example/x"},
    ):
        assert c.post("/scan", data={**form, "scan_type": "org"}).status_code == 403  # only a quick check is theirs
    c.get("/logout")
    c.post("/login/local", data={"role": "admin"})
    assert 'id="scanform"' in c.get("/systems/new").text
    assert c.post("/login/local", data={"role": "superuser"}, follow_redirects=False).headers["location"] == "/login"


@pytest.fixture
def scan(monkeypatch):
    from dpdp_guard import report

    def run(o=None, **kw):
        monkeypatch.setattr(report, "scan_website", lambda *a: build_result(copy.deepcopy(o or OBS), "fixture"))
        return report.run_scan(site_url="https://acme.example/", **kw)

    return run


def test_clean_website_unknown_profile(scan):
    p = points.compute(scan())
    t, e = p["technical"], p["evidence"]
    assert (
        t["score"] == 100 and p["known"] == p["conclusive"] == 21 and p["coverage"] == 100
    )  # WEB-SEC-002 is advisory and not counted
    assert t["earned"] == t["total"] == 111 and p["gate"]["status"] == "Pass" and p["rating"] == "Strong"
    assert e["score"] is None and e["unknown"] == 38 and e["total"] == 0
    assert all(i["ref"] and i["evidence"] and i["reason"] for i in p["checks"] if i["points"])


def test_manual_proof_is_independent(scan):
    r = scan()

    def result(status):
        a = {"duties": {"C2": {"status": status}, "G2": {"status": "Needs evidence", "pending_review": 1}}}
        p = points.compute(r, a)
        assert p["technical"]["score"] == 100
        return p["evidence"]

    assert result("Attested")["score"] == 0 and result("Attested")["attested"] == 1  # decision 8: tracked, no credit
    assert result("Attested")["earned"] == 0
    assert result("Proved (document)")["earned"] == result("Proved (system)")["earned"] == 10
    for state in ("Not applicable", "Applicability unknown"):
        assert result(state)["total"] == 6
    assert result("Risk accepted")["earned"] == result("Needs evidence")["earned"] == 0


def test_partial_failed_and_legacy_no_grade(scan):
    from dpdp_guard import report

    for state in ("failed", "partial"):
        r = scan()
        r["meta"]["run_state"] = state
        p = points.compute(r, {"duties": {"C2": {"status": "Attested"}}})
        assert p["technical"]["score"] is None  # no percentage for a partial or failed run
        assert p["evidence"]["earned"] == 0 and p["evidence"]["attested"] == 1  # readiness stays visible, separately
        assert p["gate"]["status"] == "Insufficient evidence"  # model 4.0: never a pass, never blank
    r = scan()
    del r["model_version"]
    r["website_readiness"] = {"score": 100}
    assert "Historical scan" in report.render_html(r)
    assert "website_readiness" not in report.public_json(r)
    assert points.compute(r)["technical"]["score"] is None


def test_review_not_charged_even_when_critical(scan):
    o = copy.deepcopy(OBS)
    o["journeys"]["reject"] = {"state": "completed"}
    p = points.compute(scan(o))
    # A review is outstanding: never a failure, never earned. The score uses decided checks only; never 100 while open.
    assert (p["technical"]["total"], p["technical"]["earned"], p["decided"], p["lost"], p["outstanding"]) == (
        111,
        105,
        105,
        0,
        6,
    )
    assert [i["rule_id"] for i in p["reviews"]] == ["WEB-CON-004"] and not p["fixes"]
    assert p["reviews"][0]["points"] == 6 and p["provisional"] and p["score"] == 99 and p["coverage"] == 95
    o["journeys"]["reject"] = {"state": "not_run"}
    p = points.compute(scan(o))
    assert p["score"] == 99 and p["coverage"] == 95  # untested stays outstanding: no 100 without proof
    assert any(i["rule_id"] == "WEB-CON-004" and i["points"] == 6 for i in p["untested"])


def test_critical_cap_and_comparable_change(scan):
    from dpdp_guard import engine

    before = scan()
    o = copy.deepcopy(OBS)
    o["pages"][-1]["forms"][0]["action_scheme"] = "http"
    r = scan(o)
    p = points.compute(r)
    assert p["technical"]["score"] == 91 and p["technical"]["level"] == "Needs improvement" and p["capped"]
    assert p["gate"]["status"] == "Fail" and p["fixes"][0]["points"] == 10
    assert p["fixes"][0]["gain"] == 6  # Back to the normal weight after the escalation clears.
    assert engine.compare(r, before)["score_delta"] == -9
    assert engine.compare(before, r)["fixed"][0]["rule_id"] == "WEB-SEC-001"
    for key in ("rulepack_version", "model_version"):
        assert engine.compare({**r, key: "old"}, before)["score_delta"] is None
    for key in ("settings", "pages", "dictionary", "eligible"):
        changed = copy.deepcopy(o)
        if key == "pages":
            changed["pages"][2]["url"] += "/extra"
        elif key == "settings":
            changed["settings"]["page_limit"] += 1
        elif key == "eligible":
            changed["journeys"]["reject"]["confirmed"] = False
        new = scan(changed)
        if key == "dictionary":
            new["website"]["versions"]["dictionary"] = "old"
            points.snapshot(new)
        c = engine.compare(new, before)
        if key == "eligible":  # model 4.0: a check turning to review in the same scope stays comparable (SCORE-06)
            assert c["comparable"] and c["score_delta"] < 0, key
        else:
            assert not c["comparable"] and c["score_delta"] is None, key
        fixed = [f["rule_id"] for f in engine.compare(before, new)["fixed"]]
        assert fixed == (["WEB-SEC-001"] if key == "eligible" else []), key  # only a re-checked, comparable fix


def test_regression_gate_and_one_charge_per_rule(scan):
    from dpdp_guard import engine

    o = copy.deepcopy(OBS)
    o["pages"][-1]["forms"][0]["checkboxes"][0]["checked"] = True
    o["pages"][1]["forms"] = copy.deepcopy(o["pages"][-1]["forms"])
    r = scan(o)
    assert len(r["findings"]) == 2
    assert r["readiness"]["technical"]["earned"] == 105
    assert r["readiness"]["gate"]["status"] == "Pass"
    r["comparison"] = engine.compare(r, scan())
    from dpdp_guard.report import exit_code

    assert points.compute(r)["gate"]["status"] == "Fail"
    assert exit_code(r, "CRITICAL") == 1
    r["comparison"] = engine.compare(r, scan(o))
    assert exit_code(r, "CRITICAL") == 0
    assert points.compute(r)["gate"]["status"] == "Pass"


def test_instance_decisions_isolated_audited_and_reversible(app, scan):
    c, storage, mod = app
    o = copy.deepcopy(OBS)
    o["pages"][-1]["forms"][0]["checkboxes"][0]["checked"] = True
    o["pages"][1]["forms"] = copy.deepcopy(o["pages"][-1]["forms"])
    r = scan(o)
    for sid in ("w1", "w2"):
        storage.create_scan(sid, "", r["meta"]["site_url"], "acme")
        storage.update_scan(sid, status="done", report=r)
    url = "/scan/w1/decision"

    def live(sid="w1"):
        return mod._reviewed(storage.get_scan(sid))

    body = {"rule_id": "WEB-CON-003", "decision": "not_issue", "reason": points.DISMISS_REASONS[0]}
    assert c.post("/scan/w1/suppress", data={"fingerprint": r["findings"][0]["fingerprint"]}).status_code == 410
    assert c.post(url, data=body).status_code == 400
    assert c.post(url, data={**body, "instance_id": "other"}).status_code == 400
    for remaining, f in zip((1, 0), r["findings"], strict=False):
        body["instance_id"] = f["instance_id"]
        assert c.post(url, data={**body, "reason": "private@example.invalid"}).status_code == 400
        assert c.post(url, data=body, follow_redirects=False).status_code == 303
        assert len(live()["findings"]) == remaining
        assert len(live("w2")["findings"]) == 2
    assert live()["rule_status"]["WEB-CON-003"] == "EXCLUDED"
    assert live()["readiness"]["technical"]["earned"] == 105  # a dismissal never earns the points
    assert c.get("/scan/w1/report.json").json()["readiness"]["technical"]["total"] == 111
    from dpdp_guard import issues

    assert any(i["state"] == "not_issue" and i["scan"] == "w2" for i in issues.every()) is False  # w2 was not decided
    assert not c.get("/scan/w1/report.sarif").json()["runs"][0]["results"]
    assert c.post(url, data={**body, "decision": "withdraw"}, follow_redirects=False).status_code == 303
    assert live()["rule_status"]["WEB-CON-003"] == "FAIL"
    assert sum(a["action"] == "finding.review" for a in storage.audit_log()) == 3
    assert "private@example.invalid" not in str(storage.audit_log())
    assert len(storage.get_scan("w1")["report"]["findings"]) == 2


def test_confirmed_review_updates_findings_and_exports(app, scan):
    c, storage, mod = app
    o = copy.deepcopy(OBS)
    o["journeys"]["reject"]["confirmed"] = False
    r = scan(o)
    storage.create_scan("w", "", r["meta"]["site_url"], "acme")
    storage.update_scan("w", status="done", report=r)
    item = r["website"]["reviews"][0]
    assert (
        c.post(
            "/scan/w/decision",
            data={"rule_id": item["rule_id"], "instance_id": item["instance_id"], "decision": "confirmed"},
            follow_redirects=False,
        ).status_code
        == 303
    )
    actual = c.get("/scan/w/report.json").json()
    assert actual["readiness"]["technical"]["total"] == 111
    assert actual["findings"][0]["rule_id"] == item["rule_id"]
    assert actual["website"]["reviews"] == []
    assert "Needs review" not in c.get("/scan/w/finding/WEB-CON-004").text


def test_scope_and_masking(scan):
    from dpdp_guard import report

    o = copy.deepcopy(OBS)
    o["pages"][0]["url"] += "?privateMarker=hidden"
    o["pages"][0]["html"] = "<p>privateMarker</p>"
    o["pages"][0]["headers"]["content-security-policy"] = "privateMarker"
    o["journeys"]["before_choice"]["cookies"] = [{"name": "privateMarker@example.invalid", "value": "privateMarker"}]
    o["pages"][-1]["forms"][0]["fields"][0].update(value="privateMarker", label="privateMarker")
    o["notice_docs"][0]["text"] = o["notice_docs"][0]["text"].replace("privacy@", "privateMarker@")
    o["banner"]["buttons"].append("privateMarker")
    r = scan(o)
    assert "privateMarker" not in json.dumps(r) + report.render_html(r) + json.dumps(report.to_sarif(r))


@pytest.mark.parametrize(
    "role,allowed",
    [
        ("admin", False),
        ("viewer", False),
        ("contributor", False),
        ("engineering_manager", True),
        ("compliance_manager", True),
    ],
)
def test_review_policy_for_each_role(role, allowed, app, scan, monkeypatch):
    c, storage, mod = app
    o = copy.deepcopy(OBS)
    o["journeys"]["reject"]["confirmed"] = False
    result = scan(o)
    storage.create_scan("role", "", result["meta"]["site_url"], "acme")
    storage.update_scan("role", status="done", report=result)
    item = result["website"]["reviews"][0]
    monkeypatch.setattr(mod.auth, "local_user", lambda name="local": mod.auth.persona_user(role))
    body = {
        "rule_id": item["rule_id"],
        "instance_id": item["instance_id"],
        "decision": "not_issue",
        "reason": points.DISMISS_REASONS[1],
    }
    response = c.post("/scan/role/decision", data=body, follow_redirects=False)
    assert response.status_code == (303 if allowed else 403)
    assert sum(a["action"] == "finding.review" for a in storage.audit_log()) == int(allowed)
