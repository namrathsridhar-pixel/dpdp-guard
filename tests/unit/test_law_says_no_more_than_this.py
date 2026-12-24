"""A "No" fails a check only when the Act or the Rules ask for it of this organisation. Each case failed before."""

import re

import pytest

from dpdp_guard import policy, rulepack
from dpdp_guard.scanners import website_rules

CONTRACT = [{"name": "Host", "country": "India", "contract": "Signed"}]


def yes(section, **other):
    return {q["id"]: "Yes" for q in policy.questions(section) if q["kind"] == "yn"} | other


def check(rid, profile):
    return next(c for c in policy.checks(profile) if c["rule_id"] == rid)


@pytest.mark.parametrize(
    "rid,section,question,more",
    [
        ("POL-011", "security", "government_requests", {}),
        ("POL-008", "notice", "earlier_consent", {}),
        ("POL-014", "vendor_terms", "sector_transfer_rules", {"processors": CONTRACT}),
        ("POL-014", "vendor_terms", "foreign_state_orders", {"processors": [{**CONTRACT[0], "country": "Germany"}]}),
        (
            "POL-012",
            "retention",
            "erase_when_done",
            {"organisation": {"third_schedule": "No"}},
        ),  # erased after the year
        (
            "POL-012",
            "retention",
            "erase_after_minimum",
            {"organisation": {"third_schedule": "No", "special_class": "State"}},
        ),
        ("POL-010", "rights", "correction_erasure", {"organisation": {"special_class": "State"}}),
        ("POL-010", "rights", "access", {"organisation": {"special_class": "Notified"}}),
        ("POL-008", "notice", "itemised", {"organisation": {"special_class": "Notified"}}),
    ],
)
def test_a_no_that_the_law_allows_is_a_question(rid, section, question, more):
    c = check(rid, {section: yes(section, **{question: "No"}), **more})
    assert c["outcome"] == "Needs Review" and not c.get("stated")
    assert any(e.startswith("Please look: ") for e in c["evidence"])


@pytest.mark.parametrize(
    "rid,section,question,more",
    [
        ("POL-011", "security", "encryption", {}),
        ("POL-011", "security", "accuracy", {}),  # s.8(3)
        ("POL-014", "vendor_terms", "contract_safeguards", {"processors": CONTRACT}),
        (
            "POL-008",
            "notice",
            "itemised",
            {"organisation": {"special_class": "State"}},
        ),  # section 17(4) does not lift it
        ("POL-010", "rights", "correction_erasure", {}),
        ("POL-012", "retention", "keep_logs", {"organisation": {"special_class": "State", "third_schedule": "No"}}),
    ],
)
def test_a_no_to_a_duty_still_fails(rid, section, question, more):
    assert check(rid, {section: yes(section, **{question: "No"}), **more})["outcome"] == "Failed"


def test_data_that_is_never_erased_still_fails():
    kept = yes("retention", erase_when_done="No", erase_after_minimum="No")
    assert check("POL-012", {"retention": kept, "organisation": {"third_schedule": "No"}})["outcome"] == "Failed"


def test_nothing_abroad_means_no_question_about_foreign_states():
    c = check("POL-014", {"vendor_terms": yes("vendor_terms", foreign_state_orders=""), "processors": CONTRACT})
    assert c["stated"]


def test_a_breach_plan_without_an_owner_is_a_question():
    plan = {"board_report_hours": 72, "board_without_delay": "Yes", "notify_principals": "Yes"}
    c = check("POL-003", {"breach": plan})
    assert c["outcome"] == "Needs Review" and "Owner: missing" in " ".join(c["evidence"])
    assert (
        check("POL-003", {"breach": {**plan, "owner": "Head of Security", "board_report_hours": 90}})["outcome"]
        == "Failed"
    )


def test_a_large_shop_must_say_whether_it_erases_after_three_years():
    org = {"organisation": {"third_schedule": "Yes"}}
    assert check("POL-012", {"retention": yes("retention"), **org})["stated"]
    c = check("POL-012", {"retention": yes("retention", erase_inactive=""), **org})
    assert "three years" in " ".join(c["evidence"]) and not c.get("stated")


@pytest.mark.parametrize("sectors,answer", [("childcare", "care_exemption"), ("education", "school_exemption")])
def test_the_exemptions_for_child_care_and_schools(sectors, answer):
    profile = {
        "organisation": {"sectors": [sectors]},
        "children": {"processes_children": "Yes", answer: "Yes", "no_tracking": "No"},
    }
    assert policy.exemption(profile)
    assert check("POL-004", profile)["outcome"] == check("POL-013", profile)["outcome"] == "Needs Review"


def test_the_order_of_the_sectors_is_clear():
    orders = [s["order"] for s in policy._sectors().values()]
    assert len(orders) == len(set(orders))


def test_the_act_applies_to_processing_in_india_wherever_the_people_live():
    q = next(q for q in rulepack.load()["applicability"]["questions"] if q["id"] == "in_scope")
    assert q["text"].startswith("Do you process digital personal data in India")


def test_a_breach_letter_names_what_the_person_can_do():
    items = rulepack.load()["checklists"]["checklists"]["breach_procedure"]["items"]
    assert any("safety measures the person can take" in i for i in items)  # Rule 7(1)(d)


def test_logs_are_cleaned_and_not_deleted():
    said = rulepack.load()["rules"]["DB-SEC-003"]["remediation"]
    assert "purge" not in said and "one year" in said


def test_nobody_is_promised_a_copy():
    from pathlib import Path

    root = Path(policy.__file__).parent
    for name in ("plain.yaml", "places.yaml"):
        assert not re.search(r"copy of their data", (root / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("fields,outcome", [([], "Needs Review"), ([{"category": "email"}], "Failed")])
def test_a_page_without_encryption_fails_where_it_takes_data(fields, outcome):
    page = {"url": "http://shop.example/", "ok": True, "kind": "start", "path": "/", "text": "", "links": []}
    page["forms"] = [{"id": "f0", "fields": fields, "checkboxes": []}] if fields else []
    ev = website_rules._Eval({"start": {"url": page["url"], "https": False}, "pages": [page], "scope": {}})
    ev.sec001()
    assert website_rules.summarise(ev.out["WEB-SEC-001"])["outcome"] == outcome
