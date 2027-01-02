"""A2 regressions. All pages and observations are local, all contacts fictitious."""

import json
from pathlib import Path

import pytest

from dpdp_guard.scanners import website_rules as rules


def site(text=None, lang="en"):
    obs = json.loads((Path(__file__).parents[1] / "fixtures/website/obs_good.json").read_text(encoding="utf-8"))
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


def test_a_word_is_not_a_contact():
    assert (
        outcome(site("Our Data Protection Officer reports in the form of a yearly paper."), "DPO-001") == "Needs Review"
    )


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


def with_form(text, *, inline=False, origin="https://acme.example"):
    obs = site(text)
    doc = obs["notice_docs"][0]
    page = next(p for p in obs["pages"] if p.get("forms"))
    form = page["forms"][0]
    form["notice"] = text if inline else ""
    page["inline_notices"] = []
    doc["url"] = origin + "/privacy"
    page["links"] = [{"href": doc["url"], "text": "Privacy"}]
    if inline:
        doc.update(url=page["url"], kind="inline", form=form["id"], page=page["url"])
        page["links"] = []
    return obs


@pytest.mark.parametrize(
    "text,inline",
    [
        ("Privacy policy. Coming soon.", False),
        ("Privacy window film sold by the metre.", False),
        ("I agree to the processing of my personal data.", True),
        ("Read the privacy policy.", True),
        ("Privacy notice. Under construction.", False),
    ],
)
def test_placeholder_is_not_a_notice(text, inline):
    obs = with_form(text, inline=inline)
    for rid in ("NOT-001", "NOT-013"):
        assert outcome(obs, rid) == "Needs Review"


@pytest.mark.parametrize(
    "host", ["https://policies.vendor.example", "https://acme.example.vendor.invalid", "https://other.example"]
)
def test_external_policy_and_third_party_disclosure(host):
    obs = with_form("We use your email address to send receipts.", origin=host)
    for rid in ("NOT-001", "NOT-013", "NOT-002"):
        assert outcome(obs, rid) != "Passed"


@pytest.mark.parametrize("inline", [True, False])
def test_real_per_form_notice(inline):
    obs = with_form("We use your full name, email address and mobile number only to process your order.", inline=inline)
    for rid in ("NOT-001", "NOT-013", "NOT-002"):
        assert outcome(obs, rid) == "Passed"


@pytest.mark.parametrize(
    "lang,text",
    [
        ("en", "Wir verwenden Ihre Daten. " * 20),
        ("en", "Nous utilisons votre adresse et votre nom pour traiter la commande. " * 6),
        ("", "Wir verwenden Ihre Daten. " * 20),
        ("hi", "We use your email address to send receipts."),
        ("en", "Privacy notice. Coming soon."),
    ],
)
def test_mislabeled_language(lang, text):
    assert outcome(site(text, lang), "NOT-006") == "Needs Review"


def test_hindi_meaning_and_language():
    text = "हम आपका नाम, ईमेल और मोबाइल नंबर आपके ऑर्डर भेजने के लिए लेते हैं। आप अपने डेटा को देखने, सुधारने और मिटाने का अधिकार रखते हैं: privacy@acme.example। आप अपनी सहमति वापस ले सकते हैं: privacy@acme.example।"
    obs = with_form(text)
    obs["notice_docs"][0]["lang"] = "hi"
    for rid in ("NOT-006", "NOT-002", "NOT-004", "NOT-003"):
        assert outcome(obs, rid) == "Passed"


@pytest.mark.parametrize(
    "phrase",
    [
        "A domain name is used for the store.",
        "Our service works pan India.",
        "We never ask for your email address to send offers.",
    ],
)
def test_no_misleading_category_match(phrase):
    group = result(with_form(phrase), "NOT-002")
    assert all(i["outcome"] != "Passed" for i in group["instances"])


@pytest.mark.parametrize(
    "text",
    [
        "We use email.",
        "We collect your personal data. Contact us.",
        "We store your email address. Privacy policy.",
        "We use email and mobile. Terms and conditions apply.",
    ],
)
def test_disclosure_has_data_and_purpose(text):
    obs = with_form(text)
    for rid in ("NOT-001", "NOT-013", "NOT-002"):
        assert outcome(obs, rid) != "Passed"


@pytest.mark.parametrize(
    "text", ["We use your email address to verify your identity.", "We collect mobile numbers for order delivery."]
)
def test_short_specific_disclosure(text):
    assert outcome(with_form(text), "NOT-001") == "Passed"


@pytest.mark.parametrize(
    "journey,rid",
    [
        ("before_choice", "CON-001"),
        ("reject", "CON-004"),
        ("revisit", "CON-004"),
        ("withdraw", "CON-004"),
        ("withdraw", "CON-007"),
    ],
)
@pytest.mark.parametrize("cookie", ["_ga", "_fbp", "_ga_TEST"])
def test_cookie_is_evidence(journey, rid, cookie):
    obs = site()
    j = obs["journeys"].setdefault(journey, {"state": "completed", "services": [], "requests": 2})
    j["cookies"] = [{"name": cookie, "category": "known_tracker", "domain": "acme.example"}]
    assert outcome(obs, rid) == "Needs Review"


def test_reject_is_not_a_withdrawal():
    obs = site()
    obs["journeys"]["withdraw"]["services"] = [
        {
            "name": "Google Analytics",
            "category": "analytics",
            "phase": "reload",
            "host": "analytics.example",
            "page": "https://acme.example/",
            "completed": True,
        }
    ]
    assert outcome(obs, "CON-007") != "Passed"
    assert outcome(obs, "CON-004") == "Failed"


@pytest.mark.parametrize("host", ["cdn.quantummetric.com", "recorder.vendor.test", "unknown.example"])
def test_unclassified_recorder(host):
    obs = site()
    obs["journeys"]["before_choice"]["third_party_hosts"] = [host]
    assert outcome(obs, "CON-008") == "Needs Review"


def test_tag_manager_not_exempt():
    obs = site()
    obs["banner"] = {"found": False, "buttons": []}
    obs["journeys"]["before_choice"]["services"] = [
        {
            "name": "Google Tag Manager",
            "category": "unclassified",
            "phase": "load",
            "host": "googletagmanager.com",
            "page": "https://acme.example/",
            "completed": True,
        }
    ]
    assert outcome(obs, "CON-002") == "Needs Review"
    assert outcome(obs, "CON-008") == "Needs Review"


def test_first_party_measurement_no_query_or_values():
    from dpdp_guard.scanners import website

    rec = {
        "requests": [
            {
                "url": "https://acme.example/g/collect?v=2&tid=G-TEST&en=page_view",
                "host": "acme.example",
                "phase": "reload",
                "page": "https://acme.example/",
                "done": True,
            }
        ]
    }
    services, other = website.Collector("https://acme.example/")._services(rec)
    assert services and services[0]["category"] == "analytics" and not other
    assert "G-TEST" not in str(services) and "?" not in str(services)
    obs = site()
    obs["journeys"]["reject"]["services"] = services
    assert outcome(obs, "CON-004") == "Failed"


@pytest.mark.parametrize(
    "base", ["/collection/", "/docs/g/collect", "/g/collect?course=", "/g/collect?tid=", "/g/collect?v=2&en="]
)
def test_do_not_flag_ordinary_paths(base):
    from dpdp_guard.scanners import website

    col = website.Collector("https://acme.example/")
    for i in range(12):
        rec = {
            "requests": [
                {
                    "url": "https://acme.example" + base + str(i),
                    "host": "acme.example",
                    "phase": "reload",
                    "page": "https://acme.example/",
                    "done": True,
                }
            ]
        }
        assert not any(s["category"] == "analytics" for s in col._services(rec)[0])


@pytest.mark.parametrize("name", ["_garden", "_gate", "IDEAS"])
def test_cookie_name_collision(name):
    from dpdp_guard.scanners import website

    class Browser:
        def cookies(self):
            return [{"name": name, "domain": "acme.example"}]

    assert (
        website.Collector("https://acme.example/")._cookies(Browser(), "acme.example")[0]["category"] != "known_tracker"
    )


@pytest.mark.parametrize("phase", ["immediate", "reload", "revisit"])
def test_transmitted_tracker_cookie(phase):
    from dpdp_guard.scanners import website

    col = website.Collector("https://acme.example/")
    request = {
        "host": "acme.example",
        "phase": phase,
        "page": "https://acme.example/",
        "done": True,
        "tracker_sent": True,
    }
    services, _ = col._services({"requests": [request]})
    assert services and services[0]["phase"] == phase and "cookie" in services[0]["name"].lower()
    obs = site()
    key = "revisit" if phase == "revisit" else "reject"
    obs["journeys"].setdefault(key, {"state": "completed", "requests": 1})["services"] = services
    assert outcome(obs, "CON-004") != "Passed"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("I agree to the processing of my personal data", "Failed"),
        ("मैं अपने डेटा के उपयोग के लिए सहमत हूँ", "Failed"),
        ("मैं अपने डेटा के उपयोग के लिए सहमत नहीं हूँ", "Not Applicable"),
        ("ನನ್ನ ಮಾಹಿತಿಯ ಬಳಕೆಗೆ ಒಪ್ಪುತ್ತೇನೆ", "Failed"),
        ("Do not send me marketing emails", "Not Applicable"),
        ("Don't send me marketing", "Not Applicable"),
        ("No marketing messages", "Not Applicable"),
        ("Opt out of offers", "Not Applicable"),
        ("Unsubscribe from the newsletter", "Not Applicable"),
        ("Dark mode", "Not Applicable"),
    ],
)
def test_consent_direction(text, expected):
    obs = site()
    form = next(p["forms"][0] for p in obs["pages"] if p.get("forms"))
    form["checkboxes"] = [{"label": text, "checked": True}]
    assert outcome(obs, "CON-003") == expected


@pytest.mark.parametrize("label", ["Non-essential cookies", "Non essential", "Not required"])
def test_saved_preselected_optional_switch_is_not_proof(label):
    obs = site()
    obs["banner"]["buttons"] = ["accept all", "manage preferences"]
    obs["journeys"]["reject"] = {"state": "not_run"}
    obs["journeys"]["preferences"]["categories"] = [
        {"label": label, "necessary": False, "initial": True},
        {"label": "metrics", "necessary": False, "initial": False},
    ]
    assert outcome(obs, "CON-005") == "Needs Review"
    assert outcome(obs, "CON-006") == "Failed"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Sign up. Protected by reCAPTCHA.", False),
        ("Protected by reCAPTCHA and subject to our terms", False),
        ("Verify you are human. CAPTCHA", True),
        ("Access denied", True),
        ("Please complete the CAPTCHA to continue", True),
    ],
)
def test_challenge_vs_disclosure(text, expected):
    from dpdp_guard.scanners import website

    assert website._challenge(text, rules._cfg()["challenge_phrases"]) is expected
