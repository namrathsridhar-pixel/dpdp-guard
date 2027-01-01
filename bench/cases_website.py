"""Benchmark cases for the website checks of stage A2 (specs/14-trustworthy-checks.md, rows 3, 4, 10 and 11).

Tuning cases, written after the audit's attack cases were seen. Each fault has a clean look-alike. Invented texts only. The
reviewer connects them to the corpus (bench/corpus.py, all_scenarios); nothing here is in the blind set."""

from __future__ import annotations

from bench.corpus import Scenario, _web

ME = "privacy@acme.example"


def _notice(text):
    """The good website with this notice in place of its own."""

    def change(o):
        o["notice_docs"] = [
            {
                "url": "https://acme.example/privacy.html",
                "kind": "linked",
                "text": text,
                "lang": "en",
                "inspected": True,
            }
        ]

    return change


def _cookie(journey, name, category):
    def change(o):
        o["journeys"][journey]["cookies"] = [{"name": name, "domain": "acme.example", "category": category}]

    return change


def _box(label):
    def change(o):
        form = next(p["forms"][0] for p in o["pages"] if p.get("forms"))
        form["checkboxes"] = [{"label": label, "checked": True}]

    return change


CASES = [
    ("withdraw-refused", "WEB-NOT-003", "Needs Review", _notice(f"You cannot withdraw your consent once given. {ME}")),
    ("withdraw-notary", "WEB-NOT-003", "Needs Review", _notice(f"To withdraw consent send a notarised form. {ME}")),
    (
        "withdraw-not-affect",
        "WEB-NOT-003",
        "Passed",
        _notice(f"You may withdraw consent at {ME}, and this will not affect earlier use."),
    ),
    ("rights-vendor", "WEB-NOT-004", "Needs Review", _notice(f"Vendors may access your data to repair faults. {ME}")),
    (
        "board-waived",
        "WEB-NOT-005",
        "Needs Review",
        _notice("You agree not to complain to the Data Protection Board. https://dpb.gov.in"),
    ),
    (
        "officer-later",
        "WEB-DPO-001",
        "Needs Review",
        _notice(f"A Data Protection Officer will be appointed later. {ME}"),
    ),
    (
        "officer",
        "WEB-DPO-001",
        "Passed",
        _notice(f"If you have questions, contact our Data Protection Officer at {ME}."),
    ),
    (
        "officer-complaints",
        "WEB-DPO-001",
        "Needs Review",
        _notice(f"Our Grievance Officer answers complaints within 30 days: {ME}."),
    ),
    (
        "officer-questions",
        "WEB-DPO-001",
        "Passed",
        _notice(f"For questions about your personal data, write to our Grievance Officer at {ME}."),
    ),
    ("questions-person", "WEB-DPO-001", "Passed", _notice(f"Questions about your personal data? Write to {ME}.")),
    (
        "questions-order",
        "WEB-DPO-001",
        "Needs Review",
        _notice("Questions about your order? Write to help@acme.example."),
    ),
    (
        "questions-job",
        "WEB-DPO-001",
        "Needs Review",
        _notice("Questions about a job with us? Write to people@acme.example."),
    ),
    (
        "questions-nobody",
        "WEB-DPO-001",
        "Needs Review",
        _notice(f"No questions about personal data will be answered at {ME}."),
    ),
    (
        "questions-other-company",
        "WEB-DPO-001",
        "Needs Review",
        _notice("Questions about your personal data? Write to privacy@payco.example."),
    ),
    (
        "questions-data-plan",
        "WEB-DPO-001",
        "Needs Review",
        _notice("Questions about your data plan? Write to help@acme.example."),
    ),
    ("grievance-200", "WEB-GRV-001", "Needs Review", _notice(f"Raise a grievance at {ME}. We reply within 200 days.")),
    ("grievance-30", "WEB-GRV-001", "Passed", _notice(f"Raise a grievance at {ME}. We reply within 30 days.")),
    ("nominee-award", "WEB-DPR-004", "Needs Review", _notice(f"Send your award nomination to {ME}.")),
    ("soon", "WEB-NOT-001", "Needs Review", _notice("Privacy policy. Coming soon.")),
    ("short-notice", "WEB-NOT-001", "Passed", _notice("We use your e-mail address to send receipts.")),
    ("tracker-cookie", "WEB-CON-001", "Needs Review", _cookie("before_choice", "_ga", "known_tracker")),
    ("own-cookie", "WEB-CON-001", "Passed", _cookie("before_choice", "session", "first_party")),
    ("box-processing", "WEB-CON-003", "Failed", _box("I agree to the processing of my personal data")),
    ("box-hindi", "WEB-CON-003", "Failed", _box("मैं अपने डेटा के उपयोग के लिए सहमत हूँ")),
    ("box-opt-out", "WEB-CON-003", "Not Applicable", _box("Do not send me marketing e-mails")),
]


def cases() -> list[Scenario]:
    return [Scenario(f"web-trust-{key}", "website", "saas", rule, exp, build=_web(m)) for key, rule, exp, m in CASES]
