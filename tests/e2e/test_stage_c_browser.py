"""Stage C of feat/more-checks in a real browser, on local fixture sites only: an age that can be skipped, privacy
questions in the support inbox, a notice written by a script, and error reporting that sends personal data. Every
address, name and setting is made up; the error-reporting library is a stand-in with no network."""

import pytest
from playwright.sync_api import sync_playwright
from test_website_browser import FIX, local  # noqa: F401  (the local fixture site)

from dpdp_guard import rulepack
from dpdp_guard.scanners.website import ERROR_JS, FORMS_JS, _launch, age_question, scan_website

pytestmark = pytest.mark.slow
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


def outcomes(res):
    return {k: v["summary"]["outcome"] for k, v in res["website"]["rules"].items()}


def test_the_four_please_checks_on_a_site(local, proposed):  # noqa: F811
    s = local(FIX / "stagec", tracker=False)
    res = scan_website(s.url, lambda m: None, {})
    o = outcomes(res)
    assert {rid: o[rid] for rid in PROPOSED} == dict.fromkeys(PROPOSED, "Needs Review")
    assert not s.posts  # no form was sent
    text = str(res)
    assert "acme.example" not in text.replace("support@…", "")  # the inbox's kind is said, not the address


def test_a_good_site_is_never_passed(local, proposed):  # noqa: F811
    s = local(FIX / "good")
    o = outcomes(scan_website(s.url, lambda m: None, {}))
    assert {o[rid] for rid in PROPOSED} <= {"Not Tested", "Needs Review"}


PAGE = """<form><label>Name <input name="n" required></label><label>Age <input name="age" type="number"></label></form>
<form><label>Date of birth <input name="dob" type="date" required></label></form>
<form><label><input type="checkbox" name="adult"> I am 18 years or older</label></form>
<form><input name="page_size"><input name="message"></form>"""


def test_forms_say_whether_age_must_be_given():
    with sync_playwright() as p:
        b = _launch(p)
        page = b.new_page()
        page.set_content(PAGE)
        forms = page.evaluate(FORMS_JS, rulepack.load()["website_v1"]["field_categories"])
        b.close()
    ages = [age_question(f["asks"], f["checkboxes"], lambda x: None) for f in forms]
    assert ages == [
        {"asked": True, "required": False, "how": "age"},
        {"asked": True, "required": True, "how": "date of birth"},
        {"asked": True, "required": False, "how": "an 18+ tick box"},
        None,  # page_size and message are not ages
    ]


def test_error_reporting_settings_are_read_from_the_page():
    stubs = (
        "<script>window.DD_RUM = { getInitConfiguration: function () { return { defaultPrivacyLevel: 'allow' }; } };"
        "window.LogRocket = {};</script>"
    )
    with sync_playwright() as p:
        b = _launch(p)
        page = b.new_page()
        page.set_content(stubs)
        got = page.evaluate(ERROR_JS)
        fresh = b.new_page()  # a new page: the stand-ins above stay on the old window
        fresh.set_content("<p>No reporting here</p>")
        none = fresh.evaluate(ERROR_JS)
        b.close()
    assert got == [{"tool": "Datadog RUM", "read": True, "privacy": "allow"}, {"tool": "LogRocket", "read": False}]
    assert none == []
