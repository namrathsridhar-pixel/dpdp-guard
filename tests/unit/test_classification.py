"""Contracts for all rules, plus real observation and coverage boundary cases."""

import json
import sqlite3

import pytest
import yaml
from test_website_v1 import obs, with_notice

from dpdp_guard import engine, points, report, rulepack
from dpdp_guard.scanners import website_rules as wr
from dpdp_guard.scanners.website import build_result

PACK = rulepack.load()
RULES = PACK["rules"]


def test_complete_risk_catalogue():
    raw = yaml.safe_load((rulepack.ROOT / "rules.yaml").read_text(encoding="utf-8"))
    assert raw["version"] == PACK["version"]
    assert set(raw["severity_levels"]) == set(points.SEV_ORDER)
    assert set(wr.OUTCOMES) <= set(raw["outcomes"])
    assert len(RULES) == 78  # 35 website, 28 repository, 15 database
    assert all(r["ref"] and r["rationale"] and r["remediation"] for r in RULES.values())
    duties = [o for o in PACK["obligations"] if o["check"] == "manual"]
    assert len(duties) == 38 and {o["evidence_weight"] for o in duties} == {
        4,
        6,
        10,
    }  # C8 is also looked at on websites
    assert all(o["ref"] and o["evidence_reason"] for o in duties)


@pytest.mark.parametrize("rid", wr.WEB_RULES)
def test_website_rule_decision_contract(rid):
    """Exercise the scoring boundary for every rule, even outcomes the detector cannot emit."""
    group = wr.evaluate(obs())["rules"][rid]
    row = group["instances"][0]
    advisory = rid == "WEB-SEC-002"  # header hygiene keeps its pass/fail evidence but is never scored (Appendix B)
    assert group["summary"]["outcome"] == (
        "Informational" if RULES[rid]["severity"] == "INFO" and not advisory else "Passed"
    )
    for outcome in wr.OUTCOMES:
        item = {**row, "outcome": outcome, "confidence": "High", "evidence": ["Fixture observation"]}
        group = {"instances": [wr.validate(item)]}
        res = {"website": {"rules": {rid: group}}, "signals": []}
        checks = engine._checks({"website": res}, {rid: RULES[rid]}, [], [])
        if RULES[rid]["severity"] == "INFO":
            assert not checks
            continue
        assert checks[rid]["status"] == engine.STATUS[outcome]
        ledger = points.compute(
            {
                "model_version": points.VERSION,
                "rulepack_version": PACK["version"],
                "meta": {"run_state": "complete"},
                "checks": checks,
            }
        )["technical"]
        assert ledger["score"] == {"Passed": 100, "Failed": 0}.get(outcome)
    for conclusive in ("Passed", "Failed"):
        with pytest.raises(ValueError):
            wr.validate({**row, "outcome": conclusive, "evidence": [], "confidence": "High"})
        with pytest.raises(ValueError):
            wr.validate({**row, "outcome": conclusive, "evidence": ["uncertain"], "confidence": "Low"})


def provisional(r):
    """Below 80% coverage the score is shown but labelled Provisional (specs/08-criteria.md §4), or absent if nothing ran."""
    snap = r.get("assessment_snapshot") or {}
    return r["score"] is None or bool(snap.get("limited") or snap.get("note"))


@pytest.mark.parametrize("rid", [k for k, r in RULES.items() if r["target"] != "website"])
def test_code_and_database_rule_contract(rid):
    """Heuristics remain review-only until adjudicated. Inventory has no score path."""
    r = RULES[rid]
    target = r["target"]
    result = {"signals": []}

    def check():
        return engine.evaluate({target: result})

    assert check()["rule_status"][rid] == "NOT_EVALUATED"
    result["signals"] = [{"rule_id": rid, "evidence": {"file": "fixture", "snippet": "Masked observation"}}]
    result["executed"] = {rid: "Execution recorded"}
    match = check()
    if r["severity"] == "INFO":
        assert rid not in match["checks"] and match["score"] is None
        return
    expected = "FAIL" if r["confidence"] == "Confirmed" else "REVIEW"
    assert match["rule_status"][rid] == expected
    assert provisional(match)  # one conclusive rule among untested siblings: coverage below 80%, score provisional
    assert match["assessment_snapshot"]["counts"]["failed" if expected == "FAIL" else "review"] == 1
    match["meta"]["scan_date"] = "2026-12-18"
    key = match["findings"][0]["instance_id"]
    assert provisional(engine.reviewed(match, {key: {"decision": "not_issue"}}))
    if expected == "REVIEW":
        confirmed = engine.reviewed(match, {key: {"decision": "confirmed"}})
        assert provisional(confirmed) and confirmed["assessment_snapshot"]["counts"]["failed"] == 1
    result["signals"] = []
    clean = check()  # one passing rule among untested siblings: Limited assessment, never 100
    assert clean["rule_status"][rid] == "PASS" and provisional(clean) and clean["score"] != 100
    assert clean["assessment_snapshot"]["limited"] and clean["assessment_snapshot"]["counts"]["passed"] == 1
    result["skipped"] = {rid}
    assert check()["score"] is None


@pytest.mark.parametrize(
    "rid", ["WEB-NOT-002", "WEB-NOT-003", "WEB-NOT-004", "WEB-NOT-005", "WEB-DPO-001", "WEB-GRV-001", "WEB-DPR-004"]
)
def test_unmatched_wording_and_missing_notice_are_distinct(rid):
    o = with_notice("Privacy notice. Alternative wording outside this dictionary.")
    o["notice_docs"] = o["notice_docs"][:1]
    assert wr.evaluate(o)["rules"][rid]["summary"]["outcome"] == "Needs Review"
    o["notice_docs"] = []
    assert wr.evaluate(o)["rules"][rid]["summary"]["outcome"] == "Not Tested"


@pytest.mark.parametrize(
    "rid,mutation,expected",
    [
        ("WEB-SEC-001", lambda o: o["start"].pop("https"), "Not Tested"),
        ("WEB-SEC-002", lambda o: o["pages"][0].pop("headers"), "Not Tested"),
        ("WEB-CON-001", lambda o: o["journeys"]["before_choice"].pop("requests"), "Not Tested"),
        (
            "WEB-CON-001",
            lambda o: o["journeys"]["before_choice"].update(third_party_hosts=["other.invalid"]),
            "Needs Review",
        ),
        ("WEB-CON-003", lambda o: o["pages"][3]["forms"][0]["checkboxes"][0].pop("checked"), "Not Tested"),
        ("WEB-CON-004", lambda o: o["journeys"]["reject"].pop("confirmed"), "Needs Review"),
        ("WEB-CON-004", lambda o: o["journeys"]["reject"].pop("services"), "Not Tested"),
        ("WEB-CON-004", lambda o: o["journeys"]["reject"].update(persisted=False), "Needs Review"),
        ("WEB-CON-006", lambda o: o["journeys"]["preferences"].update(persisted=False), "Needs Review"),
    ],
)
def test_missing_proof_never_passes(rid, mutation, expected):
    o = obs()
    mutation(o)
    assert build_result(o)["website"]["rules"][rid]["summary"]["outcome"] == expected


def test_empty_samples_and_unreadable_tools(tmp_path, monkeypatch):
    db = tmp_path / "empty.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE customers (id INTEGER, phone TEXT)")
    r = report.run_scan(db_url=f"sqlite:///{db}")
    assert r["readiness"]["gate"]["status"] == "Insufficient evidence"
    assert r["rule_status"]["DB-SEC-001"] == "NOT_EVALUATED"
    assert report.exit_code(r, "CRITICAL") == 2
    (tmp_path / "test.py").write_text("")
    monkeypatch.setattr("dpdp_guard.scanners.repo.run_gitleaks", lambda root, **_: None)
    r = report.run_scan(str(tmp_path), allow_local=True)
    assert provisional(r) and r["rule_status"]["CODE-SEC-003"] == "NOT_EVALUATED"


def test_repository_comment_cannot_earn_or_lose_points(tmp_path, monkeypatch):
    monkeypatch.setattr("dpdp_guard.scanners.repo.run_gitleaks", lambda root, **_: [])
    scores = []
    for comment in ("", " # consent"):
        (tmp_path / "checkout.py").write_text("email = None" + comment + '\nlogger.info("privateMarker", email)')
        r = report.run_scan(str(tmp_path), allow_local=True)
        scores.append(r["score"])
        assert r["rule_status"]["CODE-CON-001"] == r["rule_status"]["CODE-SEC-002"] == "REVIEW"
        assert "privateMarker" not in json.dumps(report.public_json(r), default=list)
    assert scores[0] == scores[1]
