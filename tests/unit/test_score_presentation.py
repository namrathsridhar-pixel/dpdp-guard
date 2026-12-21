"""Score presentation (brief §6): never a bare 0, the cap and its reason, Provisional with its range, a drawer that
rebuilds the score from the stored snapshot, and per-criterion scores."""

from fractions import Fraction

from dpdp_guard import criteria, points


def item(rid, state, sev="MAJOR", in_k=True):
    w = points.PTS.get(sev, 0)
    return {
        "rule_id": rid,
        "title": rid,
        "state": state,
        "severity": sev,
        "points": w,
        "in_k": in_k,
        "earned": w if state == "done" else 0,
        "conclusive": state in ("done", "fix"),
        "gate_critical": False,
        "gain": 0,
        "section": "database",
    }


def present(items, **kw):
    A = points.assess_controls(items, **kw)
    P = {**A, "checks": A["items"], "level": A["rating"]}
    return P, points.explain(P)


def test_zero_is_never_bare():
    P, X = present([item("DB-SEC-001", "fix", "CRITICAL"), item("DB-SEC-003", "fix", "CRITICAL")])
    assert P["score"] == 0 and X["grade"] == "E"
    assert X["points"] == "0 of 20 points"
    assert "No check that ran has passed yet" in X["zero"]
    assert "2 critical failures are open" in X["cap"]


def test_cap_names_the_grade_it_would_reach():
    items = [item(f"R{i}", "done", "MAJOR") for i in range(30)] + [item("C1", "fix", "CRITICAL")]
    P, X = present(items)
    assert P["score"] == 95 and P["rating"] == "Needs improvement"
    assert X["grade"] == "C" and X["cap"].startswith("Capped at C: 1 critical failure is open. Fix it to reach A")


def test_provisional_shows_the_range():
    items = [item("A", "done"), item("B", "fix"), item("C", "review"), item("D", "untested", "MINOR")]
    P, X = present(items)
    assert P["limited"] and X["label"] == "Provisional"
    # 6 earned of 12 decided; 9 points still open -> between 6/21 and 15/21
    assert (X["provisional"]["low"], X["provisional"]["high"]) == (29, 71)
    assert "between 29 and 71" in X["provisional"]["text"]


def test_drawer_rebuilds_the_score_exactly():
    items = [item("A", "done", "CRITICAL"), item("B", "done"), item("C", "fix", "MINOR"), item("D", "review")]
    P, X = present(items)
    earned = sum(s["earned"] for s in X["steps"])
    decided = sum(s["points"] for s in X["steps"])
    assert points.present(Fraction(100 * earned, decided)) == P["score"] == 84
    assert [o["rule_id"] for o in X["outstanding"]] == ["D"]
    assert X["formula"] == "16 ÷ 19 × 100 = 84.2 → 84"


def test_never_100_while_open_is_explained():
    items = [item(f"R{i}", "done") for i in range(9)] + [item("Z", "review")]
    P, X = present(items)
    assert P["score"] == 99 and "never 100 while anything is unresolved" in X["formula"]


def test_no_score_keeps_the_reason():
    P, X = present([item("A", "review")])
    assert P["score"] is None and X["grade"] is None and X["reason"]


def test_criterion_scores_and_effective_dates():
    items = [
        dict(item("DB-SEC-001", "fix", "CRITICAL")),
        dict(item("DB-SEC-002", "done")),
        dict(item("DB-CON-001", "done")),
        dict(item("DB-RET-002", "review")),
    ]
    C = criteria.build(items)
    by = {c["key"]: c for c in C["criteria"]}
    assert by["security"]["score"] == 38 and by["security"]["status"] == "Not met"  # 6 of 16
    assert by["consent"]["score"] == 100 and by["consent"]["status"] == "Met"
    assert by["retention"]["score"] is None and by["retention"]["status"] == "Needs review"
    assert by["consent"]["effective"] == "2027-05-13"  # most consent duties; consent managers alone from 13 Nov 2026
    assert by["security"]["effective"] == "2027-05-13"
