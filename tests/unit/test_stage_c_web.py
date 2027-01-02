"""Stage C of feat/more-checks, website: an optional age field, one inbox for support and privacy, a notice that
cannot be read without scripts, and error-report settings for JavaScript. "Please check" (Needs Review) or "could not
confirm" (Not Tested with the reason); never Failed, never Passed. Built on the recorded observation of the local
fixture site; every address and value is made up.

WEB-CHD-001: a form asks for age or date of birth but lets it be skipped.
WEB-GRV-002: privacy questions go to the general support inbox.
WEB-NOT-015: the privacy notice cannot be read without scripts.
WEB-SEC-003: error reports or session replays from the browser can carry personal data."""

import copy
import json
from pathlib import Path

import pytest

from dpdp_guard import engine, rulepack
from dpdp_guard.scanners import website_rules as wr

BASE = json.loads((Path(__file__).resolve().parents[1] / "fixtures/website/obs_good.json").read_text(encoding="utf-8"))
PROPOSED = ("WEB-CHD-001", "WEB-GRV-002", "WEB-NOT-015", "WEB-SEC-003")


@pytest.fixture
def proposed(monkeypatch):
    rules = rulepack.load()["rules"]
    for rid in PROPOSED:
        monkeypatch.setitem(
            rules,
            rid,
            {
                "id": rid,
                "target": "website",
                "title": rid,
                "severity": "MINOR",
                "confidence": "Possible",
                "obligations": [],
                "ref": [],
                "rationale": "",
                "remediation": "",
            },
        )


def obs(**over):
    o = copy.deepcopy(BASE)
    o.update(over)
    return o


def rule(o, rid):
    r = wr.evaluate(o)["rules"][rid]
    return r["summary"]["outcome"], r["instances"]


def form(o, **kw):
    page = next(p for p in o["pages"] if p.get("forms"))
    page["forms"][0].update(kw)
    return o


# ---------------------------------------------------------------- an optional age field
def test_an_age_that_can_be_skipped(proposed):
    out, inst = rule(form(obs(), age={"asked": True, "required": False, "how": "date of birth"}), "WEB-CHD-001")
    assert out == "Needs Review" and "date of birth" in inst[0]["observed"]
    out, _ = rule(form(obs(), age={"asked": True, "required": True, "how": "date of birth"}), "WEB-CHD-001")
    assert out == "Not Tested"  # asked and required: whether it is checked is for a person
    out, inst = rule(form(obs(), age={"asked": True, "required": False, "how": "an 18+ tick box"}), "WEB-CHD-001")
    assert out == "Needs Review" and "18+" in inst[0]["observed"]
    out, inst = rule(obs(), "WEB-CHD-001")
    assert out == "Not Tested" and "No form" in inst[0]["observed"]


# ---------------------------------------------------------------- one inbox for support and privacy
def notice_says(text, contact=""):
    o = obs()
    o["notice_docs"][0]["text"] = text
    if contact:
        page = next(p for p in o["pages"] if "contact" in p["url"])
        page["text"] = contact
    return o


def test_privacy_questions_to_the_support_inbox(proposed):
    out, inst = rule(notice_says("For privacy questions or grievances, write to support@acme.example."), "WEB-GRV-002")
    assert out == "Needs Review" and "support@" in inst[0]["observed"]
    assert "acme.example" not in inst[0]["observed"]  # the address is not kept, only the kind of inbox
    shared = notice_says(
        "Grievance Officer: write to care@acme.example within 30 days.",
        contact="Orders, returns and refunds: care@acme.example",
    )
    assert rule(shared, "WEB-GRV-002")[0] == "Needs Review"
    own = notice_says(
        "Grievance Officer: grievance@acme.example. Data Protection Officer: dpo@acme.example.",
        contact="Orders and returns: support@acme.example",
    )
    assert rule(own, "WEB-GRV-002")[0] == "Not Tested"
    named = notice_says("Grievance Officer: Asha Verma, asha.verma@acme.example")
    out, inst = rule(named, "WEB-GRV-002")
    assert out == "Not Tested" and "asha" not in json.dumps(inst).lower()  # a person's own address: never shown
    out, inst = rule(notice_says("Use the form on our contact page for privacy questions."), "WEB-GRV-002")
    assert out == "Not Tested" and "No e-mail address" in inst[0]["observed"]


# ---------------------------------------------------------------- a notice that needs scripts
def test_a_notice_that_needs_scripts(proposed):
    o = obs()
    o["notice_docs"][0]["scriptless_chars"] = 25
    out, inst = rule(o, "WEB-NOT-015")
    assert out == "Needs Review" and "25" in inst[0]["observed"]
    o["notice_docs"][0]["scriptless_chars"] = len(o["notice_docs"][0]["text"]) - 10
    assert rule(o, "WEB-NOT-015")[0] == "Not Tested"
    del o["notice_docs"][0]["scriptless_chars"]
    out, inst = rule(o, "WEB-NOT-015")
    assert out == "Not Tested" and "could not" in inst[0]["observed"].lower()


# ---------------------------------------------------------------- error reports from the browser
def reporting(*tools, hosts=()):
    o = obs()
    o["pages"][0]["error_reporting"] = list(tools)
    o["journeys"]["before_choice"]["third_party_hosts"] = list(hosts)
    return o


def test_error_reports_from_the_browser(proposed):
    pii = {"tool": "Sentry", "version": "8.1.0", "read": True, "send_default_pii": True, "replay": False}
    out, inst = rule(reporting(pii), "WEB-SEC-003")
    assert out == "Needs Review" and "Sentry 8.1.0" in inst[0]["observed"]
    unmasked = {
        "tool": "Sentry",
        "version": "7.99.0",
        "read": True,
        "send_default_pii": False,
        "replay": True,
        "replay_unmasked": True,
    }
    assert rule(reporting(unmasked), "WEB-SEC-003")[0] == "Needs Review"
    allow = {"tool": "Datadog RUM", "read": True, "privacy": "allow"}
    assert rule(reporting(allow), "WEB-SEC-003")[0] == "Needs Review"
    safe = {
        "tool": "Sentry",
        "version": "8.1.0",
        "read": True,
        "send_default_pii": False,
        "replay": True,
        "replay_unmasked": False,
    }
    assert rule(reporting(safe), "WEB-SEC-003")[0] == "Not Tested"
    unread = {"tool": "LogRocket", "read": False}
    out, inst = rule(reporting(unread), "WEB-SEC-003")
    assert out == "Not Tested" and "could not" in inst[0]["observed"].lower()
    out, inst = rule(reporting(hosts=["o123.ingest.sentry.io"]), "WEB-SEC-003")
    assert out == "Not Tested" and "could not" in inst[0]["observed"].lower()
    out, inst = rule(reporting(), "WEB-SEC-003")
    assert out == "Not Tested" and "No error reporting" in inst[0]["observed"]


# ---------------------------------------------------------------- never Failed or Passed; off without the IDs
def test_never_failed_never_passed(proposed):
    o = form(obs(), age={"asked": True, "required": False, "how": "age"})
    o["notice_docs"][0]["scriptless_chars"] = 0
    o["pages"][0]["error_reporting"] = [{"tool": "Datadog RUM", "read": True, "privacy": "allow"}]
    checks = engine.evaluate({"website": {"signals": [], "skipped": [], "website": wr.evaluate(o)}})["checks"]
    assert {checks[r]["outcome"] for r in PROPOSED} <= {"Needs Review", "Not Tested"}


def test_off_without_the_proposed_ids(monkeypatch):
    for rid in PROPOSED:
        monkeypatch.delitem(rulepack.load()["rules"], rid)
    o = form(obs(), age={"asked": True, "required": False, "how": "age"})
    assert not set(PROPOSED) & set(wr.evaluate(o)["rules"])


@pytest.mark.parametrize(
    "full,chars,want",
    [(300, 0, "Needs Review"), (150, 100, "Not Tested"), (90, 0, "Not Tested"), (300, 180, "Not Tested")],
)
def test_short_notices(proposed, full, chars, want):
    o = obs()
    o["notice_docs"][0]["text"] = ("We collect your name to deliver orders. " * 20)[:full]
    o["notice_docs"][0]["scriptless_chars"] = chars
    assert rule(o, "WEB-NOT-015")[0] == want
