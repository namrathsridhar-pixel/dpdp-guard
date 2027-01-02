"""The records of the demo company: what "Vidya Online Academy", a made-up school for adults, does with personal data.

Six activities with their systems, six vendors, one notice in two versions, the facts of five policies, two requests of
people and one breach exercise. Every day is counted from today, so the demo looks the same whenever it is loaded. Some
facts are open on purpose: one vendor has no contract, one activity has no period, people cannot name another person yet.

The names of the vendors are invented. Only types of data, names and days are written here, never a value of a person."""

from __future__ import annotations

import hashlib
import html
import re
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from . import activities, activity_form, dates, demo, demo_data, notices, register, storage, topics, vendors

CONSENT, USE, _, EMPLOYMENT = register.BASES[:4]
NOTICE = "Privacy notice for learners"
NO = {"pick": topics.NOT}
DAY = 86400
# the systems by their place in demo.SEEDED
SITES, CODE, FILE, SERVER = (0, 1), (2, 3), (4,), (5,)


def ago(days: int) -> str:
    """The day so many days before today. A day to come is a number below zero."""
    return (date.today() - timedelta(days=days)).isoformat()


# ---------------------------------------------------------------- vendors
def _signed(since: int, ends_in: int, *terms: str) -> dict:
    """A signed contract. terms: what it asks for, each with its clause."""
    pages = dict(zip(("safeguards", "breach", "erase", "year"), terms, strict=False))
    said = {t: {"said": "yes", "page": p} for t, p in pages.items()}
    return {"contract": "signed", "signed_on": ago(since), "ends_on": ago(-ends_in), "terms": said}


def company_vendors() -> dict[str, dict]:
    """{short name: vendor}. One contract ends in 20 days, one is not there at all."""
    works = {"role": "handles", "country": "India", "contract": "none", "signed_on": "", "ends_on": "", "terms": {}}
    vendor = lambda name, does, gets, **more: {
        **works, "name": name, "does": does, "gets": gets, "contact": "", "words": {}, **more
    }  # fmt: skip
    return {
        "hosting": vendor("Nimbora Hosting", "Runs our servers and backups", ["NAME", "EMAIL", "PHONE", "ISSUED_ID"],
                          contact="support@nimbora.example", **_signed(400, 695, "clause 7", "clause 9", "clause 11", "clause 12")),
        "mail": vendor("Dakvani Mail", "Sends our e-mails", ["NAME", "EMAIL"], country="Ireland",
                       contact="privacy@dakvani.example", **_signed(345, 20, "clause 5", "clause 6", "clause 8")),
        "sms": vendor("Sandeva SMS", "Sends text messages", ["PHONE"],
                      contact="help@sandeva.example", **_signed(210, 520, "clause 4", "clause 6", "clause 7", "clause 7")),
        "payments": vendor("Mudravo Payments", "Takes the course fees", ["NAME", "EMAIL", "CARD", "UPI"],
                           contact="privacy@mudravo.example", **_signed(300, 795, "clause 8", "clause 10", "clause 12", "clause 13")),
        "payroll": vendor("Vetano Payroll", "Pays our staff", ["NAME", "BANK", "PAN", "INCOME"],
                          contact="privacy@vetano.example", **_signed(150, 580, "clause 3", "clause 5", "clause 6", "clause 6")),
        "helpdesk": vendor("Sahayo Helpdesk", "Keeps the questions of learners", ["NAME", "EMAIL"]),
    }  # fmt: skip


# ---------------------------------------------------------------- activities
def company_activities(ids: dict[str, str], notice: str, systems: list[str], owner: str) -> list[dict]:
    """The six activities. ids: {short name of a vendor: its ID}. systems: the IDs of the six systems, "" for one that is
    not there."""
    at = lambda *groups: [systems[n] for g in groups for n in g if systems[n]]
    gets = lambda **v: [{"id": ids[k], "gets": list(types)} for k, types in v.items()]
    kinds = lambda *types, **why: [
        activity_form.item(c, why=why.get(c, ""), collected_at="Registration form" if c in _ASKED else "") for c in types
    ]  # fmt: skip
    consent = {"basis": CONSENT, "notice": notice, "withdraw_at": "Privacy settings on the website"}
    period = activities.period
    return [
        activity_form.empty(
            name="Enrol learners", purpose="To create the account and give access to the course", people=["customers"],
            data=kinds("NAME", "EMAIL", "PHONE", "ISSUED_ID", ISSUED_ID="The office that pays knows its people by this code"),
            keep=period("3 years after the last course"), agree_at="Registration form", vendors=gets(hosting=("NAME", "EMAIL", "PHONE", "ISSUED_ID")),
            systems=at(SITES, CODE, FILE), owner_id=owner, decides="no", **consent,
        ),
        activity_form.empty(
            name="Take course payments", purpose="To collect the fee and give a receipt", people=["customers"],
            data=kinds("NAME", "EMAIL", "CARD", "UPI", CARD="To pay the fee by card", UPI="To pay the fee by UPI"),
            basis=USE, clause="7(a)", keep=period("1 year after the payment"),
            longer="Companies Act 2013, section 128(5): books of account", longer_keep=period("8 years after the payment"),
            vendors=gets(payments=("NAME", "EMAIL", "CARD", "UPI")), systems=at(FILE), decides="no",
        ),
        activity_form.empty(
            name="Send course updates", purpose="To tell learners about dates, results and changes", people=["customers"],
            data=kinds("NAME", "EMAIL", "PHONE"), keep=period("3 years after the last course"), agree_at="Registration form",
            vendors=gets(mail=("NAME", "EMAIL"), sms=("PHONE",)), systems=at(CODE, FILE), decides="no", **consent,
        ),
        activity_form.empty(
            name="Answer questions", purpose="To help learners who write to us", people=["customers"], data=kinds("NAME", "EMAIL"),
            basis=USE, clause="7(a)", keep=period("1 year after the last answer"), vendors=gets(helpdesk=("NAME", "EMAIL")),
            systems=at(SITES), decides="no",
        ),
        activity_form.empty(  # nobody has said for how long
            name="Issue certificates", purpose="To prove that a learner finished the course", people=["customers"],
            data=kinds("NAME", "ISSUED_ID", ISSUED_ID="It stands on the certificate"), agree_at="Registration form",
            vendors=gets(hosting=("NAME", "ISSUED_ID")), systems=at(CODE, FILE), decides="no", **consent,
        ),
        activity_form.empty(
            name="Pay staff", purpose="To pay salaries and the contributions on them", people=["employees"],
            data=kinds("NAME", "BANK", "PAN", "INCOME", BANK="To pay the salary", PAN="For the tax on the salary", INCOME="The salary itself"),
            basis=EMPLOYMENT, clause="7(i)", keep=period("8 years after the last salary"), vendors=gets(payroll=("NAME", "BANK", "PAN", "INCOME")),
            nowhere=True, decides="no",
        ),
    ]  # fmt: skip


_ASKED = ("NAME", "EMAIL", "PHONE", "ISSUED_ID")  # what the registration form asks for


# ---------------------------------------------------------------- the notice, in two versions
def notice_text(version: str) -> bytes:
    """The words of the privacy page of the demo website ("before" or "after"), without its menus."""
    page = (Path(__file__).parent / "demo_site" / version / "privacy.html").read_text(encoding="utf-8")
    main = re.search(r"(?s)<main.*?</main>", page)
    lines = re.sub(r"</(?:h\d|p|li|div|section)>", "\n\n", re.sub(r"\s+", " ", main[0] if main else page))
    words = html.unescape(re.sub(r"<[^>]+>", "", lines))
    return ("\n\n".join(x.strip() for x in words.splitlines() if x.strip()) + "\n").encode()


def company_notices(link: str = "") -> list[tuple[dict, tuple[str, str, bytes]]]:
    """(the notice, its file) of both versions, the older one first. link: where version 2 is published."""
    notice = lambda version, since, page, **more: (
        {"name": NOTICE, "version": version, "valid_from": ago(since), "link": "", "answers": {}} | more,
        (f"privacy-notice-{version.lower().replace(' ', '-')}.txt", "text/plain", notice_text(page)),
    )
    return [
        notice("Version 1", 430, "before", earlier="nobody", earlier_on=""),
        notice("Version 2", 21, "after", earlier="sent", earlier_on=ago(20), link=link),
    ]


# ---------------------------------------------------------------- the policies
def company_profile() -> dict:
    """The organisation profile. The school teaches adults only."""
    no = dict.fromkeys(("sdf", "body", "benefits", "is_manager", "manager", "exempt"), "no")
    return {"name": demo.ORG, "sectors": ["education"], "people": ["customers", "employees"], "users": "under_50_lakh",
            "users_on": ago(35), "abroad": "yes", "countries": "Ireland", **no}  # fmt: skip


def company_policies(systems: list[str]) -> dict[str, dict]:
    """The facts of each policy. systems: as for the activities."""
    v = lambda value, **more: {"v": value, **more}
    named = lambda place: systems[place] if systems[place] else ""
    how = {
        named(2): {"how": topics.NOT},
        named(3): {"how": "auto", "on": ago(48)},
        named(4): {"how": "hand", "on": ago(26)},
        named(5): {"how": "hand", "on": ago(26)},
    }
    how.pop("", None)
    return {
        "requests": {
            "contact_name": v("Priya Menon"), "contact_email": v("dpo@academy.example"),
            "complaint_email": v("grievance@academy.example"), "reply_days": v(30),
            "published_at": v("https://academy.example/privacy"), "published": v(["contact", "means", "days"]), "in_replies": v(["yes"]),
            "see": v("hand", who="Learner support"), "correct": v("product"), "nominate": dict(NO),
            "id_check": v("A code to the registered e-mail address"),
        },
        "consent": {
            "proof_in": v(named(3) or "The Learner API"), "stop_days": v(2), "stop_who": v("Learner support"),
            "outside_at": {"pick": "none"},
        },
        "security": {
            "access_checked": v(ago(33)), "logs_months": v(6), "second_step": v("partly"), "trained_on": v(ago(140)),
            "backup_tested": v(ago(47)), "security_document": v("Information security policy, version 3"),
            "government": v("Head of Legal"), "secret": v("Head of Legal"), "board_letters": v("Priya Menon"), "devices": v("managed"),
            "orders_who": v("Head of Legal"), "sector_rule": {"pick": "none"},
        },
        "breach": {
            "leads": v("Head of Security"), "tells_board": v("Priya Menon"), "tells_people": v("Learner support"),
            "tells_cert": v("Head of Security"), "plan": v(demo.DOCUMENT[0]), "plan_tested": v(ago(EXERCISE)),
        },
        "deleting": {**({"deletes": v(how)} if how else {}), "backups_days": v(35)},
    }  # fmt: skip


# ---------------------------------------------------------------- loading
def _systems(conn, org_id: str) -> list[str]:
    """The IDs of the six systems of the demo in this organisation, "" for one that is not there."""
    rows = storage.as_it_stands(conn, "sources", org_id)
    same = lambda name, target: (r["id"] for r in rows if r["name"] == name and re.fullmatch(target, r["target"] or ""))
    return [next(same(*seeded), "") for seeded in demo.SEEDED]


def load_register(actor: str, org_id: str = "default", link: str = "") -> dict:
    """The notices, the vendors and the activities, in one save. One with the same name that is there already stays.
    link: the page with version 2 of the notice. It is opened and read, as with the button "Open and read it"."""
    with storage.together() as conn:
        systems = _systems(conn, org_id)
        who = privacy_officer(conn, org_id)
        made = lambda ids, newest: company_activities(ids, newest, systems, who)
        done = put_records(conn, company_notices(link), company_vendors(), made, actor, org_id)
        said = f"{done['added']} loaded, {done['kept']} kept"
        storage.audit_put(conn, actor, "register.demo_data", org_id, said)
    read_notices(done["read"], org_id)
    return {k: done[k] for k in ("added", "kept")}


def privacy_officer(conn, org_id: str) -> str:
    """The ID of Priya, when the people of the demo are there."""
    email = next(mail for sub, _, mail, _ in demo.PEOPLE if sub == "demo-dpo")
    who = conn.execute("SELECT id FROM users WHERE org_id=? AND email=?", (org_id, email)).fetchone()
    return who[0] if who else ""


def put_records(conn, given: list, companies: dict[str, dict], made, actor: str, org_id: str) -> dict:
    """Load records inside storage.together(), and remember them for "Remove demo data". given: the notices, each with its
    file, the older one first. companies: {short name: vendor}. made: the activities, from ({short name: ID of the vendor}, ID
    of the newest notice). "read" in the answer is for read_notices(), after the save."""
    added = kept = 0
    read = []
    remember = lambda kind, item, body: demo_data.remember(conn, kind, item, body, actor, org_id)
    newest = ""
    known = {(n["name"], n["version"]): n["id"] for n in notices._read(conn, org_id)}
    for body, file in given:
        if there := known.get((body["name"], body["version"])):
            newest, kept = there, kept + 1
            continue
        newest = notices.put(conn, body, actor, org_id, file=file)
        remember("notice", newest, next(notices.said_only(n) for n in notices._read(conn, org_id) if n["id"] == newest))
        read.append((newest, file, body["link"]))
        added += 1
    ids = {}
    known = {v["name"]: v["id"] for v in [*vendors._read(conn, org_id), *vendors._waiting(conn, org_id)]}
    for key, body in companies.items():
        if there := known.get(body["name"]):
            ids[key], kept = there, kept + 1
            continue
        ids[key] = vendors.put(conn, body, actor, org_id)
        remember(
            "vendor", ids[key], next(vendors.said_only(v) for v in vendors._read(conn, org_id) if v["id"] == ids[key])
        )
        added += 1
    names = {activities.title(a) for a in activities._read(conn, org_id)}
    for body in made(ids, newest):
        if body["name"] in names:
            kept += 1
            continue
        aid = activities.put(conn, body, actor, org_id)
        (new,) = activities._read(conn, org_id, aid)
        remember("activity", aid, activities.said_only(new))
        added += 1
    return {"added": added, "kept": kept, "read": read}


def read_notices(read: list, org_id: str) -> None:
    """The text is really read, as when a person gives the file or the link."""
    for nid, (name, media, data), page in read:
        what = notices.read_link(page) if page else {}
        if what.get("state") != "done":
            what = notices.read_file(name, data, media)
        notices.found(nid, what, org_id)


def load_policies(actor: str, org_id: str = "default", replace: bool = False) -> dict:
    """The organisation profile and the facts of each policy, in one save. Own answers stay unless replace is True."""
    added = kept = 0
    with storage.together() as conn:
        said = {r["section"] for r in storage.as_it_stands(conn, "policy_profile", org_id)}
        facts = topics._rows(conn, org_id)
        if "profile" in said and not replace:
            kept += 1
        else:
            demo_data.put_answer(conn, "profile", company_profile(), actor, org_id)
            added += 1
        for topic, given in company_policies(_systems(conn, org_id)).items():
            own = topic in facts and facts[topic]["facts"] or said & set(topics.TOPIC[topic]["steps"]) - {"protection"}
            if own and not replace:
                kept += 1
                continue
            demo_data.put_facts(conn, topic, given, actor, org_id)
            added += 1
        storage.audit_put(conn, actor, "policy.demo_data", org_id, f"{added} loaded, {kept} kept")
    return {"added": added, "kept": kept}


# ---------------------------------------------------------------- requests of people, and a breach exercise
EXERCISE = 38  # days since the breach exercise, and since the plan was tested


def company_cases() -> list[dict]:
    """[{"type", "title", "received": days ago, "steps": [(step, days after that, what was done)], ...}]"""
    return [
        {
            "type": "rights_access", "title": "A learner asks to see their data", "reference": "Request 14", "received": 24,
            "steps": [("verify", 1, "Code sent to the registered e-mail address"), ("compile", 19, "Learner app, database and e-mail service")],
        },
        {
            "type": "rights_correction", "title": "A learner asks to correct a mobile number", "reference": "Request 15", "received": 6,
            "steps": [("verify", 1, "Code sent to the registered e-mail address")],
        },
        {
            "type": "breach", "title": "Exercise: a list of learners sent to the wrong address", "reference": "Exercise, no real breach",
            "received": EXERCISE,
            "steps": [
                ("contain", 0.05, "Exercise: the address was blocked and the logs were kept"),
                ("cert_in", 0.15, "Exercise: the report was written, nothing was sent"),
                ("inform_people", 0.3, "Exercise: the message was written, nothing was sent"),
                ("intimate_board", 0.35, "Exercise: the first notice was written, nothing was sent"),
                ("report_board", 1.9, "Exercise: the report was ready 46 hours after we knew"),
            ],
        },
    ]  # fmt: skip


def load_cases(actor: str, org_id: str = "default") -> list[str]:
    """The requests and the exercise, with the days on which each step was done."""
    from .app import _case_hours, _case_types

    out = []
    for c in company_cases():
        kind = _case_types()[c["type"]]
        start = time.time() - c["received"] * DAY
        hours, own = _case_hours(kind, org_id)
        done = {step: {"by": actor, "at": start + after * DAY, "note": note} for step, after, note in c["steps"]}
        data: dict[str, Any] = {"reference": c["reference"], "milestones": done} | ({"own_days": own} if own else {})
        rec = {"type": c["type"], "title": c["title"], "opened_at": start, "aware_at": start, "due_at": start + hours * 3600, "data": data}  # fmt: skip
        cid = storage.add_case(rec, actor, org_id)
        label = {m["id"]: m["label"] for m in kind["milestones"]}
        for step, _, note in c["steps"]:
            storage.case_event(cid, actor, "step.done", f"{label[step]}: {note}")
        closed = len(done) == len(kind["milestones"])
        if closed:
            storage.case_event(cid, actor, "closed", "All required steps done")
            storage.update_case(cid, status="closed", closed_at=max(x["at"] for x in done.values()))
        when = [start, *(x["at"] for x in done.values())]
        demo_data.put_case(cid, [*when, when[-1] + 60][: len(when) + closed], actor, org_id)
        out.append(cid)
    return out


# ---------------------------------------------------------------- who repairs what
WORK: list[dict[str, Any]] = [  # an open issue: who gets it, how many days ago, and the last day (days from today)
    {"who": "demo-eng", "rule": "DB-RET-002", "system": "Academy database (reporting copy)", "given": 16, "due": -2},
    {"who": "demo-eng", "rule": "DB-RET-001", "system": "Academy database (reporting copy)", "given": 2, "due": 4},
    {"who": "demo-eng", "rule": "DB-SEC-002", "system": "Academy database (reporting copy)", "given": 2, "due": 18},
    {"who": "demo-dev", "rule": "CODE-SEC-002", "system": "Learner app", "given": 6, "due": 8},
    {"who": "demo-dev", "rule": "CODE-RET-001", "system": "Learner app", "given": 6, "due": 22},
]
REPAIRED = {"who": "demo-eng", "rule": "DB-SEC-001", "system": "Academy database (reporting copy)", "given": 19, "due": -5, "repaired": 4}  # fmt: skip


def _step(issue: dict, days: float, **note):
    """The day on which the last step of an issue was done. The audit log keeps the time at which the demo was loaded."""
    at = time.time() - days * DAY
    with storage.together() as conn:
        last = "SELECT MAX(rowid) FROM issue_events WHERE issue=?"
        conn.execute(f"UPDATE issue_events SET at=? WHERE rowid=({last})", (at, issue["id"]))
        if note.get("repaired"):
            conn.execute("UPDATE issue_notes SET repaired_at=? WHERE issue=?", (at, issue["id"]))


def give(work: list[dict[str, Any]], org_id: str = "default") -> list[str]:
    """Priya gives open issues to people, and whoever repaired one says so, both through the functions of the page of an
    issue. An issue that no scan found is left out. What a later scan says is for that scan alone."""
    from . import issues

    people = {u["sub"]: storage.get_user(u["id"]) for u in storage.list_users(org_id)}
    out = []
    for w in work:
        open_ = [i for i in issues.every(org_id) if i["open"] and i["lead"] == w["rule"] and i["system"] == w["system"]]
        for i in open_[:1]:
            issues.assign(i, people["demo-dpo"], people[w["who"]]["id"], ago(-w["due"]))
            _step(i, w["given"])
            if "repaired" in w:
                issues.repaired(i, people[w["who"]])
                _step(i, w["repaired"], repaired=True)
            out.append(i["id"])
    return out


def breach_plan() -> bytes:
    """The breach plan as a document, with each part that Rule 7 asks for. The day of the exercise is the one of the breach
    exercise."""
    return f"""{demo.DOCUMENT[0]}
{demo.ORG} (a made-up school)
Owner: Head of Security. Last look: {dates.day(ago(EXERCISE))}. All our products, systems and vendors are covered.

1. Who decides
The Head of Security decides that a breach happened. The privacy officer tells the people and the Data Protection Board.

2. Message to each affected person, without delay
What happened, how much data, when and where. What it can mean for you. What we did about it. What you can do to stay safe.
Write to dpo@academy.example, the privacy officer, with your questions.

3. First notice to the Board, without delay
What happened, how much data, when and where, and what it will probably lead to.

4. Detailed report to the Board, within 72 hours after we know of it (Rule 7(2)(b))
The facts and the reasons. What we did and will do against the risk. What we know about who caused it. What we do so that it
does not happen again. How we told the affected people.

5. Another law
The Head of Security informs CERT-In within 6 hours where that applies.

6. Exercise
Last exercise: {dates.day(ago(EXERCISE))}.
""".encode()


def training_record() -> bytes:
    """What the school does to keep data safe, with the last training. The days are those of the facts in the policies."""
    return f"""{demo.ACCEPTED[0][0]}
{demo.ORG} (a made-up school)

1. Who may see what
Each person gets a role: learner support, course team, accounts, or engineering. A role opens only the data that its work
needs. The Head of Security looks at every role twice a year. Last look: {dates.day(ago(33))}.

2. Who looked at the data
Each look at the data of a learner is written down. The Head of Security reads these lines on the first Monday of a month.

3. Backups
A backup is made each night. The last test to bring one back was on {dates.day(ago(47))}. It worked.

4. Training
Last training: {dates.day(ago(140))}, 90 minutes, in the office and online.
What it was about: what personal data is, whom to tell about a breach, and never to send a list of learners by e-mail.
Who came: 34 of 34 people of the staff. Three of them came on the second date, a week later.

5. Last look at this document
{dates.day(ago(14))}

6. Approved by
The Head of Security, on {dates.day(ago(14))}.

7. What it covers
All our products, systems and vendors.
""".encode()


def delivery_record() -> bytes:
    """The notice to the learners who agreed before the Act: what was sent, to how many people, and when."""
    return f"""{demo.ACCEPTED[1][0]}
{demo.ORG} (a made-up school)

1. What was sent
"{NOTICE}", Version 2, as an e-mail with the whole text. It says which data we use and for what, how to take the consent
back, how to use the other rights, and how to complain to the Data Protection Board.

2. To whom
To every learner who agreed before the Act applied: 2,000 people.

3. When and how
{dates.day(ago(20))}: sent by e-mail to 2,000 learners. 1,962 arrived.
{dates.day(ago(18))}: sent as a letter to the other 38. All 38 arrived.
The line for each learner is in the e-mail service and in the post book.

4. Last look at this document
{dates.day(ago(14))}

5. Approved by
The Head of Learner support, on {dates.day(ago(14))}.

6. What it covers
All our courses, products and systems, and the vendors that send our e-mail.
""".encode()


def load_documents(accepted: bool = True) -> None:
    """Nila hands in the documents. Priya accepts all but the breach plan, which waits. Whoever handed a document in cannot
    accept it: the same question is asked here as on the page of a duty."""
    from . import issues
    from .app import evidence_guide

    people = {u["sub"]: storage.get_user(u["id"]) for u in storage.list_users()}
    nila, priya = people["demo-po2"], people["demo-dpo"]
    year = lambda since: ago(since - 365)  # noqa: E731
    given = [  # the duty, title and note, the file, its text, the owner, until when, handed in and accepted how many days ago
        ("B3", demo.DOCUMENT, "breach-plan-v2.txt", breach_plan(), "Head of Security", year(EXERCISE), 3, None),
    ]
    if accepted:
        given += [
            ("S7", demo.ACCEPTED[0], "security-and-training.txt", training_record(), "Head of Security", year(140), 13, 12),
            ("N8", demo.ACCEPTED[1], "notice-delivery.txt", delivery_record(), "Learner support", year(14), 13, 11),
        ]  # fmt: skip
    for duty, (title, note), name, text, owner, until, handed, seen in given:
        rec = {
            "obligation_id": duty, "kind": "document", "status": "submitted", "title": title, "note": note, "checklist": [],
            "filename": name, "media_type": "text/plain", "sha256": hashlib.sha256(text).hexdigest(), "content": text,
            "owner": owner, "expires_at": until,
        }  # fmt: skip
        eid = storage.add_evidence(rec, nila["name"], issues.member_id(nila))
        storage._exec("UPDATE evidence SET created_at=? WHERE id=?", (time.time() - handed * DAY, eid))
        if seen is None or issues.same_person(priya, issues.member_id(nila), nila["name"]):
            continue
        said = f"[checked: {len(evidence_guide(duty)['items'])} items]"
        storage.review_evidence(eid, "accepted", said, priya["name"], issues.member_id(priya), False)
        storage._exec("UPDATE evidence SET reviewed_at=? WHERE id=?", (time.time() - seen * DAY, eid))
