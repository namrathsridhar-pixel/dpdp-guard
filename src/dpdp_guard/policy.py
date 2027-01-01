"""Organisation policy used by scans (brief §9).

What the organisation declares is compared with what scans find. This module turns declarations into the small,
value-free inputs the scanners need (retention periods in days per category, confirmed consent-to-processing links).
"""

from __future__ import annotations

import re

from . import ownwords, register, storage
from .datatypes import TEXT
from .declared import in_india, is_nothing, period_days, read_date
from .scanners import chosen, line


def retention_days(text: str | None) -> int | None:
    """'3 years after the account closes' -> 1095. None when the period is not one number and one unit
    (declared.period_days): such a period cannot be checked and is reported by REG-002."""
    return period_days(text)


def declared_retention(rows) -> dict[str, int]:
    """Longest declared retention, in days, for each data category."""
    out: dict[str, int] = {}
    for r in rows or []:
        for use in _limits(r):
            if use["days"]:
                out[r["category"]] = max(use["days"], out.get(r["category"], 0))
    return out


def _limits(r: dict) -> list[dict]:
    """The period of an entry, and beside it the longer one of a law that keeps the data for its own purpose only. Both as
    {"days", "said", "purpose"}; days is None for a limit that nobody can check."""
    said = str(r.get("retention") or "").strip()
    own = {"days": retention_days(said), "said": said, "purpose": str(r.get("purpose") or "").strip()[:60]}
    law = retention_days(r.get("law_keep"))
    if not law or not r.get("law") or law <= (own["days"] or 0):
        return [own]  # the latest end counts: a law that ends earlier changes nothing
    return [own, {"days": law, "said": r["law_keep"], "purpose": r["law"].strip()[:60], "law": True}]


def holds(rows) -> dict[str, str]:
    """{type: the legal hold in words} for the data that may not be deleted today (activities.held)."""
    from .activities import held, hold_said

    out: dict[str, list[str]] = {}
    for r in rows or []:
        if held(r.get("hold")) == "now" and (said := hold_said(r["hold"])) not in out.setdefault(r["category"], []):
            out[r["category"]].append(said)
    return {c: "; ".join(said) for c, said in out.items() if said}


def uses_with_limits(rows) -> dict[str, list[dict]]:
    """{type: its uses, the longest limit first} for each type that is recorded more than once, or that a law keeps longer:
    {"days", "said", "purpose"}. days is None for a limit that nobody can check."""
    by: dict[str, list[dict]] = {}
    for r in rows or []:
        by.setdefault(r["category"], []).extend(_limits(r))
    longest = lambda u: (-(u["days"] or 0), u["purpose"].lower())
    return {k: sorted(v, key=longest) for k, v in by.items() if len(v) > 1}


def database_policy(src: dict, org_id: str = "default") -> dict:
    """Inputs for the database scan of one saved connection (organisation scans only)."""
    settings = (src or {}).get("settings") or {}
    links = [l for l in settings.get("consent_links") or [] if isinstance(l, dict)]
    rows, own = storage.register_rows(org_id), own_types(org_id)
    stricter = stricter_tiers(storage.policy_get(org_id), own)
    known = [r for r in rows if not r["category"].startswith(TEXT)]  # an entry kept as text: nothing a scan could find
    here, elsewhere = register.for_system(known, (src or {}).get("id") or "")
    uses, kept = uses_with_limits(here), holds(here)
    return {
        **connection_policy(settings),
        **({"retention_uses": uses} if uses else {}),
        **({"retention_elsewhere": sorted(elsewhere)} if elsewhere else {}),
        **({"holds": kept} if kept else {}),
        "retention_days": declared_retention(here),
        "consent_links": links[:10],
        "declared": sorted({r["category"] for r in known}) if rows else None,
        # an added type marked sensitive is protected like a PAN; it can need review but never fails a check
        "protection": {**{t["key"]: _own_default(t) for t in own if t["sensitive"]}, **stricter},
        "custom_types": own,
        "non_production": bool(settings.get("non_production")),
        # what people already answered about tables and columns of this database: used again, never asked twice
        "column_answers": storage.column_answers(src["id"], org_id) if (src or {}).get("id") else [],
    }


def connection_policy(settings: dict) -> dict:
    """The line and the tables that a person chose for a database, for the scanner. Empty when everything is as before."""
    how, chose = line.of(settings), {"out": settings.get("tables_out") or [], "known": settings.get("tables_known")}
    return ({"line": how} if how["mode"] != "auto" else {}) | ({} if chosen.empty(chose) else {"tables": chose})


def own_types(org_id: str = "default") -> list[dict]:
    """The organisation's own data types, as the scanners need them. A type that is only recorded is left out."""
    fields = ("key", "name", "sensitive", "pattern", "words")
    return [{k: t[k] for k in fields} for t in storage.custom_types(org_id) if t["search"]]


def _own_default(kind: dict) -> str:
    """The protection level an added type starts with: B when it was marked sensitive, else C."""
    return "B" if kind["sensitive"] else "C"


def stricter_tiers(profile: dict, custom=()) -> dict[str, str]:
    """The types this organisation protects more strictly than the default ({CATEGORY: tier}), from the answers of the
    "Protection by data type" step; never looser. custom: the types that were added."""
    from . import protection

    given = profile.get("protection") or {}
    if given.get("stricter") != "Yes":
        return {}
    chosen = {k: given.get(TIER_Q + k) for k in protection.types()}
    out = {k: v for k, v in chosen.items() if v and protection.tighten(k, v) != protection.default_tier(k)}
    for t in custom:
        if (v := given.get(TIER_Q + t["key"])) in protection.TIERS and _stricter(_own_default(t), v):
            out[t["key"]] = v
    return out


def _stricter(base: str, wanted: str) -> bool:
    from . import protection

    return protection.TIERS.index(wanted) > protection.TIERS.index(base)


# ---------------------------------------------------------------- the DPDP questionnaire (brief §9)
CONTRACT = ["Signed", "In negotiation", "No contract"]
YESNO = ["Yes", "No", "Not sure"]
YN = ("Yes", "No", "Not sure")
STATED = "Stated, not proven"  # first in the evidence of a check that rests only on an answer
MAX_REPLY_DAYS = 90  # Rule 14(3)
PARENT_CHECK = {  # Rule 10(1): how to check that the person who consents for a child is an identifiable adult
    "held": "We already hold reliable details of the parent's identity and age",
    "issued": "The parent shows details of identity and age that a Government body, or a body trusted by law, issued",
    "token": "A virtual token from an authorised entity, for example through DigiLocker",
}
TOLD = (
    "given"  # Rule 10(1)(b) with Cases 2 and 4: details that nobody issued are a question until a lawyer has answered
)
PARENT_WAYS = {**PARENT_CHECK, TOLD: "The parent tells us their identity and age"}

VENDOR_ROLES = {"handles": "Only handles data for us", "own": "Decides about the data itself"}
VENDOR_TERMS = {  # what a vendor contract can say: (question, words for the check when it does not)
    "t_safeguards": ("Asks for the Rule 6 safeguards", "the contract does not ask for safeguards (Rule 6(1)(f))"),
    "t_breach": (
        "Says to tell you about a breach at once",
        "the contract does not say to tell you about a breach at once",
    ),
    "t_erase": ("Says to delete data when you ask", "the contract does not say to delete data when you ask"),
    "t_year": ("Keeps data and logs for one year", "does not keep data and logs for one year (Rule 8(3))"),
}
GOOD_PRACTICE = "Good practice"
SPECIAL = {"No": "No", "State": "Yes, a Government body", "Notified": "Yes, notified under section 17(3)"}
OWN_DEVICES = {
    "none": "No",
    "managed": "Yes, and we control the device or the app",
    "open": "Yes, without control",
    "unsure": "Not sure",
}

# ---------------------------------------------------------------- the guided questionnaire (v5)
# Built like the records-of-processing and readiness assessments in privacy tools (sections, one topic per step,
# conditional follow-ups, a check-your-answers summary) and like GOV.UK question pages. Every question names the DPDP
# duties it evidences (rulepack/obligations.yaml ids, verified against the gazette). Answers are statements about the
# organisation, never personal data about customers.
#   kind: yn (Yes / No / Not sure), text, email, url, number, date, select, multi, list (processors, purposes)
#   show: (question id, value) the question applies only when that answer is given (in this step or "organisation")
#   sector: asked only of companies of this sector; these questions live in rulepack/sectors/<sector>.yaml
#   extra: beyond the letter of the DPDP Act or for some organisations only. It can stay empty: the step is still
#          complete, and a profile from before the question existed keeps its results
#   tag: what an extra question rests on ("Good practice", another law, "Healthcare"); it never fails a DPDP check
#   also: duties that another question asks for and this one covers as well
#   soft: the words for the check when the answer is not Yes: a person looks again, never a failure
#   advice: {answer: one sentence}; stale: what a date is about, for a reminder after twelve months
STEPS = [
    {
        "key": "organisation",
        "title": "About your organisation",
        "intro": "A few facts that decide which duties apply to you.",
        "checks": [],
        "questions": [
            {
                "id": "principals",
                "kind": "multi",
                "text": "Whose personal data do you process?",
                "options": [
                    "Customers or users",
                    "Employees",
                    "Children (under 18)",
                    "Persons with disability",
                    "Business contacts",
                ],
                "help": "Tick all that apply. Children and persons with disability bring extra duties (s.9).",
            },
            {
                "id": "sector",
                "kind": "text",
                "text": "What does your organisation do?",
                "help": "One line, for example: online learning platform.",
                "max": 160,
            },
            {
                "id": "third_schedule",
                "kind": "yn",
                "short": "Third Schedule class",
                "text": "Are you in a class listed in the Third Schedule of the DPDP Rules (large e-commerce, online "
                "gaming or social media platforms)?",
                "help": "These classes must erase personal data after a set period of inactivity and warn the person "
                "48 hours before (Rule 8).",
                "ob": ["R2"],
                "info": True,
            },
            {
                "id": "special_class",
                "kind": "select",
                "options": list(SPECIAL),
                "labels": SPECIAL,
                "short": "Government body or notified start-up",
                "text": "Are you a Government body, or a start-up that the Central Government has notified under section 17(3)?",
                "help": "Section 17 lifts some duties for these. A No to such a duty is then a question, not a failure.",
                "extra": True,
                "tag": "Section 17",
            },
            {
                "id": "state_benefits",
                "kind": "yn",
                "short": "Benefits or services of the State",
                "text": "Does a government body, or somebody for it, use this data to give a subsidy, benefit, service, certificate, licence or permit?",
                "help": "If yes, the Consent step asks for the standards of the Second Schedule (Rule 5).",
                "info": True,
                "extra": True,
                "tag": "Rule 5",
            },
            {
                "id": "consent_manager",
                "kind": "yn",
                "short": "Consent Manager used",
                "text": "Do people give or withdraw consent to you through a registered Consent Manager?",
                "help": "If yes, you must accept consent and withdrawals made through it (s.6(7)-(9), Rule 4).",
                "ob": ["C6"],
                "info": True,
            },
        ],
    },
    {
        "key": "contacts",
        "title": "Privacy contact and complaints",
        "intro": "Who answers people's questions about their data, and how fast complaints are answered.",
        "checks": ["POL-001", "POL-002"],
        "questions": [
            {
                "id": "dpo_name",
                "kind": "text",
                "text": "Privacy contact or Data Protection Officer",
                "help": "Name or role people can contact. DPDP s.8(9).",
                "max": 120,
            },
            {"id": "dpo_email", "kind": "email", "text": "Their business email", "max": 120},
            {"id": "grievance_email", "kind": "email", "text": "Email for complaints", "max": 120, "ob": ["D2"]},
            {
                "id": "grievance_url",
                "kind": "url",
                "text": "Complaint page",
                "max": 200,
                "placeholder": "https://…/grievance",
            },
            {
                "id": "response_days",
                "kind": "number",
                "text": "Complaints are answered within (days)",
                "help": "90 days or less. Rule 14(3).",
                "ob": ["P3"],
            },
            {
                "id": "published",
                "kind": "yn",
                "short": "Contact published on website or app",
                "text": "Is this contact published prominently on your website or app?",
                "ob": ["D1"],
            },
            {
                "id": "in_responses",
                "kind": "yn",
                "short": "Contact named in every reply",
                "text": "Do you name this contact in every reply to a request from a person?",
                "ob": ["D1"],
            },
        ],
    },
    {
        "key": "notice",
        "title": "Privacy notice",
        "intro": "What your notice tells people before or when you ask for their data.",
        "checks": ["POL-008"],
        "questions": [
            {
                "id": "before_consent",
                "kind": "yn",
                "short": "Notice before or with every consent request",
                "text": "Is the notice shown before, or at the same time as, every request for consent?",
                "ob": ["N1"],
            },
            {
                "id": "standalone",
                "kind": "yn",
                "short": "Standalone, plain-language notice",
                "text": "Is your notice standalone and understandable on its own, in clear and plain language?",
                "ob": ["N7", "N2"],
            },
            {
                "id": "itemised",
                "kind": "yn",
                "short": "Data and purposes itemised",
                "text": "Does it list each type of personal data and the specific purpose it is used for?",
                "ob": ["N2"],
            },
            {
                "id": "withdraw_link",
                "kind": "yn",
                "short": "How to withdraw consent",
                "text": "Does it explain how to withdraw consent, with a link to do it?",
                "ob": ["N3"],
            },
            {
                "id": "rights_link",
                "kind": "yn",
                "short": "How to use rights and complain",
                "text": "Does it explain how to use their rights and make a complaint, with a link?",
                "ob": ["N4"],
            },
            {
                "id": "board",
                "kind": "yn",
                "short": "How to complain to the Board",
                "text": "Does it explain how to complain to the Data Protection Board, with a link to do it?",
                "ob": ["N5"],
            },
            {
                "id": "languages",
                "kind": "yn",
                "short": "English or a Schedule 8 language",
                "text": "Can people read it in English or any language of the Eighth Schedule to the Constitution?",
                "ob": ["N6"],
            },
            {
                "id": "earlier_consent",
                "kind": "yn",
                "short": "Notice to people who consented earlier",
                "text": "Have people who gave consent before the Act been sent this notice, or is it being sent?",
                "help": "Section 5(2): as soon as reasonably practicable. If nobody consented before the Act, answer Yes.",
                "no_is": "if anybody consented before the Act, send them this notice as soon as you reasonably can (s.5(2))",
                "ob": ["N8"],
            },
        ],
    },
    {
        "key": "consent",
        "title": "Consent",
        "intro": "How you ask for consent, keep proof of it, and honour a withdrawal.",
        "checks": ["POL-009"],
        "questions": [
            {
                "id": "affirmative",
                "kind": "yn",
                "short": "Clear affirmative action, nothing pre-ticked",
                "text": "Is consent given by a clear action (no pre-ticked boxes, no consent by silence)?",
                "ob": ["C1"],
            },
            {
                "id": "necessary_only",
                "kind": "yn",
                "short": "Only data needed for the purpose",
                "text": "Do you ask only for the personal data needed for the stated purpose?",
                "ob": ["C2"],
            },
            {
                "id": "clear_request",
                "kind": "yn",
                "short": "Clear request with your contact",
                "text": "Is each consent request in clear and plain language, with your contact details?",
                "ob": ["C5"],
            },
            {
                "id": "easy_withdrawal",
                "kind": "yn",
                "short": "Withdrawal as easy as consent",
                "text": "Can people withdraw consent as easily as they gave it?",
                "ob": ["C3"],
            },
            {
                "id": "stop_on_withdrawal",
                "kind": "yn",
                "short": "Processing stops after withdrawal",
                "text": "After a withdrawal, do you and your vendors stop processing within a reasonable time?",
                "ob": ["C4"],
            },
            {
                "id": "legitimate_use",
                "kind": "yn",
                "short": "Without consent only for a legitimate use",
                "text": "Where you process without consent, is it only for a legitimate use listed in section 7?",
                "ob": ["L1"],
            },
            {
                "id": "lawful_purpose",
                "kind": "yn",
                "short": "No law forbids a purpose",
                "text": "Did somebody check for each activity that no law forbids its purpose?",
                "ob": ["L4"],
                "extra": True,
                "soft": "check for each purpose that no law forbids it (s.4)",
            },
            {
                "id": "records",
                "kind": "yn",
                "short": "Proof of notice and consent kept",
                "text": "Do you keep records that prove which notice was shown and when consent was given?",
                "ob": ["C7"],
            },
            {
                "id": "no_waiver",
                "kind": "yn",
                "short": "No consent gives up a right",
                "text": "Are your consent texts and terms free of anything that asks people to give up a right, such as complaining to the Board?",
                "ob": ["C8"],
            },
            {
                "id": "stop_on_objection",
                "kind": "yn",
                "short": "Stops when a person objects",
                "text": "When a person who gave data without a consent request says no, do you stop using it?",
                "ob": ["L2"],
            },
            {
                "id": "benefit_lawful",
                "kind": "yn",
                "short": "Second Schedule: lawful manner",
                "text": "Is the data processed in a lawful manner?",
                "help": "These questions are about the benefits and services of the State, and about research (s.17(2)(b)). Standard (a). Accuracy, time limit and security are standards too: the steps Security safeguards and Retention and erasure ask for them.",
                "ob": ["L3"],
                "show": ["state_benefits", "Yes"],
                "research": True,
                "extra": True,
            },
            {
                "id": "benefit_only_use",
                "kind": "yn",
                "short": "Second Schedule: used only for this purpose",
                "text": "Is it used only for this subsidy, benefit, service, certificate, licence or permit, or only for this research?",
                "help": "Standard (b).",
                "ob": ["L3"],
                "show": ["state_benefits", "Yes"],
                "research": True,
                "extra": True,
            },
            {
                "id": "benefit_only_needed",
                "kind": "yn",
                "short": "Second Schedule: only the necessary data",
                "text": "Do you take only the data that is necessary for it?",
                "help": "Standard (c).",
                "ob": ["L3"],
                "show": ["state_benefits", "Yes"],
                "research": True,
                "extra": True,
            },
            {
                "id": "benefit_told",
                "kind": "yn",
                "short": "Second Schedule: people are told",
                "text": "Do you tell people about it, with a contact person and the link where they can use their rights?",
                "help": "Standard (g)(i) and (ii).",
                "ob": ["L3"],
                "show": ["state_benefits", "Yes"],
                "extra": True,
            },
            {
                "id": "benefit_policy",
                "kind": "yn",
                "short": "Second Schedule: other standards of the Government",
                "text": "Do you follow the other standards that government policy or law sets for this data?",
                "help": "Standard (g)(iii).",
                "ob": ["L3"],
                "show": ["state_benefits", "Yes"],
                "extra": True,
            },
            {
                "id": "benefit_accountable",
                "kind": "yn",
                "short": "Second Schedule: somebody is accountable",
                "text": "Is the person or body that decides why and how the data is used accountable for these standards?",
                "help": "Standard (h).",
                "ob": ["L3"],
                "show": ["state_benefits", "Yes"],
                "research": True,
                "extra": True,
            },
        ],
    },
    {
        "key": "purposes",
        "title": "Consent purposes",
        "intro": "Each purpose you ask people to agree to, and the notice version it was collected under.",
        "checks": ["POL-006"],
        "questions": [{"id": "purposes", "kind": "list"}],
    },
    {
        "key": "rights",
        "title": "Rights requests",
        "intro": "How people see, correct, erase and nominate, and how you check who is asking.",
        "checks": ["POL-010"],
        "questions": [
            {
                "id": "means_published",
                "kind": "yn",
                "short": "How to make a request is published",
                "text": "Do you publish on your website or app how people can make a request about their data?",
                "ob": ["P5"],
            },
            {
                "id": "access",
                "kind": "yn",
                "short": "Summary of data on request",
                "text": "Can you give a person a summary of their personal data, what you do with it, who got it, and which data each of them got?",
                "ob": ["P1"],
            },
            {
                "id": "correction_erasure",
                "kind": "yn",
                "short": "Correction and erasure",
                "text": "Can you correct, complete, update and erase a person's data when asked?",
                "ob": ["P2"],
            },
            {
                "id": "nomination",
                "kind": "yn",
                "short": "Nomination",
                "text": "Can a person nominate someone to act for them on death or incapacity?",
                "ob": ["P4"],
            },
            {
                "id": "id_check",
                "kind": "text",
                "text": "How do you check who is making a request?",
                "help": "For example: one-time code to the registered email. Rule 14(1)(b).",
                "max": 200,
            },
        ],
    },
    {
        "key": "security",
        "title": "Security safeguards",
        "intro": "The reasonable security safeguards Rule 6 lists. Scans check some of this in your systems.",
        "checks": ["POL-011"],
        "questions": [
            {
                "id": "encryption",
                "kind": "yn",
                "short": "Encryption, masking or tokens",
                "text": "Is personal data protected by encryption, obfuscation, masking or virtual tokens?",
                "ob": ["S1"],
            },
            {
                "id": "access_control",
                "kind": "yn",
                "short": "Access control",
                "text": "Is access to systems holding personal data limited to people who need it?",
                "ob": ["S2"],
            },
            {
                "id": "monitoring",
                "kind": "yn",
                "short": "Logs, monitoring and review",
                "text": "Do logs, monitoring and review show who accessed personal data?",
                "ob": ["S3"],
            },
            {
                "id": "continuity",
                "kind": "yn",
                "short": "Backups and continuity",
                "text": "Can you keep processing after an incident (backups, recovery)?",
                "ob": ["S4"],
            },
            {
                "id": "logs_one_year",
                "kind": "yn",
                "short": "Security logs kept one year",
                "text": "Are those logs kept for at least one year?",
                "ob": ["S5"],
            },
            {
                "id": "measures",
                "kind": "yn",
                "short": "Policies, training and review",
                "text": "Do you have written security measures that staff follow and that are reviewed?",
                "ob": ["S7", "G4"],
                "also": ["L3"],
            },
            {
                "id": "government_requests",
                "kind": "yn",
                "short": "Someone answers Government requests",
                "text": "Is a named person responsible for answering a lawful Government request for information in time?",
                "help": "Rule 23 asks for an answer in time and does not name such a person.",
                "no_is": "name somebody who answers Government requests, so that the time they set is kept (Rule 23)",
                "ob": ["G5"],
            },
            {
                "id": "secret_requests",
                "kind": "yn",
                "short": "Secret Government requests stay secret",
                "text": "Does somebody check whether a Government request must stay secret?",
                "ob": ["G7"],
                "extra": True,
                "soft": "name somebody who checks whether a Government request must stay secret (Rule 23(2))",
            },
            {
                "id": "board_letters",
                "kind": "yn",
                "short": "Someone handles letters of the Board",
                "text": "Is somebody named for letters, directions and orders of the Data Protection Board?",
                "ob": ["G6"],
                "extra": True,
                "soft": "name somebody who handles letters and directions of the Board, so that they are followed in time (s.27(2))",
            },
            {
                "id": "accuracy",
                "kind": "yn",
                "short": "Accuracy for decisions",
                "text": "Where data is used for a decision about a person or shared, do you keep it complete and "
                "accurate?",
                "ob": ["G3"],
                "also": ["L3"],
            },
            {
                "id": "mfa",
                "kind": "yn",
                "short": "Second step at sign-in",
                "text": "Do staff need a second step to sign in to systems with personal data?",
                "help": "For example a code on the phone. Rule 6(1)(b) asks for access control and names no method.",
                "extra": True,
                "tag": GOOD_PRACTICE,
                "advice": {"No": "Add a second step when staff sign in, so that one stolen password is not enough."},
            },
            {
                "id": "session_limit",
                "kind": "yn",
                "short": "Automatic sign-out",
                "text": "Are staff signed out by themselves after some time without activity?",
                "extra": True,
                "tag": GOOD_PRACTICE,
                "advice": {
                    "No": "Sign staff out after some time without activity, so that a lost device shows nothing."
                },
            },
            {
                "id": "own_devices",
                "kind": "select",
                "options": list(OWN_DEVICES),
                "labels": OWN_DEVICES,
                "short": "Own phones and laptops",
                "text": "Can staff open personal data on their own phones or laptops?",
                "extra": True,
                "tag": GOOD_PRACTICE,
                "advice": {
                    "open": "Control the device or the app that staff use for personal data, or stop access from their own devices."
                },
            },
            {
                "id": "access_reviewed",
                "kind": "date",
                "text": "When did you last check who has access?",
                "help": "Rule 6(1)(c) asks for review and names no interval. We remind you after 12 months.",
                "extra": True,
                "tag": GOOD_PRACTICE,
                "stale": "check of who has access",
            },
            {
                "id": "training_done",
                "kind": "date",
                "text": "When was the last privacy and security training?",
                "extra": True,
                "tag": GOOD_PRACTICE,
                "stale": "privacy and security training",
            },
            {
                "id": "restore_tested",
                "kind": "date",
                "text": "When did you last test that a backup can be restored?",
                "extra": True,
                "tag": GOOD_PRACTICE,
                "stale": "test of restoring a backup",
            },
        ],
    },
    {
        "key": "breach",
        "title": "Breach response",
        "intro": "Who leads a personal data breach and how fast the Board and people are told.",
        "checks": ["POL-003"],
        "questions": [
            {
                "id": "owner",
                "kind": "text",
                "text": "Breach owner (role or team)",
                "placeholder": "e.g. Head of Security",
                "max": 120,
            },
            {
                "id": "board_report_hours",
                "kind": "number",
                "text": "Detailed report to the Board within (hours)",
                "help": "72 hours or less. Rule 7(2)(b).",
                "ob": ["B3"],
            },
            {"id": "plan", "kind": "text", "text": "Plan document (title or ID)", "max": 200},
            {"id": "tested", "kind": "date", "text": "Plan last tested"},
            {
                "id": "board_without_delay",
                "kind": "yn",
                "short": "Board told without delay",
                "text": "Will you tell the Board without delay, before the detailed report?",
                "ob": ["B2"],
            },
            {
                "id": "notify_principals",
                "kind": "yn",
                "short": "Each affected person told",
                "text": "Will you tell each affected person without delay, in plain language?",
                "ob": ["B1"],
            },
            {
                "id": "cert_in",
                "kind": "yn",
                "short": "CERT-In report within 6 hours",
                "text": "Is it clear who reports a cyber incident to CERT-In within 6 hours?",
                "help": "Not the DPDP Act: CERT-In's Directions of April 2022 list the incidents. This clock runs beside the 72 hours.",
                "extra": True,
                "tag": "Another law: CERT-In Directions 2022",
                "advice": {
                    "No": "Name who reports a cyber incident to CERT-In within 6 hours. This is a different law from the DPDP Act."
                },
            },
        ],
    },
    {
        "key": "retention",
        "title": "Retention and erasure",
        "intro": "When data is erased. Set each type's retention period in the Data register.",
        "checks": ["POL-012"],
        "questions": [
            {
                "id": "erase_when_done",
                "kind": "yn",
                "short": "Erased when purpose served or consent withdrawn",
                "text": "Do you erase personal data when consent is withdrawn or the purpose is served?",
                "help": "Rule 8(3) asks you to keep the data and the logs of its processing for one year first. "
                "If you erase after that year, answer Yes.",
                "ob": ["R1"],
                "also": ["L3"],
            },
            {
                "id": "processors_erase",
                "kind": "yn",
                "short": "Vendors erase too",
                "text": "Do your vendors erase it too when you ask?",
                "ob": ["R1"],
            },
            {
                "id": "vendors_keep",
                "kind": "yn",
                "short": "Vendors keep data and logs for one year",
                "text": "Do your vendors keep the data and the logs of what they do for you for at least one year?",
                "ob": ["R4"],
                "extra": True,
                "soft": "ask your vendors to keep the data and the logs for at least one year (Rule 8(3))",
            },
            {
                "id": "notice_48h",
                "kind": "yn",
                "short": "48-hour warning before erasure",
                "text": "Do you warn the person at least 48 hours before erasing their data for inactivity?",
                "ob": ["R3"],
                "show": ["third_schedule", "Yes"],
            },
            {
                "id": "erase_inactive",
                "kind": "yn",
                "short": "Erased after three years without contact",
                "text": "Do you erase the data of people who have not used your service, contacted you or used their rights for three years?",
                "help": "Rule 8(1) and the Third Schedule, for the large classes named there. The three years do not start before the Rules did. Access to the account and "
                "to stored money is left out.",
                "ob": ["R2"],
                "show": ["third_schedule", "Yes"],
            },
            {
                "id": "keep_logs",
                "kind": "yn",
                "short": "Processing logs kept one year",
                "text": "Do you keep processing logs and related data for at least one year?",
                "ob": ["R4"],
            },
            {
                "id": "erase_after_minimum",
                "kind": "yn",
                "short": "Erased after the one-year minimum",
                "text": "After that year, do you erase the data and logs, unless another law needs them longer?",
                "ob": ["R5"],
            },
            {
                "id": "backups_erased",
                "kind": "yn",
                "short": "Erased data leaves the backups too",
                "text": "When data is erased, does it also leave your backups within a known time?",
                "help": "s.8(7) says erase and does not mention backups. A copy in a backup is still personal data.",
                "ob": ["R1"],
                "extra": True,
                "soft": "erased data may stay in your backups: set a time after which it is gone there too",
            },
        ],
    },
    {
        "key": "children",
        "title": "Children and guardians",
        "intro": "Extra duties for children's data and for persons with disability who have a lawful guardian.",
        "checks": ["POL-004", "POL-013"],
        "questions": [
            {
                "id": "processes_children",
                "kind": "select",
                "options": list(YN),
                "text": "Do you process personal data of children (under 18)?",
                "ob": ["K1"],
            },
            {
                "id": "method",
                "kind": "select",
                "options": list(PARENT_WAYS),
                "labels": PARENT_WAYS,
                "text": "How do you check that the parent is an identifiable adult?",
                "help": "Rule 10(1) names these three ways.",
                "own_in": "method_note",
                "ob": ["K1"],
                "show": ["processes_children", "Yes"],
            },
            {
                "id": "method_note",
                "kind": "text",
                "text": "How it works in your product",
                "help": f"Optional. Needed when you chose \u201c{ownwords.LABEL}\u201d.",
                "placeholder": "e.g. DigiLocker age token at sign-up",
                "max": 300,
                "show": ["processes_children", "Yes"],
            },
            {
                "id": "no_tracking",
                "kind": "yn",
                "short": "No tracking or targeted ads for children",
                "text": "Do you avoid tracking, behavioural monitoring and targeted advertising directed at children?",
                "ob": ["K4"],
                "show": ["processes_children", "Yes"],
            },
            {
                "id": "no_detriment",
                "kind": "yn",
                "short": "No processing harmful to a child",
                "text": "Have you checked that no processing is likely to harm a child's well-being?",
                "ob": ["K3"],
                "show": ["processes_children", "Yes"],
            },
            {
                "id": "disability",
                "kind": "select",
                "options": list(YN),
                "text": "Do you process data of persons with disability through a lawful guardian?",
            },
            {
                "id": "guardian_check",
                "kind": "yn",
                "short": "Guardian appointment verified",
                "text": "Do you verify that the guardian was appointed by a court, a designated authority or a local level committee?",
                "ob": ["K2"],
                "show": ["disability", "Yes"],
            },
        ],
    },
    {
        "key": "processors",
        "title": "Vendors and transfers",
        "intro": "Every service that processes personal data for you, its contract, and where it is.",
        "checks": ["POL-005", "POL-014"],
        "questions": [
            {
                "id": "uses_vendors",
                "kind": "yn",
                "text": "Does any vendor or service process personal data for you?",
                "help": "Hosting, e-mail, payments, analytics and support tools count.",
                "info": True,
                "section": "vendor_terms",
            },
            {"id": "processors", "kind": "list"},
            {
                "id": "contract_safeguards",
                "kind": "yn",
                "short": "Contracts require the security safeguards",
                "text": "Do your vendor contracts require the security safeguards of Rule 6?",
                "help": "Rule 6(1)(f). Let the contract also say that the vendor tells you of a breach and erases data "
                "when you ask: you answer for both (s.8(6), s.8(7)).",
                "ob": ["S6", "G2", "G1"],
                "section": "vendor_terms",
            },
            {
                "id": "transfers_checked",
                "kind": "yn",
                "short": "Transfers checked against restrictions",
                "text": "Have you checked that no data goes to a country the Central Government has restricted: to a vendor, "
                "to a server of your own, or to a company of your group?",
                "ob": ["X1"],
                "section": "vendor_terms",
            },
            {
                "id": "foreign_state_orders",
                "kind": "yn",
                "short": "Orders on foreign State access are watched",
                "text": "For data sent abroad, does someone check for Government orders about access by foreign States?",
                "no_is": "let somebody watch for orders of the Central Government about foreign States (Rule 15)",
                "abroad": True,
                "ob": ["X2"],
                "section": "vendor_terms",
            },
            {
                "id": "sector_transfer_rules",
                "kind": "yn",
                "short": "Stricter sector rules are followed",
                "text": "Do you follow any stricter storage or transfer rule of your sector, such as those of RBI?",
                "help": "s.16(2) keeps such rules in force. If your sector has none, answer Yes.",
                "no_is": "check whether your sector has a stricter rule, such as RBI's for payment data (s.16(2))",
                "ob": ["X3"],
                "section": "vendor_terms",
            },
        ],
    },
    {
        "key": "sdf",
        "title": "Significant Data Fiduciary",
        "intro": "Only if the Central Government has notified you as a Significant Data Fiduciary.",
        "checks": ["POL-007", "POL-015"],
        "questions": [
            {
                "id": "status",
                "kind": "select",
                "options": list(YN),
                "text": "Has the Central Government notified you as a Significant Data Fiduciary?",
            },
            {"id": "notified_on", "kind": "date", "text": "Notified on", "show": ["status", "Yes"]},
            {
                "id": "dpo_india",
                "kind": "yn",
                "short": "DPO based in India",
                "text": "Have you appointed a Data Protection Officer based in India?",
                "help": "The officer answers to your Board of Directors and is the contact for complaints (s.10(2)(a)).",
                "ob": ["F1"],
                "show": ["status", "Yes"],
            },
            {
                "id": "auditor",
                "kind": "yn",
                "short": "Independent data auditor",
                "text": "Have you appointed an independent data auditor?",
                "ob": ["F2"],
                "show": ["status", "Yes"],
            },
            {
                "id": "dpia",
                "kind": "yn",
                "short": "DPIA and audit every 12 months",
                "text": "Do you carry out a Data Protection Impact Assessment and an audit every 12 months?",
                "help": "Rule 13(1) asks for both, once in every period of twelve months.",
                "ob": ["F3"],
                "show": ["status", "Yes"],
            },
            {
                "id": "audit_report",
                "kind": "yn",
                "short": "Audit findings reported to the Board",
                "text": "Are significant observations of the DPIA and audit reported to the Board?",
                "ob": ["F4"],
                "show": ["status", "Yes"],
            },
            {
                "id": "algorithms",
                "kind": "yn",
                "short": "Algorithms checked",
                "text": "Do you check that algorithmic software does not put people's rights at risk?",
                "ob": ["F5"],
                "show": ["status", "Yes"],
            },
            {
                "id": "localisation",
                "kind": "yn",
                "short": "Localisation as directed",
                "text": "Is personal data the Government specifies kept in India as directed?",
                "ob": ["F6"],
                "show": ["status", "Yes"],
            },
        ],
    },
]
TIER_Q = "tier_"  # the question id of a type's tier in the protection step: tier_PHONE


def _protection_step() -> dict:
    """How strictly each data type must be protected, as a questionnaire step. The types, the defaults and the choices
    come from the rule pack; a type can be made stricter, never looser, so the default is the first choice offered."""
    from . import protection, rulepack

    cats = rulepack.load()["pii"]["categories"]
    label = lambda k: (cats.get(k) or {}).get("label", k)
    choices = {k: protection.allowed_tiers(k) for k in protection.types()}
    fixed = sorted(label(k) for k, tiers in choices.items() if len(tiers) == 1)
    return {
        "key": "protection",
        "title": "Protection by data type",
        "intro": "How each type of personal data must be stored. Every database scan compares this with what it sees.",
        "checks": [],
        "questions": [
            {
                "id": "stricter",
                "kind": "yn",
                "short": "Stricter than the default",
                "text": "Do you protect any type of personal data more strictly than the default?",
                "help": "The defaults are our reading of s.8(5) and Rule 6(1)(a). You can make a type stricter, never "
                f"looser. Already the strictest: {', '.join(fixed)}.",
                "ob": ["S1"],
                "info": True,
            },
            *(
                {
                    "id": TIER_Q + k,
                    "kind": "select",
                    "row": True,
                    "text": label(k),
                    "help": f"Default: {protection.required_text(k, tiers[0])}",
                    "options": tiers,
                    "labels": {t: protection.tier_label(t) for t in tiers},
                    "default": tiers[0],
                    "show": ["stricter", "Yes"],
                }
                for k, tiers in choices.items()
                if len(tiers) > 1
            ),
        ],
    }


STEPS.insert([s["key"] for s in STEPS].index("security") + 1, _protection_step())


def own_rows(custom) -> list[dict]:
    """The data types that were added, as rows of "Protection by data type": they too can only be made stricter."""
    from . import protection

    out = []
    for t in custom:
        tiers = list(protection.TIERS[protection.TIERS.index(_own_default(t)) :])
        out.append(
            {
                "id": TIER_Q + t["key"],
                "kind": "select",
                "row": True,
                "text": t["name"],
                "help": f"Default: {protection.required_text(t['key'], tiers[0])}"
                + ("" if t.get("search", True) else ". Not searched by scans"),
                "options": tiers,
                "labels": {x: protection.tier_label(x) for x in tiers},
                "default": tiers[0],
                "show": ["stricter", "Yes"],
            }
        )
    return out


def steps(custom=(), profile: dict | None = None) -> list[dict]:
    """STEPS as one organisation sees them: with the data types it added and without what the organisation profile
    asks."""
    more = own_rows(custom)
    rest = lambda s: [q for q in s["questions"] if not q.get("profile")]
    return [
        {**s, "questions": [*rest(s), *more] if s["key"] == "protection" else rest(s)}
        for s in STEPS
        if s["key"] != "organisation"
    ]


# What "Other, please explain" may do (ownwords.py). Every question with fixed choices stands in one of these lists; a test
# fails for a new question that does not. If in doubt it is a switch.
DESCRIBED, JUDGED, SWITCH = "described", "judged", "switch"
DESCRIBED_ONLY = {"principals", "sectors"}  # describe the organisation: own entries, no result
WITH_OTHER = {  # a check or a person judges the answer: own words keep it at "Needs review"
    *("published", "in_responses", "before_consent", "standalone", "itemised", "withdraw_link", "rights_link", "board"),
    *("languages", "earlier_consent", "affirmative", "necessary_only", "clear_request", "easy_withdrawal"),
    *("stop_on_withdrawal", "legitimate_use", "loan_app", "emergency_use", "records", "no_waiver", "stop_on_objection"),
    *("means_published", "access", "correction_erasure", "nomination", "encryption", "access_control", "monitoring"),
    *(
        "continuity",
        "logs_one_year",
        "measures",
        "government_requests",
        "secret_requests",
        "board_letters",
        "lawful_purpose",
        "vendors_keep",
        "accuracy",
        "card_full",
        "mfa",
        "session_limit",
    ),
    *("own_devices", "board_without_delay", "notify_principals", "cert_in", "erase_when_done", "processors_erase"),
    *("notice_48h", "erase_inactive", "keep_logs", "erase_after_minimum", "backups_erased", "method", "care_rest"),
    *("school_rest", "exemption_rest", "no_tracking", "no_detriment", "guardian_check", "contract_safeguards"),
    *(
        "transfers_checked",
        "foreign_state_orders",
        "sector_transfer_rules",
        "payment_data_india",
        "dpo_india",
        "auditor",
    ),
    *("dpia", "audit_report", "algorithms", "localisation"),
}
WITHOUT_OTHER = {  # turns a duty on or off, or loosens protection: only a fixed answer counts
    *(
        "benefit_lawful",
        "benefit_only_use",
        "benefit_only_needed",
        "benefit_told",
        "benefit_policy",
        "benefit_accountable",
    ),
    *(
        "third_schedule",
        "special_class",
        "state_benefits",
        "consent_manager",
        "stricter",
        "processes_children",
        "disability",
        "status",
    ),
    *("care_exemption", "school_exemption", "clinic_exemption", "uses_vendors"),
    *(q["id"] for s in STEPS if s["key"] == "protection" for q in s["questions"] if q.get("row")),
}
ROW_KINDS = {"contract": JUDGED, "role": JUDGED, **dict.fromkeys(VENDOR_TERMS, JUDGED), "optional": SWITCH}


def own_kind(q: dict) -> str:
    """What "Other" may do with a question: DESCRIBED, JUDGED or SWITCH (no "Other" at all)."""
    return DESCRIBED if q["id"] in DESCRIBED_ONLY else JUDGED if q["id"] in WITH_OTHER else SWITCH


def own_field(q: dict) -> str:
    """Where the text of "Other" is kept. The way a parent is checked had a field for that before."""
    return q.get("own_in") or q["id"] + "_other"


def explained(q: dict, data: dict) -> str:
    """The person's own words in place of a fixed answer, or "". They never count as an answer."""
    if own_kind(q) != JUDGED or data.get(q["id"]) in (q.get("options") or YN):
        return ""
    text = str(data.get(own_field(q)) or "").strip()
    return "" if is_nothing(text) else text


OWN_HINT = {  # an example in the empty field, where "only in one department" does not fit
    "contract": "e.g. covered by the contract of our parent company",
    "role": "e.g. both, for different data",
    "own_devices": "e.g. only email, in a separate app",
    "principals": "e.g. Job applicants",
    "sectors": "e.g. Travel agency",
}


def _own_words(name: str, text: str) -> str:
    return f"{ownwords.SAID}: {name}: \u201c{text}\u201d"


def _sectors() -> dict:
    from . import rulepack

    return rulepack.load()["sectors"]


def _add_sectors():
    """The list of sectors, and the extra questions of each one at its place in the questionnaire. An extra is always
    "extra": it can stay empty, and choosing a sector alone changes no result."""
    known = _sectors()
    label = lambda s: s["label"] + (f" ({s['hint']})" if s.get("hint") else "")
    org = next(s for s in STEPS if s["key"] == "organisation")["questions"]
    org.insert(
        [q["id"] for q in org].index("sector") + 1,
        {
            "id": "sectors",
            "kind": "multi",
            "options": list(known),
            "labels": {k: label(s) for k, s in known.items()},
            "text": "Which of these are you?",
            "help": "Tick all that fit. It never takes a duty away. Extra questions exist for: "
            + ", ".join(s["label"] for s in known.values() if s.get("questions"))
            + ". Not yet for: "
            + ", ".join(s["label"] for s in known.values() if not s.get("questions") and s["label"][:5] != "Other")
            + ". There the general duties apply.",
            "extra": True,
            "tag": "Optional",
        },
    )
    for key, sector in known.items():
        for q in sector.get("questions") or []:
            into = next(s for s in STEPS if s["key"] == q["step"])["questions"]
            into.insert([x["id"] for x in into].index(q["after"]) + 1, {**q, "sector": key, "extra": True})


_add_sectors()
# Facts about the organisation are asked once, in its profile (org_profile.py). They keep their place here because the
# checks and other questions depend on them; the pages of the questionnaire do not ask them.
IN_PROFILE = {
    "organisation": None,  # the whole step
    "children": ("processes_children", "disability"),
    "sdf": ("status", "notified_on"),
}
for _step in STEPS:
    for _q in _step["questions"]:
        if _step["key"] in IN_PROFILE and (
            IN_PROFILE[_step["key"]] is None or _q["id"] in (IN_PROFILE[_step["key"]] or ())
        ):
            _q["profile"] = True
STEP = {s["key"]: s for s in STEPS}
SECTIONS = tuple(s["key"] for s in STEPS) + ("vendor_terms",)

CHECKS = {
    "POL-001": {
        "title": "Complaints are answered within 90 days",
        "severity": "MAJOR",
        "criterion": "rights",
        "issue": "Complaint response time is longer than 90 days or not set",
        "ref": ["s.13", "Rule 14(3)"],
        "remediation": "Set a complaint response time of 90 days or less under Policies and publish it.",
        "reason": "Rule 14(3) requires a complaint to be responded to within a period not exceeding 90 days.",
    },
    "POL-002": {
        "title": "A Data Protection Officer or privacy contact and a complaint route are named",
        "severity": "MAJOR",
        "criterion": "rights",
        "issue": "No privacy contact or complaint route declared",
        "ref": ["s.8(9)", "s.8(10)", "Rule 9"],
        "remediation": "Name the person who answers privacy questions (the DPO for a Significant Data Fiduciary) "
        "with a business email, and the complaint contact.",
        "reason": "The business contact information of that person must be published and included in every response.",
    },
    "POL-003": {
        "title": "A breach plan names an owner and a detailed Board report within 72 hours",
        "severity": "MAJOR",
        "criterion": "breach",
        "issue": "The breach plan misses the 72-hour report or tells nobody",
        "ref": ["s.8(6)", "Rule 7(2)(b)"],
        "remediation": "Tell the Board and each affected person without delay, name who leads a breach, and commit to the detailed report to the Board within 72 hours.",
        "reason": "Rule 7(2)(b): a detailed report to the Board within 72 hours of becoming aware of a breach.",
    },
    "POL-004": {
        "title": "Children's data has a verifiable parental-consent method",
        "severity": "CRITICAL",
        "criterion": "children",
        "issue": "Children's data is processed with no verification method declared",
        "ref": ["s.9(1)", "Rule 10"],
        "remediation": "Declare how a parent's identity and age are verified before a child's data is processed "
        "(Rule 10(1): reliable details already held, details that a body trusted by law or the Government issued, or a virtual token from an authorised entity).",
        "reason": "Verifiable consent of the parent is required before processing a child's personal data.",
    },
    "POL-005": {
        "title": "Every vendor has a signed contract",
        "severity": "MAJOR",
        "criterion": "sharing",
        "issue": "Vendors without a signed or current contract",
        "ref": ["s.8(2)", "Rule 6(1)(f)"],
        "remediation": "Sign a contract with each vendor that requires Rule 6 safeguards, breach notice and erasure.",
        "reason": "A vendor (Data Processor) may process personal data only under a valid contract.",
    },
    "POL-006": {
        "title": "Consent purposes are tied to a notice version",
        "severity": "MINOR",
        "criterion": "notice",
        "issue": "Consent purposes without a notice version",
        "ref": ["s.5(1)", "s.6(10)", "Rule 3"],
        "remediation": "Record which notice version each consent purpose was collected under.",
        "reason": "To prove consent you must show the notice that accompanied the request (s.6(10)).",
    },
    "POL-007": {
        "title": "Significant Data Fiduciary status is declared",
        "severity": "MINOR",
        "criterion": "governance",
        "issue": "Significant Data Fiduciary status not declared",
        "ref": ["s.10", "Rule 13"],
        "remediation": "Record whether the Central Government has notified you as a Significant Data Fiduciary. "
        "If yes, the DPIA, audit and DPO duties apply.",
        "reason": "Additional duties apply to a Significant Data Fiduciary (s.10, Rule 13).",
    },
    "POL-008": {
        "title": "The privacy notice gives every item the Act and Rule 3 require",
        "severity": "MAJOR",
        "criterion": "notice",
        "issue": "Privacy notice is missing items the Act requires",
        "ref": ["s.5", "Rule 3"],
        "remediation": "Make the notice standalone and itemised, with links to withdraw consent, use rights and "
        "complain to the Board, in English or an Eighth Schedule language; send it to people who consented earlier.",
        "reason": "A notice must accompany or precede every consent request and contain what Rule 3 lists.",
    },
    "POL-009": {
        "title": "Consent is clear, limited, provable and as easy to withdraw as to give",
        "severity": "MAJOR",
        "criterion": "consent",
        "issue": "Consent practice falls short of section 6",
        "ref": ["s.6(1)", "s.6(3)", "s.6(4)", "s.6(6)", "s.6(10)"],
        "remediation": "Ask by a clear action for only the data needed, keep proof of notice and consent, and let "
        "people withdraw as easily as they agreed; stop processing (and your vendors) after a withdrawal.",
        "reason": "Consent must be free, specific, informed, unconditional and unambiguous, and the Data Fiduciary "
        "must be able to prove it (s.6(10)).",
    },
    "POL-010": {
        "title": "People can see, correct, erase and nominate, and know how to ask",
        "severity": "MAJOR",
        "criterion": "rights",
        "issue": "Rights requests cannot all be handled",
        "ref": ["s.11", "s.12", "s.14", "Rule 14(1)"],
        "remediation": "Publish how to make a request, and be able to give a summary, correct, erase and record a "
        "nomination.",
        "reason": "Sections 11 to 14 give these rights; Rule 14(1) requires the means to be published.",
    },
    "POL-011": {
        "title": "The security safeguards of Rule 6 are in place, and data used for decisions is accurate (s.8(3))",
        "severity": "MAJOR",
        "criterion": "security",
        "issue": "A security safeguard, or the accuracy of data, is declared missing",
        "ref": ["s.8(3)", "s.8(5)", "Rule 6(1)"],
        "remediation": "Put in place encryption or masking, access control, access logs with monitoring kept one "
        "year, backups, and written measures that are reviewed.",
        "reason": "Reasonable security safeguards must prevent a personal data breach (s.8(5)); Rule 6 lists the "
        "minimum.",
    },
    "POL-012": {
        "title": "Personal data is erased on time, by you and your vendors",
        "severity": "MAJOR",
        "criterion": "retention",
        "issue": "Erasure practice falls short of section 8(7) and Rule 8",
        "ref": ["s.8(7)", "Rule 8"],
        "remediation": "Erase data when consent is withdrawn or the purpose is served, once the year of Rule 8(3) is over; "
        "have vendors erase too, keep the data and processing logs for that year, and give the 48-hour warning where Rule 8(1) applies.",
        "reason": "Personal data must be erased once its purpose is served, unless the law requires it to be kept.",
    },
    "POL-013": {
        "title": "Children and persons with disability are protected as section 9 requires",
        "severity": "CRITICAL",
        "criterion": "children",
        "issue": "Children's or guardians' protections not in place",
        "ref": ["s.9(1)", "s.9(2)", "s.9(3)", "Rule 11"],
        "remediation": "Stop any tracking, behavioural monitoring or targeted advertising directed at children, check "
        "no processing harms a child, and verify that each guardian was lawfully appointed.",
        "reason": "Section 9(3) prohibits tracking, behavioural monitoring and targeted advertising directed at "
        "children.",
    },
    "POL-014": {
        "title": "Vendor contracts require safeguards and transfers are checked",
        "severity": "MAJOR",
        "criterion": "sharing",
        "issue": "Vendor contracts or transfers not checked",
        "ref": ["s.8(2)", "Rule 6(1)(f)", "s.16"],
        "remediation": "Put the Rule 6 safeguards in every vendor contract, best with breach notice and erasure, and check transfers "
        "abroad against any restriction the Central Government notifies.",
        "reason": "A vendor may act only under a valid contract with the safeguards; transfers can be restricted "
        "by notification (s.16).",
    },
    "POL-015": {
        "title": "Significant Data Fiduciary duties are met",
        "severity": "MAJOR",
        "criterion": "governance",
        "issue": "Significant Data Fiduciary duties not met",
        "ref": ["s.10(2)", "Rule 13"],
        "remediation": "Appoint a DPO in India and an independent auditor, run a DPIA and audit every 12 months, "
        "report significant observations to the Board, and check algorithms and localisation.",
        "reason": "A notified Significant Data Fiduciary has these additional duties (s.10, Rule 13).",
    },
}

# Which step's yes/no answers each new check reads.
ANSWER_CHECKS = {
    "POL-008": "notice",
    "POL-009": "consent",
    "POL-010": "rights",
    "POL-011": "security",
    "POL-012": "retention",
    "POL-013": "children",
    "POL-014": "vendor_terms",
    "POL-015": "sdf",
}


def questions(section: str) -> list[dict]:
    """The questions stored in a section (a step's questions, or the vendor terms asked on the vendors step)."""
    if section == "vendor_terms":
        return [q for q in STEP["processors"]["questions"] if q.get("section") == "vendor_terms"]
    step = STEP.get(section)
    return [q for q in (step["questions"] if step else []) if not q.get("section")]


def offered(q: dict, profile: dict | None = None) -> bool:
    """False when a fact about the organisation rules the question out, whatever is answered in this step."""
    return not q.get("sector") or q["sector"] in sectors_of(profile)


def sectors_of(profile: dict | None) -> list[str]:
    """The sectors this organisation chose. "Do you provide health services?" was a question of its own before."""
    org = (profile or {}).get("organisation") or {}
    chosen = list(org.get("sectors") or [])
    return chosen + (["health"] if org.get("health") == "Yes" and "health" not in chosen else [])


def applies(q: dict, answers: dict, profile: dict | None = None) -> bool:
    """A question shown only after a given answer (in its own step, or in About your organisation)."""
    if not offered(q, profile):
        return False
    if not q.get("show"):
        return True
    key, value = q["show"]
    if q.get("research") and ((profile or {}).get("consent") or {}).get("research") == "Yes":
        return True  # the Second Schedule counts for research too (Rule 16)
    org = (profile or {}).get("organisation") or {}
    return (answers.get(key) if key in answers else org.get(key)) == value


def answers(section: str, form, draft: bool = False) -> dict:
    """Yes / No / Not sure, text, number, date and multi-choice answers of one section, cleaned. draft: for a page that
    shows a form again, so an "Other" without a text is kept as well."""
    get = form.get
    out: dict = {}
    for q in questions(section):
        k, qid = q["kind"], q["id"]
        if k == "list":
            continue
        if k in ("yn", "select"):
            v = _clean(get(qid), 10)
            out[qid] = v if v in (q.get("options") or YN) else ""
            if v and v == q.get("default"):
                out[qid] = ""  # not stored, so a later change of the default applies
            if own_kind(q) == JUDGED and not q.get("own_in"):
                _add_own(out, qid, v, get(qid + "_other"), draft)
            elif draft and v == ownwords.OTHER and q.get("own_in"):
                out[qid + "_other"] = ""  # only for the page: "Other" was chosen
            _add_note(out, q, get)
        elif k == "multi":
            vals = _all_of(form, qid)
            out[qid] = [v for v in vals if v in q["options"]]
            texts = [t for x in _all_of(form, qid + "_other") if (t := str(x or "").strip())]
            if ownwords.OTHER in vals and (texts or draft):
                out[qid + "_other"] = texts
        elif k == "number":
            v = _clean(get(qid), 4)
            out[qid] = int(v) if v.isdigit() else None
        elif k == "date":
            v = _clean(get(qid), 10)
            out[qid] = v if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else ""
        else:
            out[qid] = _clean(get(qid), q.get("max", 200))
    return out


def _all_of(form, name: str) -> list:
    return form.getlist(name) if hasattr(form, "getlist") else (form.get(name) or [])


def _add_own(out: dict, qid: str, chosen: str, text, draft: bool = False):
    """Keep the text of "Other": only when it was chosen, or when nothing was chosen and there is a text."""
    text = str(text or "").strip()
    if chosen == ownwords.OTHER or (text and not chosen):
        if text or draft:
            out[qid] = ""
            out[qid + "_other"] = text


def _add_note(out: dict, q: dict, get):
    """A note and a link to a proof, beside any answer. They change no result. A table row (q["row"]) has none."""
    for end in () if q.get("row") else ("_link",) if q.get("own_in") else ("_note", "_link"):
        if text := str(get(q["id"] + end) or "").strip():
            out[q["id"] + end] = text


def step_state(key: str, profile: dict, by_id: dict) -> str:
    """Task-list status of a step: not_started, in_progress, done, or attention (one of its checks fails)."""
    step = STEP[key]
    states = ["done" if by_id[c].get("stated") else by_id[c]["state"] for c in step["checks"] if c in by_id]
    data = profile.get(key)
    extra = profile.get("vendor_terms") if key == "processors" else None
    if (not data and not extra) or (isinstance(data, dict) and data.get("untouched") and "Yes" in data.values()):
        return "not_started"
    if "fix" in states:
        return "attention"
    qs = [
        q
        for q in step["questions"]
        if q["kind"] != "list"
        and not q.get("extra")
        and not q.get("profile")
        and applies(q, data if isinstance(data, dict) else {}, profile)
    ]
    if key == "processors":
        listed = bool(profile.get("processors"))
        qs = [q for q in qs if q.get("section") != "vendor_terms" or (listed != (q["id"] == "uses_vendors"))]
    missing = []
    for q in qs:
        src = (extra or {}) if q.get("section") == "vendor_terms" else (data if isinstance(data, dict) else {})
        v = src.get(q["id"])
        if q["kind"] in ("yn", "select") and (v or q.get("default")) not in (q.get("options") or YN):
            missing.append(q["id"])
    if missing or "review" in states:
        return "in_progress"
    return "done"


def faults(section: str, form, now=None, profile: dict | None = None) -> dict[str, tuple[str, str]]:
    """{field: (name of the question, what to correct)} for every text of a step. Fields of a list end with ".0", ".1", ...
    now: what is saved today; profile: all answers, to leave out a question that is not asked."""
    out: dict[str, tuple[str, str]] = {}

    def look(field, name, wrong):
        if wrong and field not in out:
            out[field] = (name, wrong)

    given = answers(section, form, True)
    for q in questions(section):
        if q["kind"] == "list":
            continue
        qid, name, sent = q["id"], q.get("short") or q["text"], lambda x: str(form.get(x) or "").strip()
        if q["kind"] == "multi":
            texts, before = given.get(qid + "_other"), (now or {}).get(qid) or []
            old = ownwords.OTHER in before and not (now or {}).get(
                qid + "_other"
            )  # chosen before a text could be given
            if texts is not None and (texts or not old):
                look(qid + "_other", name, ownwords.entries_fault(texts))
        elif q["kind"] in ("yn", "select"):
            if own_kind(q) == JUDGED:
                chosen = sent(qid) == ownwords.OTHER or (qid + "_other" in given)
                if chosen and applies(q, given, profile if profile is not None else {"organisation": {}}):
                    look(own_field(q), name, ownwords.fault(sent(own_field(q))))
                elif sent(qid) not in (q.get("options") or YN):
                    look(own_field(q), name, ownwords.text_fault(sent(own_field(q))))
            if not q.get("own_in"):
                look(qid + "_note", name, ownwords.text_fault(sent(qid + "_note")))
            look(qid + "_link", name, ownwords.link_fault(sent(qid + "_link")))
        elif q["kind"] in ("text", "email", "url"):
            look(qid, name, ownwords.text_fault(sent(qid), q.get("max", 200), strict=False))
    if section in ROWS:
        _row_faults(section, form, look)
    return out


ROWS = {  # the lists: each column with its words and its longest text
    "processors": {"name": ("Name", 120), "service": ("What they do", 160), "country": ("Country", 60), "categories": ("Data they receive", 200)},
    "purposes": {"purpose": ("Purpose", 160), "notice_version": ("Notice version", 40)},
}  # fmt: skip
ROW_NAMES = {
    "contract": "Contract",
    "role": "Role",
    **{k: t[0] for k, t in VENDOR_TERMS.items()},
    "optional": "Optional",
}


def _row_faults(section: str, form, look):
    texts = ROWS[section]
    first = next(iter(texts))
    cell = lambda k, i: str(x[i] or "").strip() if i < len(x := _all_of(form, k)) else ""
    for i in range(len(_all_of(form, first))):
        if not cell(first, i):
            continue
        title = f"{'Vendor' if section == 'processors' else 'Purpose'} {i + 1}"
        for k, (words, size) in texts.items():
            look(f"{k}.{i}", f"{title}, {words}", ownwords.text_fault(cell(k, i), size, strict=False))
        for k in [k for k, kind in ROW_KINDS.items() if (section == "processors") == (k != "optional")]:
            name = f"{title}, {ROW_NAMES[k]}"
            if ROW_KINDS[k] == JUDGED and (cell(k, i) == ownwords.OTHER or (cell(k + "_other", i) and not cell(k, i))):
                look(f"{k}_other.{i}", name, ownwords.fault(cell(k + "_other", i)))
        for k in ("contract",) if section == "processors" else ("optional",):
            look(f"{k}_note.{i}", f"{title}, note", ownwords.text_fault(cell(k + "_note", i)))
            look(f"{k}_link.{i}", f"{title}, link", ownwords.link_fault(cell(k + "_link", i)))


def problems(section: str, form, now=None, profile: dict | None = None) -> list[str]:
    """What must be corrected before a step is saved, in plain words. Empty when it can be saved."""
    out = [f"{name}: {wrong}" for name, wrong in faults(section, form, now, profile).values()]
    if section == "contacts":
        given = _clean(form.get("response_days"), 10)
        if given and not (given.isdigit() and 1 <= int(given) <= MAX_REPLY_DAYS):
            out.append(
                f"Write the reply time as a number of days from 1 to {MAX_REPLY_DAYS}. Rule 14(3) allows at most {MAX_REPLY_DAYS}."
            )
    if section == "purposes":
        versions = form.getlist("notice_version") if hasattr(form, "getlist") else form.get("notice_version", [])
        for v in dict.fromkeys(_clean(x, 40) for x in versions):
            if v and is_nothing(v):
                out.append(f"'{v}' is not a notice version. Write the version people saw, or leave it empty.")
    return out


def upgraded(profile: dict) -> dict:
    """The profile with earlier answers in today's form. The way a parent is checked was free text before: the words are
    kept as the note, and one of the ways of Rule 10(1) still has to be chosen. Facts about the organisation come from its
    profile and from nowhere else."""
    from . import org_profile

    profile = org_profile.into(profile)
    if sectors_of(profile) != ((profile.get("organisation") or {}).get("sectors") or []):
        profile = {**profile, "organisation": {**profile["organisation"], "sectors": sectors_of(profile)}}
    kids = profile.get("children") or {}
    if not kids.get("method") or kids["method"] in PARENT_WAYS:
        return profile
    return {**profile, "children": {**kids, "method": "", "method_note": kids.get("method_note") or kids["method"]}}


def _clean(v, n=200):
    return str(v or "").strip()[:n]


def normalise(section: str, form, draft: bool = False, custom=()) -> object:
    """Form fields to a stored section. Only labels and contacts: never personal data about customers. custom: the data
    types that were added."""
    if section in ("organisation", "notice", "consent", "rights", "security", "retention", "vendor_terms"):
        return answers(section, form, draft)
    if section == "protection":  # only stricter choices are kept: the default can never be loosened
        given = answers(section, form)
        for q in own_rows(custom):
            v = _clean(form.get(q["id"]), 10)
            given[q["id"]] = v if v in q["options"] and v != q["default"] else ""
        note = {k: v for k, v in given.items() if k in ("stricter_note", "stricter_link")}
        kept = {k: v for k, v in given.items() if v and given["stricter"] == "Yes"}
        return {**kept, "stricter": given["stricter"], **note}
    core = _normalise_core(section, form, draft)
    if isinstance(core, dict):  # the earlier fields keep their own parsing; the questionnaire adds its answers
        return {**answers(section, form, draft), **core}
    return core


def _normalise_core(section: str, form, draft: bool = False) -> object:
    get = form.get
    if section == "processors":
        names = form.getlist("name") if hasattr(form, "getlist") else form.get("name", [])
        rows = []
        for i, name in enumerate(names):
            if not _clean(name):
                continue
            pick = lambda k, d="": (
                (form.getlist(k) if hasattr(form, "getlist") else form.get(k, []))[i]
                if i < len(form.getlist(k) if hasattr(form, "getlist") else form.get(k, []))
                else d
            )
            contract = _clean(pick("contract"), 40)
            row = {
                "name": _clean(name, 120),
                "service": _clean(pick("service"), 160),
                "country": _clean(pick("country"), 60),
                "contract": contract if contract in CONTRACT else "No contract",
                "expires": _clean(pick("expires"), 10),
                "categories": _clean(pick("categories"), 200),
                "role": role if (role := _clean(pick("role"), 10)) in VENDOR_ROLES else "",
                **{t: v if (v := _clean(pick(t), 10)) in ("Yes", "No") else "" for t in VENDOR_TERMS},
            }
            for k in ("contract", "role", *VENDOR_TERMS):
                _add_own(row, k, _clean(pick(k), 40), pick(k + "_other"), draft)
            _add_note(row, {"id": "contract"}, pick)
            rows.append(row)
        return rows[:100]
    if section == "purposes":
        names = form.getlist("purpose") if hasattr(form, "getlist") else form.get("purpose", [])
        out = []
        for i, p in enumerate(names):
            if not _clean(p):
                continue
            nv = form.getlist("notice_version") if hasattr(form, "getlist") else form.get("notice_version", [])
            opt = form.getlist("optional") if hasattr(form, "getlist") else form.get("optional", [])
            row = {
                "purpose": _clean(p, 160),
                "notice_version": _clean(nv[i] if i < len(nv) else "", 40),
                "optional": (opt[i] if i < len(opt) else "") in ("Yes", "yes", "on", "1"),
            }
            _add_note(row, {"id": "optional"}, lambda k, i=i: x[i] if i < len(x := _all_of(form, k)) else "")
            out.append(row)
        return out[:50]
    if section == "contacts":
        days = _clean(get("response_days"), 4)
        return {
            "dpo_name": _clean(get("dpo_name"), 120),
            "dpo_email": _clean(get("dpo_email"), 120),
            "grievance_email": _clean(get("grievance_email"), 120),
            "grievance_url": _clean(get("grievance_url"), 200),
            "response_days": int(days) if days.isdigit() else None,
        }
    if section == "breach":
        hours = _clean(get("board_report_hours"), 4)
        return {
            "owner": _clean(get("owner"), 120),
            "board_report_hours": int(hours) if hours.isdigit() else None,
            "plan": _clean(get("plan"), 200),
            "tested": _clean(get("tested"), 10),
        }
    if section == "children":
        v = _clean(get("processes_children"), 10)
        return {"processes_children": v if v in YESNO else ""}
    if section == "sdf":
        v = _clean(get("status"), 10)
        return {"status": v if v in YESNO else "", "notified_on": _clean(get("notified_on"), 10)}
    raise ValueError(section)


class Unanswered(str):
    """The questions of one check without an answer, in one line. names: each of them, for the list of issues."""

    names: tuple

    def __new__(cls, names):
        out = super().__new__(cls, f"Not answered or not sure: {', '.join(names)}")
        out.names = tuple(names)
        return out


def checks(profile: dict, today=None) -> list[dict]:
    """The declared policy against the law, in the shape of points.control items.

    An answer is what the organisation says. It can show a problem ("No"), but it never proves that something is done, so
    a check whose answers are all good is "Needs Review" with item["stated"] and "Stated, not proven" first. A blank or
    "Not sure" stays open. "Not Applicable" needs an explicit answer."""
    from datetime import date

    from . import points

    today, profile = today or date.today(), upgraded(profile)
    out = []

    def item(rid, outcome, evidence, stated=False, own=(), wrong=0):
        c = CHECKS[rid]
        it = points.control(
            rid,
            "register",
            outcome,
            c["severity"],
            title=c["title"],
            issue=c["issue"],
            ref=c["ref"],
            remediation=c["remediation"],
            reason=c["reason"],
            evidence=[*evidence, *own],
        )
        it["key"], it["count"], it["decision"], it["policy"] = f"policy:{rid}", 0, None, True
        if stated:
            it["stated"] = True
        if own:
            it["explained"] = len(own)
        if wrong:
            it["wrong"] = wrong
        return it

    def judge(rid, wrong=(), open_=(), good=(), own=()):
        """Failed with what is wrong, else Needs Review with what is open, else stated. own: answers in the person's own
        words. They are open, whatever they say: they neither pass nor fail a check."""
        if wrong:
            out.append(item(rid, "Failed", [*wrong, *open_], own=own, wrong=len(wrong)))
        elif open_ or own:
            out.append(item(rid, "Needs Review", list(open_), own=own))
        else:
            out.append(item(rid, "Needs Review", [STATED, *good], stated=True))

    def unsure(section, data):
        qs = [q for q in questions(section) if q["kind"] == "yn" and not q.get("extra")]
        away = data.get("elsewhere") or ()  # a scan or another record says it (topics.py), so nobody has to answer
        return [
            q["short"]
            for q in qs
            if data.get(q["id"]) not in ("Yes", "No") and not explained(q, data) and q["id"] not in away
        ]

    def in_own_words(section, data):
        qs = [q for q in questions(section) if q["kind"] == "yn" and not q.get("extra")]
        return [_own_words(q["short"], text) for q in qs if (text := explained(q, data))]

    def refused(section, data):
        qs = [q for q in questions(section) if q["kind"] == "yn" and not q.get("extra")]
        return [f"No: {q['short']}" for q in qs if data.get(q["id"]) == "No"]

    left = lambda names: [Unanswered(names)] if names else []

    contacts = profile.get("contacts") or {}
    days = contacts.get("response_days")
    if days is None:
        judge("POL-001", open_=["No complaint response time declared"])
    elif days < 1:
        judge("POL-001", open_=[f"{days} days is not a reply time"])
    else:
        said = f"Complaints answered within {days} days (limit {MAX_REPLY_DAYS})"
        judge("POL-001", wrong=[said] if days > MAX_REPLY_DAYS else (), good=[said])

    if not contacts:
        judge("POL-002", open_=["No privacy contact declared"])
    else:
        # s.8(9) and Rule 9 ask for contact information. A name alone is a question, not a failure: the e-mail address
        # for complaints may reach the same person.
        name_only = is_nothing(contacts.get("dpo_email")) and not is_nothing(contacts.get("dpo_name"))
        has_contact = name_only or not is_nothing(contacts.get("dpo_email"))
        has_route = not (is_nothing(contacts.get("grievance_email")) and is_nothing(contacts.get("grievance_url")))
        missing = ([] if has_contact else ["Privacy contact: missing"]) + (
            [] if has_route else ["Complaint route: missing"]
        )
        judge(
            "POL-002",
            wrong=missing + refused("contacts", contacts),
            open_=(["Privacy contact: only a name. Add the e-mail address"] if name_only else [])
            + left(unsure("contacts", contacts)),
            good=["Privacy contact: declared · complaint route: declared"],
            own=in_own_words("contacts", contacts),
        )

    breach = profile.get("breach") or {}
    if not breach or not any(v not in (None, "", []) for v in breach.values()):
        judge("POL-003", open_=["No breach plan declared"])
    else:
        hours = breach.get("board_report_hours")
        wrong = []
        if hours is not None and hours > 72:
            wrong.append(f"Detailed Board report within {hours} hours (limit 72)")
        known = hours or "board_report_hours" in (breach.get("elsewhere") or ())
        open_ = [] if known else ["No time given for the detailed Board report (limit 72 hours)"]
        if is_nothing(breach.get("owner")):  # neither s.8(6) nor Rule 7 asks for one
            open_.append("Owner: missing. The law names none, but somebody must act within the 72 hours")
        judge(
            "POL-003",
            wrong=wrong + refused("breach", breach),
            open_=open_ + left(unsure("breach", breach)),
            good=["Owner: named" + (f" · detailed Board report within {hours} hours (limit 72)" if hours else "")],
            own=in_own_words("breach", breach),
        )

    kids = profile.get("children") or {}
    if kids.get("processes_children") == "Yes":
        how = next(q for q in questions("children") if q["id"] == "method")
        own = [_own_words("How the parent is checked", text)] if (text := explained(how, kids)) else []
        if kids.get("untouched"):
            judge("POL-004", open_=["How the parent is checked: not answered yet"])
        elif parent_exempt(profile) and kids.get("method") not in PARENT_CHECK:
            judge("POL-004", open_=[parent_exempt(profile)["text"]], own=own)
        elif kids.get("method") in PARENT_CHECK:
            judge("POL-004", good=[f"The parent is checked: {PARENT_CHECK[kids['method']]}"])
        elif kids.get("method") == TOLD:
            ask = "say who issued these details. The cases in Rule 10 name a body that the law or the Government trusts with them"
            judge("POL-004", open_=[f"{PARENT_WAYS[TOLD]}: {ask}"])
        else:
            choose = "Choose how the parent is checked: Rule 10(1) names three ways"
            judge("POL-004", wrong=[] if own else ["No verification method declared"], open_=[choose], own=own)
    elif kids.get("processes_children") == "No":
        out.append(item("POL-004", "Not Applicable", ["You declared that you do not process children's data"]))
    else:
        judge("POL-004", open_=["Children's data: not declared"])

    procs, uses = profile.get("processors") or [], (profile.get("vendor_terms") or {}).get("uses_vendors")
    if not procs and uses == "No":
        out.append(item("POL-005", "Not Applicable", ["You declared that no vendor processes personal data for you"]))
    elif not procs:
        judge(
            "POL-005", open_=["Vendors: none listed" if uses == "Yes" else "Vendors: not declared whether you use any"]
        )
    else:
        wrong, open_, own = [], [], []
        for p in procs:
            ends = read_date(p.get("expires"))
            own += _vendor_words(p, "role", *(() if p.get("role") == "own" else ("contract",)))
            if p.get("role") == "own":  # another Data Fiduciary, not a processor: s.8(2) is not about it
                open_.append(
                    f"{p['name']} decides about the data itself: name the purpose and the consent or other basis for sharing it, "
                    "and list it when a person asks who received their data (s.11(1)(b))"
                )
            elif row_explained(p, "contract"):
                continue
            elif p.get("contract") != "Signed":
                wrong.append(f"{p['name']}: {p.get('contract') or 'No contract'}")
            elif ends and ends < today:
                wrong.append(f"{p['name']}: contract expired {p['expires']}")
            elif not ends and not is_nothing(p.get("expires")):
                open_.append(f"{p['name']}: the end date '{p['expires']}' could not be read")
        good = [f"{len(procs)} vendor{'s' if len(procs) != 1 else ''}, all with signed contracts"]
        judge("POL-005", wrong, open_, good, own)

    purposes = profile.get("purposes") or []
    if not purposes:
        judge("POL-006", open_=["No purposes listed"])
    else:
        judge(
            "POL-006",
            # s.6(10) asks for proof that a notice was given; a version is the usual way. Open for a lawyer: another proof
            wrong=[f"{p['purpose']}: no notice version" for p in purposes if is_nothing(p.get("notice_version"))],
            good=[f"{len(purposes)} purposes, each tied to a notice version"],
        )

    sdf = (profile.get("sdf") or {}).get("status")  # this check only asks whether the status is declared
    out.append(
        item(
            "POL-007",
            "Passed" if sdf in ("Yes", "No") else "Needs Review",
            [f"Significant Data Fiduciary: {sdf or 'not declared'}"],
        )
    )
    for rid, section in ANSWER_CHECKS.items():
        reason = _not_applicable(rid, profile)
        if reason:
            out.append(item(rid, "Not Applicable", [reason]))
            continue
        judge(rid, *_answers_of(rid, section, profile))
    return out


# which answers belong to a check that has no step of its own
TOPICS = {
    "POL-001": ("contacts", "response_days"),
    "POL-002": ("contacts", ""),
    "POL-003": ("breach", ""),
    "POL-004": ("children", "processes_children"),
    "POL-005": ("processors", ""),
    "POL-006": ("purposes", ""),
    "POL-007": ("sdf", "status"),
}


def topic_started(rid: str, profile: dict) -> bool:
    """Whether anything was answered about the topic of a check. Without an answer it is an open step, and no issue."""
    if rid in ANSWER_CHECKS:
        given = upgraded(profile).get(ANSWER_CHECKS[rid]) or {}
        asked = [q for q in questions(ANSWER_CHECKS[rid]) if q["kind"] == "yn" and not q.get("extra")]
        return any(given.get(q["id"]) in ("Yes", "No") or explained(q, given) for q in asked)
    section, field = TOPICS[rid]
    given = upgraded(profile).get(section)
    if rid == "POL-005" and not given:
        return (profile.get("vendor_terms") or {}).get("uses_vendors") == "Yes"
    if rid == "POL-004" and (given or {}).get("untouched"):
        return False
    if field:
        return (given or {}).get(field) not in (None, "")
    return any(v not in (None, "", []) for v in given.values()) if isinstance(given, dict) else bool(given)


def row_explained(row: dict, field: str) -> str:
    """The person's own words in a list of vendors, in place of a fixed answer, or ""."""
    text = str(row.get(field + "_other") or "").strip()
    return "" if row.get(field) or ROW_KINDS[field] != JUDGED or is_nothing(text) else text


def _vendor_words(p: dict, *fields) -> list[str]:
    return [_own_words(f"{p['name']}, {ROW_NAMES[f]}", text) for f in fields if (text := row_explained(p, f))]


def exemption(profile: dict) -> dict:
    """The exemption for children's data that a clinic or a school says it relies on (Rule 12, Fourth Schedule), in the
    words of its sector file. It is never proof that the limits are kept."""
    kids = profile.get("children") or {}
    for key in sectors_of(profile):
        given = _sectors().get(key, {}).get("exemption") or {}
        if given and kids.get(given["question"]) == "Yes":
            return given
    if not kids.get("by_purpose"):
        return {}
    used = "; ".join(x[:1].lower() + x[1:] for x in kids["by_purpose"])
    return {
        "text": f"An activity relies on an exemption by purpose (Rule 12(2), Fourth Schedule, Part B): {used}. It covers this "
        "activity only, as far as the purpose needs it. A lawyer should confirm the limits",
        "tracking": f"children are tracked, and an activity relies on an exemption by purpose ({used}): it covers this "
        "activity only, and advertising to a child is never one of these purposes",
        "by_purpose": True,
    }


def parent_exempt(profile: dict) -> dict:
    """The exemption when it covers every activity with children. Another activity still needs the consent of the parent."""
    given = exemption(profile)
    return {} if given.get("by_purpose") and (profile.get("children") or {}).get("not_exempt") else given


def advice(profile: dict, today=None) -> dict[str, list[str]]:
    """{step: what to improve}, from the questions beyond the letter of the DPDP Act. Advice, never a result."""
    from datetime import date, timedelta

    today, out = today or date.today(), {}
    for step in STEPS:
        for q in step["questions"]:
            data = profile.get(q.get("section") or step["key"])
            if not isinstance(data, dict):
                continue
            given = data.get(q["id"])
            if not q.get("extra") or not isinstance(given, str) or not given or not applies(q, data, profile):
                continue
            said = (q.get("advice") or {}).get(given, "")
            when = read_date(given) if q.get("stale") else None
            if when and when > today:
                said = f"The date of the last {q['stale']} is in the future. Write the day it took place."
            elif when and when < today - timedelta(days=366):
                said = f"The last {q['stale']} was more than 12 months ago."
            if said:
                out.setdefault(step["key"], []).append(said)
    return out


def no_vendor(profile: dict) -> bool:
    return not profile.get("processors") and (profile.get("vendor_terms") or {}).get("uses_vendors") == "No"


def goes_abroad(profile: dict) -> bool:
    """The profile says that data is stored or opened abroad, or that nobody knows. Section 16 is about the country, not about
    vendors: an own server or a company of the same group counts too."""
    return ((profile.get("profile") or {}).get("abroad") or "no") != "no"


def _not_applicable(rid: str, profile: dict) -> str:
    """Why a check does not apply, only ever from an explicit "No"."""
    kids = profile.get("children") or {}
    if rid == "POL-013" and kids.get("processes_children") == "No" and kids.get("disability") == "No":
        return "You declared no children's data and no guardians"
    if rid == "POL-014" and no_vendor(profile) and not goes_abroad(profile):
        return "You declared that no vendor processes personal data for you"
    if rid == "POL-015" and (profile.get("sdf") or {}).get("status") == "No":
        return "You declared that you are not a Significant Data Fiduciary"
    return ""


def _answers_of(rid: str, section: str, profile: dict) -> tuple[list, list, list, list]:
    """(wrong, open, good, in own words) from the yes/no answers of one step. A question whose own condition is still
    unanswered is open too: "Not sure" about the Third Schedule leaves the 48-hour warning open."""
    data, org = profile.get(section) or {}, profile.get("organisation") or {}
    procs = profile.get("processors") or []
    wrong, open_, good, look, own = [], [], [], [], []
    for q in questions(section):
        if q["kind"] != "yn" or q.get("info") or (q.get("tag") and q.get("extra")):
            continue
        text = explained(q, data)
        if q["id"] in (data.get("elsewhere") or ()) and data.get(q["id"]) not in ("Yes", "No") and not text:
            continue  # a scan or another record says it
        if q.get("extra") and (not applies(q, data, profile) or (q.get("soft") and not data.get(q["id"]) and not text)):
            continue  # asked only of some, or added later: silence says nothing here
        if q.get("extra") and text:
            own.append(_own_words(q["short"], text))
            continue
        if q.get("soft") and data.get(q["id"]) != "Yes":
            look.append(q["soft"])
            continue
        if q["id"] == "no_tracking" and data.get("no_tracking") == "No" and exemption(profile):
            look.append(exemption(profile)["tracking"])
            continue
        if q["id"] in ("contract_safeguards", "uses_vendors") and no_vendor(profile):
            continue  # there is no contract to look at
        if q.get("abroad") and procs and all(in_india(p.get("country")) for p in procs) and not goes_abroad(profile):
            continue  # nothing goes abroad
        if q["id"] == "transfers_checked":
            where = [in_india(p.get("country")) for p in procs]
            if None in where:
                open_.append(
                    "country not given for " + ", ".join(p["name"] for p in procs if in_india(p.get("country")) is None)
                )
            if False not in where and not goes_abroad(profile):
                continue
        if not applies(q, data, profile):
            key, value = q["show"]
            first = data.get(key) if key in data else org.get(key)
            if first not in ("Yes", "No"):
                open_.append(q["short"])
            continue
        if text:
            own.append(_own_words(q["short"], text))
            continue
        given = data.get(q["id"])
        if given == "No" and (why := _lifted(q["id"], profile) or q.get("no_is") or _one_year_first(q["id"], data)):
            look.append(why)
            continue
        (good if given == "Yes" else wrong if given == "No" else open_).append(q["short"])
    named = []
    for p in procs if rid == "POL-014" else ():
        if p.get("role") == "own":
            continue
        own += _vendor_words(p, *VENDOR_TERMS)
        if p.get("t_safeguards") == "No":
            named.append(f"{p['name']}: {VENDOR_TERMS['t_safeguards'][1]}")
        # the Act binds you to tell of a breach and to have data erased; it does not say the contract must repeat it
        look += [f"{p['name']}: {VENDOR_TERMS[t][1]}" for t in ("t_breach", "t_erase", "t_year") if p.get(t) == "No"]
    return (
        [f"No: {x}" for x in wrong] + named,
        ([Unanswered(dict.fromkeys(open_))] if open_ else []) + [f"Please look: {x}" for x in look],
        [f"All {len(good)} answered Yes"],
        own,
    )


# Section 17 lifts single duties for some organisations. Their "No" is then a question for a lawyer, never a failure.
_LIFTED = {
    "State": (
        ("erase_when_done", "processors_erase", "erase_after_minimum", "correction_erasure"),
        "section 17(4) lifts the duty to erase (s.8(7), s.12(3)) for processing by the State. A lawyer should confirm it",
    ),
    "Notified": (
        ("before_consent", "standalone", "itemised", "withdraw_link", "rights_link", "board", "languages", "earlier_consent",
         "accuracy", "erase_when_done", "processors_erase", "erase_after_minimum", "access"),
        "section 17(3) lifts this duty (s.5, 8(3), 8(7), 10, 11) for those the Government notifies. A lawyer should confirm it",
    ),
}  # fmt: skip


def _lifted(question: str, profile: dict) -> str:
    """Why section 17 may excuse a "No", for a Government body or a notified start-up; "" for everybody else."""
    ids, why = _LIFTED.get((profile.get("organisation") or {}).get("special_class"), ((), ""))
    return why if question in ids else ""


def _one_year_first(question: str, data: dict) -> str:
    """Rule 8(3) wants data and logs kept for a year. Who erases after that year does not fail for keeping them till then."""
    if question == "erase_when_done" and data.get("keep_logs") == data.get("erase_after_minimum") == "Yes":
        return "the data is kept for one year and then erased, as Rule 8(3) asks. A lawyer should confirm how this fits s.8(7)"
    return ""


def processor_names(profile: dict) -> list[str]:
    """Names of the processors declared in the DPDP questionnaire."""
    return [p["name"] for p in profile.get("processors") or [] if p.get("name")]


def transfers(profile: dict) -> list[dict]:
    """Processors outside India (s.16, Rule 15). No country is restricted yet; listed so it can be monitored."""
    return [p for p in profile.get("processors") or [] if in_india(p.get("country")) is False]
