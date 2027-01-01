"""One core for every company, and small extras for some sectors. An extra can only add: it never hides a duty of the DPDP
Act, never turns a failure into a pass, and says which law it rests on."""

from datetime import date

import pytest
from helpers import in_sections

from dpdp_guard import policy, rulepack, scenarios

TODAY = date(2026, 12, 23)
GOOD = in_sections(scenarios.POLICY["positive"])
SECTORS = rulepack.load()["sectors"]


def by_id(profile):
    return {c["rule_id"]: c for c in policy.checks(profile, TODAY)}


def with_(profile, **sections):
    return {**profile, **{k: {**(profile.get(k) or {}), **v} for k, v in sections.items()}}


def every():
    return [(k, q) for k, s in SECTORS.items() for q in s.get("questions") or []]


def test_the_list_is_offered_and_can_stay_empty():
    q = next(x for x in policy.STEP["organisation"]["questions"] if x["id"] == "sectors")
    assert q["kind"] == "multi" and {"health", "banking", "education", "shop", "other"} <= set(q["options"])
    assert all(q["labels"][k] for k in q["options"])
    assert by_id(with_(GOOD, organisation={"sectors": []}))["POL-009"] == by_id(GOOD)["POL-009"]


@pytest.mark.parametrize("key, q", every(), ids=lambda x: x if isinstance(x, str) else x["id"])
def test_an_extra_question_is_marked_and_shown_only_to_its_sector(key, q):
    real = next(x for x in policy.STEP[q["step"]]["questions"] if x["id"] == q["id"])
    assert real["extra"] and (real.get("tag") or real.get("ob"))
    assert policy.offered(real, {"organisation": {"sectors": [key]}})
    assert not policy.offered(real, {"organisation": {"sectors": ["other"]}}) and not policy.offered(real, {})
    if "Another law" in (real.get("tag") or ""):
        assert "20" in real["help"]  # the law is named with its year


@pytest.mark.parametrize("key", list(SECTORS))
def test_choosing_a_sector_never_changes_a_result(key):
    """No answer given in the extras: every DPDP result is what it was."""
    for profile in map(in_sections, scenarios.POLICY.values()):
        before = {k: (v["outcome"], v["evidence"]) for k, v in by_id(profile).items()}
        after = {
            k: (v["outcome"], v["evidence"]) for k, v in by_id(with_(profile, organisation={"sectors": [key]})).items()
        }
        assert before == after


def test_a_school_may_track_for_education_or_safety_and_nothing_more():
    kids = {
        "processes_children": "Yes",
        "method": "held",
        "no_tracking": "No",
        "no_detriment": "Yes",
        "disability": "No",
    }
    p = with_(GOOD, organisation={"sectors": ["education"]}, children=kids)
    assert by_id(p)["POL-013"]["outcome"] == "Failed"
    c = by_id(with_(p, children={"school_exemption": "Yes", "school_rest": "Yes"}))["POL-013"]
    assert c["outcome"] == "Needs Review" and "education" in " ".join(c["evidence"]) and not c.get("stated")
    assert by_id(with_(p, children={"school_exemption": "Yes", "school_rest": "No"}))["POL-013"]["outcome"] == "Failed"


def test_banking_extras_give_advice_and_name_rbi():
    p = with_(GOOD, organisation={"sectors": ["banking"]}, security={"card_full": "Yes"}, consent={"loan_app": "No"})
    said = policy.advice(p, TODAY)
    assert "last 4 digits" in said["security"][0] and said["consent"]
    assert by_id(p)["POL-011"].get("stated") and by_id(p)["POL-009"].get("stated")
    p = with_(GOOD, organisation={"sectors": ["banking"]}, vendor_terms={"payment_data_india": "No"})
    assert "India" in policy.advice(p, TODAY)["processors"][0]


def test_an_answer_given_before_the_list_existed_still_counts():
    old = with_(GOOD, organisation={"health": "Yes", "sectors": []})
    q = next(x for x in policy.STEP["consent"]["questions"] if x["id"] == "emergency_use")
    assert policy.applies(q, {}, old)
    assert policy.upgraded(old)["organisation"]["sectors"] == ["health"]
