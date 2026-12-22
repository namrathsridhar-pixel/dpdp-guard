"""Model 4.0 arithmetic: every acceptance example in spec §10 (T14), plus rounding, order and determinism."""

import random
from fractions import Fraction

import pytest

from dpdp_guard import points

C = points.control
SEV = {10: "CRITICAL", 6: "MAJOR", 3: "MINOR"}


def items(*specs):
    """specs: (outcome, weight, count) -> control items with distinct rule ids."""
    out, n = [], 0
    for outcome, weight, count in specs:
        for _ in range(count):
            n += 1
            out.append(C(f"R{n:03}", "website", outcome, SEV.get(weight, "INFO") if weight else "INFO"))
    return out


def test_clean_manifest_17_checks_worth_84_and_7_inventory():
    xs = items(("Passed", 6, 11), ("Passed", 3, 6), ("Informational", 0, 7))
    A = points.assess_controls(xs)
    assert (A["earned"], A["available"], A["score"], A["known"], A["conclusive"]) == (84, 84, 100, 17, 17)
    assert A["coverage"] == 100 and A["rating"] == "Strong" and A["gate"]["status"] == "Pass"
    assert "No baseline for regression checks" in A["gate"]["reason"]


def test_five_passed_eight_review_four_untested_equal_weights():
    xs = items(("Passed", 6, 5), ("Needs Review", 6, 8), ("Not Tested", 6, 4), ("Informational", 0, 7))
    A = points.assess_controls(xs)
    assert (
        A["coverage"] == 29 and A["limited"] and A["score"] == 99 and A["note"].startswith("Provisional")
    )  # 5/17: shown as Provisional
    assert A["counts"] == {"passed": 5, "failed": 0, "review": 8, "untested": 4}
    assert (A["conclusive"], A["known"], A["lost"]) == (5, 17, 0)  # zero confirmed failures
    assert A["gate"]["status"] == "Insufficient evidence" and A["rating"] == "Limited assessment"


def test_mixed_with_critical_failure():
    xs = items(("Passed", 6, 3), ("Failed", 10, 1), ("Needs Review", 6, 1), ("Not Tested", 3, 1))
    A = points.assess_controls(xs)
    assert (A["earned"], A["decided"], A["available"]) == (18, 28, 37)  # score base: decided checks only
    assert (A["conclusive"], A["known"], A["coverage"]) == (4, 6, 67)
    assert A["score"] == 64 and A["rating"] == "Limited assessment" and A["note"]  # coverage 67% < 80%: Provisional
    assert (A["lost"], A["outstanding"]) == (10, 9)
    assert A["gate"]["status"] == "Fail" and "Critical" in A["gate"]["reason"]  # severe failures still fail


def test_ninety_passed_ten_critical_failed():
    xs = items(("Passed", 6, 15), ("Failed", 10, 1))
    A = points.assess_controls(xs)
    assert (A["earned"], A["available"], A["score"], A["coverage"]) == (90, 100, 90, 100)
    assert A["rating"] == "Needs improvement" and A["capped"] and A["gate"]["status"] == "Fail"


def test_six_known_passed_two_scope_facts_unresolved():
    xs = items(("Passed", 6, 6))
    A = points.assess_controls(xs, unknown=2)
    assert (A["conclusive"], A["known"]) == (6, 6) and A["scope_pending"]
    assert A["score"] == 99 and A["rating"] == "Limited assessment"  # no final 100, no grade
    assert A["gate"]["status"] == "Insufficient evidence"


def test_evidence_readiness_attestation_tracked_without_credit():
    """Owner decision 8: self-attestation is tracked separately and earns nothing until a policy is validated."""
    report = {
        "obligations": [
            {"id": "X1", "check": "manual", "summary": "a", "evidence_weight": 10},
            {"id": "X2", "check": "manual", "summary": "b", "evidence_weight": 6},
        ]
    }
    items = list(
        points._manual(report, {"duties": {"X1": {"status": "Attested"}, "X2": {"status": "Needs evidence"}}}, {})
    )
    E = points.readiness(items)
    assert (E["earned"], E["total"], E["score"], E["attested"]) == (0, 16, 0, 1)


def test_one_check_failing_on_five_forms_loses_its_weight_once(monkeypatch):
    from dpdp_guard import engine

    rows = [
        {
            "page": f"https://acme.example/f{i}",
            "outcome": "Failed",
            "evidence": ["checked=true"],
            "confidence": "High",
            "severity": "MAJOR",
            "observed": "Marketing box preselected",
            "expected": "Unticked",
        }
        for i in range(5)
    ]
    rules = {"WEB-CON-003": points.rulepack.load()["rules"]["WEB-CON-003"]}
    res = {"website": {"website": {"rules": {"WEB-CON-003": {"instances": rows}}}, "signals": []}}
    checks = engine._checks(res, rules, [], [])
    p = points.compute(
        {
            "model_version": points.VERSION,
            "rulepack_version": points.rulepack.load()["version"],
            "meta": {"run_state": "complete"},
            "checks": checks,
        }
    )
    assert (p["lost"], p["available"]) == (6, 6)  # one control, one weight


def test_no_applicable_checks_or_no_conclusive_result_gives_no_score():
    for xs in ([], items(("Informational", 0, 3)), items(("Not Tested", 6, 3)), items(("Needs Review", 3, 2))):
        A = points.assess_controls(xs)
        assert A["score"] is None and A["gate"]["status"] != "Pass" and A["reason"]


def test_partial_cancelled_legacy_and_quick():
    xs = items(("Passed", 6, 10))
    for state in ("partial", "failed", "cancelled", "interrupted"):
        A = points.assess_controls(xs, run_state=state)
        assert A["score"] is None and A["gate"]["status"] == "Insufficient evidence", state
    assert points.assess_controls(xs, legacy=True)["score"] is None
    Q = points.assess_controls(xs, mode="quick")
    assert Q["score"] == 100 and Q["rating"] == "Limited assessment" and Q["gate"]["status"] == "Insufficient evidence"
    Qf = points.assess_controls(items(("Passed", 6, 5), ("Failed", 10, 1)), mode="quick")
    assert Qf["gate"]["status"] == "Fail"  # Quick still reports confirmed severe failures


def test_new_major_on_comparable_rescan_fails_and_mandatory_check_blocks_pass():
    xs = items(("Passed", 6, 10))
    assert points.assess_controls(xs, new_major=True)["gate"]["status"] == "Fail"
    xs[0]["gate_critical"] = True
    xs[0].update(points.control("R001", "website", "Not Tested", "MAJOR", gate_critical=True))
    xs += items(("Passed", 6, 10))
    A = points.assess_controls(xs)
    assert A["coverage"] >= 80 and A["gate"]["status"] == "Insufficient evidence"


def test_dismissal_returns_to_outstanding_and_never_earns():
    xs = items(("Passed", 6, 4)) + [C("D1", "website", "Excluded", "MAJOR")]
    A = points.assess_controls(xs)
    assert (A["earned"], A["available"], A["outstanding"]) == (24, 30, 6)
    assert A["score"] == 99 and A["coverage"] == 80  # 24/24 decided, but never 100 while one check is open


def test_score_uses_decided_checks_and_coverage_is_independent():
    xs = items(("Passed", 6, 8), ("Failed", 6, 1), ("Not Tested", 6, 1))
    A = points.assess_controls(xs)
    assert (A["earned"], A["decided"], A["coverage"]) == (48, 54, 90)
    assert A["score"] == 89 and A["rating"] == "Good" and A["provisional"]  # 48/54 = 88.9, untested not charged
    assert A["counts"] == {"passed": 8, "failed": 1, "review": 0, "untested": 1}


def test_exact_80_percent_coverage_is_enough_and_just_below_is_withheld():
    ok = points.assess_controls(items(("Passed", 6, 8), ("Not Tested", 6, 2)))
    low = points.assess_controls(items(("Passed", 6, 79), ("Not Tested", 6, 21)))
    assert ok["coverage"] == 80 and ok["score"] == 99 and not ok["limited"]
    assert low["score"] == 99 and low["limited"] and low["rating"] == "Limited assessment" and low["note"]


def test_rounding_half_up_and_cap_below_100():
    assert points.present(Fraction(49, 2)) == 25 and points.present(Fraction(99, 1) + Fraction(1, 2)) == 99
    assert points.present(Fraction(1999, 20)) == 99 and points.present(Fraction(100)) == 100
    assert points.present(Fraction(89, 2)) == 45


@pytest.mark.parametrize(
    "cut,name",
    [
        (90, "Strong"),
        (Fraction(8999, 100), "Good"),
        (75, "Good"),
        (60, "Needs improvement"),
        (40, "High risk"),
        (Fraction(3999, 100), "Critical attention"),
    ],
)
def test_rating_ladder_uses_exact_fractions(cut, name):
    assert points.rating(Fraction(cut)) == name


def test_order_independent_and_deterministic():
    xs = items(("Passed", 6, 7), ("Failed", 3, 2), ("Needs Review", 10, 1), ("Not Tested", 6, 2))
    base = points.assess_controls(xs)
    for seed in range(5):
        ys = list(xs)
        random.Random(seed).shuffle(ys)
        again = points.assess_controls(ys)
        assert {k: again[k] for k in ("score", "coverage", "rating", "gate", "earned", "available")} == {
            k: base[k] for k in ("score", "coverage", "rating", "gate", "earned", "available")
        }
        assert [i["rule_id"] for i in again["items"]] == [i["rule_id"] for i in base["items"]]


def test_escalation_is_reported_and_gain_uses_normal_weight():
    i = C("WEB-SEC-001", "website", "Failed", "CRITICAL", default_severity="MAJOR")
    assert i["escalated"] and i["points"] == 10 and i["gain"] == 6


def test_broken_ordinary_link_keeps_run_complete_but_failed_notice_makes_it_partial():
    from dpdp_guard.scanners.website import run_state

    ok = {"url": "https://a.example/", "ok": True, "kind": "start", "path": "/"}

    def obs(*pages):
        return {"start": {"ok": True}, "pages": [ok, *pages], "journeys": {}, "scope": {"failed": len(pages)}}

    dead = {
        "url": "https://a.example/hi/",
        "ok": False,
        "kind": "page",
        "path": "/hi/",
        "link_text": "Hindi",
        "error_kind": "http_error",
        "status": 404,
    }
    notice = {**dead, "path": "/privacy", "link_text": "Privacy policy"}
    slow = {**dead, "error_kind": "budget"}
    assert run_state(obs({**dead, "status": 500}))[0] == "Completed"  # listed under "Not checked", never a pass
    assert run_state(obs(dead))[0] == "Completed"
    assert run_state(obs(notice))[0] == "Partial" and "Privacy notice page" in run_state(obs(notice))[1]
    assert run_state(obs(slow))[0] == "Completed"
