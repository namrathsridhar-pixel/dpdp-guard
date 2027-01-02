"""Exemptions by purpose for children (Rule 12(2)), research (s.17(2)(b), Rule 16), and data that goes abroad without a vendor
(s.16): law audit, a7, a8 and d2. Made-up data only."""

import pytest
from test_activity_pages import Shop, fields, text

from dpdp_guard import activities, activity_form, policy, proof, register, storage, topics

RESEARCH = register.BASES[5]
PROFILE = {"name": "Example Academy", "sectors": ["shop"], "people": ["customers", "children"], "abroad": "no", "sdf": "no",
           "benefits": "no", "vendors": "no", "users": "under_50_lakh"}  # fmt: skip


@pytest.fixture
def shop(env):
    storage.policy_save("profile", PROFILE, "Asha")
    return Shop(env)


def activity(name, **given):
    keep = activities.period("3 years")
    body = {
        "name": name,
        "purpose": name,
        "people": ["customers"],
        "basis": register.BASES[0],
        "keep": keep,
        "nobody": True,
    }
    return activities.save(activity_form.empty(**body | {"data": [activity_form.item("PHONE")]} | given), "Asha")


def check(rid):
    return next(c for c in policy.checks(storage.policy_get()) if c["rule_id"] == rid)


def duty(oid):
    return next(d for d in proof.duties(storage.policy_get(), [], [], {}) if d["id"] == oid)


# ---------------------------------------------------------------- a7: Part B of the Fourth Schedule
@pytest.mark.parametrize("code", ["B1", "B2", "B3", "B4", "B5", "B6"])
def test_a_valid_exemption_by_purpose_never_fails(shop, code):
    storage.policy_save("children", {"no_tracking": "No", "no_detriment": "Yes", "method": ""}, "Asha")
    assert check("POL-004")["outcome"] == check("POL-013")["outcome"] == "Failed"
    activity("Find a lost child", people=["children"], exempt=code)
    for rid in ("POL-004", "POL-013"):
        c = check(rid)
        assert c["outcome"] == "Needs Review" and "exemption by purpose" in str(c["evidence"]), rid
    assert "advertising to a child is never one of these purposes" in str(check("POL-013")["evidence"])


def test_another_activity_with_children_still_needs_the_parent(shop):
    storage.policy_save("children", {"no_tracking": "Yes", "no_detriment": "Yes", "method": ""}, "Asha")
    activity("Find a lost child", people=["children"], exempt="B4")
    activity("Sell toys", people=["children"])
    assert check("POL-004")["outcome"] == "Failed"


def test_an_exemption_is_never_proof(shop):
    storage.policy_save("children", {"no_tracking": "Yes", "no_detriment": "Yes", "method": ""}, "Asha")
    activity("Find a lost child", people=["children"], exempt="B4")
    assert check("POL-004")["outcome"] == "Needs Review" and not check("POL-004").get("stated")


# ---------------------------------------------------------------- a8: research
def test_research_opens_the_standards_of_the_second_schedule(shop):
    assert duty("L3")["state"] == "not" and topics.applies(storage.policy_get())["benefits"] == "no"
    activity("Count visits", basis=RESEARCH, clause="17(2)(b)")
    assert duty("L3")["state"] == "open" and topics.applies(storage.policy_get())["benefits"] == "yes"
    page = text(shop.c.get("/records/policies?topic=benefits").text)
    assert "Only the data that is needed" in page and "or for this research" in page and "Rule 16" in page
    assert "People are told, with a contact" not in page and "other standards of the Government" not in page


def test_research_lifts_no_other_duty(shop):
    before = {d["id"] for d in proof.duties(storage.policy_get(), [], [], {}) if d["state"] == "not"}
    activity("Count visits", basis=RESEARCH, clause="17(2)(b)")
    after = {d["id"] for d in proof.duties(storage.policy_get(), [], [], {}) if d["state"] == "not"}
    assert before - after == {"L3"} and not after - before


def test_a_standard_that_is_not_kept_is_an_issue(shop):
    activity("Count visits", basis=RESEARCH, clause="17(2)(b)")
    storage.policy_save("consent", {"benefit_only_needed": "No"}, "Asha")
    assert "only the necessary data" in str(check("POL-009")["evidence"])


def test_research_that_decides_about_a_person_is_asked_again(shop):
    aid = activity("Count visits", basis=RESEARCH, clause="17(2)(b)", decides="no")
    page = shop.c.get(f"/records/register/{aid}").text
    assert 'id="research-decides"' not in page and fields(page)["basis"] == ["research"]
    data = fields(page) | {"decides": ["decide"]}
    assert shop.c.post(f"/records/register/{aid}", data=data, follow_redirects=False).status_code == 303
    page = text(shop.c.get(f"/records/register/{aid}").text)
    assert "It counts only when the data decides nothing about a person" in page


@pytest.mark.parametrize("words", ["Research", "statistics", "s.17(2)(b)", RESEARCH])
def test_an_imported_record_may_name_research(words):
    assert register._basis(words) == RESEARCH and register._basis("s.17(1)") == register.BASES[4]


# ---------------------------------------------------------------- d2: abroad without a vendor
@pytest.mark.parametrize("abroad, applies", [("yes", True), ("unsure", True), ("no", False)])
def test_no_vendor_does_not_mean_no_transfer(shop, abroad, applies):
    storage.policy_save("profile", PROFILE | {"abroad": abroad}, "Asha")
    c = check("POL-014")
    assert (c["outcome"] != "Not Applicable") == applies
    if applies:
        assert "Transfers checked against restrictions" in str(c["evidence"])
        assert "Contracts require" not in str(c["evidence"])  # there is no contract to look at


def test_an_answer_about_transfers_counts_without_a_vendor(shop):
    storage.policy_save("profile", PROFILE | {"abroad": "yes"}, "Asha")
    storage.policy_save("vendor_terms", {"uses_vendors": "No", "transfers_checked": "No"}, "Asha")
    assert check("POL-014")["outcome"] == "Failed"
    asked = next(q for q in policy.questions("vendor_terms") if q["id"] == "transfers_checked")
    assert "server of your own" in asked["text"] and "company of your group" in asked["text"]


def test_a_consent_manager_is_told_what_is_not_covered(shop):
    storage.policy_save("profile", PROFILE | {"is_manager": "yes"}, "Asha")
    assert "The duties of a Consent Manager are not covered here." in text(shop.c.get("/profile").text)


def test_research_counts_before_the_profile_is_saved(env):
    assert topics.applies(storage.policy_get())["benefits"] == "ask"
    activity("Count visits", basis=RESEARCH, clause="17(2)(b)")
    assert topics.applies(storage.policy_get())["benefits"] == "yes"
