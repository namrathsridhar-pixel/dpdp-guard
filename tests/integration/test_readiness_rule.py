"""DPDP readiness, the agreed result area by area: a scan that passed and good answers make an area Met; an area that no
scan can test is "Answered, keep your documents ready" and never counts as Met; "No" or a problem is Not met.

The perfect organisation of these tests:
- Scans: three complete scans, one website, one code, one database. Every WEB-, CODE- and DB- rule of the rule pack has the
  outcome Passed. A test that needs a problem changes one named rule (DB-SEC-001).
- Answers: scenarios.POLICY["positive"], every question of the policy profile answered well. All yes/no questions say "Yes",
  except four where "No" is a full answer: processes children's data, Significant Data Fiduciary, Third Schedule
  organisation, registered Consent Manager. So 11 of the 15 checks are "stated" (good, no proof: POL-001, 002, 003, 005,
  006, 008 to 012 and 014), one is done (POL-007) and three do not apply (POL-004, 013, 015).
- Result before the repair, measured: 2 of 10 areas met, data inventory and children. No good answer counts there: no question
  belongs to the inventory, and the two about children do not apply. In the other eight a good answer pulled the area down,
  to "Needs review" (seven) or "Partly checked" (governance).
  Result now: 9 met, 1 answered (breach response, the only area that no scan can test).
"""

import pytest

from dpdp_guard import criteria, points, policy, products, rulepack, scenarios

ANSWERED = "Answered, keep your documents ready"


def _scan(kind, answers, **outcomes):
    """One completed scan of a kind (WEB, CODE, DB) where every check passed, except those named in outcomes."""
    checks = {
        rid: {"rule_id": rid, "outcome": outcomes.get(rid.replace("-", "_"), "Passed"), "evidence": ["read"]}
        for rid in rulepack.load()["rules"]
        if rid.startswith(kind + "-")
    }
    report = {
        "model_version": points.VERSION,
        "rulepack_version": rulepack.load()["version"],
        "meta": {"run_state": "complete"},
        "checks": checks,
        "findings": [],
        "register_checks": answers,
    }
    return {"source": {"name": kind}, "scan": {"id": kind}, "P": points.compute(report)}


def _ready(profile, **outcomes):
    answers = policy.checks(profile)
    return products.rollup([_scan(kind, answers, **outcomes) for kind in ("WEB", "CODE", "DB")])


def _status(R, key):
    return next(a["status"] for a in R["areas"] if a["key"] == key)


GOOD = scenarios.POLICY["positive"]


def test_the_perfect_profile_has_only_good_answers():
    # "No" to "are you a Significant Data Fiduciary?" is a full answer, and it makes other questions not applicable
    assert all(c.get("stated") or c["state"] in ("done", "excluded") for c in policy.checks(GOOD))


def test_the_answers_and_scans_are_the_ones_described_above():
    said = {c["rule_id"][-3:]: "stated" if c.get("stated") else c["state"] for c in policy.checks(GOOD)}
    assert {k for k, v in said.items() if v == "stated"} == set("001 002 003 005 006 008 009 010 011 012 014".split())
    assert said["007"] == "done" and {k for k, v in said.items() if v == "excluded"} == {"004", "013", "015"}
    R = _ready(GOOD)
    assert (R["met"], R["answered"], R["not_met"], R["review"]) == (9, 1, 0, 0)


def test_a_perfect_organisation_is_met_wherever_a_scan_can_test():
    R = _ready(GOOD)
    kinds = criteria.scan_kinds()
    can_be_scanned = {k for k, *_ in criteria.CRITERIA if kinds.get(k)}
    assert {k for k, *_ in criteria.CRITERIA if _status(R, k) == "Met"} == can_be_scanned
    assert R["met"] == len(can_be_scanned)


def test_an_area_no_scan_can_test_is_answered_and_not_counted_as_met():
    R = _ready(GOOD)
    assert "breach" not in criteria.scan_kinds()
    assert _status(R, "breach") == ANSWERED
    assert R["answered"] == sum(a["status"] == ANSWERED for a in R["areas"]) >= 1


@pytest.mark.parametrize("said", ["", "Not sure"])
def test_a_missing_or_unsure_answer_is_not_proven_yet(said):
    R = _ready({**GOOD, "breach": {**GOOD["breach"], "notify_principals": said}})
    assert _status(R, "breach") in ("Needs review", "Partly checked")


def test_the_answer_no_is_not_met_even_when_every_scan_passed():
    R = _ready({**GOOD, "breach": {**GOOD["breach"], "notify_principals": "No"}})
    assert _status(R, "breach") == "Not met"


def test_a_problem_or_an_open_check_in_a_scan_wins_over_good_answers():
    assert _status(_ready(GOOD, DB_SEC_001="Failed"), "security") == "Not met"
    assert _status(_ready(GOOD, DB_SEC_001="Needs Review"), "security") == "Needs review"


def test_answers_without_any_scan_never_make_an_area_met():
    P = points.compute(
        {
            "model_version": points.VERSION,
            "rulepack_version": rulepack.load()["version"],
            "meta": {"run_state": "complete"},
            "checks": {},
            "findings": [],
            "register_checks": policy.checks(GOOD),
        }
    )
    assert products.rollup([{"source": {"name": "x"}, "scan": {"id": "x"}, "P": P}])["met"] == 0


GOOD_ANSWER, FIT, NO, OPEN = (
    {"state": "review", "stated": True},
    {"state": "done"},
    {"state": "fix"},
    {"state": "review"},
)
M, N, R_, P_, X = "Met", "Not met", "Needs review", "Partly checked", "Not checked"


@pytest.mark.parametrize(
    "tested, answers, scannable, result",
    [
        ([M, M], [GOOD_ANSWER, FIT], True, M),
        ([M], [], True, M),
        ([M, N], [GOOD_ANSWER], True, N),
        ([M, R_], [GOOD_ANSWER], True, R_),
        ([M, X], [GOOD_ANSWER], True, P_),
        ([X], [GOOD_ANSWER], True, P_),
        ([M, M], [GOOD_ANSWER, OPEN], True, R_),
        ([M, M], [GOOD_ANSWER, NO], True, N),
        ([], [GOOD_ANSWER, GOOD_ANSWER], False, ANSWERED),
        ([], [GOOD_ANSWER, OPEN], False, R_),
        ([], [OPEN, NO], False, N),
        ([], [GOOD_ANSWER], True, P_),
        ([], [], False, None),
    ],
)
def test_one_rule_for_scans_and_answers_together(tested, answers, scannable, result):
    assert criteria.together(tested, answers, scannable) == result


def test_the_result_page_and_the_exports_follow_the_same_rule():
    from dpdp_guard import dashboard, report

    P = _scan("WEB", policy.checks(GOOD))["P"]
    C = P["criteria"]
    assert C["answered"] >= 1 and next(c for c in C["criteria"] if c["key"] == "breach")["state"] == ANSWERED
    assert C["met"] + C["answered"] + C["review"] + C["not_met"] + C["unchecked"] == C["total"]
    assert report.areas_json(P)["answered"] == C["answered"] and report.areas_json(P)["met"] == C["met"]
    assert dashboard.areas_line(dashboard.areas_and_issues(P)).endswith(f"{C['total']}, {C['answered']} answered")
    assert "meet the requirements" not in C["verdict"]["text"]


def test_every_screen_knows_every_state_of_an_area():
    """A missing entry would stop the page, or show a good answer in the colour of a problem."""
    from pathlib import Path

    folder = Path(criteria.__file__).parent / "templates"
    for name in ("_criteria.html", "_board.html", "products.html", "readiness.html"):
        assert ANSWERED in (folder / name).read_text(encoding="utf-8"), name
