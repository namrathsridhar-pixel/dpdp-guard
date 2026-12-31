"""One profile, every fact asked once (org_profile.py; FORMS.md section 1). Each contradiction that the review of the two
older forms found (law_audit.md, section 5) has its test: it is asked, never chosen."""

import pytest

from dpdp_guard import org_profile as op
from dpdp_guard import policy

FULL = {
    "name": "Made-up Academy",
    "sectors": ["education"],
    "people": ["customers", "children"],
    "abroad": "no",
    **dict.fromkeys(("sdf", "body", "benefits", "is_manager", "manager", "exempt"), "no"),
}


def setup(**answers):
    return {k: {"key": k, "value": v, "updated_by": "Asha", "updated_at": 1790000000.0} for k, v in answers.items()}


def asks(p):
    return {a["fact"] for a in p.get("ask") or []}


def open_duties(sections):
    return sum(len(g["duties"]) for g in op.duties(sections)["open"])


def test_a_complete_profile_leaves_no_duty_unknown():
    assert open_duties({"profile": FULL}) == 0 and op.progress(FULL)["done"]
    for sectors, users in (
        (["shop"], "under_50_lakh"),
        (["shop", "games"], "50_lakh_to_2_crore"),
        (["social"], "over_2_crore"),
    ):
        assert open_duties({"profile": {**FULL, "sectors": sectors, "users": users}}) == 0


def test_every_question_can_be_answered_with_i_do_not_know_and_the_duty_stays_open():
    d = {q["id"] for q in op.QUESTIONS if q["kind"] == "one" and op.UNSURE not in q["options"]}
    assert not d
    for fact in ("sdf", "abroad", "manager", "benefits"):
        p = {**FULL, fact: "unsure"}
        assert open_duties({"profile": p}) > 0 and not op.progress(p)["done"] and op.progress(p)["may_scan"]
    p = {k: v for k, v in FULL.items() if k != "people"} | {"people_unsure": True}
    assert open_duties({"profile": p}) == 4 and op.progress(p)["may_scan"] and not op.progress(p)["done"]


def test_a_question_without_an_answer_stops_the_first_scan():
    assert not op.progress({k: v for k, v in FULL.items() if k != "sdf"})["may_scan"]
    assert not op.progress({})["may_scan"]


# ---------------------------------------------------------------- the contradictions of the review
@pytest.mark.parametrize(
    "fact, old, sections",
    [
        ("sdf", {"sdf": "yes"}, {"sdf": {"status": "No"}}),
        ("sdf", {"sdf": "no"}, {"sdf": {"status": "Yes"}}),
        ("children", {"children": "yes"}, {"children": {"processes_children": "No"}}),
        ("children", {}, {"organisation": {"principals": ["Children (under 18)"]}, "children": {"processes_children": "No"}}),
        ("guardian", {"disability_guardian": "yes"}, {"children": {"disability": "No"}}),
        ("guardian", {}, {"organisation": {"principals": ["Persons with disability"]}, "children": {"disability": "No"}}),
        ("manager", {"consent_manager": "no"}, {"organisation": {"consent_manager": "Yes"}}),
        ("vendors", {"processors": "no"}, {"processors": [{"name": "Made-up Host", "country": "India"}]}),
        ("vendors", {"processors": "yes"}, {"vendor_terms": {"uses_vendors": "No"}}),
        ("abroad", {"transfers_abroad": "no"}, {"processors": [{"name": "Made-up Mail", "country": "Ireland"}]}),
        ("users", {"sector": "ecommerce", "users_in_india": "over_2_crore"}, {"organisation": {"third_schedule": "No", "sectors": ["shop"]}}),
        ("sectors", {"sector": "ecommerce"}, {"organisation": {"sectors": ["education"]}}),
        ("body", {"state_or_notified": "yes"}, {"organisation": {"special_class": "No"}}),
        ("body", {"state_or_notified": "no"}, {"organisation": {"special_class": "State"}}),
        ("benefits", {"state_benefits": "no"}, {"organisation": {"state_benefits": "Yes"}}),
    ],
)  # fmt: skip
def test_two_different_answers_are_asked_and_none_is_chosen(fact, old, sections):
    p = op.moved(setup(**old), sections)
    assert asks(p) == {fact}
    (a,) = p["ask"]
    assert len(a["said"]) == 2 and a["said"][0]["what"] != a["said"][1]["what"]
    assert not op.progress(p)["done"]
    if fact in ("children", "guardian"):
        assert op.group(p, fact) == ""
    elif fact == "vendors":
        assert op.vendors({**sections, "profile": p}) == "yes"  # until it is settled both vendor duties apply
    elif fact != "abroad":
        assert op.answer(p, fact) == ""


def test_equal_answers_and_single_answers_move_by_themselves():
    p = op.moved(
        setup(
            sdf="no", children="yes", consent_manager="no", sector="online_gaming", users_in_india="50_lakh_to_2_crore"
        ),
        {"sdf": {"status": "No"}, "organisation": {"state_benefits": "No", "principals": ["Employees"]}},
    )
    assert not asks(p)
    assert p["sdf"] == "no" and p["manager"] == "no" and p["benefits"] == "no" and p["sectors"] == ["games"]
    assert p["people"] == ["employees", "children"] and p["open"] == {"guardian": ""}
    assert op.large(p) == "yes"


def test_somebody_who_knew_counts_more_than_not_sure():
    assert op.moved(setup(sdf="no"), {"sdf": {"status": "Not sure"}})["sdf"] == "no"
    assert op.moved({}, {"sdf": {"status": "Not sure"}})["sdf"] == "unsure"


def test_nothing_is_made_up_from_silence():
    assert op.moved({}, {}) == {} and op.moved({}, {"contacts": {"dpo_name": "Privacy desk"}}) == {}
    p = op.moved({}, {"organisation": {"principals": ["Employees"]}})
    assert op.group(p, "children") == "" and op.group(p, "guardian") == ""


# ---------------------------------------------------------------- vendors
def test_an_empty_vendor_list_is_not_the_answer_we_have_no_vendors():
    for sections in ({}, {"processors": []}, {"vendor_terms": {"uses_vendors": "Yes"}}, {"vendor_terms": {}}):
        assert op.vendors(sections) == "yes"
    assert op.vendors({"processors": [], "vendor_terms": {"uses_vendors": "No"}}) == "no"
    assert op.vendors({"processors": [{"name": "X"}], "vendor_terms": {"uses_vendors": "No"}}) == "yes"
    ids = {o["id"] for g in op.duties({"profile": FULL})["not"] for o in g["duties"]}
    assert not {"G2", "S6"} & ids
    ids = {
        o["id"]
        for g in op.duties({"profile": FULL, "vendor_terms": {"uses_vendors": "No"}})["not"]
        for o in g["duties"]
    }
    assert {"G2", "S6"} <= ids


def test_a_vendor_abroad_keeps_the_transfer_duties_whatever_the_profile_says():
    s = {"profile": FULL, "processors": [{"name": "Made-up Mail", "country": "Ireland"}]}
    assert op.facts(s)["transfers_abroad"] == "yes"


# ---------------------------------------------------------------- the law
@pytest.mark.parametrize(
    "sectors, users, state",
    [
        (["shop"], "over_2_crore", "yes"),
        (["shop"], "50_lakh_to_2_crore", "no"),
        (["games"], "50_lakh_to_2_crore", "yes"),
        (["games"], "under_50_lakh", "no"),
        (["social"], "over_2_crore", "yes"),
        (["education"], "", "no"),
        (["education", "shop"], "unsure", "unsure"),
        (["shop"], "", ""),
    ],
)
def test_the_third_schedule_is_worked_out(sectors, users, state):
    assert op.large({"sectors": sectors, "users": users}) == state


def test_exactly_two_crore_counts():
    assert op.USERS["over_2_crore"] == "2 crore or more"


# ---------------------------------------------------------------- the checks of our own answers read the same facts
def result(sections, rid):
    return next(c for c in policy.checks(sections) if c["rule_id"] == rid)


def test_the_checks_and_the_duties_read_the_same_answer():
    old = {"children": {"processes_children": "No", "disability": "No"}, "sdf": {"status": "Yes"}}
    s = {**old, "profile": FULL}
    assert result(s, "POL-004")["outcome"] != "Not Applicable" and result(s, "POL-015")["outcome"] == "Not Applicable"
    assert op.facts(s)["children"] == "yes" and op.facts(s)["sdf"] == "no"


def test_children_in_the_profile_open_the_topic_and_fail_nothing():
    s = {"profile": FULL}
    assert result(s, "POL-004")["outcome"] == "Needs Review" and not policy.topic_started("POL-004", s)
    s["children"] = {"method": "", "no_tracking": "Yes"}
    assert result(s, "POL-004")["outcome"] == "Failed" and policy.topic_started("POL-004", s)


# ---------------------------------------------------------------- the form
def test_the_form_keeps_two_answers_apart_until_somebody_settles_them():
    now = op.moved(
        setup(children="yes", sdf="yes"), {"children": {"processes_children": "No"}, "sdf": {"status": "No"}}
    )
    p, wrong = op.read({"people": ["customers"], "sectors": ["education"]}, now)
    assert not wrong and asks(p) == {"children", "sdf"} and op.group(p, "children") == ""
    p, _ = op.read({"people": ["customers"], "settle_children": "no", "sdf": "no"}, now)
    assert not asks(p) and op.group(p, "children") == "no"
    p, _ = op.read({"people": ["customers"], "settle_children": "yes", "sdf": "unsure"}, now)
    assert "children" in p["people"] and not asks(p) and p["sdf"] == "unsure"


def test_the_form_refuses_a_foreign_answer_a_future_day_and_a_personal_value():
    _, wrong = op.read({"sdf": "perhaps"}, {})
    assert "sdf" in wrong
    _, wrong = op.read({"sdf": "yes", "sdf_on": "2199-01-01"}, {})
    assert "future" in wrong["sdf_on"]
    _, wrong = op.read({"abroad": "yes", "countries": "write to someone@example.in"}, {})
    assert "countries" in wrong


def test_the_number_of_users_is_only_asked_of_the_three_kinds():
    ask = lambda *s: "users" in {q["id"] for q in op.asked({"sectors": list(s)})}  # noqa: E731
    assert ask("shop") and ask("games", "education") and ask("social") and not ask("education") and not ask()
    p, _ = op.read({"sectors": ["education"], "users": "over_2_crore"}, {})
    assert "users" not in p
