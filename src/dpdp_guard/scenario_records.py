"""The records of the two demo scenarios (scenarios.py), in the form in which the app keeps them: activities, vendors, one
notice, the organisation profile and the facts of five policies.

They tell the same story as the older form of the scenarios: "positive" is a well-protected organisation. "negative" has no way
to name another person, does not stop when consent is taken back, deletes nothing, has a vendor without a contract, answers a
complaint after 120 days, and has personal data in its database that no activity names.

Every day is counted from today. The names of the vendors are invented. Only types of data, names and days stand here, never a
value of a person."""

from __future__ import annotations

import socket
from typing import Any
from urllib.parse import urlsplit

from . import activities, activity_form, demo_company, register, topics
from .demo_company import NO, ago

CONSENT, USE, LAW = register.BASES[:3]
NOTICE = "Privacy notice for the learners of the scenario"
# the steps of the older questionnaire that these records answer instead
OLDER = ("contacts", "breach", "processors", "purposes", "notice", "consent", "rights", "security", "retention", "vendor_terms", "protection")  # fmt: skip


# ---------------------------------------------------------------- vendors
def company_vendors(kind: str) -> dict[str, dict]:
    """{short name: vendor}"""
    good = kind == "positive"
    terms = ("clause 5", "clause 7", "clause 9", "clause 10")
    blank = {"role": "handles", "country": "India", "contract": "none", "signed_on": "", "ends_on": "", "terms": {}}
    vendor = lambda name, does, gets, **more: {
        **blank, "name": name, "does": does, "gets": gets, "contact": "", "words": {}, **more
    }  # fmt: skip
    signed = demo_company._signed
    mail = signed(280, 270, *terms)
    if not good:  # somebody read the contract: it asks for no safeguards, and says nothing about deleting
        mail["terms"] = {"safeguards": {"said": "no", "page": ""}, "breach": {"said": "yes", "page": "clause 4"}}
    out = {
        "hosting": vendor("Taravi Cloud", "Hosting and backups", ["NAME", "EMAIL"], contact="privacy@taravi.example", **signed(310, 450, *terms)),
        "mail": vendor("Lekhani Mail", "Sends our e-mails", ["EMAIL"], contact="privacy@lekhani.example", **mail),
        "sms": vendor("Dhvani SMS", "Sends the sign-in codes", ["PHONE"], contact="privacy@dhvani.example", **signed(190, 540, *terms)),
    }  # fmt: skip
    if good:
        out["payments"] = vendor("Ankura Pay", "Takes card payments and keeps the number, we keep a token", ["CARD", "BANK"],
                                 contact="privacy@ankura.example", **signed(220, 760, *terms))  # fmt: skip
    else:
        out["helpdesk"] = vendor("Prashna Helpdesk", "Keeps the support tickets", ["NAME", "EMAIL", "PHONE"], country="United States")  # fmt: skip
    return out


# ---------------------------------------------------------------- activities
def company_activities(kind: str, ids: dict[str, str], notice: str, system: str, owner: str) -> list[dict]:
    """ids: {short name of a vendor: its ID}. system: the ID of the database of the scenario."""
    good = kind == "positive"
    consent = {"basis": CONSENT, "notice": notice, "agree_at": "Sign-up form"}
    if good:  # the other one leaves it open: nobody can say where people take consent back
        consent["withdraw_at"] = "Privacy settings in the account"
    law = {"basis": LAW, "clause": "7(d)"}

    def act(name: str, purpose: str, data: dict[str, str], where: str, vendors: tuple = (), **how) -> dict:
        kinds = [activity_form.item(c, why=why, collected_at=where) for c, why in data.items()]
        gets = [{"id": ids[v], "gets": [c for c in data if c in company_vendors(kind)[v]["gets"]]} for v in vendors]
        return activity_form.empty(
            name=name, purpose=purpose, people=["customers"], data=kinds, keep=activities.period("3 years after the last course"),
            vendors=gets, nobody=not gets, systems=[system] if system else [], owner_id=owner, decides="no", **how,
        )  # fmt: skip

    form, check = "Sign-up form", "Identity check"
    asked = ("hosting",) if good else ("hosting", "helpdesk")
    out = [
        act("Learner accounts", "Learner account and certificates", {"NAME": ""}, form, asked, **consent),
        act("Course updates", "Course updates and sign-in", {"EMAIL": ""}, form, (*asked, "mail"), **consent),
    ]
    if good:
        return [
            *out,
            act("Sign-in codes", "Sign-in codes, the number is stored as a hash", {"PHONE": ""}, form, ("sms",), **consent),
            act("Training centre", "To find the nearest training centre, only the city is kept", {"ADDRESS": ""}, form, **consent),
            act("Identity check", "To check who the learner is", {"AADHAAR": "Only the reference key of the vault is kept"}, check, **law),
            act("Course fees", "To take the fee and to pay it back", {"CARD": "Only the token of the payment service is kept", "BANK": "Only a token is kept, to pay back a fee"},
                "Checkout", ("payments",), **consent),
            act("Fee receipts", "Receipts for the tax office", {"PAN": "Only a token is kept"}, check, **law),
        ]  # fmt: skip
    return [
        *out,
        act("Sign-in codes", "Sign-in codes and reminders", {"PHONE": ""}, form, ("sms", "helpdesk"), **consent),
        act("Training centre", "To find the nearest training centre", {"ADDRESS": ""}, form, **consent),
        act(
            "Eligibility", "To see who may take a course", {"DOB": "Some courses are only for adults"}, form, **consent
        ),
        # the notice says nothing about it. Aadhaar, PAN, bank account, UPI, payment card and child data are in the database,
        # and no activity names them: a scan shows them (REG-001)
        act("Partner offers", "Offers of our partners", {"EMAIL": ""}, form, ("mail",), **consent | {"notice": ""}),
    ]


# ---------------------------------------------------------------- the notice
SHORT = """{name}
The school uses your name, e-mail address, mobile number, address and date of birth to open your account, to send you sign-in codes and course
updates, and to check who may take a course.

Taking your consent back
You can withdraw your consent at any time by writing to privacy@academy.example. We ask for a signed letter with a copy of your notice.

Your rights
You can ask for a copy of your personal data, and you can have it corrected, completed, updated or erased. Write to dpo@academy.example.

Complaints
Write to our grievance officer at grievance@academy.example. We answer a complaint within 120 days. If you
are not satisfied with our answer, you may complain to the Data Protection Board of India at https://www.dpb.gov.in.

Questions
The Data Protection Officer answers your questions: dpo@academy.example.
"""


def company_notices(kind: str, link: str = "") -> list[tuple[dict, tuple[str, str, bytes]]]:
    """[(the notice, its file)]. link: where the notice of "positive" is published, when the demo website runs."""
    if kind == "positive":
        body = {"version": "Version 4", "valid_from": ago(45), "link": link, "earlier": "sent", "earlier_on": ago(44)}
        text = demo_company.notice_text("after")
    else:  # only a file, in one language, and the people who agreed before the Act did not get it yet
        body = {"version": "Version 2", "valid_from": ago(700), "link": "", "earlier": "open", "earlier_on": ""}
        text = SHORT.format(name=NOTICE).encode()
    return [({"name": NOTICE, "answers": {}} | body, ("privacy-notice.txt", "text/plain", text))]


def notice_page() -> str:
    """The page of the repaired demo website, when it is served here now. Otherwise "", and the file is read."""
    from . import demo

    at = urlsplit(link := demo.notice_link())
    try:
        socket.create_connection((at.hostname, at.port), timeout=0.5).close()
    except OSError:
        return ""
    return link


# ---------------------------------------------------------------- the profile and the policies
def company_profile(kind: str) -> dict:
    no = dict.fromkeys(("body", "benefits", "is_manager", "manager", "exempt"), "no")
    about = {"name": "Vidya Online Academy", "sectors": ["education"], "people": ["customers", "employees"], "users": "under_50_lakh",
             "users_on": ago(35)}  # fmt: skip
    if kind == "positive":
        return {**about, **no, "sdf": "no", "abroad": "no"}
    # this organisation does not know whether the Government has named it
    return {**about, **no, "sdf": "unsure", "abroad": "yes", "countries": "United States"}


def company_policies(kind: str, systems: list[str]) -> dict[str, dict]:
    """The facts of each policy. systems: the IDs of all systems of the organisation."""
    v = lambda value, **more: {"v": value, **more}
    good = kind == "positive"
    contact: dict[str, Any] = {
        "contact_name": v("Priya Menon"), "contact_email": v("dpo@academy.example"), "complaint_email": v("grievance@academy.example"),
        "complaint_page": v("https://academy.example/grievance"), "published_at": v("https://academy.example/privacy"),
        "id_check": v("A code to the registered e-mail address or phone"),
    }  # fmt: skip
    security: dict[str, Any] = {
        "access_checked": v(ago(40)), "trained_on": v(ago(90)), "backup_tested": v(ago(50)), "government": v("Head of Legal"),
        "secret": v("Head of Legal"), "board_letters": v("Priya Menon"), "sector_rule": {"pick": "none"},
    }  # fmt: skip
    if good:
        return {
            "requests": contact | {"reply_days": v(30), "published": v(["contact", "means", "days"]), "in_replies": v(["yes"]),
                                   "see": v("product"), "correct": v("product"), "nominate": v("product")},
            "consent": {"proof_in": v(systems[0] if systems else "The learner database"), "stop_days": v(1), "stop_who": v("Learner support"),
                        "outside_at": v("Pictures of the app, version 5"), "outside_shows": v(["clear", "back", "contact", "rights"])},
            "security": security | {"logs_months": v(12), "second_step": v("everywhere"), "security_document": v("Information security policy, version 5"),
                                    "devices": v("no"), "orders_who": v("Head of Legal")},
            "breach": {"leads": v("Head of Security"), "tells_board": v("Priya Menon"), "tells_people": v("Learner support"), "tells_cert": v("Head of Security"),
                       "plan": v("Breach response plan, version 3"), "plan_tested": v(ago(80))},
            "deleting": {"deletes": v({s: {"how": "auto", "on": ago(20)} for s in systems}), "backups_days": v(30)},
        }  # fmt: skip
    return {
        "requests": contact | {"reply_days": v(120), "published": v(["contact", "means"]), "see": v("hand", who="Learner support"),
                               "correct": v("hand", who="Learner support"), "nominate": dict(NO)},
        # the app asks by a clear action, but taking consent back is harder than giving it
        "consent": {"stop_days": dict(NO), "outside_at": v("Pictures of the app, version 2"), "outside_shows": v(["clear", "contact", "rights"])},
        "security": security | {"logs_months": {"pick": "always"}, "second_step": v("no"), "security_document": v("Information security policy, version 1"),
                                "devices": v("yes"), "orders_who": dict(NO)},
        "breach": {"leads": dict(NO), "tells_board": v("Priya Menon"), "tells_people": dict(NO), "plan": dict(NO), "plan_tested": dict(NO)},
        "deleting": {"deletes": v({s: {"how": topics.NOT} for s in systems}), "backups_days": dict(NO)},
    }  # fmt: skip


# ---------------------------------------------------------------- loading
def put(
    conn, kind: str, system: str, actor: str, org_id: str, keep: tuple[set, set] = (set(), set()), link: str = ""
) -> dict:
    """Load all of it inside storage.together(), in the place of what the register and the policies hold now. What makes way
    is kept for "Remove demo data". system: the database of the scenario. keep: the steps of the older
    questionnaire, and the topics, that a person changed: they stay.
    Afterwards: demo_company.read_notices(the answer's "read", org_id)."""
    from . import demo_data, storage

    demo_data.fill(conn, [], {}, actor, org_id)  # the entries of the older register, and the demo before this one
    steps, topics_ = keep
    demo_data.clear_answers(conn, [s for s in OLDER if s not in steps], actor, org_id)
    owner = demo_company.privacy_officer(conn, org_id)
    made = lambda ids, notice: company_activities(kind, ids, notice, system, owner)
    done = demo_company.put_records(conn, company_notices(kind, link), company_vendors(kind), made, actor, org_id)
    if "profile" not in steps:
        demo_data.put_answer(conn, "profile", company_profile(kind), actor, org_id)
    if kind == "positive" and "protection" not in steps:  # this organisation never keeps a readable or hashed PAN
        demo_data.put_answer(conn, "protection", {"stricter": "Yes", "tier_PAN": "A"}, actor, org_id)
    systems = [system, *(s["id"] for s in storage.as_it_stands(conn, "sources", org_id) if s["id"] != system)]
    for topic, given in company_policies(kind, systems).items():
        if topic not in topics_ and not steps & set(topics.TOPIC[topic]["steps"]) - {"protection"}:
            demo_data.put_facts(conn, topic, given, actor, org_id)
    return done


def names() -> set[tuple[str, str]]:
    """{(kind of record, name)} of both scenarios, to see whether a record is theirs."""
    out = {("notice", NOTICE)}
    for kind in ("positive", "negative"):
        sold = company_vendors(kind)
        out |= {("vendor", v["name"]) for v in sold.values()}
        out |= {("activity", a["name"]) for a in company_activities(kind, dict.fromkeys(sold, ""), "", "", "")}
    return out
