"""A2 regressions. All pages and observations are local, all contacts fictitious."""

import json
from pathlib import Path

import pytest

from dpdp_guard.scanners import website_rules as rules


def site(text=None, lang="en"):
    obs = json.loads((Path(__file__).parents[1] / "fixtures/website/obs_good.json").read_text())
    if text is not None:
        obs["notice_docs"] = [
            {"url": "https://acme.example/privacy", "kind": "linked", "text": text, "lang": lang, "inspected": True}
        ]
    return obs


def result(obs, rid):
    return rules.evaluate(obs)["rules"]["WEB-" + rid]


def outcome(obs, rid):
    return result(obs, rid)["summary"]["outcome"]


CONTACT = " Write to privacy@acme.example."


@pytest.mark.parametrize(
    "rid,text",
    [
        ("NOT-003", "You cannot withdraw your consent once given."),
        ("NOT-003", "To withdraw consent visit the office with a notarised form."),
        (
            "NOT-003",
            "We may continue to use your data after withdrawal of consent. The settings page changes the theme.",
        ),
        ("NOT-003", "Withdrawal of consent is coming soon."),
        ("NOT-004", "Vendors may access your data to repair faults."),
        ("NOT-004", "We do not honour requests to delete your personal data."),
        ("NOT-004", "You have no right to access, correct or erase your personal data."),
        ("NOT-004", "Requests to delete your personal data are refused."),
        ("NOT-005", "You waive the right to file a complaint. The Data Protection Board has no say."),
        (
            "NOT-005",
            "The Data Protection Board is named in the Act. To file a complaint about a late parcel, use the form.",
        ),
        ("NOT-005", "You agree not to file a complaint with the Data Protection Board of India."),
        ("DPO-001", "We have not appointed a Data Protection Officer."),
        ("DPO-001", "Our Data Protection Officer reports in the form of a yearly paper."),
        ("GRV-001", "We answer each grievance within 200 days."),
        ("GRV-001", "We answer each grievance as soon as we can."),
        ("GRV-001", "We do not run a grievance process."),
        ("DPR-004", "You may not nominate another person."),
        ("DPR-004", "Send your award nomination to HR."),
        ("NOT-002", "We never ask for your email address to send offers."),
        ("NOT-002", "Our domain name is used for our shop. We use an email provider."),
        ("NOT-007", "We never share your personal data with partners."),
        ("NOT-009", "We do not encrypt your personal data."),
    ],
)
def test_denial_or_unrelated_statement(rid, text):
    group = result(site(text + CONTACT), rid)
    assert not [i for i in group["instances"] if i["outcome"] == "Passed"]
    assert group["summary"]["outcome"] in {"Needs Review", "Not Tested", "Informational"}


@pytest.mark.parametrize(
    "days,expected", [(1, "Passed"), (90, "Passed"), (91, "Needs Review"), (200, "Needs Review"), (0, "Needs Review")]
)
def test_grievance_response_period(days, expected):
    text = f"Raise a privacy grievance by writing to grievance@acme.example. We respond within {days} days."
    assert outcome(site(text), "GRV-001") == expected


@pytest.mark.parametrize(
    "route",
    [
        "a form",
        "our portal",
        "email us",
        "https://acme.example.vendor.test/contact",
        "other@vendor.example",
        "a settings page",
        "dpo@acme.example.invalid",
    ],
)
def test_route_requires_owner_and_destination(route):
    assert outcome(site("Contact the Data Protection Officer via " + route), "DPO-001") == "Needs Review"


@pytest.mark.parametrize(
    "route", ["dpo@acme.example", "https://acme.example/privacy/support", "https://support.acme.example/contact"]
)
def test_real_route(route):
    assert outcome(site("Contact our Data Protection Officer at " + route), "DPO-001") == "Passed"


def test_contradiction_wins():
    text = "You can withdraw consent at privacy@acme.example. You may not withdraw consent after signing up."
    assert outcome(site(text), "NOT-003") == "Needs Review"
