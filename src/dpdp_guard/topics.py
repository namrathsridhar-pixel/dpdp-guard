"""Policies: what the organisation does about the duties that no scan can see, as facts under five topics, and up to three
more when they apply (FORMS.md, section 5).

A field asks for a date, a name, a number or a document, never for a promise. What another page of the app knows is not asked
here: a topic shows it with a link (`elsewhere`). Each older answer of the questionnaire stays and counts as before, until a
person gives the fact in its place. Nobody makes a date, a name or a document out of an older answer.

Every check still reads the answers in their older places (policy.checks). `into` puts the facts there."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Mapping
from datetime import date, timedelta
from typing import Any

from . import declared, org_profile, ownwords, records, storage
from .policy import MAX_REPLY_DAYS, OWN_DEVICES, PARENT_CHECK, PARENT_WAYS, TIER_Q

NOT = "not"  # "Not yet": a fact too. It is the same as an older "No"
YEARLY = {"dpia_on": "impact assessment", "audit_on": "audit"}  # Rule 13(1): both once in every twelve months
YEAR = 366  # days: one year, also over a 29 February
LOGS = 12  # months, Rule 6(1)(e) and Rule 8(3)
TEXT, LINK = 160, 300  # characters
WAYS = {"product": "In the product", "hand": "By hand"}
DELETES = {"auto": "By itself", "hand": "By hand", NOT: "Not yet"}
STEP_TWO = {"everywhere": "Everywhere", "partly": "Partly", "no": "No"}
GUARDIAN = {
    "court": "An order of a court",
    "authority": "A decision of a designated authority",
    "committee": "A decision of a local level committee",
}
DEVICES = {k: v for k, v in OWN_DEVICES.items() if k != "unsure"}


def _f(id_: str, kind: str, ask: str, **more: Any) -> dict:
    """One fact. ask: the question. miss: the words when it is missing ("Missing: who leads"). old: the older questions that
    it answers; same: the older answer that is the same fact, and is taken over as it stands. group: questions that stand
    under one heading. more: under "More details". good: good practice, never missing. when: which of the conditions in
    `_shown` must hold. picks: answers beside the value; no: what an open topic says when the answer is "Not yet"."""
    return {"id": id_, "kind": kind, "ask": ask, "old": (), "same": "", "group": id_, "picks": {}, **more}


_NOBODY, _NOT_YET = {NOT: "Nobody yet"}, {NOT: "Not yet"}
TOPICS: list[dict] = [
    {
        "key": "requests",
        "title": "Requests and complaints",
        "steps": ("contacts", "rights"),
        "groups": {
            "contact": ("Who answers questions about personal data?", "s.8(9), Rule 9", "A person or a role. People see this contact, so give the one of your work."),
            "complain": ("Where can people complain?", "s.8(10), s.13", "An e-mail address or a page. One of them is enough."),
            "page": ("On which page can people read this?", "Rule 9, Rule 14(1), Rule 14(3)", ""),
            "ways": ("How do people use their rights?", "s.11, s.12, s.14", "By hand means that somebody of you does it. Write who."),
        },
        "fields": [
            _f("contact_name", "text", "Name or role", same="contacts.dpo_name", group="contact", miss="who answers questions", ex="Privacy desk"),
            _f("contact_email", "email", "E-mail", same="contacts.dpo_email", group="contact", miss="the e-mail address of the contact"),
            _f("contact_phone", "phone", "Phone, if people can call", group="contact", good=True),
            _f("complaint_email", "email", "E-mail", same="contacts.grievance_email", group="complain"),
            _f("complaint_page", "url", "Page", same="contacts.grievance_url", group="complain"),
            _f("reply_days", "number", "Within how many days do you answer a complaint?", same="contacts.response_days", unit="days", most=999,
               miss="the reply time", law="Rule 14(3)", hint=f"At most {MAX_REPLY_DAYS}."),
            _f("published_at", "url", "The address of the page", group="page",
               miss="the page where people read it"),
            _f("published", "checks", "What does this page say?", group="page", part_of="published_at", old=("contacts.published", "rights.means_published"), miss="what the page says",
               options={"contact": "Who answers questions", "means": "How to ask for your data", "days": "How fast you answer a complaint"},
               gives={"contact": "contacts.published", "means": "rights.means_published"}),
            _f("in_replies", "checks", "And in your replies?", group="page", old=("contacts.in_responses",), miss="whether each reply names the contact",
               options={"yes": "Every reply to a person names this contact"}, gives={"yes": "contacts.in_responses"}),
            _f("see", "way", "See their data", old=("rights.access",), group="ways", miss="how people see their data", no="People cannot see their data yet",
               law="s.11(1)", hint="The answer names the data, what you do with it, who got it, and which data each of them got."),
            _f("correct", "way", "Correct or delete it", old=("rights.correction_erasure",), group="ways", miss="how data is corrected or deleted",
               no="People cannot have their data corrected or deleted yet"),
            _f("nominate", "way", "Name another person", old=("rights.nomination",), group="ways", miss="how people name another person",
               no="People cannot name another person yet"),
            _f("id_check", "text", "How do you check who is asking?", same="rights.id_check", size=200, miss="how you check who is asking",
               law="Rule 14(1)(b)", ex="A code to the registered e-mail address"),
        ],
    },
    {
        "key": "consent",
        "title": "Consent",
        "steps": ("consent",),
        "groups": {
            "proof": ("Where is the proof of consent kept?", "s.6(10)", "Who agreed, when, and to which notice."),
            "stop": ("When somebody takes consent back or says no", "s.6(6), s.7(a)", ""),
            "outside": ("Do people also agree in an app or on paper?", "s.6(1) to s.6(4)", "A scan cannot see an app or a paper form."),
        },
        "fields": [
            _f("proof_in", "system", "System or other place", old=("consent.records",), group="proof", miss="where the proof of consent is kept",
               no="No proof of consent is kept yet", picks=_NOT_YET),
            _f("stop_days", "number", "Everything stops within, also at your vendors", group="stop", unit="days", most=9999, picks=_NOT_YET,
               old=("consent.stop_on_withdrawal", "consent.stop_on_objection"), miss="how fast everything stops", no="Use does not stop yet when consent is taken back"),
            _f("stop_who", "text", "Who checks it?", group="stop", miss="who checks that use stops", ex="Learner support"),
            _f("outside_at", "doc", "A picture, a link or a document that shows how you ask", group="outside", picks={"none": "No, only on our website"},
               miss="whether people also agree in an app or on paper"),
            _f("outside_shows", "checks", "What does it show?", group="outside", part_of="outside_at",
               old=("consent.affirmative", "consent.easy_withdrawal", "consent.clear_request", "consent.no_waiver"), miss="what it shows",
               options={"clear": "People agree by a clear action", "back": "Taking it back is as easy", "contact": "It names your contact",
                        "rights": "Nobody is asked to give up a right"},
               gives={"clear": "consent.affirmative", "back": "consent.easy_withdrawal", "contact": "consent.clear_request", "rights": "consent.no_waiver"}),
            _f("emergency", "doc", "Where is it written when staff may use a patient's data without consent?", old=("consent.emergency_use",), sector="health",
               miss="the document for emergencies", law="s.7(f), s.7(g)", picks=_NOT_YET, no="It is not written down when staff may act without consent"),
            _f("loan_app", "one", "What can your loan app open on a phone?", same="consent.loan_app", sector="banking", good=True, tag="Another law: RBI",
               options={"Yes": "No contacts, call logs or files", "No": "Some of these"}),
        ],
    },
    {
        "key": "security",
        "title": "Security",
        "steps": ("security", "protection"),
        "groups": {"access": ("Who has access", "s.8(5), Rule 6(1)(b), Rule 6(1)(c)", "")},
        "fields": [
            _f("access_checked", "date", "When did you last check who has access?", same="security.access_reviewed", old=("security.access_control",),
               picks=_NOT_YET, miss="when access was last checked", no="Nobody has checked yet who has access", law="Rule 6(1)(b), Rule 6(1)(c)"),
            _f("logs_months", "number", "For how many months are logs kept?", unit="months", most=999,
               old=("security.monitoring", "security.logs_one_year", "retention.keep_logs"), miss="how long logs are kept",
               picks={NOT: "We keep no logs yet", "always": "They are never deleted"}, no="No logs are kept yet", law="Rule 6(1)(e), Rule 8(3)",
               hint=f"At least {LOGS}. The same number counts for the logs of an intrusion and for the logs of what you do with the data."),
            _f("second_step", "one", "Is there a second step when staff sign in?", old=("security.mfa",), options=STEP_TWO, good=True),
            _f("trained_on", "date", "When were staff last trained?", same="security.training_done", picks=_NOT_YET, miss="when staff were last trained",
               no="Staff have not been trained yet", law="s.8(4), Rule 6(1)(g)"),
            _f("backup_tested", "date", "When did you last test that a backup can be restored?", same="security.restore_tested", old=("security.continuity",),
               picks=_NOT_YET, miss="when a backup was last tested", no="No backup has been tested yet", law="Rule 6(1)(d)"),
            _f("security_document", "doc", "Which document says how you protect personal data?", old=("security.measures",), picks=_NOT_YET,
               miss="the security document", no="There is no security document yet", law="s.8(4), Rule 6(1)(g)", ex="Information security policy, version 2"),
            _f("government", "text", "Who answers questions of the Government?", old=("security.government_requests",), picks=_NOBODY, more=True,
               miss="who answers questions of the Government", no="Nobody answers questions of the Government yet", law="s.36, Rule 23"),
            _f("secret", "text", "Who checks whether such a question must stay secret?", old=("security.secret_requests",), picks=_NOBODY, more=True,
               miss="who checks whether a question of the Government must stay secret", no="Nobody checks yet whether a question of the Government must stay secret",
               law="Rule 23(2)"),
            _f("board_letters", "text", "Who handles letters and orders of the Data Protection Board?", old=("security.board_letters",), picks=_NOBODY, more=True,
               miss="who handles letters of the Board", no="Nobody handles letters of the Board yet", law="s.27(2), s.32"),
            _f("devices", "one", "May staff open personal data on their own phones or laptops?", same="security.own_devices", options=DEVICES, good=True, more=True),
            _f("accuracy_checked", "date", "When did you last check that the data you decide with is right?", old=("security.accuracy",), picks=_NOT_YET, more=True,
               when="decides", miss="when data for decisions was last checked", no="Data for decisions has not been checked yet", law="s.8(3)"),
            _f("orders_who", "text", "Who watches for orders of the Government about data abroad?", more=True, when="abroad", picks=_NOBODY,
               old=("vendor_terms.transfers_checked", "vendor_terms.foreign_state_orders"), miss="who watches for orders about data abroad",
               no="Nobody watches for orders about data abroad yet", law="s.16, Rule 15"),
            _f("sector_rule", "text", "Which rule of your sector is stricter about where data is kept?", more=True, picks={"none": "None"},
               old=("vendor_terms.sector_transfer_rules",), miss="whether your sector has a stricter rule", law="s.16(2)",
               ex="RBI circular on storage of payment system data"),
            _f("payment_data", "one", "Where is payment data stored?", same="vendor_terms.payment_data_india", sector="banking", good=True, more=True,
               tag="Another law: RBI", options={"Yes": "Only in India", "No": "Also outside India"}),
            _f("tiers", "tiers", "Stricter rules for a data type", old=(), good=True, more=True),
        ],
    },
    {
        "key": "breach",
        "title": "Breach",
        "steps": ("breach",),
        "groups": {"tells": ("Who tells them, without delay?", "s.8(6), Rule 7", "The detailed report to the Board is due within 72 hours, as the clock of a breach shows. CERT-In is told within 6 hours, by its Directions of 2022.")},
        "fields": [
            _f("leads", "text", "Who leads when data is lost or stolen?", same="breach.owner", picks=_NOBODY, miss="who leads", no="Nobody leads a breach yet",
               law="s.8(6), Rule 7", ex="Head of security"),
            _f("tells_board", "text", "The Data Protection Board", old=("breach.board_without_delay",), group="tells", picks=_NOBODY, miss="who tells the Board",
               no="Nobody tells the Board yet"),
            _f("tells_people", "text", "The people it is about", old=("breach.notify_principals",), group="tells", picks=_NOBODY, miss="who tells the people",
               no="Nobody tells the people yet"),
            _f("tells_cert", "text", "CERT-In", old=("breach.cert_in",), group="tells", picks=_NOBODY, good=True, tag="Another law"),
            _f("plan", "doc", "Which document is your plan?", same="breach.plan", picks=_NOT_YET, miss="the plan", no="There is no plan yet", size=200,
               law="s.8(4), Rule 7", ex="Breach plan, version 2"),
            _f("plan_tested", "date", "When did you last test the plan?", same="breach.tested", picks=_NOT_YET, good=True),
        ],
    },
    {
        "key": "deleting",
        "title": "Deleting",
        "steps": ("retention",),
        "groups": {"inactive": ("When somebody has not been in touch for years", "s.8(8), Rule 8, Third Schedule", "")},
        "fields": [
            _f("deletes", "systems", "How is data deleted in each system?", old=("retention.erase_when_done",), miss="how data is deleted", law="s.8(7), Rule 8(3)",
               hint="When its period ends, or when consent is taken back. Rule 8(3) asks you to keep it for one year first."),
            _f("backups_days", "number", "After how many days is deleted data gone from the backups too?", old=("retention.backups_erased",), unit="days", most=9999,
               picks={NOT: "It stays there"}, miss="when deleted data leaves the backups", no="Deleted data stays in the backups", law="s.8(7)"),
            _f("inactive_years", "number", "Their data is deleted after", group="inactive", unit="years", most=99, old=("retention.erase_inactive",), when="large",
               picks=_NOT_YET, miss="when data of inactive people is deleted", no="Data of inactive people is not deleted yet", hint="At most 3, from the last contact, the last use of a right, or the start of the Rules, whichever is latest. Access to the account and to stored money is left out."),
            _f("warned_by", "text", "How do you warn them 48 hours before?", group="inactive", old=("retention.notice_48h",), when="large", picks=_NOT_YET,
               miss="how people are warned 48 hours before", no="People are not warned 48 hours before", ex="E-mail and a message in the app"),
        ],
    },
    {
        "key": "children",
        "title": "Children and guardians",
        "steps": ("children",),
        "fact": ("children", "disability_guardian"),
        "groups": {
            "parent": ("How do you check that the parent is an adult?", "s.9(1), Rule 10(1)", ""),
            "harm": ("Who looked whether anything could harm a child?", "s.9(2)", ""),
            "tracking": ("Who looked that no child is tracked or sees targeted ads?", "s.9(3)", "A scan sees trackers on a website. An app needs somebody who looks."),
        },
        "fields": [
            _f("parent_check", "one", "The way", same="children.method", group="parent", options=PARENT_WAYS, when="young", miss="how the parent is checked"),
            _f("parent_how", "text", "How it works in your product", same="children.method_note", group="parent", size=300, good=True, when="young"),
            _f("harm_who", "text", "Who", group="harm", when="young", old=("children.no_detriment",), picks=_NOBODY, miss="who looked at harm to a child",
               no="Nobody has looked at harm to a child yet"),
            _f("harm_on", "date", "When", group="harm", part_of="harm_who", when="young", miss="when harm to a child was looked at"),
            _f("tracking_who", "text", "Who", group="tracking", when="young", old=("children.no_tracking",), picks={NOT: "Children are tracked, or nobody looked"},
               miss="who looked at tracking of children", no="Children may be tracked"),
            _f("tracking_on", "date", "When", group="tracking", part_of="tracking_who", when="young", miss="when tracking of children was looked at"),
            _f("guardian_paper", "one", "Which paper shows you that a guardian was appointed?", old=("children.guardian_check",), options=GUARDIAN, when="guardian",
               picks=_NOT_YET, miss="how a guardian is checked", no="The appointment of a guardian is not checked yet", law="s.9(1), Rule 11"),
        ],
    },
    {
        "key": "sdf",
        "title": "Significant Data Fiduciary",
        "steps": ("sdf",),
        "fact": ("sdf",),
        "groups": {
            "officer": ("Your Data Protection Officer", "s.10(2)(a)", ""),
            "auditor": ("Your independent data auditor", "s.10(2)(b)", ""),
        },
        "fields": [
            _f("officer_city", "text", "City in India", old=("sdf.dpo_india",), group="officer", picks={NOT: "Not based in India, or nobody yet"}, size=60,
               miss="the city of the officer", no="There is no officer in India yet"),
            _f("officer_since", "date", "Since", group="officer", part_of="officer_city", miss="since when the officer is there"),
            _f("officer_reports", "text", "Reports to", group="officer", part_of="officer_city", miss="to whom the officer reports", ex="The board of directors"),
            _f("auditor", "text", "Name", old=("sdf.auditor",), group="auditor", picks=_NOBODY, miss="the auditor", no="There is no independent auditor yet"),
            _f("auditor_since", "date", "Since", group="auditor", part_of="auditor", miss="since when the auditor is there"),
            _f("dpia_on", "date", "When was the last Data Protection Impact Assessment?", old=("sdf.dpia",), picks=_NOT_YET, miss="the last impact assessment",
               no="There is no impact assessment yet", law="Rule 13(1)", hint="Once in every 12 months."),
            _f("audit_on", "date", "When was the last audit?", old=("sdf.dpia",), picks=_NOT_YET, miss="the last audit", no="There is no audit yet", law="Rule 13(1)",
               hint="Once in every 12 months."),
            _f("report_on", "date", "When did the report go to the Board?", old=("sdf.audit_report",), picks=_NOT_YET, miss="when the report went to the Board",
               no="No report went to the Board yet", law="Rule 13(2)"),
            _f("software_on", "date", "When did somebody last look at software that decides about people?", old=("sdf.algorithms",), picks=_NOT_YET,
               miss="when deciding software was looked at", no="Nobody has looked at deciding software yet", law="Rule 13(3)"),
            _f("stays_in_india", "text", "Which data must stay in India, as the Government said?", old=("sdf.localisation",), more=True,
               picks={"none": "The Government named none"}, miss="which data must stay in India", law="Rule 13(4)"),
        ],
    },
    {
        "key": "benefits",
        "title": "Benefits of the State, and research",
        "steps": ("consent",),
        "fact": ("state_benefits", "research"),
        "groups": {"standards": ("Which document shows each standard?", "s.7(b), Rule 5, s.17(2)(b), Rule 16, Second Schedule",
                                 "Accuracy, the time limit and security are standards too. Your answers under Security and Deleting count for them.")},
        "fields": [
            _f(f"standard_{k}", "doc", ask, old=(f"consent.benefit_{k}",), group="standards", picks=_NOT_YET, miss=f"a document: {low}", no=f"Not shown yet: {low}",
               when="" if k in ("lawful", "only_use", "only_needed", "accountable") else "benefits")
            for k, ask, low in (
                ("lawful", "The data is used in a lawful way", "lawful use"),
                ("only_use", "Only for this benefit, or for this research", "only for this purpose"),
                ("only_needed", "Only the data that is needed", "only the data that is needed"),
                ("told", "People are told, with a contact and a link", "people are told"),
                ("policy", "The other standards of the Government", "the other standards of the Government"),
                ("accountable", "Somebody is accountable", "somebody is accountable"),
            )
        ],
    },
]  # fmt: skip
TOPIC = {t["key"]: t for t in TOPICS}
FIELD = {f["id"]: {**f, "topic": t["key"]} for t in TOPICS for f in t["fields"]}
MOST = 7  # questions that a topic shows before "More details" (FORMS.md, rule 5)

# Where a question of the older questionnaire is answered now, when no topic asks it. Every question stands in a field of
# TOPICS or here, and a test fails for one that does not.
NOTICE, REGISTER, VENDOR, SCAN, PROFILE = (
    "/records/notices",
    "/records/register",
    "/records/vendors",
    "/systems",
    "/profile",
)
ELSEWHERE: dict[str, tuple[str, str]] = {
    **{f"notice.{q}": (NOTICE, "Notices") for q in ("standalone", "itemised", "withdraw_link", "rights_link", "board", "languages", "earlier_consent")},
    "notice.before_consent": (REGISTER, "Data register, where people agree"),
    "purposes.purposes": (REGISTER, "Data register, the notice of each activity"),
    "consent.necessary_only": (REGISTER, "Data register, why delicate data is needed"),
    "consent.legitimate_use": (REGISTER, "Data register, why it is allowed"),
    "consent.lawful_purpose": (REGISTER, "Data register, who checked the purpose"),
    "retention.vendors_keep": (VENDOR, "Vendors, what the contract says"),
    "retention.health_law": (REGISTER, "Data register, the law for a longer period"),
    "retention.processors_erase": (VENDOR, "Vendors, what the contract says"),
    "processors.processors": (VENDOR, "Vendors"),
    "vendor_terms.uses_vendors": (VENDOR, "Vendors"),
    "vendor_terms.contract_safeguards": (VENDOR, "Vendors, what the contract says"),
    "security.encryption": (SCAN, "The scans of your systems"),
    "security.card_full": (SCAN, "The scans of your systems"),
    **{f"children.{q}": (REGISTER, "Data register, the exemption of an activity") for q in
       ("clinic_exemption", "exemption_uses", "school_exemption", "care_exemption")},
    **{f"children.{q}": ("/records/policies?topic=children", "How the parent is checked") for q in ("exemption_rest", "school_rest", "care_rest")},
    "retention.erase_after_minimum": ("/records/policies?topic=security", "How long logs are kept"),
}  # fmt: skip
GONE = {  # no longer asked, and why
    "breach.board_report_hours": "The law says 72 hours. The clock of a breach shows it.",
    "security.session_limit": "Good practice that no duty names.",
    "protection.stricter": "Said by the choice of a stricter level.",
}
EXEMPT = {  # the exemptions of an activity (records.yaml), and the older question that each one answers
    **dict.fromkeys(("A1", "A2"), "clinic_exemption"),
    "A3": "school_exemption",
    **dict.fromkeys(("A4", "A5"), "care_exemption"),
}
REST = {"clinic_exemption": "exemption_rest", "school_exemption": "school_rest", "care_exemption": "care_rest"}
_READ_IN_NOTICE = {  # an older question about the notice, and the parts of a notice that answer it
    "itemised": ("WEB-NOT-002",),
    "withdraw_link": ("WEB-NOT-003",),
    "rights_link": ("WEB-NOT-004", "WEB-GRV-001"),
    "board": ("WEB-NOT-005",),
}


# ---------------------------------------------------------------- the facts as they are kept
def _rows(conn, org_id: str) -> dict[str, dict]:
    """The saved topics. "asleep": facts that are older than the answers of a demo that somebody loaded over them. Only a
    demo still writes such answers. The facts count again when the demo is removed."""
    rows = conn.execute("SELECT section, updated_at FROM policy_profile WHERE org_id=?", (org_id,)).fetchall()
    loaded, out = {r["section"]: r["updated_at"] or 0 for r in rows if r["section"] != "protection"}, {}
    for r in conn.execute("SELECT * FROM policy_facts WHERE org_id=?", (org_id,)).fetchall():
        if r["topic"] not in TOPIC:
            continue
        since = max(loaded.get(s, 0) for s in TOPIC[r["topic"]]["steps"])
        said: tuple[dict, dict] = {}, {}
        for k, x in records.load(r["facts"], {}).items():
            said[x.get("at", 0) < since][k] = x
        out[r["topic"]] = {
            "facts": said[0],
            "asleep": said[1],
            "updated_by": r["updated_by"],
            "updated_at": r["updated_at"],
            "mark": records.mark(said[0]),
        }
    return out


def every(org_id: str = "default") -> dict[str, dict]:
    """{topic: {"facts": {field: {"v", "pick", "who", "by", "at"}}, "updated_by", "updated_at", "mark"}} of the saved topics."""
    with storage.together() as conn:
        return _rows(conn, org_id)


def save(
    topic: str,
    given: Mapping[str, dict],
    actor: str,
    org_id: str = "default",
    seen: str | None = None,
    tiers: tuple[dict, str] | None = None,
) -> None:
    """Keep the facts of one topic. Who said a fact, and when, changes only together with the fact. tiers: the stricter
    rules for types of data, and the version of them that the person saw. storage.Changed when somebody else saved the topic
    meanwhile."""
    with storage.together() as conn:
        if tiers:
            sql = "SELECT value FROM policy_profile WHERE org_id=? AND section='protection'"
            row = conn.execute(sql, (org_id,)).fetchone()
            if (storage.version(row["value"]) if row else "") != tiers[1]:
                raise storage.Changed("protection")
            storage.policy_put(conn, "protection", tiers[0], actor, org_id)
        put(conn, topic, given, actor, org_id, seen)


def put(
    conn, topic: str, given: Mapping[str, dict], actor: str, org_id: str = "default", seen: str | None = None
) -> None:
    """save() inside storage.together()."""
    now = time.time()
    was = _rows(conn, org_id).get(topic) or {"facts": {}, "asleep": {}, "mark": ""}
    if seen is not None and was["mark"] != seen:
        raise storage.Changed(topic)
    same = lambda k, v: {x: y for x, y in was["facts"].get(k, {}).items() if x not in ("by", "at")} == v
    facts = {k: was["facts"][k] if k in was["facts"] and same(k, v) else {**v, "by": actor, "at": now} for k, v in given.items()}  # fmt: skip
    if facts == was["facts"]:
        return
    row = {
        "org_id": org_id,
        "topic": topic,
        "facts": records.text({**was["asleep"], **facts}),
        "updated_by": actor,
        "updated_at": now,
    }
    records.write(conn, "policy_facts", row)
    title = {"name": TOPIC[topic]["title"]}
    before = {**title, "facts": was["facts"]}
    records.changed(conn, "policy", topic, before, {**title, "facts": facts}, actor, org_id)


# ---------------------------------------------------------------- facts in the places where the checks look
def _yes(f: dict, x: Mapping) -> dict[str, Any]:
    """{older question: answer} that one fact gives. An empty fact takes the older answer away."""
    pick, v, out = x.get("pick") or "", x.get("v"), {}
    if f["id"] == "logs_months":
        if pick == NOT:
            return dict.fromkeys((*f["old"],), "No") | {"retention.erase_after_minimum": ""}
        long = "Yes" if pick or (v or 0) >= LOGS else "No"
        ends = "No" if pick else "Yes"
        both = {"security.logs_one_year": long, "retention.keep_logs": long}
        return {"security.monitoring": "Yes", **both, "retention.erase_after_minimum": ends}
    if f["id"] == "second_step":
        return {f["old"][0]: {"everywhere": "Yes", "partly": "No", "no": "No"}.get(str(v), "")}
    if f["id"] == "inactive_years" and v:
        return {f["old"][0]: "Yes" if int(v) <= 3 else "No"}
    if f["id"] == "stop_days" or f["kind"] != "checks":
        said = "No" if pick == NOT else "Yes" if pick or v not in (None, "", [], {}) else ""
        out = dict.fromkeys(f["old"], said)
    if f["kind"] == "checks":
        out = {q: "Yes" if k in (v or []) else "" for k, q in f["gives"].items()}
    if f["same"]:
        out[f["same"]] = (None if f["kind"] == "number" else "") if pick or v is None else v
    return out


def _systems_say(x: Mapping, ids: list[str]) -> str:
    how = [((x.get("v") or {}).get(s) or {}).get("how") for s in ids]
    return "No" if NOT in how else "Yes" if how and all(how) else ""


def _yearly(facts: Mapping, named_on: str, today: date) -> str:
    """Both an impact assessment and an audit, each in the last twelve months (Rule 13(1)). "": something is open, or the first
    year is not over."""
    parts = [facts.get(k) or {} for k in YEARLY]
    days = [declared.read_date(p.get("v")) for p in parts]
    first_year = bool(d := declared.read_date(named_on)) and d >= today - timedelta(days=YEAR)
    if any(p.get("pick") == NOT for p in parts):
        return "" if first_year else "No"
    if None in days:
        return ""
    return "Yes" if all(d and d >= today - timedelta(days=YEAR) for d in days) else "No"


def into(sections: dict, org_id: str = "default", today: date | None = None) -> None:
    """Put the facts of the topics, and what the other records say, into the older answers as storage.policy_get gives them.
    Nothing changes while nobody has saved a topic, a notice or an activity."""
    saved = every(org_id)
    answers: dict[str, Any] = {}
    ids = [s["id"] for s in storage.list_sources(org_id)] if "deleting" in saved else []
    named_on = (sections.get("profile") or {}).get("sdf_on") or ""
    for row in saved.values():
        for fid, x in row["facts"].items():
            if not (f := FIELD.get(fid)) or f["kind"] == "tiers":
                continue
            if fid == "deletes":
                answers["retention.erase_when_done"] = _systems_say(x, ids)
            elif fid in YEARLY:
                answers["sdf.dpia"] = _yearly(row["facts"], named_on, today or date.today())
            elif f.get("part_of") and f["kind"] != "checks":
                continue
            else:
                answers |= _yes(f, x)
            for part in TOPIC[f["topic"]]["fields"] if x.get("pick") else ():
                if part.get("part_of") == fid:  # "only on our website": then a scan answers, and no earlier answer does
                    answers |= dict.fromkeys(part["old"], "")
    for q, v in answers.items():
        _put(sections, q, v)
    other = _from_other_records(sections, org_id)
    for q, v in other.items():
        _put(sections, q, v)
    _not_asked(sections, saved, org_id)


def _put(sections: dict, q: str, v: Any) -> None:
    section, _, name = q.partition(".")
    was = sections.get(section)
    kept = {k: x for k, x in was.items() if k != name + "_other"} if isinstance(was, dict) else {}
    sections[section] = {**kept, name: v}


def _said(sections: Mapping, q: str) -> Any:
    section, _, name = q.partition(".")
    data = sections.get(section)
    return data.get(name) if isinstance(data, dict) else None


def _exempt(sections: dict, acts: list[dict]) -> None:
    """What the activities say about an exemption: research, and the purposes of Part B for children. Each counts for its own
    activity, and none is proof that its limits are kept."""
    from . import activity_form, register

    if any(a["basis"] == register.BASES[5] for a in acts):
        _put(sections, "consent.research", "Yes")
    words = activity_form.words()["children"]
    used = sorted({a["exempt"] for a in acts if str(a.get("exempt") or "").startswith("B")})
    if used:
        rest = any("children" in a["people"] and not a.get("exempt") for a in acts)
        _put(sections, "children.by_purpose", [words[k]["text"] for k in used])
        _put(sections, "children.not_exempt", rest)


def _from_other_records(sections: dict, org_id: str) -> dict[str, Any]:
    """What the notices, the activities and the vendors answer, when they answer it completely. It counts before an older
    answer: the question is asked there now, so an older "No" must be able to end there. As long as an activity or a vendor
    leaves it open, the older answer stays."""
    from . import activities, notices, vendors

    out: dict[str, Any] = {}
    _exempt(sections, activities.every(org_id))
    valid = notices.valid(org_id)
    for q, parts in _READ_IN_NOTICE.items():
        states = [notices.says(n, p) for n in valid for p in parts]
        if not states:
            continue
        if "no" in states:
            out[f"notice.{q}"] = "No"  # a person said that it is missing: never only because a word was not found
        elif set(states) == {"yes"}:
            out[f"notice.{q}"] = "Yes"
        elif _said(sections, f"notice.{q}") != "No":
            out[f"notice.{q}"] = ""
    if valid and all(n["found"].get("languages") for n in valid):
        out["notice.languages"] = "Yes"
    earlier = [n["earlier"] for n in valid]
    if earlier and ("open" in earlier or all(earlier)):
        out["notice.earlier_consent"] = "No" if "open" in earlier else "Yes"
    acts = activities.every(org_id)
    if acts and not activities.waiting(org_id):
        own = storage.custom_types(org_id)
        agreed = [a for a in acts if activities.by_consent(a)]
        known = {n["id"]: n for n in notices.every(org_id)}
        tied = bool(agreed) and all(a.get("notice") in known and known[a["notice"]]["version"] for a in agreed)
        if all(a["basis"] for a in acts):
            out["consent.legitimate_use"] = "Yes"
        if all(a.get("allowed_by") for a in acts):
            out["consent.lawful_purpose"] = "Yes"
        if not any(activities.to_explain(a, own) for a in acts):
            out["consent.necessary_only"] = "Yes"
        if tied and all(a.get("agree_at") for a in agreed):
            out["notice.before_consent"] = "Yes"
        if tied:
            sections["purposes"] = [
                {"purpose": a["purpose"] or a["name"], "notice_version": known[a["notice"]]["version"], "optional": False}
                for a in agreed
            ]  # fmt: skip
        for q in sorted({EXEMPT[a["exempt"]] for a in acts if a.get("exempt") in EXEMPT}):
            out[f"children.{q}"] = "Yes"
            if _said(sections, "children.method") in PARENT_CHECK:
                out[f"children.{REST[q]}"] = "Yes"
    mine = [v for v in vendors.every(org_id) if v["role"] != "own"]
    if mine and all(v["looked_at"] for v in mine):
        for q, term in (
            ("vendor_terms.contract_safeguards", "safeguards"),
            ("retention.processors_erase", "erase"),
            ("retention.vendors_keep", "year"),
        ):
            if all((v["terms"].get(term) or {}).get("said") == "yes" for v in mine):
                out[q] = "Yes"
    return out


def scanned(org_id: str = "default") -> set[str]:
    """The kinds of systems with a finished scan: website, repo, database, files."""
    sql = "SELECT DISTINCT s.kind FROM sources s JOIN scans c ON c.source_id=s.id WHERE s.org_id=? AND c.status='done'"
    return {r["kind"] for r in storage._all(sql, (org_id,))}


def _not_asked(sections: dict, saved: Mapping, org_id: str) -> None:
    """Older questions without an answer that nobody has to answer here, because a scan looks at it. They are named in the
    section ("elsewhere"), so that a check does not wait for an answer. Only for a topic that somebody has saved."""
    kinds = scanned(org_id) if {"consent", "security", "breach"} & saved.keys() else set()
    facts = {k: (saved.get(k) or {}).get("facts") or {} for k in TOPIC}
    out: dict[str, list[str]] = {}
    if "website" in kinds and (facts["consent"].get("outside_at") or {}).get("pick"):
        out["consent"] = ["affirmative", "easy_withdrawal", "clear_request", "no_waiver"]
    if "security" in saved and kinds & {"database", "repo", "files"}:
        out["security"] = ["encryption"]
    if "security" in saved and not _decides(org_id):
        out.setdefault("security", []).append("accuracy")
    if facts["breach"].get("tells_board"):  # the law gives 72 hours, so nobody is asked for a number of their own
        out["breach"] = ["board_report_hours"]
    for section, names in out.items():
        was = sections.get(section)
        sections[section] = {**(was if isinstance(was, dict) else {}), "elsewhere": names}
    if "breach" in out:
        sections["breach"]["board_report_hours"] = None


def _decides(org_id: str) -> bool:
    """False only when every activity says that its data is used for no decision and passed on to nobody."""
    from . import activities

    acts = activities.every(org_id)
    return not acts or any(a.get("decides") != "no" for a in acts)


# ---------------------------------------------------------------- what applies, and what is open
def applies(sections: Mapping) -> dict[str, str]:
    """{topic: "yes", "no" or "ask"}. "ask": the profile does not say yet whether the topic applies, so it is shown."""
    facts = org_profile.facts(sections)
    out = {}
    for t in TOPICS:
        said = [facts.get(k, "") for k in t.get("fact", ())]
        out[t["key"]] = "yes" if not said or "yes" in said else "no" if all(s == "no" for s in said) else "ask"
    return out


def _holds(f: dict, sections: Mapping, org_id: str) -> bool:
    facts = org_profile.facts(sections)
    if f.get("sector"):
        from . import policy

        return f["sector"] in policy.sectors_of(dict(sections))
    test: dict[str, Callable[[], bool]] = {
        "": lambda: True,
        "abroad": lambda: facts.get("transfers_abroad") == "yes",
        "large": lambda: org_profile.large(org_profile.of(sections)) == "yes",
        "young": lambda: facts.get("children") != "no",
        "guardian": lambda: facts.get("disability_guardian") != "no",
        "decides": lambda: _passes_on(org_id),
        "benefits": lambda: facts.get("state_benefits") != "no",
    }
    return test[f.get("when", "")]()


def _passes_on(org_id: str) -> bool:
    from . import activities

    return any(a.get("decides") in ("decide", "pass", "both") for a in activities.every(org_id))


def fields(topic: str, sections: Mapping, org_id: str = "default") -> list[dict]:
    """The questions of a topic for this organisation."""
    return [f for f in TOPIC[topic]["fields"] if _holds(f, sections, org_id)]


def older(f: dict, raw: Mapping) -> list[dict]:
    """The older answers that a field takes the place of: [{"q", "short", "said", "words"}]. raw: storage.policy_raw()."""
    from . import policy

    out = []
    for q in f["old"]:
        section, _, name = q.partition(".")
        question = next(x for x in policy.questions(section) if x["id"] == name)
        data = raw.get(section)
        data = data if isinstance(data, dict) else {}
        words = policy.explained(question, data)
        note, link = data.get(name + "_note") or "", data.get(name + "_link") or ""
        if data.get(name) in ("Yes", "No", "Not sure") or words or note or link:
            out.append({"q": q, "short": question.get("short") or question["text"], "said": data.get(name) or "", "words": words, "note": note, "link": link})  # fmt: skip
    return out


def value(f: dict, facts: Mapping, raw: Mapping) -> dict:
    """The fact as the form shows it: what a person gave here, else the same fact from the older answers ("taken")."""
    if f["id"] in facts:
        return facts[f["id"]]
    was = _said(raw, f["same"]) if f["same"] else None
    if f["kind"] == "one" and was not in f["options"]:
        was = ""
    return {"v": was, "taken": True} if was not in (None, "") else {}


def _has(x: Mapping) -> bool:
    return bool(x.get("pick")) or x.get("v") not in (None, "", [], {})


def state(topic: str, sections: Mapping, raw: Mapping, facts: Mapping, systems: list[dict], org_id: str = "default", today: date | None = None) -> dict:  # fmt: skip
    """{"bad": what is not done or not enough, "missing": which facts are open}, the most important first."""
    from . import policy

    today = today or date.today()
    bad: list[str] = []
    missing: list[str] = []
    every_ = fields(topic, sections, org_id)
    ids = {f["id"]: value(f, facts, raw) for f in every_}
    for f in every_:
        x, was = ids[f["id"]], older(f, raw) if f["id"] not in facts else []
        if f.get("part_of"):
            first = ids.get(f["part_of"]) or {}
            if first.get("pick") or (not _has(first) and not was):
                continue
        if f["id"] == "parent_check" and not _has(x) and policy.parent_exempt(policy.upgraded(dict(sections))):
            continue
        if x.get("pick") == NOT:
            if first_due(f, sections, today):
                missing.append(f["miss"])
            elif "no" in f and not f.get("good"):
                bad.append(f["no"])
            continue
        refused = [o for o in was if o["said"] == "No"]
        if f["id"] not in facts and refused:
            if not f.get("good"):
                bad += [f"You said no: {o['short']}" for o in refused]
            continue
        bad += _too_little(f, x, today)
        if f["id"] == "deletes":
            rows = x.get("v") or {}
            bad += [
                f"No way to delete in {s['name']} yet" for s in systems if (rows.get(s["id"]) or {}).get("how") == NOT
            ]
            left = [s["name"] for s in systems if not (rows.get(s["id"]) or {}).get("how")]
            missing += [f"how data is deleted in {n}" for n in left] if systems else [f["miss"]]
            continue
        if f.get("good") or f["id"] in ("complaint_email", "complaint_page"):
            continue
        if f["kind"] == "checks" and f["id"] in facts and f["options"].keys() - set(x.get("v") or []):
            left = [t for k, t in f["options"].items() if k not in (x.get("v") or [])]
            missing.append(f["miss"] if len(left) == len(f["options"]) else left[0][:1].lower() + left[0][1:])
        elif not _has(x) or (x.get("taken") and sum(o["said"] == "Yes" for o in was) < len(f["old"])):
            missing.append(f["miss"])
        if f["kind"] == "way" and x.get("v") == "hand" and not x.get("who"):
            missing.append(f"who does it: {f['ask'][:1].lower()}{f['ask'][1:]}")
    hours = late_report(raw) if topic == "breach" and "tells_board" not in facts else 0
    if hours:
        bad.append(f"You said {hours} hours for the report to the Board. The law gives 72")
    if topic == "requests" and not _has(ids["complaint_email"]) and not _has(ids["complaint_page"]):
        missing.insert(0, "where people can complain")
    return {"bad": list(dict.fromkeys(bad)), "missing": list(dict.fromkeys(missing))}


def late_report(raw: Mapping) -> int:
    """The hours of an older answer for the detailed report to the Board, when they are more than the law gives."""
    n = _said(raw, "breach.board_report_hours")
    return n if isinstance(n, int) and n > 72 else 0


def _too_little(f: dict, x: Mapping, today: date) -> list[str]:
    """A fact that is given and is not enough for the law."""
    v = x.get("v")
    if f["id"] == "logs_months":
        if x.get("pick") == "always":
            return ["Logs are never deleted. After the first year they must be, unless another law needs them"]
        return [f"Logs are kept for {v} months. At least {LOGS} are needed"] if v and int(v) < LOGS else []
    if f["id"] == "reply_days" and v and int(v) > MAX_REPLY_DAYS:
        return [f"Complaints are answered within {v} days. At most {MAX_REPLY_DAYS} are allowed"]
    if f["id"] == "inactive_years" and v and int(v) > 3:
        return [f"Data of inactive people is deleted after {v} years. At most 3 are allowed"]
    if f["id"] in YEARLY and (day := declared.read_date(v)) and day < today - timedelta(days=YEAR):
        return [f"The last {YEARLY[f['id']]} was more than 12 months ago"]
    return []


def first_due(f: dict, sections: Mapping, today: date | None = None) -> str:
    """The day until when the first impact assessment and the first audit must be done (Rule 13(1): once in every twelve
    months from the day of the notification), while that day is still to come."""
    named = declared.read_date((sections.get("profile") or {}).get("sdf_on") or "") if f["id"] in YEARLY else None
    until = named + timedelta(days=365) if named else None
    return until.isoformat() if until and until >= (today or date.today()) else ""


def due(org_id: str, sections: Mapping) -> list[tuple[str, str, str]]:
    """What a Significant Data Fiduciary does again every year: [(what, why, day)]."""
    if org_profile.facts(sections).get("sdf") != "yes":
        return []
    facts, out = (every(org_id).get("sdf") or {}).get("facts") or {}, []
    for fid, what in YEARLY.items():
        last = declared.read_date((facts.get(fid) or {}).get("v"))
        day = (last + timedelta(days=365)).isoformat() if last else first_due(FIELD[fid], sections)
        if day:
            out.append((f"Next {what}", "Rule 13(1) asks for it every 12 months", day))
    return out


def told(body: Mapping, systems: Mapping[str, str] | None = None) -> dict[str, str]:
    """The facts of a topic in words, for its history."""
    facts = body.get("facts") or {}
    label = lambda f: f["ask"] if f["group"] == f["id"] else f"{group_of(f)[0]} {f['ask']}"
    return {label(f): in_words(f, facts.get(k) or {}, systems or {}) for k, f in FIELD.items()}


def in_words(f: dict, x: Mapping, systems: Mapping[str, str]) -> str:
    from . import dates

    v, pick = x.get("v"), x.get("pick") or ""
    if pick:
        return str(f["picks"].get(pick) or "Not yet")
    if v in (None, "", [], {}):
        return ""
    if f["kind"] == "date":
        return dates.day(str(v))
    if f["kind"] == "number":
        return f"{v} {f['unit'] if int(v) != 1 else f['unit'][:-1]}"
    if f["kind"] == "one":
        return str(f["options"].get(v, v))
    if f["kind"] == "checks":
        return ", ".join(t for k, t in f["options"].items() if k in v)
    if f["kind"] == "way":
        return WAYS.get(str(v), "") + (f", {x['who']}" if x.get("who") else "")
    if f["kind"] == "system":
        return systems.get(str(v)) or str(x.get("who") or "") or "A system that is not in the list any more"
    if f["kind"] == "systems":
        on = lambda r: f", last on {dates.day(r['on'])}" if r.get("on") else ""
        return ", ".join(f"{systems.get(s, 'a deleted system')}: {DELETES[r['how']].lower()}{on(r)}" for s, r in sorted(v.items()) if r.get("how"))  # fmt: skip
    return str(v)


def group_of(f: dict) -> tuple[str, str, str]:
    return TOPIC[FIELD[f["id"]]["topic"]]["groups"].get(f["group"]) or (f["ask"], f.get("law", ""), "")


def visible(fs: list[dict]) -> list[list[dict]]:
    """The questions as they stand on the page: fields under one heading are one question."""
    out: dict[str, list[dict]] = {}
    for f in fs:
        out.setdefault(f["group"], []).append(f)
    return list(out.values())


# ---------------------------------------------------------------- where an answer stands now
_OF_FIELD = {q: f for f in FIELD.values() for q in (*f["old"], *([f["same"]] if f["same"] else []), *(f.get("gives") or {}).values())}  # fmt: skip


def place(section: str, question: str = "") -> tuple[str, str]:
    """(title, link) of the page where a question of the older questionnaire is answered now. Without a question: the page for
    the whole step."""
    if question.startswith("tier_") or section == "protection":
        return "Security", "/records/policies?topic=security#q-tiers"
    key = f"{section}.{question}"
    if f := _OF_FIELD.get(key):
        return TOPIC[f["topic"]]["title"], f"/records/policies?topic={f['topic']}#q-{f['group']}"
    if key in ELSEWHERE:
        link, title = ELSEWHERE[key]
        return title, link
    if section == "organisation" or question in ("processes_children", "disability", "status", "notified_on"):
        return "Organisation profile", PROFILE
    whole = {"notice": ("Notices", NOTICE), "purposes": ("Data register", REGISTER)}
    whole |= dict.fromkeys(("processors", "vendor_terms"), ("Vendors", VENDOR))
    if section in whole:
        return whole[section]
    t = next((t for t in TOPICS if section in t["steps"]), None)
    return (t["title"], f"/records/policies?topic={t['key']}") if t else ("Policies", "/records/policies")


def place_of(rid: str, line: str = "") -> tuple[str, str]:
    """(title, link) of the page where the answer behind a check stands now. line: what the check says, which names the
    question."""
    from . import policy

    section = policy.ANSWER_CHECKS.get(rid) or (policy.TOPICS.get(rid) or ("",))[0]
    if not section:
        return "Data register", REGISTER
    if rid == "POL-001":
        return place(section, "response_days")
    if rid == "POL-004":
        return place(section, "method")
    asked = policy.questions(section) if section in policy.SECTIONS else []
    q = max((q for q in asked if q.get("short") and q["short"] in line), key=lambda q: len(q["short"]), default=None)
    return place(section, q["id"] if q else "")


def duties_of(topic: str) -> list[str]:
    """The duties that the questions of a topic are about, in the order of the questions."""
    from . import policy

    asked = {
        f"{q.get('section') or s['key']}.{q['id']}": q.get("ob") or [] for s in policy.STEPS for q in s["questions"]
    }
    here = [q for q, f in _OF_FIELD.items() if f["topic"] == topic]
    here += [q for q, (link, _) in ELSEWHERE.items() if link.endswith(f"topic={topic}")]
    return list(dict.fromkeys(o for q in here for o in asked.get(q, ())))


# ---------------------------------------------------------------- the whole page
def overview(
    org_id: str, sections: Mapping, proven: set[str] | None = None, not_ours: set[str] | None = None
) -> list[dict]:
    """Every topic: {"key", "title", "applies", "bad", "missing", "word", "more", "tone", "done", "proof": (n, of)}.
    proven, not_ours: the duties with a proof, and those that do not apply."""
    raw, saved = storage.policy_raw(org_id), every(org_id)
    systems = storage.list_sources(org_id)
    which, out = applies(sections), []
    for t in TOPICS:
        row = {"key": t["key"], "title": t["title"], "applies": which[t["key"]], "bad": [], "missing": [], "done": True}
        if which[t["key"]] == "no":
            out.append(row | {"word": "Does not apply", "more": 0, "tone": "none", "proof": (0, 0)})
            continue
        row |= state(t["key"], sections, raw, (saved.get(t["key"]) or {}).get("facts") or {}, systems, org_id)
        if row["applies"] == "ask" and not row["bad"] and not (saved.get(t["key"]) or {}).get("facts"):
            row["missing"] = ["whether it applies to you"]  # the profile asks it, so the questions wait
        need = [d for d in duties_of(t["key"]) if d not in (not_ours or ())]
        n = sum(d in (proven or ()) for d in need)
        left = [*row["bad"], *[f"Missing: {m}" for m in row["missing"]]]
        seen = bool(need) and n == len(need)
        word = left[0] if left else "Proof seen" if seen else "Self-declared, no proof yet"
        tone = "bad" if row["bad"] else "open" if left or not seen else "ok"
        out.append(row | {"word": word, "more": max(0, len(left) - 1), "tone": tone, "done": not left, "proof": (n, len(need))})  # fmt: skip
    return out


# ---------------------------------------------------------------- what a person sent
def read(fs: list[dict], form, facts: Mapping, raw: Mapping, systems: list[dict]) -> tuple[dict, dict, dict[str, str]]:
    """(the facts to keep, what the person wrote for the page that asks to correct it, {field: what is wrong}). A field that
    nobody touched keeps its older answer and is not kept as a fact of its own."""
    given, typed, wrong = dict(facts), {}, {}
    for f in fs:
        if f["kind"] == "tiers":
            continue
        x, why = _systems(form, systems) if f["kind"] == "systems" else _one(f, form, systems)
        pick = next((p for p in form.getlist(f"{f['id']}-pick") if p in f["picks"]), "")
        if pick and x and not why:
            why = {f["id"]: f"Fill it in, or choose “{f['picks'][pick]}”, but not both"}
        wrong |= why
        typed[f["id"]] = {"v": _safe(x.get("v"), why), "pick": pick, "who": _safe(x.get("who", ""), why)}
        x = {"pick": pick} if pick else x
        was = {k: v for k, v in value(f, facts, raw).items() if k not in ("by", "at", "taken")}
        said = older(f, raw) if f["id"] not in facts else []
        sure = not x or sum(o["said"] == "Yes" for o in said) == len(f["old"])
        if f["id"] in facts or x != was or not sure:
            given[f["id"]] = x
    for f in fs:
        if (given.get(f.get("part_of") or "") or {}).get("pick"):
            given.pop(f["id"], None)
    return given, typed, wrong


def _safe(v, why: dict[str, str]):
    """What a person wrote, for the page that asks to correct it: never a personal number or a key."""
    if any(map(ownwords.holds_value, why.values())):
        return ""
    return "" if isinstance(v, str) and ownwords.holds_value(ownwords.text_fault(v, strict=False)) else v


def _one(f: dict, form, systems: list[dict]) -> tuple[dict, dict[str, str]]:
    """One field: (what it holds, {field: what is wrong})."""
    fid, kind = f["id"], f["kind"]
    line = lambda k, size=TEXT: " ".join(t.split())[: size * 9] if isinstance(t := form.get(k), str) else ""  # noqa: E731
    v = line(fid)
    if kind == "checks":
        ticked = [k for k in f["options"] if k in form.getlist(fid)]
        return ({"v": ticked} if ticked else {}), {}
    if kind == "one":
        return ({"v": v} if v in f["options"] else {"pick": v} if v in f["picks"] else {}), {}
    if kind == "way":
        who = line(f"{fid}-who")
        if v == NOT:
            return {"pick": NOT}, {}
        fault = ownwords.text_fault(who, TEXT, strict=False) if v == "hand" else ""
        kept = {"who": who} if v == "hand" and who else {}
        return ({"v": v, **kept} if v in WAYS else {}), ({fid: fault} if fault else {})
    if kind == "system":
        if name := next((s["name"] for s in systems if s["id"] == v), ""):
            return {"v": v, "who": name}, {}
        v = line(f"{fid}-who")
    if not v:
        return {}, {}
    if kind == "number":
        good = v.isascii() and v.isdigit() and 1 <= int(v) <= f["most"]
        return {"v": int(v) if good else v}, {} if good else {fid: f"Write a whole number from 1 to {f['most']}"}
    if kind == "date":
        return {"v": v}, _date_fault(fid, v)
    if kind == "url" or (kind == "doc" and re.match(r"(https?://|www\.)", v, re.I)):
        v = v if "://" in v or kind == "doc" and not v.lower().startswith("www.") else f"https://{v}"
        fault = ownwords.link_fault(v) or ("" if "." in v.split("/")[2] else "Write the whole address of the page")
    elif kind == "email":
        fault = ownwords.text_fault(v, TEXT, strict=False)
        fault = fault or ("" if EMAIL.fullmatch(v) else "Write an e-mail address, for example: privacy@example.org")
    elif kind == "phone":
        fault = ownwords.text_fault(v, TEXT, strict=False)
        fault = fault or ("" if PHONE.fullmatch(v) else "Write a phone number with 5 to 15 digits")
    else:
        fault = ownwords.text_fault(v, f.get("size", TEXT), strict=False)
        if not fault and declared.is_nothing(v):
            fault = "This says nothing yet. Write it, or leave the field empty"
    return {"v": v}, {fid: fault} if fault else {}


EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s.]{2,}")
PHONE = re.compile(r"\+?(?:[ ()/-]*\d){5,15}")


def _date_fault(fid: str, v: str) -> dict[str, str]:
    try:
        day = date.fromisoformat(v)
    except ValueError:
        return {fid: "Write the day as a date, for example 2026-11-30"}
    if day > date.today():
        return {fid: "This day is still to come. Write the day when it was done"}
    return {} if day.year >= 2000 else {fid: "Write a day after the year 2000"}


def _systems(form, systems: list[dict]) -> tuple[dict, dict[str, str]]:
    out, wrong = {}, {}
    for s in systems:
        how, on = str(form.get(f"how-{s['id']}") or ""), str(form.get(f"on-{s['id']}") or "").strip()
        if how not in DELETES:
            continue
        out[s["id"]] = {"how": how, **({"on": on} if on and how != NOT else {})}
        if on and how != NOT:
            wrong |= _date_fault(f"on-{s['id']}", on)
    return ({"v": out} if out else {}), wrong


def read_tiers(form, raw: Mapping, custom=()) -> dict | None:
    """The stricter rules for types of data as the person wants them, or None when nothing changed. A rule is never looser
    than the default."""
    was = raw.get("protection")
    was = dict(was) if isinstance(was, dict) else {}
    choices = tier_choices(custom)
    chosen = {
        c: t
        for c, t in zip(form.getlist("tier_cat"), form.getlist("tier_to"), strict=False)
        if c in choices and t in [k for k, _ in choices[c]["to"]]
    }
    notes = {k: v for k, v in was.items() if k in ("stricter_note", "stricter_link")}
    new = {"stricter": "Yes" if chosen else "No", **{TIER_Q + c: t for c, t in chosen.items()}, **notes}
    if not chosen and was.get("stricter") != "Yes":
        return None
    return None if new == was else new


def tier_choices(custom=()) -> dict[str, dict]:
    """{type: {"name", "now": the default in words, "to": [(level, words)]}} for every type that can be made stricter."""
    from . import policy

    rows = [q for q in policy.STEP["protection"]["questions"] if q["id"].startswith(TIER_Q)]
    return {
        q["id"][len(TIER_Q) :]: {"name": q["text"], "now": q["help"].removeprefix("Default: "), "to": [(t, q["labels"][t]) for t in q["options"][1:]]}
        for q in [*rows, *policy.own_rows(custom)]
        if len(q["options"]) > 1
    }  # fmt: skip


def chosen_tiers(raw: Mapping, custom=()) -> list[tuple[str, str]]:
    was = raw.get("protection")
    if not isinstance(was, dict) or was.get("stricter") != "Yes":
        return []
    return [
        (c, was[TIER_Q + c]) for c, x in tier_choices(custom).items() if was.get(TIER_Q + c) in [t for t, _ in x["to"]]
    ]
