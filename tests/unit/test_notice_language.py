"""Notices the way companies really write them: a right that is given must be recognised, whatever "not" stands around it,
and a right that is refused, postponed or made hard must never pass. Invented companies and texts."""

import json
from pathlib import Path

import pytest

from dpdp_guard.scanners import notice_language as said
from dpdp_guard.scanners import website_rules as rules

ME = "privacy@acme.example"


def outcome(text, rid, lang="en", links=()):
    obs = json.loads((Path(__file__).parents[1] / "fixtures/website/obs_good.json").read_text(encoding="utf-8"))
    url = "https://acme.example/privacy"
    obs["notice_docs"] = [{"url": url, "kind": "linked", "text": text, "lang": lang, "inspected": True}]
    if links:
        obs["pages"].append({**obs["pages"][0], "url": url, "forms": [], "links": list(links)})
    return rules.evaluate(obs)["rules"]["WEB-" + rid]["summary"]["outcome"]


GIVEN = [
    (
        "NOT-003",
        f"You may withdraw your consent at any time by writing to {ME}, and this will not affect earlier processing.",
    ),
    ("NOT-003", f"If you do not want us to use your data any more, you can withdraw your consent at {ME}."),
    ("NOT-003", f"Withdrawal of consent does not cost you anything. Write to {ME}."),
    ("NOT-003", f"We do not charge a fee when you withdraw your consent; e-mail {ME}."),
    ("NOT-003", f"You can withdraw consent in person at our office or by e-mail to {ME}."),
    ("NOT-003", "To withdraw your consent, open https://acme.example/privacy-settings."),
    ("NOT-003", "You can withdraw your consent by calling our helpline on 1800 200 30000."),
    (
        "NOT-004",
        f"You have the right to access, correct or erase your personal data. Do not hesitate to write to {ME}.",
    ),
    ("NOT-004", f"You may ask that we correct, delete or give you a copy of your personal data: {ME}."),
    ("DPO-001", f"If your question is not answered, contact our Data Protection Officer at {ME}."),
    ("DPO-001", "Data Protection Officer: Asha Rao, dpo@acme.co.in"),
    ("GRV-001", f"Raise a grievance at {ME}. We will respond no later than 30 days after we receive it."),
    ("GRV-001", f"Grievance Officer: {ME}. Every complaint is resolved within one month."),
    ("GRV-001", f"Grievance redressal\nWrite to {ME}.\nWe reply within thirty (30) days."),
    ("GRV-001", f"Contact the grievance officer at {ME}. Response time: 15 working days."),
    ("DPR-004", f"You may nominate another individual to act for you in case of death. Write to {ME}."),
    (
        "NOT-005",
        "If you are not satisfied, you may complain to the Data Protection Board of India at https://dpb.gov.in/complaint.",
    ),
    ("NOT-001", "We collect your name and e-mail address. We use them to process your orders."),
    ("NOT-001", "Your mobile number is used for delivery updates, not for marketing."),
    ("NOT-001", "We need your date of birth to check that you are an adult."),
]
NOT_GIVEN = [
    ("NOT-003", f"Consent once given cannot be taken back and you will not be able to withdraw your consent. {ME}"),
    ("NOT-003", f"Withdrawal of consent is not possible after 7 days. Write to {ME}."),
    ("NOT-003", f"To withdraw your consent, send a notarised affidavit by registered post. Questions: {ME}."),
    ("NOT-003", f"We will continue to use your information even after withdrawal of consent. {ME}"),
    ("NOT-003", "You can withdraw your consent from the settings of the app."),  # which settings, where?
    ("NOT-003", "You can withdraw your consent at help@other-company.example."),
    ("NOT-004", f"Our partners can access your data to improve their products. Contact: {ME}."),
    ("NOT-004", f"We have no obligation and you have no right to erasure of your data. {ME}"),
    ("DPO-001", f"A Data Protection Officer will be appointed in the next year. {ME}"),
    ("GRV-001", f"Raise a grievance at {ME}."),
    ("GRV-001", f"Raise a grievance at {ME}. We reply within 4 months."),
    ("GRV-001", f"Raise a grievance at {ME}. We keep your data for 30 days."),
    ("NOT-005", f"The Data Protection Board supervises companies. For help write to {ME}."),
    ("NOT-005", "By using this site you agree not to approach the Data Protection Board. https://dpb.gov.in"),
    ("DPR-004", f"Nominations for the award close in March. Write to {ME}."),
    ("NOT-001", "Privacy. Your privacy matters to us. We are committed to it."),
    ("NOT-001", "Our e-mail provider is used for sending newsletters."),
    ("NOT-001", "We never collect your personal data to sell it."),
]


@pytest.mark.parametrize("rid,text", GIVEN)
def test_a_right_that_is_given_is_recognised(rid, text):
    assert outcome(text, rid) == "Passed"


@pytest.mark.parametrize("rid,text", NOT_GIVEN)
def test_a_right_that_is_not_given_never_passes(rid, text):
    assert outcome(text, rid) in ("Needs Review", "Not Tested")


FULL = f"""Privacy notice
Acme Retail Private Limited ("Acme", "we") respects your privacy. This notice does not apply to other companies' websites.
What we collect
We collect your name, e-mail address and phone number when you create an account. We do not collect more than we need.
We use this information to deliver your orders and to send order updates. We never sell it.
How long
We do not keep your data longer than 3 years after your last order.
Your choices
You can withdraw your consent at any time. Click Privacy settings at the bottom of any page, or write to {ME}.
Withdrawing does not affect what we did before. If you withdraw your consent, we may not be able to deliver your order.
Your rights
You have the right to access your personal data, to have it corrected and to request the erasure of your data.
To use these rights with respect to your personal data, write to {ME}. We do not charge for this.
You may nominate another person to exercise your rights if you cannot. Write to {ME}.
Grievances
Our Grievance Officer answers complaints: grievance@acme.example. We respond within 30 days.
Our Data Protection Officer can be reached at dpo@acme.example.
If you are not satisfied with our answer, you may complain to the Data Protection Board of India at https://www.dpb.gov.in.
"""


@pytest.mark.parametrize(
    "rid", ["NOT-001", "NOT-003", "NOT-004", "NOT-005", "NOT-006", "DPO-001", "GRV-001", "DPR-004"]
)
def test_a_complete_everyday_notice_passes(rid):
    assert outcome(FULL, rid) == "Passed"


def test_click_here_counts_only_when_the_link_is_real():
    text = "You can withdraw your consent at any time. Click here to manage consent."
    link = lambda href: [{"text": "manage consent", "href": href}]
    assert outcome(text, "NOT-003") == "Needs Review"
    assert outcome(text, "NOT-003", links=link("/consent")) == "Passed"
    assert outcome(text, "NOT-003", links=link("https://ads.other.example/x")) == "Needs Review"


@pytest.mark.parametrize(
    "lang,text",
    [
        ("ta", "உங்கள் மின்னஞ்சல் முகவரியை ஆர்டர்களை அனுப்ப பயன்படுத்துகிறோம். தகவல் சேவைக்காக சேகரிக்கப்படுகிறது."),
        ("kn", "ನಿಮ್ಮ ಮಾಹಿತಿಯನ್ನು ಆರ್ಡರ್ ಕಳುಹಿಸುವ ಉದ್ದೇಶದಿಂದ ಸಂಗ್ರಹಿಸುತ್ತೇವೆ."),
        ("bn", "আমরা আপনার অর্ডার পাঠানোর জন্য আপনার ইমেল এবং তথ্য ব্যবহার করি।"),
        ("te", "మీ ఆర్డర్ పంపడం కోసం మీ సమాచారాన్ని ఉపయోగిస్తాము."),
        ("gu", "તમારો ઓર્ડર મોકલવા માટે અમે તમારી માહિતીનો ઉપયોગ કરીએ છીએ."),
    ],
)
def test_notices_in_indian_languages(lang, text):
    assert outcome(text, "NOT-006", lang) == "Passed" and outcome(text, "NOT-001", lang) == "Passed"
    assert outcome(text, "NOT-006", "hi") == "Needs Review"  # the page declares another language


@pytest.mark.parametrize(
    "a,b,own",
    [
        ("www.acme.in", "privacy.acme.com", True),
        ("acme.example", "support.acme.example", True),
        ("acme.example", "acme.example.vendor.test", False),
        ("127.0.0.1", "10.0.0.1", False),
        ("localhost", "localhost", True),
    ],
)
def test_whose_address_it_is(a, b, own):
    assert said.is_own(a, b) is own


def test_a_test_copy_on_a_local_address_accepts_the_published_contact():
    text = "You can withdraw your consent at privacy@acme.example."
    assert said.way_to_act(text, "127.0.0.1") and said.way_to_act(text, "localhost")
    assert not said.way_to_act(text, "www.other.example")
    assert not said.way_to_act("Withdraw at https://ads.other.example/x", "127.0.0.1")


def test_a_label_has_no_language_to_judge():
    assert outcome("I agree to the processing of my personal data", "NOT-006") == "Needs Review"


def test_reply_times():
    days = lambda s: said.reply_days("Raise a grievance here. " + s, ["grievance"])
    assert days("We reply within 72 hours.") == [3] and days("Resolved in two weeks.") == [14]
    assert days("We answer within thirty (30) days.") == [30] and days("We keep it for 9 years.") == []


@pytest.mark.parametrize(
    "text,rid",
    [
        ("By using this website you consent to the collection of your personal data.", "CON-009"),
        ("By continuing to browse, you agree to our use of cookies.", "CON-009"),
        ("Your use of this site constitutes your acceptance and consent to processing.", "CON-009"),
        ("You waive your right to complain to the Data Protection Board.", "CON-010"),
        ("You agree not to withdraw the consent given here.", "CON-010"),
        ("Your consent is irrevocable: you give up any claim for deletion of your personal data.", "CON-010"),
        ("This consent overrides your Do Not Disturb registration.", "CON-010"),
    ],
)
def test_terms_that_the_act_does_not_accept(text, rid, monkeypatch):
    found = {"CON-009": said.consent_by_use, "CON-010": said.right_given_up}[rid]
    assert found(text)
    assert "WEB-" + rid in rules.PENDING_RULES
    known = rules.rulepack.load()["rules"]
    obs = json.loads((Path(__file__).parents[1] / "fixtures/website/obs_good.json").read_text(encoding="utf-8"))
    obs["pages"][0]["text"] = "Welcome. " + text
    assert "WEB-" + rid not in rules.evaluate(obs)["rules"]  # the rule pack does not have it yet
    monkeypatch.setitem(known, "WEB-" + rid, {**known["WEB-CON-003"], "id": "WEB-" + rid})
    r = rules.evaluate(obs)["rules"]["WEB-" + rid]
    assert r["summary"]["outcome"] == "Needs Review" and text not in json.dumps(r)
    obs["pages"][0]["text"] = "Welcome to our shop."
    assert rules.evaluate(obs)["rules"]["WEB-" + rid]["summary"]["outcome"] in ("Passed", "Not Tested")
    obs["scope"] = {"omitted": ["https://acme.example/terms"]}
    assert rules.evaluate(obs)["rules"]["WEB-" + rid]["summary"]["outcome"] == "Not Tested"


@pytest.mark.parametrize(
    "text",
    [
        "By using this website you agree to these terms of sale.",
        "By visiting our office you can meet the team.",
        "By using this site you do not consent to marketing; we ask for that separately.",
        "You do not waive any right to complain to the Data Protection Board.",
        "You can withdraw your consent and complain to the Data Protection Board.",
        "The warranty gives up after two years of use.",
    ],
)
def test_ordinary_terms_are_left_alone(text):
    assert not said.consent_by_use(text) and not said.right_given_up(text)


@pytest.mark.parametrize(
    "beside,expected",
    [
        ("We use your full name, e-mail address and mobile number to process your order.", "Passed"),
        ("We use your e-mail address and phone number to deliver your orders.", "Needs Review"),  # and the name?
        ("We care about your personal data.", "Needs Review"),
    ],
)
def test_text_beside_a_form_must_cover_everything_it_asks(beside, expected):
    obs = json.loads((Path(__file__).parents[1] / "fixtures/website/obs_good.json").read_text(encoding="utf-8"))
    for p in obs["pages"]:
        p["links"], p["inline_notices"] = [], []
        for f in p.get("forms", []):
            f["notice"] = beside
    assert rules.evaluate(obs)["rules"]["WEB-NOT-013"]["summary"]["outcome"] == expected


def test_hindi_for_the_purpose_of():
    text = "हम आपका नाम और ईमेल पता केवल कक्षाएँ उपलब्ध कराने के उद्देश्य से एकत्र करते हैं।"
    assert outcome(text, "NOT-001", "hi") == "Passed" and outcome(text, "NOT-006", "hi") == "Passed"
