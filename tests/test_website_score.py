from test_rbac import env  # noqa: F401
import json
from pathlib import Path

from dpdp_guard.scanners.website import build_result
from dpdp_guard import engine, rulepack, website_score, report


def sample():
    fixture = Path(__file__).parent / "fixtures/website/obs_good.json"
    return build_result(json.loads(fixture.read_text(encoding="utf-8")))


def set_outcome(web, rid, state, severity=None):
    web["website"]["rules"][rid]["summary"].update(outcome=state, severity=severity)


def score(web, complete=True):
    pack = rulepack.load()
    return website_score.calculate(web, pack["rules"], engine.WEIGHT, pack["version"], complete)


def test_technical_weight_and_skips():
    web = sample()
    assert score(web)["score"] == 100
    set_outcome(web, "WEB-SEC-001", "Failed", "CRITICAL")
    web["skipped"].add("WEB-CON-004")
    s = score(web)
    assert s["critical"] == 1 and s["tested"] == 8
    assert s["score"] == round(100 * (s["possible"] - 8) / s["possible"])
    assert s["groups"][0]["score"] == 20
    web["signals"] = [{"rule_id": "WEB-NOT-004"}] * 4
    assert score(web) == s


def test_incomplete_missing_and_zero():
    web = sample()
    assert score(web, False)["score"] is None
    for rid in website_score.CHECKS:
        set_outcome(web, rid, "Failed")
    assert score(web)["score"] == 0
    web["errors"].append("Page failed")
    assert score(web)["score"] is None
    web["errors"].clear()
    web["skipped"] = set(website_score.CHECKS)
    assert score(web)["score"] is None
    del web["website"]["rules"]
    assert score(web)["score"] is None


def test_delta_only_for_same_scope():
    web = sample()
    old = {"score": None, "findings": [], "website_readiness": score(web)}
    set_outcome(web, "WEB-CON-003", "Failed")
    new = {**old, "website_readiness": score(web)}
    assert engine.compare(new, old)["website_score_delta"] < 0
    web["inventory"]["pages"][0]["url"] += "other"
    new["website_readiness"] = score(web)
    assert engine.compare(new, old)["website_score_delta"] is None


def test_score_report_and_legacy(monkeypatch):
    web = sample()
    monkeypatch.setattr(report, "scan_website", lambda *args, **kwargs: web)
    r = report.run_scan(site_url="https://example.in")
    assert report.public_json(r)["website_readiness"]["score"] == 100
    # The report shows one score: readiness points (specs/06-points.md), not a second website score box
    html = report.render_html(r)
    assert "Compliance score" in html and "How the score works" in html and "How this score works" not in html
    assert "Compliance score" in report.render_html(r, printable=True)


def test_v1_review_does_not_inflate_readiness():
    web = sample()
    set_outcome(web, "WEB-CON-004", "Needs Review")
    s = score(web)
    assert s["tested"] == 8
    assert s["possible"] == sum(c["weight"] for c in s["checks"] if c["passed"] is not None)
    assert next(c for c in s["checks"] if c["id"] == "WEB-CON-004")["passed"] is None


def test_worker_combines_v1_evidence_score_and_activity(env, monkeypatch):
    from dpdp_guard import app
    from test_rbac import member, as_user

    storage = env[2]
    admin = member(storage, "asha", [])
    client = as_user(env, admin["id"])
    url = "https://acme.example/"
    storage.create_scan("joined", "", url, "Test")
    events = []

    def visit(target, detail, settings):
        assert target == url and settings["page_limit"] == 5
        detail("Testing Reject on the homepage")
        events.append(storage.get_scan("joined"))
        return sample()

    monkeypatch.setattr(report, "scan_website", visit)
    app._work("joined", None, None, url, site_settings={"page_limit": 5})
    row = storage.get_scan("joined")
    assert events[0]["step"] == "Testing consent banner"
    assert events[0]["detail"] == "Testing cookie consent: Reject"
    assert row["status"] == "done" and row["website_score"] == 100
    assert row["score"] is None and len(row["report"]["website"]["rules"]) == 24
    html = client.get("/scan/joined").text
    assert "Findings" in html and "Scan evidence" in html and "Compliance score" in html
    assert "History" in client.get("/").text
