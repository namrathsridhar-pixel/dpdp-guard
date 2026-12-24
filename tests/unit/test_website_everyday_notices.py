"""Which page is a privacy notice, and what it says to people in India."""

import pytest

from dpdp_guard.scanners import notice_language as said
from dpdp_guard.scanners import website, website_rules

SITE = "https://shop.example/"
FORM = [{"id": "f0", "fields": [{"category": "email"}], "checkboxes": [], "notice": ""}]
GOOD = "We collect your email address to deliver your orders."


def judge(rule, text=None, **obs):
    docs = (
        [] if text is None else [{"url": SITE + "p", "kind": "linked", "inspected": True, "text": text, "lang": "en"}]
    )
    pages = [{"url": SITE, "ok": True, "kind": "start", "path": "/", "text": "", "forms": FORM, "links": []}]
    ev = website_rules._Eval({"start": {"url": SITE}, "pages": pages, "notice_docs": docs, "scope": {}, **obs})
    getattr(ev, {"WEB-NOT-001": "not001", "WEB-CON-002": "con002"}.get(rule, "notices_rules"))()
    return website_rules.summarise(ev.out[rule])["outcome"]


@pytest.mark.parametrize(
    "text,outcome",
    [
        (GOOD, "Passed"),
        ("Page not found. Sorry, this page does not exist. We use cookies to improve your experience.", "Needs Review"),
        ("Privacy Policy. This page is under construction. Coming soon.", "Needs Review"),
        ("Privacy screen guard, Rs 299. Enter your email address to receive offers.", "Needs Review"),
        (None, "Failed"),
    ],
)
def test_a_page_is_a_notice_by_what_it_says(text, outcome):
    assert judge("WEB-NOT-001", text) == outcome


def test_a_notice_on_another_website_is_a_question():
    assert judge("WEB-NOT-001", notice_elsewhere=["parentgroup.example"]) == "Needs Review"


@pytest.mark.parametrize(
    "words,href,notice",
    [
        ("data policy", "/x", True),
        ("தனியுரிமைக் கொள்கை", "/page/12", True),
        ("प्राइवेसी पॉलिसी", "/page/12", True),
        ("read", "/our-commitment-to-privacy", True),
        ("legal", "/#/privacy", True),
        ("privacy screen guard", "/p/privacy-screen-guard", False),
        ("your privacy choices", "/choices", False),
        ("contact", "/contact", False),
    ],
)
def test_links_that_name_a_notice(words, href, notice):
    assert website.Collector(SITE)._names_a_notice(words, "https://shop.example" + href) is notice


def test_an_address_is_compared_whole_only_when_it_names_a_notice():
    key = website.Collector._key
    assert key(SITE + "?page_id=3") == key(SITE) and key(SITE + "?page_id=3", whole=True) != key(SITE)
    a, b = SITE + "our-commitment-to-privacy-and-your-information", SITE + "our-story-from-a-small-town-to-the-country"
    assert website.safe_url(a) == website.safe_url(b) and key(a) != key(b)  # both hidden in the record, both opened


def rights(text):
    ev = website_rules._Eval({"start": {"url": SITE}})
    return [r for r in ("access", "correction", "erasure") if ev.right_sentences(r, text)]


@pytest.mark.parametrize(
    "text,found",
    [
        ("You have the right to access your personal data by writing to privacy@shop.example.", ["access"]),
        ("If you live in the European Economic Area, you have the right to access your personal data.", []),
        ("EU residents have the right to erasure of their personal data. It does not apply to users in India.", []),
        ("People in India and EU residents have the right to erasure of their personal data.", ["erasure"]),
        ("You can request a copy of your invoice by writing to billing@shop.example.", []),
        ("To request correction of your delivery slot write to orders@shop.example.", []),
        ("You can request a copy of your personal data.", ["access"]),
    ],
)
def test_rights_are_about_data_and_for_people_in_india(text, found):
    assert rights(text) == found


@pytest.mark.parametrize(
    "text,outcome",
    [
        (
            "You may nominate a person to exercise your rights after your death by writing to privacy@shop.example.",
            "Passed",
        ),
        (
            "The right of nomination for our Best Customer award: nominate a person by writing to award@shop.example.",
            "Needs Review",
        ),
    ],
)
def test_a_nomination_is_about_rights(text, outcome):
    assert judge("WEB-DPR-004", GOOD + "\n" + text) == outcome


def test_working_days_are_longer_than_days():
    about = ["grievance"]
    assert said.reply_days("We answer every grievance within 60 days.", about) == [60]
    assert said.reply_days("We answer every grievance within 90 working days.", about) == [126]


def consent(banner):
    service = {"name": "Google Analytics", "category": "analytics", "optional": True, "page": SITE}
    before = {"state": "completed", "requests": 5, "services": [service], "cookies": [], "third_party_hosts": []}
    return judge("WEB-CON-002", banner=banner, journeys={"before_choice": before})


def test_a_consent_tool_without_a_banner_is_a_question():
    assert consent({"found": False, "tool": "Usercentrics"}) == "Needs Review"
    assert consent({"found": False, "tool": None}) == "Failed"
