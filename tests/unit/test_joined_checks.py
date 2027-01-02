"""Scan and records side by side (joined.py, scanners/published.py; SPEC 6, B6). Everything here is made up. Each check only
asks, and each gets at least 50 look-alikes that must stay silent."""

import pytest

from dpdp_guard import joined, rulepack
from dpdp_guard.scanners import published

WORDS = rulepack.load()["website_v1"]
OWN = {"dpo": "dpo@acme.example", "grievance": "grievance@acme.example"}


def seen(text, own=OWN):
    return published.compare([{"url": "https://acme.example/privacy", "inspected": True, "text": text}], own, WORDS)


def asks(text, days=30, own=OWN):
    """The checks that ask something about this notice."""
    profile = {"contacts": {"response_days": days, "dpo_email": own["dpo"], "grievance_email": own["grievance"]}}
    return sorted({rid for rid, _k, _t in joined.notice_lines(seen(text, own), profile)})


# ---------------------------------------------------------------- the time to answer a complaint
@pytest.mark.parametrize("text, days", [
    ("Send a grievance to grievance@acme.example. We reply within 45 days.", 30),
    ("Our grievance officer responds within 60 days.", 30),
    ("A grievance is answered within ninety days.", 30),
    ("We resolve every grievance in two months.", 30),
    ("Grievance redressal: we reply within 7 days.", 90),
    ("We acknowledge a grievance within 48 hours. We answer it within 60 days.", 30),
])  # fmt: skip
def test_another_time_is_asked_about(text, days):
    assert asks(text, days) == ["REG-004"]


SAME_TIME = [
    "Send a grievance to grievance@acme.example. We reply within 30 days.",
    "We reply to a grievance within thirty days.",
    "We reply to a grievance within thirty (30) days.",
    "We reply to a grievance within one month.",
    "We reply to a grievance within 30 working days.",
    "We reply to a grievance within 30 business days.",
    "We reply to a grievance within 31 days.",
    "We reply to a grievance in 30 calendar days.",
    "We acknowledge a grievance within 48 hours. We answer it within 30 days.",
    "We acknowledge a grievance within 24 hours.",
    "You get an acknowledgement of your grievance within 3 days.",
    "We confirm receipt of a grievance within 2 days.",
    "An automatic reply to your grievance comes within 1 day.",
    "We reply to a grievance within 15 days, and to a difficult one within 30 days.",
    "Most grievances are answered within 7 days, all of them within 30 days.",
    "We tell the Data Protection Board about a breach within 72 hours. For a grievance write to us.",
    "A breach is reported within 72 hours. Our grievance officer is there for you.",
    "For a grievance write to us. If we do not reply, you may go to the Data Protection Board within 60 days.",
    "Write to our grievance officer. Orders are delivered within 5 days.",
    "Write to our grievance officer. We pay a refund within 7 days.",
    "Write to our grievance officer.",
    "We take every grievance seriously and reply soon.",
    "We reply to a grievance without delay.",
    "We have answered grievances since 2019.",
    "Our grievance officer is there 7 days a week.",
    "Our grievance officer works from 9 to 5.",
    "We keep your data for 365 days.",
    "Logs are kept for 180 days. Write to our grievance officer.",
    "We delete your account within 90 days.",
    "We write to you 2 days before we delete your data. Our grievance officer helps.",
    "You can unsubscribe, and we stop within 10 days.",
    "The offer ends in 3 days.",
    "We use your e-mail address to send receipts.",
    "Cookies are kept for 30 days.",
    "We reply to a grievance within the time that the law allows.",
    "We reply to a grievance within a reasonable time.",
    "Grievances: 30 days to reply.",
    "Our grievance desk replies within 4 weeks and 2 days at most, that is 30 days.",
    "We reply to your grievance within thirty days of receipt.",
    "Any grievance is replied to within a period not exceeding 30 days.",
    "You can raise a grievance within 90 days. We reply within 30 days.",
    "Reply time for a grievance: one month.",
    "Grievances are answered in 30 days; requests for a copy in 30 days.",
    "शिकायत अधिकारी को लिखें।",
    "We respond to a grievance within 30 days. The bank settles a claim within 45 days.",
    "Our privacy policy changes within 15 days after a new law.",
    "We answer a grievance within 29 days.",
    "We check a grievance and answer within 720 hours.",
    "Grievance officer: Ms Asha. Visiting hours on 2 days a week.",
    "Your grievance goes to a second officer after 30 days without a reply.",
    "We respond to grievances within 30 (thirty) days.",
]


def test_the_same_time_in_other_words_is_no_question():
    wrong = [t for t in SAME_TIME if "REG-004" in asks(t, 30)]
    assert len(SAME_TIME) >= 50 and wrong == []


@pytest.mark.parametrize("days", [None, 0])
def test_nothing_is_compared_without_a_number_in_the_records(days):
    assert asks("We reply to a grievance within 60 days.", days) == []


# ---------------------------------------------------------------- the contact
@pytest.mark.parametrize("text", [
    "Our Data Protection Officer: privacy@old-acme.example",
    "Write to our Data Protection Officer at data@acme.example.",
    "Our Data Protection Officer is Asha Rao. E-mail: asha@acme.example",
    "Questions about your personal data? Write to help@acme.example.",
    "Grievance officer: complaints@acme.example",
    "Send a grievance to old.grievance@acme.example.",
    "The DPO can be reached at dpo2@acme.example",
])  # fmt: skip
def test_another_address_is_asked_about(text):
    assert asks(text) == ["REG-005"]


SAME_CONTACT = [
    "Our Data Protection Officer: dpo@acme.example",
    "Our Data Protection Officer: DPO@Acme.Example",
    "Our Data Protection Officer: dpo@acme.example.",
    "Our Data Protection Officer: <dpo@acme.example>",
    "Our Data Protection Officer: dpo [at] acme.example",
    "Our Data Protection Officer: dpo(at)acme(dot)example",
    "Our Data Protection Officer: dpo [at] acme [dot] example",
    "Our Data Protection Officer: dpo at acme dot example",
    "Our Data Protection Officer: dpo\u200b@acme.example",
    "Our Data Protection Officer: dpo@\nacme.example",
    "Our Data Protection Officer: dpo@acme.\nexample",
    "Our Data Protection Officer: dpo@acme.example or office@acme.example",
    "Write to office@acme.example or to our Data Protection Officer at dpo@acme.example.",
    "Our Data Protection Officer. Write to dpo@acme.example. Sales: sales@acme.example",
    "Our Data Protection Officer is Asha Rao. Sales: sales@acme.example",
    "Our Data Protection Officer is Asha Rao. For orders write to orders@acme.example.",
    "Our Data Protection Officer is Asha Rao.",
    "Our Data Protection Officer answers your questions.",
    "Our Data Protection Officer: use the form on this page.",
    "Our Data Protection Officer: call 1800 000 000.",
    "Our Data Protection Officer: https://acme.example/privacy/contact",
    "You can reach our DPO with the form.",
    "Sales: sales@acme.example",
    "For orders write to orders@acme.example.",
    "Jobs: jobs@acme.example",
    "Press: press@acme.example",
    "For support write to support@acme.example.",
    "Technical questions go to support@acme.example.",
    "Investors: investors@acme.example",
    "Newsletter: news@acme.example",
    "Our bank is at bank@other.example",
    "Security researchers write to security@acme.example.",
    "Google answers questions at privacy@google.example.",
    "We use your e-mail address, such as name@mail.example, to sign you in.",
    "An address looks like this: you@example.in",
    "Grievance officer: grievance@acme.example",
    "Grievance officer: GRIEVANCE@ACME.EXAMPLE",
    "Grievance officer: grievance [at] acme.example",
    "Grievance officer: Mr Ravi Kumar, 2nd floor, Pune.",
    "A grievance can be raised with the form.",
    "Raise a grievance by post.",
    "Our grievance officer is there from 9 to 5. Orders: orders@acme.example",
    "Our grievance officer: grievance@acme.example, copy to legal@acme.example",
    "If you have a grievance, call us.",
    "We take grievances seriously. The shop is at shop@acme.example.",
    "Complaints about a delivery: delivery@acme.example",
    "We collect your name and e-mail address.",
    "We never ask for your password by e-mail.",
    "शिकायत अधिकारी: grievance@acme.example",
    "No questions will be answered at this address: noreply@acme.example",
    "Our data centre is run by host@host.example",
    "Our Data Protection Officer: dpo @ acme.example",
]


def test_the_same_contact_in_other_ways_and_other_addresses_are_no_question():
    wrong = [t for t in SAME_CONTACT if "REG-005" in asks(t)]
    assert len(SAME_CONTACT) >= 50 and wrong == []


def test_without_an_address_in_the_records_nothing_is_compared():
    for none in ("", None, "not yet", "call us"):
        assert asks("Our Data Protection Officer: x@acme.example", own={"dpo": none, "grievance": none}) == []


def test_no_address_is_kept():
    out = seen(
        "Our Data Protection Officer: privacy@old-acme.example. Grievance officer: g2@acme.example, within 45 days."
    )
    assert out["contact"] == out["complaints"] == "other" and "@" not in str(out)


def test_a_notice_that_was_not_read_says_nothing():
    assert published.compare([{"url": "u", "inspected": False}], OWN, WORDS) == {}
    assert joined.notice_lines({}, {"contacts": {"response_days": 30}}) == []


# ---------------------------------------------------------------- services and vendors
def lines(services, rows=(), vendors=(), uses=None, aside=()):
    profile = {
        "processors": [{"name": n, "contract": "Signed"} for n in vendors],
        "vendor_terms": {"uses_vendors": uses},
    }
    return [text for _r, _k, text in joined.vendor_lines(services, list(rows), profile, aside)]


def shares(*names):
    return [{"category": "EMAIL", "shared_with": ", ".join(names)}]


def test_no_vendors_beside_a_service_that_a_scan_saw():
    (text,) = lines(["Razorpay", "Google Analytics"], uses="No")
    assert "you have no vendors" in text and "Google Analytics, Razorpay" in text
    assert lines([], uses="No") == [] and lines(["Razorpay"], uses="No", aside=["Razorpay"]) == []


def test_a_service_in_the_register_and_not_in_the_list_of_vendors():
    (text,) = lines(["Razorpay"], shares("Razorpay"), ["AWS"])
    assert text.startswith("Razorpay is named in your data register")


SERVICES = "Google Analytics,Razorpay,Mixpanel,Segment,Twilio,SendGrid,Hotjar,Sentry,Stripe,Facebook Pixel,Firebase,Zendesk,Freshdesk,Intercom,Mailchimp,HubSpot,Salesforce,OpenAI,Cashfree,PayU,MoEngage,CleverTap,WebEngage,AppsFlyer,Branch".split(",")  # fmt: skip


def test_vendors_that_fit_are_no_question():
    """50 and more: in the list, in the list under a longer name, in neither place (REG-003 says that), and put aside."""
    quiet = [lines([s], shares(s), [s]) for s in SERVICES]
    quiet += [lines([s], shares(s), [f"{s} India Private Limited"]) for s in SERVICES]
    quiet += [lines([s], [], ["AWS"]) for s in SERVICES]
    quiet += [lines([s], shares(s), ["AWS"], aside=[s]) for s in SERVICES]
    quiet += [lines([s], shares(s), []) for s in SERVICES]  # no list yet: another check asks for it
    assert len(quiet) >= 125 and [q for q in quiet if q] == []


def test_a_vendor_without_a_contract_stays_one_issue_and_says_where_it_was_seen():
    from dpdp_guard import issues

    profile = {"processors": [{"name": "Razorpay", "contract": "No contract"}], "vendor_terms": {"uses_vendors": "Yes"}}
    rows = [{"id": "1", "category": "EMAIL", "purpose": "To take payments", "basis": "Consent (s.6)", "retention": "3 years", "shared_with": "Razorpay", "updated_at": 1}]  # fmt: skip
    found = issues.of_records(rows, profile, seen=[("Course app", {"services": {"Razorpay": ["Code · package.json"]}})])
    about = [i for i in found if "Razorpay" in i["title"]]
    (one,) = [i for i in about if i["lead"] == "POL-005"]
    assert one["seen_in"] == ["Course app"] and not [i for i in about if i["lead"] == "REG-006"]
    before = issues.of_records(rows, profile)
    assert one["id"] in {i["id"] for i in before}  # the same issue as before the scan


def test_each_of_them_only_asks():
    report = {"meta": {}, "inventory": {"website": {"published": {"contact": "other", "complaints": "", "days": [45.0], "page": "u"}, "trackers": [{"name": "Razorpay", "host": "x"}]}}}  # fmt: skip
    profile = {"contacts": {"response_days": 30}, "vendor_terms": {"uses_vendors": "No"}, "processors": []}
    out = joined.of_report(report, [], profile)
    assert [(i["rule_id"], i["outcome"]) for i in out] == [
        (r, "Needs Review") for r in ("REG-004", "REG-005", "REG-006")
    ]
    assert joined.of_report({"meta": {}, "inventory": {}}, [], {}) == []
