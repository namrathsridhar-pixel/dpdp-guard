"""Questions beyond the letter of the DPDP Act: good practice, another law, and healthcare. They are recorded and give
advice. They never fail a DPDP check by themselves, and never reopen a step that was complete before they existed."""

from datetime import date

import pytest
from helpers import in_sections

from dpdp_guard import policy, scenarios

TODAY = date(2026, 12, 23)
EXTRA = {
    "security": ("mfa", "session_limit", "own_devices", "access_reviewed", "training_done", "restore_tested"),
    "breach": ("cert_in",),
    "retention": ("backups_erased", "health_law"),
    "consent": ("emergency_use",),
    "organisation": ("sectors",),
    "children": ("clinic_exemption", "exemption_uses", "exemption_rest"),
}


def q(section, qid):
    return next(x for x in policy.STEP[section]["questions"] if x["id"] == qid)


def by_id(profile):
    return {c["rule_id"]: c for c in policy.checks(profile, TODAY)}


def with_(profile, **sections):
    return {**profile, **{k: {**(profile.get(k) or {}), **v} for k, v in sections.items()}}


GOOD = in_sections(scenarios.POLICY["positive"])


def test_every_new_question_says_that_it_is_not_the_dpdp_act_or_names_the_clause():
    for section, ids in EXTRA.items():
        for i in ids:
            assert q(section, i).get("tag") or q(section, i).get("ob"), i
    assert q("security", "mfa")["tag"] == "Good practice"
    assert "CERT-In" in q("breach", "cert_in")["tag"]


def test_a_profile_from_before_keeps_its_results_and_its_finished_steps():
    old, new = by_id(GOOD), by_id(with_(GOOD, organisation={"sectors": []}))
    assert {k: v["outcome"] for k, v in old.items()} == {k: v["outcome"] for k, v in new.items()}
    for step in (s["key"] for s in policy.steps()):
        assert policy.step_state(step, GOOD, old) == "done", step


@pytest.mark.parametrize("qid, bad", [("mfa", "No"), ("session_limit", "No"), ("own_devices", "open")])
def test_good_practice_gives_advice_and_never_fails_the_law(qid, bad):
    p = with_(GOOD, security={qid: bad})
    c = by_id(p)["POL-011"]
    assert c["outcome"] == "Needs Review" and c.get("stated"), c["evidence"]
    assert len(policy.advice(p, TODAY)["security"]) == 1
    assert policy.advice(GOOD, TODAY) == {}


def test_old_dates_give_advice_and_recent_ones_do_not():
    old = with_(GOOD, security={"training_done": "2025-01-10", "restore_tested": "2026-11-01"})
    assert policy.advice(old, TODAY)["security"] == [
        "The last privacy and security training was more than 12 months ago."
    ]
    ahead = with_(GOOD, security={"training_done": "2027-05-01"})
    assert "in the future" in policy.advice(ahead, TODAY)["security"][0]


def test_backups_that_keep_erased_data_are_a_question_not_a_failure():
    assert by_id(GOOD)["POL-012"].get("stated")
    for answer in ("No", "Not sure"):
        c = by_id(with_(GOOD, retention={"backups_erased": answer}))["POL-012"]
        assert c["outcome"] == "Needs Review" and not c.get("stated") and "backups" in " ".join(c["evidence"]).lower()
    assert by_id(with_(GOOD, retention={"backups_erased": "Yes"}))["POL-012"].get("stated")


def test_cert_in_is_another_law():
    p = with_(GOOD, breach={"cert_in": "No"})
    assert by_id(p)["POL-003"].get("stated") and "CERT-In" in policy.advice(p, TODAY)["breach"][0]


# ---- healthcare
HEALTH = {"organisation": {"sectors": ["health"]}}
KIDS = {"processes_children": "Yes", "no_tracking": "Yes", "no_detriment": "Yes", "disability": "No"}


def test_healthcare_questions_show_only_to_healthcare():
    x = q("consent", "emergency_use")
    assert not policy.applies(x, {}, {}) and policy.applies(x, {}, HEALTH)
    ex = q("children", "clinic_exemption")
    assert policy.applies(ex, KIDS, HEALTH) and not policy.applies(
        ex, KIDS, {"organisation": {"sectors": ["education"]}}
    )
    assert not policy.applies(ex, {"processes_children": "No"}, HEALTH)


def test_the_clinic_exemption_is_never_a_pass_and_never_a_wrong_failure():
    base = with_(GOOD, organisation={"sectors": ["health"]}, children={**KIDS, "method": ""})
    assert by_id(base)["POL-004"]["outcome"] == "Failed"  # no exemption claimed, no way to check the parent
    c = by_id(with_(base, children={"clinic_exemption": "Yes", "exemption_rest": "Yes"}))["POL-004"]
    assert c["outcome"] == "Needs Review" and not c.get("stated")
    said = " ".join(c["evidence"])
    assert "Fourth Schedule" in said and "marketing" in said.lower() and "lawyer" in said.lower()
    other = with_(base, organisation={"sectors": ["shop"]}, children={"clinic_exemption": "Yes"})
    assert by_id(other)["POL-004"]["outcome"] == "Failed"  # the exemption is for healthcare only


def test_outside_the_exemption_a_parent_must_still_agree():
    p = with_(GOOD, organisation={"sectors": ["health"]}, children={**KIDS, "method": "", "clinic_exemption": "Yes"})
    assert by_id(with_(p, children={"exemption_rest": "No"}))["POL-013"]["outcome"] == "Failed"
    assert not by_id(p)["POL-013"].get("stated")  # not answered: open
    assert by_id(with_(p, children={"exemption_rest": "Yes"}))["POL-013"].get("stated")


def test_tracking_a_child_patient_is_checked_not_failed_under_the_exemption():
    p = with_(
        GOOD, organisation={"sectors": ["health"]}, children={**KIDS, "no_tracking": "No", "exemption_rest": "Yes"}
    )
    assert by_id(p)["POL-013"]["outcome"] == "Failed"
    c = by_id(with_(p, children={"clinic_exemption": "Yes"}))["POL-013"]
    assert c["outcome"] == "Needs Review" and "advertising is never covered" in " ".join(c["evidence"]).lower()
    harm = with_(p, children={"clinic_exemption": "Yes", "no_detriment": "No"})
    assert by_id(harm)["POL-013"]["outcome"] == "Failed"  # s.9(2) has no exemption


def test_care_without_consent_must_be_written_down():
    p = with_(GOOD, organisation={"sectors": ["health"]}, consent={"emergency_use": "No"})
    c = by_id(p)["POL-009"]
    assert c["outcome"] == "Needs Review" and not c.get("stated") and "emergency" in " ".join(c["evidence"]).lower()


def test_fertility_records_name_the_other_law_and_a_lawyer():
    h = q("retention", "health_law")["help"]
    assert "10 years" in h and "s.23" in h and "lawyer" in h.lower()
