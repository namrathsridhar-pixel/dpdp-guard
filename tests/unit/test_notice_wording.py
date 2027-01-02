"""Privacy notices written in other words: rights, one contact for every request, open-ended lists and language.

The phrases come from real public notices (reworded). Look-alike sentences must never count as a right: a wrong pass
hides a gap, which is worse than one more review."""

import copy
import json
from pathlib import Path

import pytest

from dpdp_guard.scanners import website_rules as wr

BASE = json.loads((Path(__file__).resolve().parents[1] / "fixtures/website/obs_good.json").read_text(encoding="utf-8"))
CONTACT = "Write to privacy@acme.example with any question about your personal data."


def rules(text, lang="en"):
    o = copy.deepcopy(BASE)
    o["notice_docs"] = [{**o["notice_docs"][0], "text": "Privacy notice\n" + text, "lang": lang}]
    return wr.evaluate(o)["rules"]


def rights(text):
    return {
        i["component"].split(":")[1]: i["outcome"]
        for i in rules(text)["WEB-NOT-004"]["instances"]
        if i["component"] != "right:any"
    }


@pytest.mark.parametrize(
    "right, sentence",
    [
        ("access", "Access to your personal data\nYou are entitled to review which information we handle about you."),
        ("access", "You may ask us for a copy of your information."),
        ("access", "You can also request access to the personal data we hold."),
        ("access", "In the same e-mail you can: Request to have a registry extract with your personal data."),
        ("correction", "You are entitled to request that we correct or delete information that is incorrect."),
        ("correction", "Right to amend and delete your personal data"),
        ("correction", "You have the right to rectification of your personal data."),
        ("correction", "Request change or deletion of your personal information."),
        ("erasure", "You can at any time ask us to remove your profile from our systems."),
        ("erasure", "Correction and deletion of personal data"),
        ("erasure", "You have the right to have your personal data erased."),
    ],
)
def test_a_right_in_other_words_is_recognised_with_the_notices_own_contact(right, sentence):
    assert rights(f"{sentence}\n{CONTACT}")[right] == "Passed"
    assert rights(sentence)[right] == "Needs Review"  # named, but no way to use it


LOOKALIKES = [
    "You can view our product information online.",
    "You cannot request access to your personal data.",
    "You are not entitled to delete your personal data.",
    "We may request that you update your personal information.",
    "We may ask you to correct your details before delivery.",
    "Authorities may request access to your personal data.",
    "Partners can request deletion of your personal data from their own systems.",
    "We review information about you to prevent fraud.",
    "We delete your browsing history every night.",
    "Please update your browser to the correct version.",
    "Use the right to left setting to change the text direction.",
    "We reserve the right to change this notice.",
    "We reserve the right to remove comments.",
    "Our staff can access your personal data only when needed.",
    "We obtain your personal data from the forms you fill in.",
    "You may change the language in the menu.",
    "You can remove items from your basket.",
    "Access to the building requires an identity card.",
    "We correct errors in our price list every week.",
    "Data is removed from the cache after one hour.",
]


@pytest.mark.parametrize("sentence", LOOKALIKES)
def test_a_look_alike_sentence_never_proves_a_right(sentence):
    assert set(rights(f"{sentence}\n{CONTACT}").values()) == {"Needs Review"}, sentence


def test_a_contact_for_something_else_is_not_a_route_for_a_right():
    named = "You are entitled to review which information we handle about you."
    for other in ("Order support: orders@acme.example", "Contact sales at sales@acme.example for a quote."):
        assert rights(f"{named}\n\nDelivery\n{other}")["access"] == "Needs Review", other


def test_the_role_named_in_a_heading_does_not_hide_the_contact_below_it():
    text = "1. Data Controller and Data Protection Officer\nAcme runs this site.\nThe Data Protection Officer: dpo@acme.example"
    assert rules(text)["WEB-DPO-001"]["summary"]["outcome"] == "Passed"
    assert rules(text.replace("dpo@acme.example", "Asha"))["WEB-DPO-001"]["summary"]["outcome"] == "Needs Review"


@pytest.mark.parametrize(
    "sentence",
    [
        "These are examples of types of data that might be collected:",
        "We collect personal data including but not limited to your name and phone number.",
        "We collect your name, email address and any other information.",
    ],
)
def test_a_list_given_only_as_examples_is_reviewed_never_failed(sentence):
    r = rules(f"We use your email address to deliver your orders.\n{sentence}")["WEB-NOT-002"]
    hit = [i for i in r["instances"] if i["reason"] == "data_listed_as_examples"]
    assert [i["outcome"] for i in hit] == ["Needs Review"] and r["summary"]["outcome"] == "Needs Review"


@pytest.mark.parametrize(
    "sentence",
    [
        "For example, we use your email address to send receipts.",
        "We share data with partners, including delivery companies.",
        "Cookies are small files; examples of cookies are listed below.",
        "We collect your name, email address and phone number.",
    ],
)
def test_ordinary_examples_are_not_an_open_ended_list(sentence):
    r = rules(f"We use your email address to deliver your orders.\n{sentence}")["WEB-NOT-002"]
    assert not [i for i in r["instances"] if i["reason"] == "data_listed_as_examples"]


def test_an_english_notice_without_a_language_tag_is_read_as_english():
    english = " ".join(
        ["We use your personal data to deliver the order that you placed with us, and for nothing else."] * 8
    )
    r = rules(english, lang="")["WEB-NOT-006"]
    assert r["summary"]["outcome"] == "Passed" and r["instances"][0]["reason"] == "language_read_as_english"
    swedish = " ".join(["Vi behandlar dina personuppgifter bara om du har godkant det och sparar dem sedan inte."] * 8)
    for text in (swedish, "Short text."):
        assert rules(text, lang="")["WEB-NOT-006"]["summary"]["outcome"] == "Needs Review"


def test_how_long_cookies_last_is_advice_only():
    def cookie(text):
        return [i for i in rules(text)["WEB-NOT-008"]["instances"] if i["component"] == "notice:cookies"]

    assert cookie("We use cookies. The session cookie expires after 30 days.")[0]["reason"] == "cookie_lifetime_stated"
    missing = cookie("We use cookies to remember your choices.")[0]
    assert missing["outcome"] == "Informational" and "not required" in missing["limitation"]
    assert cookie("We keep your order for 3 years.") == []


def test_a_refusal_that_could_not_be_confirmed_is_not_called_missing():
    o = copy.deepcopy(BASE)
    o["journeys"]["reject"] = {"state": "stopped", "control": "allow necessary only", "reason": "Banner still visible"}
    i = wr.evaluate(o)["rules"]["WEB-CON-005"]["instances"][0]
    assert i["outcome"] == "Needs Review" and i["reason"] == "refusal_not_confirmed" and "offers" in i["observed"]
    o["journeys"]["reject"] = {
        **BASE["journeys"]["reject"],
        "control": "allow necessary only",
        "steps": 2,
        "save_control": "save preferences",
    }
    i = wr.evaluate(o)["rules"]["WEB-CON-005"]["instances"][0]
    assert i["outcome"] == "Passed" and "2 clicks" in i["observed"]
