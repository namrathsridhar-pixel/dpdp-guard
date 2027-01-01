"""Questions and texts that said less, or more, than the law (law audit, d5 to d9). Made-up data only."""

import re

import pytest
from test_activity_pages import Shop, text

from dpdp_guard import org_profile, policy, report, rulepack, storage, topics

DUTY = {o["id"]: o for o in rulepack.load()["obligations"]}
ASKED = {f"{s['key']}.{q['id']}": q for s in policy.STEPS for q in s["questions"]}


@pytest.fixture
def shop(env):
    return Shop(env)


def test_three_years_run_from_the_latest_of_three_dates(shop):
    """d5"""
    assert "whichever is latest" in DUTY["R2"]["further"][0]["quote"]
    assert "whichever is latest" in topics.FIELD["inactive_years"]["hint"]
    storage.policy_save("profile", {"name": "Example Shop", "sectors": ["shop"], "users": "over_2_crore"}, "Asha")
    page = text(shop.c.get("/records/policies?topic=deleting").text)
    assert "or the start of the Rules, whichever is latest" in page


@pytest.mark.parametrize("kind, users, state", [("shop", "over_2_crore", "yes"), ("shop", "50_lakh_to_2_crore", "no"), ("games", "50_lakh_to_2_crore", "yes")])  # fmt: skip
def test_exactly_two_crore_counts_and_a_seller_is_told(kind, users, state):
    """d6"""
    assert org_profile.large({"sectors": [kind], "users": users}) == state
    assert (
        org_profile.USERS["over_2_crore"] == "2 crore or more"
        and "under 2 crore" in org_profile.USERS["50_lakh_to_2_crore"]
    )
    assert "somebody else's marketplace" in org_profile.BY_ID["sectors"]["help"]


def parent(way):
    asked = {"children": {"processes_children": "Yes", "method": way}}
    return next(c for c in policy.checks(asked) if c["rule_id"] == "POL-004")


@pytest.mark.parametrize("way", ["held", "issued", "token"])
def test_the_three_ways_of_the_rule_count(way):
    """d7"""
    c = parent(way)
    assert c["stated"] and "The parent is checked" in str(c["evidence"])  # an answer, so never more than "stated"


def test_a_birth_date_that_a_parent_types_in_is_a_question_and_no_fault():
    """d7"""
    c = parent("given")
    assert c["outcome"] == "Needs Review" and not c.get("stated") and "who issued these details" in str(c["evidence"])


def test_the_answer_to_a_person_names_the_activities_and_the_data_that_was_shared(shop):
    """d8"""
    words = ASKED["rights.access"]["text"]
    assert "what you do with it" in words and "which data each of them got" in words
    assert (
        "description of the personal data so shared" in DUTY["P1"]["quote"]
        and "processing activities" in DUTY["P1"]["quote"]
    )
    assert "which data each of them got" in text(shop.c.get("/records/policies?topic=requests").text)


def test_the_way_to_the_board_needs_a_link():
    """d9"""
    assert all("with a link" in ASKED[f"notice.{q}"]["text"] for q in ("withdraw_link", "rights_link", "board"))
    assert all("particular communication link" in DUTY[o]["quote"] for o in ("N3", "N4", "N5"))


def test_every_further_sentence_has_a_place_in_the_law():
    for o in DUTY.values():
        for x in o.get("further") or ():
            assert report.cite(x["ref"])[0]["url"] and not re.search(r"[!]|ensure", x["text"])
