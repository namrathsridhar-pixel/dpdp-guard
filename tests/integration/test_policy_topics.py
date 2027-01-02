"""Policies with facts: a date, a name, a number or a document in place of a promise. An older answer stays until a person
gives the fact, and it never becomes one by itself. Every name here is made up."""

import html
import random
import re
import time
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from helpers import as_user
from test_activity_pages import CONSENT, Shop, fields, good, text

from bench.corpus import aadhaar
from dpdp_guard import (
    activities,
    activity_form,
    demo,
    demo_data,
    demo_db,
    issues,
    notices,
    policy,
    scenarios,
    steps,
    storage,
    topics,
    vendors,
)

P = "/records/policies"
TODAY = date.today()
AGO = lambda days: (TODAY - timedelta(days=days)).isoformat()  # noqa: E731
EVERYTHING = {  # a made-up profile for which every topic and every question applies
    "name": "Vidya Online Academy",
    "sectors": ["education", "health", "banking", "shop"],
    "people": ["customers", "children", "guardian"],
    "users": "over_2_crore",
    "abroad": "yes",
    "sdf": "yes",
    "sdf_on": AGO(30),
    "benefits": "yes",
    "manager": "no",
    "body": "no",
    "is_manager": "no",
}


@pytest.fixture
def shop(env):
    return Shop(env)


def older(section, **answers):
    """What an earlier version of the questionnaire saved."""
    storage.policy_save(section, answers, "Asha")


def profile(**more):
    storage.policy_save("profile", {**EVERYTHING, **more}, "Asha")


def form(shop, topic):
    return fields(shop.c.get(f"{P}?topic={topic}").text, "tform")


def form_of(shop, topic):
    return re.search(r'<form[^>]*id="tform".*?</form>', shop.c.get(f"{P}?topic={topic}").text, re.S)[0]


def post(shop, topic, c=None, **given):
    data = form(shop, topic)
    for k, v in given.items():
        data[k.replace("__", "-")] = v if isinstance(v, list) else [v]
    return (c or shop.c).post(f"{P}/{topic}", data=data, follow_redirects=False)


def check(rid):
    return next(c for c in policy.checks(storage.policy_get()) if c["rule_id"] == rid)


def row(topic):
    return next(r for r in topics.overview("default", policy.upgraded(storage.policy_get())) if r["key"] == topic)


def facts(topic):
    return (topics.every().get(topic) or {"facts": {}})["facts"]


# ---------------------------------------------------------------- an older answer
def test_an_older_yes_stays_and_asks_for_the_date(shop):
    older("security", access_control="Yes")
    page = text(shop.c.get(f"{P}?topic=security").text)
    assert re.search(r"You said yes on \d{1,2} \w+ \d{4} *\. Add the date to prove it\.", page)
    assert "Missing: when access was last checked" in page
    assert storage.policy_get()["security"]["access_control"] == "Yes" and not facts("security")


def test_an_older_no_stays_an_issue_until_the_fact_is_there(shop):
    older("security", access_control="No")
    user = {"id": "x", "name": "x", "roles": ["admin"]}
    titles = lambda: [i["title"] for i in issues.every("default", user) if i["open"]]
    assert "Access control: your answer is No" in titles()
    page = text(shop.c.get(f"{P}?topic=security").text)
    assert "You said no on" in page and "It stays an issue until you answer here." in page
    assert row("security")["word"] == "You said no: Access control"
    assert post(shop, "security", access_checked=AGO(5)).status_code == 303
    assert "Access control: your answer is No" not in titles()
    assert storage.policy_get()["security"]["access_reviewed"] == AGO(5)


ALL_YES = {
    "rights": dict.fromkeys(("access", "correction_erasure", "nomination", "means_published"), "Yes"),
    "security": {q["id"]: "Yes" for q in policy.questions("security") if q["kind"] == "yn"},
    "breach": {"board_without_delay": "Yes", "notify_principals": "Yes", "cert_in": "Yes"},
    "retention": dict.fromkeys(("erase_when_done", "backups_erased", "keep_logs", "erase_after_minimum"), "Yes"),
    "consent": {q["id"]: "Yes" for q in policy.questions("consent") if q["kind"] == "yn"},
    "children": {"no_detriment": "Yes", "no_tracking": "Yes", "guardian_check": "Yes"},
    "sdf": dict.fromkeys(("dpo_india", "auditor", "dpia", "audit_report", "algorithms", "localisation"), "Yes"),
}


def test_an_older_answer_never_becomes_a_date_a_name_or_a_document(shop):
    profile()
    for section, answers in ALL_YES.items():
        older(section, **answers)
    before = {c["rule_id"]: (c["outcome"], c["evidence"]) for c in policy.checks(storage.policy_get())}
    for t in topics.TOPICS:
        sent = form(shop, t["key"])
        said = {k: v for k, v in sent.items() if k not in ("seen", "seen_tiers", "loan_app") and v not in ([""], [])}
        assert not said, (t["key"], said)
        assert shop.c.post(f"{P}/{t['key']}", data=sent, follow_redirects=False).status_code == 303
        assert facts(t["key"]) == {}, t["key"]
    assert {c["rule_id"]: (c["outcome"], c["evidence"]) for c in policy.checks(storage.policy_get())} == before


def test_the_same_fact_from_before_is_shown_as_it_was(shop):
    older(
        "contacts",
        dpo_name="Privacy desk",
        dpo_email="privacy@vidya.example",
        grievance_email="help@vidya.example",
        grievance_url="",
        response_days=30,
    )
    older("breach", owner="Head of security", plan="Breach plan v2", tested="2026-03-01")
    sent = form(shop, "requests")
    assert sent["contact_name"] == ["Privacy desk"] and sent["reply_days"] == ["30"]
    sent = form(shop, "breach")
    assert (sent["leads"], sent["plan"], sent["plan_tested"]) == (
        ["Head of security"],
        ["Breach plan v2"],
        ["2026-03-01"],
    )
    assert "From your earlier answers." in text(shop.c.get(f"{P}?topic=breach").text)


def test_words_notes_and_links_of_before_are_shown_and_stay_open(shop):
    older(
        "security",
        access_control="",
        access_control_other="Only in the office",
        continuity="Yes",
        continuity_note="See the plan",
        continuity_link="https://wiki.example/backup",
    )
    page = shop.c.get(f"{P}?topic=security").text
    assert "“Only in the office”" in text(page) and "“See the plan”" in text(page)
    assert 'href="https://wiki.example/backup"' in page


def test_an_older_answer_that_another_page_asks_now_is_still_shown(shop):
    older("vendor_terms", contract_safeguards="No", uses_vendors="Yes")
    older("notice", itemised="Yes")
    page = shop.c.get(P).text
    block = text(page[page.index('id="earlier"') :])
    assert "No," in block and "Yes," in block and "Vendors, what the contract says" in block and "Notices" in block


def test_more_hours_than_the_law_gives_stay_an_issue_until_somebody_tells_the_board(shop):
    older("breach", owner="Head of security", board_report_hours=96)
    assert "96 hours" in str(check("POL-003")["evidence"]) and "96 hours" in row("breach")["bad"][0]
    assert "You said 96 hours for the report to the Board. The law gives 72." in text(form_of(shop, "breach"))
    post(shop, "breach", plan="Breach plan, version 2")
    assert check("POL-003")["outcome"] == "Failed"  # the plan says nothing about the Board
    post(shop, "breach", tells_board="Head of security")
    assert check("POL-003")["outcome"] == "Needs Review" and "hours" not in str(check("POL-003")["evidence"])


# ---------------------------------------------------------------- facts where the checks look
@pytest.mark.parametrize(
    "topic, given, answers",
    [
        ("requests", {"contact_email": "privacy@vidya.example"}, {"contacts.dpo_email": "privacy@vidya.example"}),
        ("requests", {"reply_days": "30"}, {"contacts.response_days": 30}),
        ("requests", {"published_at": "vidya.example/privacy", "published": ["contact", "means"]}, {"contacts.published": "Yes", "rights.means_published": "Yes"}),
        ("requests", {"see": "product", "correct": "hand", "correct__who": "Learner support", "nominate": "not"},
         {"rights.access": "Yes", "rights.correction_erasure": "Yes", "rights.nomination": "No"}),
        ("consent", {"proof_in__who": "Paper forms in the office"}, {"consent.records": "Yes"}),
        ("consent", {"stop_days": "2"}, {"consent.stop_on_withdrawal": "Yes", "consent.stop_on_objection": "Yes"}),
        ("consent", {"stop_days__pick": "not"}, {"consent.stop_on_withdrawal": "No", "consent.stop_on_objection": "No"}),
        ("security", {"logs_months": "12"}, {"security.monitoring": "Yes", "security.logs_one_year": "Yes", "retention.keep_logs": "Yes", "retention.erase_after_minimum": "Yes"}),
        ("security", {"logs_months": "6"}, {"security.monitoring": "Yes", "security.logs_one_year": "No", "retention.keep_logs": "No"}),
        ("security", {"logs_months__pick": "not"}, {"security.monitoring": "No", "security.logs_one_year": "No", "retention.keep_logs": "No"}),
        ("security", {"logs_months__pick": "always"}, {"security.logs_one_year": "Yes", "retention.erase_after_minimum": "No"}),
        ("security", {"backup_tested": AGO(9)}, {"security.continuity": "Yes", "security.restore_tested": AGO(9)}),
        ("security", {"backup_tested__pick": "not"}, {"security.continuity": "No", "security.restore_tested": ""}),
        ("security", {"sector_rule__pick": "none"}, {"vendor_terms.sector_transfer_rules": "Yes"}),
        ("breach", {"leads": "Head of security", "tells_board": "Head of security"}, {"breach.owner": "Head of security", "breach.board_without_delay": "Yes"}),
        ("breach", {"tells_people__pick": "not"}, {"breach.notify_principals": "No"}),
        ("deleting", {"backups_days": "30"}, {"retention.backups_erased": "Yes"}),
        ("deleting", {"inactive_years": "3", "warned_by": "E-mail"}, {"retention.erase_inactive": "Yes", "retention.notice_48h": "Yes"}),
        ("deleting", {"inactive_years": "5"}, {"retention.erase_inactive": "No"}),
        ("children", {"harm_who": "Head of courses", "harm_on": AGO(3)}, {"children.no_detriment": "Yes"}),
        ("children", {"guardian_paper": "court"}, {"children.guardian_check": "Yes"}),
        ("children", {"guardian_paper": "not"}, {"children.guardian_check": "No"}),
        ("sdf", {"officer_city": "Pune", "auditor__pick": "not"}, {"sdf.dpo_india": "Yes", "sdf.auditor": "No"}),
        ("benefits", {"standard_lawful": "Order 12 of 2026"}, {"consent.benefit_lawful": "Yes"}),
    ],
)  # fmt: skip
def test_a_fact_answers_the_question_behind_it(shop, topic, given, answers):
    profile()
    assert post(shop, topic, **given).status_code == 303
    now = policy.upgraded(storage.policy_get())
    for q, said in answers.items():
        section, name = q.split(".")
        assert now[section][name] == said, q


def test_a_fact_that_is_taken_out_leaves_the_question_open(shop):
    older("security", access_control="Yes")
    post(shop, "security", access_checked=AGO(5))
    post(shop, "security", access_checked="")
    assert storage.policy_get()["security"]["access_control"] == ""
    assert "Access control" in str(check("POL-011")["evidence"])


def test_logs_shorter_than_a_year_are_an_issue_and_the_number_is_asked_once(shop):
    post(shop, "security", logs_months="6")
    assert row("security")["word"] == "Logs are kept for 6 months. At least 12 are needed"
    page = "".join(shop.c.get(f"{P}?topic={t['key']}").text for t in topics.TOPICS)
    assert page.count('name="logs_months"') == 1 and "logs" not in text(form_of(shop, "deleting")).lower()


def test_what_a_scan_sees_is_not_asked(shop):
    page = "".join(shop.c.get(f"{P}?topic={t['key']}").text for t in topics.TOPICS)
    assert not re.search(r'name="[^"]*encrypt', page)
    sid = storage.save_source(None, "database", "Course data", "sqlite:///x.db", {}, "Asha")
    assert "A scan looks at encryption in Course data." in text(shop.c.get(f"{P}?topic=security").text)
    post(shop, "security", access_checked=AGO(5))
    assert "Encryption" in str(check("POL-011")["evidence"])  # no scan is finished: still open
    storage.create_scan("s1", "", "", "Course data", source_id=sid)
    storage._exec("UPDATE scans SET status='done' WHERE id='s1'")
    assert "Encryption" not in str(check("POL-011")["evidence"])


def test_the_way_of_deleting_is_said_for_each_system(shop):
    a = storage.save_source(None, "database", "Course data", "sqlite:///x.db", {}, "Asha")
    b = storage.save_source(None, "repo", "Course app", "https://git.example/app", {}, "Asha")
    assert "Missing: how data is deleted in Course app" in text(shop.c.get(f"{P}?topic=deleting").text)
    post(shop, "deleting", **{f"how__{a}": "auto", f"on__{a}": AGO(2)})
    assert storage.policy_get()["retention"]["erase_when_done"] == ""
    post(shop, "deleting", **{f"how__{b}": "not"})
    assert storage.policy_get()["retention"]["erase_when_done"] == "No"
    assert row("deleting")["word"] == "No way to delete in Course app yet"
    post(shop, "deleting", **{f"how__{b}": "hand"})
    assert storage.policy_get()["retention"]["erase_when_done"] == "Yes"


def test_the_yearly_duties_of_a_significant_data_fiduciary(shop):
    profile(sdf_on=AGO(800))
    post(shop, "sdf", dpia_on=AGO(20))
    assert policy.upgraded(storage.policy_get())["sdf"]["dpia"] == ""  # the audit is open
    post(shop, "sdf", audit_on=AGO(500))
    assert policy.upgraded(storage.policy_get())["sdf"]["dpia"] == "No"
    assert "The last audit was more than 12 months ago" in row("sdf")["bad"]
    post(shop, "sdf", audit_on=AGO(10))
    assert policy.upgraded(storage.policy_get())["sdf"]["dpia"] == "Yes"
    user = {"id": "x", "name": "x", "roles": ["admin"]}
    due = {d["what"]: d["day"] for d in steps.due_soon("default", user, policy.upgraded(storage.policy_get()))}
    assert due["Next impact assessment"] == (TODAY + timedelta(days=345)).isoformat() and "Next audit" in due


def test_in_the_first_year_the_first_assessment_is_still_to_come(shop):
    profile(sdf_on=AGO(30))
    post(shop, "sdf", dpia_on__pick="not", audit_on__pick="not")
    assert policy.upgraded(storage.policy_get())["sdf"]["dpia"] == ""
    assert "the last impact assessment" in row("sdf")["missing"]
    assert "The first one is due by" in text(shop.c.get(f"{P}?topic=sdf").text)


# ---------------------------------------------------------------- what the other records say
NOTICE = {"name": "Privacy notice", "version": "3", "valid_from": "2026-01-01", "link": "", "earlier": "sent", "earlier_on": "", "answers": {}}  # fmt: skip


def test_the_questions_about_the_notice_are_read_from_it(shop):
    older("notice", board="No", itemised="Yes")
    nid = notices.save(NOTICE, "Asha")
    assert storage.policy_get()["notice"]["board"] == "No"  # nobody has read a text yet
    at = {
        "state": "done",
        "missed": [],
        "points": {k: {"state": "found", "said": "x", "reason": ""} for k in notices.POINTS},
    }
    notices.found(nid, at)
    now = storage.policy_get()["notice"]
    assert (now["board"], now["itemised"], now["earlier_consent"]) == ("Yes", "Yes", "Yes")
    for part in ("WEB-NOT-005", "WEB-NOT-002"):
        at["points"][part] = {"state": "missing", "said": "", "reason": "no_phrase_match"}
    notices.found(nid, at)
    now = storage.policy_get()["notice"]
    assert now["itemised"] == ""  # a word that was not found is a question, never a "No"
    assert now["board"] == "No"  # and it does not take an older "No" away


def test_an_older_no_about_the_register_ends_when_the_register_says_it(shop):
    older("consent", legitimate_use="No", necessary_only="No")
    assert shop.c.post("/records/register/new", data=good(data=["NAME", "HEALTH"])).status_code == 200
    now = storage.policy_get()["consent"]
    assert now["legitimate_use"] == "Yes" and now["necessary_only"] == "No"
    (a,) = activities.every()
    page = shop.c.get(f"/records/register/{a['id']}").text
    assert 'name="why-HEALTH"' in page and "Why do you need it?" in text(page)
    data = fields(page) | {"why-HEALTH": ["To plan the sports day"]}
    shop.c.post(f"/records/register/{a['id']}", data=data)
    assert storage.policy_get()["consent"]["necessary_only"] == "Yes"
    assert (
        next(d for d in activities.every()[0]["data"] if d["category"] == "HEALTH")["why"] == "To plan the sports day"
    )


def test_an_exemption_is_chosen_in_the_activity_and_only_shown_here(shop):
    profile(sectors=["education"])
    shop.c.post("/records/register/new", data=good(exempt="A3", people=["children"]))
    page = text(shop.c.get(f"{P}?topic=children").text)
    assert "Exemption: Educational institution." in page and "Enrol learners" in page
    assert storage.policy_get()["children"]["school_exemption"] == "Yes"
    assert "how the parent is checked" not in row("children")["missing"]


def test_the_page_opens_with_every_older_answer_there_is(shop):
    """Every question of the older questionnaire answered Yes, then No: no topic may break."""
    profile()
    for said in ("Yes", "No"):
        for step in policy.STEPS:
            if step["key"] in ("organisation", "processors", "purposes"):
                continue
            storage.policy_save(
                step["key"],
                {q["id"]: said for q in step["questions"] if q["kind"] == "yn" and not q.get("section")},
                "Asha",
            )
        storage.policy_save("vendor_terms", {q["id"]: said for q in policy.questions("vendor_terms")}, "Asha")
        for t in topics.TOPICS:
            assert shop.c.get(f"{P}?topic={t['key']}").status_code == 200


def test_nothing_changes_for_an_organisation_that_saved_no_fact(shop):
    for section, answers in ALL_YES.items():
        older(section, **answers)
    raw, now = storage.policy_raw(), storage.policy_get()
    assert {k: now[k] for k in ALL_YES} == {k: raw[k] for k in ALL_YES}


# ---------------------------------------------------------------- the page
def test_five_topics_and_up_to_three_more(shop):
    profile(people=["customers"], sdf="no", benefits="no")
    page = shop.c.get(P).text
    assert [html.unescape(t) for t in re.findall(r'aria-expanded="false"><span>(.*?)</span>', page)] == [
        "Requests and complaints", "Consent", "Security", "Breach", "Deleting"]  # fmt: skip
    assert (
        text(page).count("Does not apply, as your profile says.") == 3
        and "<form" not in page.split('id="t-requests"')[1]
    )
    profile()
    assert shop.c.get(P).text.count('aria-expanded="false"><span>') == 8


def test_a_topic_that_may_not_apply_asks_for_the_profile_first(shop):
    page = text(shop.c.get(P).text)
    assert page.count("Missing: whether it applies to you") == 3
    assert "Your profile does not say yet whether this applies to you." in text(shop.c.get(f"{P}?topic=sdf").text)


def test_one_topic_is_open_at_a_time_and_asks_at_most_seven_questions_first(shop):
    profile()
    for t in topics.TOPICS:
        page = shop.c.get(f"{P}?topic={t['key']}").text
        assert page.count('id="tform"') == 1 and page.count('aria-expanded="true"><span>') == 1
        first = re.search(r'id="tform".*?</form>', page, re.S)[0].split('<details class="mo"')[0]
        assert 1 <= first.count("<fieldset") <= topics.MOST, t["key"]


def test_the_words_for_the_state_of_a_topic(shop):
    profile(people=["customers"], sdf="no", benefits="no")
    assert row("breach")["word"] == "Missing: who leads" and row("breach")["more"] == 3
    post(
        shop,
        "breach",
        leads="Head of security",
        tells_board="Head of security",
        tells_people="Learner support",
        plan="Breach plan, version 2",
    )
    assert row("breach")["word"] == "Self-declared, no proof yet"
    every = policy.upgraded(storage.policy_get())
    proven = set(topics.duties_of("breach"))
    said = {r["key"]: r["word"] for r in topics.overview("default", every, proven)}
    assert said["breach"] == "Proof seen" and said["sdf"] == "Does not apply"
    post(shop, "breach", leads="", leads__pick="not")
    assert row("breach")["word"] == "Nobody leads a breach yet"


@pytest.mark.parametrize(
    "topic, given, said",
    [
        ("security", {"access_checked": (TODAY + timedelta(days=2)).isoformat()}, "This day is still to come"),
        ("security", {"access_checked": "last spring"}, "Write the day as a date"),
        ("security", {"access_checked": AGO(5), "access_checked__pick": "not"}, "but not both"),
        ("security", {"logs_months": "a year"}, "Write a whole number"),
        ("security", {"government": "none"}, "This says nothing yet"),
        ("requests", {"contact_email": "privacy desk"}, "Write an e-mail address"),
        ("requests", {"contact_phone": "call us"}, "Write a phone number"),
        ("requests", {"published_at": "https://x.example/p?token=abc"}, "holds a password or a key"),
        ("requests", {"see": "hand", "see__who": "9" * 200}, "At most 160 characters"),
    ],
)
def test_a_fault_says_what_to_correct_and_saves_nothing(shop, topic, given, said):
    r = post(shop, topic, **given)
    assert r.status_code == 400 and said in text(r.text) and "Not saved yet" in text(r.text)
    assert facts(topic) == {}


def test_a_real_number_is_refused_and_never_shown_again(shop):
    number = aadhaar(random.Random(7))
    r = post(shop, "breach", leads=f"Asha {number}", plan="Breach plan, version 2")
    assert r.status_code == 400 and number not in r.text and "Breach plan, version 2" in r.text
    for topic, field in (
        ("security", "logs_months"),
        ("security", "access_checked"),
        ("requests", "contact_phone"),
        ("requests", "contact_email"),
    ):
        r = post(shop, topic, **{field: number})
        assert r.status_code == 400 and number not in r.text, field
    r = post(shop, "requests", see="hand", see__who=f"Asha {number}")
    assert r.status_code == 400 and number not in r.text
    assert number not in str([dict(x) for x in storage._all("SELECT * FROM audit")])


def test_who_and_when_stay_with_the_fact_and_the_history_shows_both_values(shop):
    post(shop, "security", access_checked=AGO(9), trained_on=AGO(20))
    at = facts("security")["trained_on"]["at"]
    post(shop, "security", c=shop.as_("eng"), access_checked=AGO(1))
    now = facts("security")
    assert now["trained_on"]["at"] == at and now["access_checked"]["by"] != now["trained_on"]["by"]
    page = shop.c.get(f"{P}?topic=security").text
    said = text(page[page.index('id="history"') :])
    from dpdp_guard import dates

    assert f"{dates.day(AGO(9))} → {dates.day(AGO(1))}" in said
    assert "No proof yet." in text(page)


def test_somebody_was_faster(shop):
    late = form(shop, "breach") | {"leads": ["Learner support"]}
    post(shop, "breach", leads="Head of security")
    r = shop.c.post(f"{P}/breach", data=late)
    assert r.status_code == 409 and "Learner support" in r.text
    assert facts("breach")["leads"]["v"] == "Head of security"


def test_a_stricter_rule_for_a_type_of_data(shop):
    post(shop, "security", tier_cat=["PHONE"], tier_to=["A"])
    assert policy.stricter_tiers(storage.policy_get()) == {"PHONE": "A"}
    sent = form(shop, "security")
    assert sent["tier_cat"][0] == "PHONE"
    sent["tier_cat"][0] = ""
    shop.c.post(f"{P}/security", data=sent)
    assert policy.stricter_tiers(storage.policy_get()) == {}


def test_a_demo_covers_own_facts_only_while_it_is_loaded(shop, monkeypatch):
    now = time.time()
    with monkeypatch.context() as m:
        m.setattr(topics, "time", SimpleNamespace(time=lambda: now - 100))  # said before the demo
        post(shop, "breach", leads="Head of courses", plan="Breach plan, version 2")
        post(shop, "requests", reply_days="14")
    with storage.together() as conn:
        demo_data.fill(conn, [], scenarios.POLICY["negative"], "Priya", "default")
    demo_says = scenarios.POLICY["negative"]
    assert storage.policy_get()["contacts"]["response_days"] == demo_says["contacts"]["response_days"] != 14
    assert facts("breach") == {} and "Head of courses" not in form_of(shop, "breach")
    with monkeypatch.context() as m:
        m.setattr(topics, "time", SimpleNamespace(time=lambda: now + 100))
        post(shop, "breach", tells_people="Learner support")  # a fact that a person adds meanwhile is their own
    demo_data.remove("Priya")
    assert storage.policy_get()["contacts"]["response_days"] == 14
    assert {k: x["v"] for k, x in facts("breach").items()} == {
        "leads": "Head of courses", "plan": "Breach plan, version 2", "tells_people": "Learner support"}  # fmt: skip
    assert set(storage.policy_raw()) == {"_meta"}


def test_the_example_of_one_page_keeps_a_topic_with_facts(shop):
    post(shop, "requests", reply_days="14")
    r = demo.load_demo_data("policy", "Priya")
    assert r["kept"] == 1 and storage.policy_get()["contacts"]["response_days"] == 14


def test_the_demo_of_a_database_leaves_own_facts_alone(shop):
    post(shop, "requests", reply_days="14")
    with storage.together() as conn:
        assert demo_db._records(conn, "negative", "", "Priya", "default") is None
    assert storage.policy_get()["contacts"]["response_days"] == 14 and not storage.register_rows()


def test_not_yet_asks_for_no_proof(shop):
    post(shop, "security", backup_tested__pick="not", trained_on="2026-09-14")
    page = shop.c.get(f"{P}?topic=security").text
    part = lambda q: text(re.search(rf'<fieldset[^>]*id="q-{q}".*?</fieldset>', page, re.S)[0])
    assert "No proof yet." in part("trained_on") and "Proof" not in part("backup_tested")
    assert "No proof" not in part("backup_tested") and "Priya" in part("backup_tested")
    assert "?:" not in text(page)


def test_an_older_no_under_more_details_is_open_to_see(shop):
    profile()
    more = lambda: re.search(r'<details class="mo"[^>]*>', form_of(shop, "security"))[0]
    assert " open" not in more()
    older("vendor_terms", transfers_checked="No")
    assert " open" in more()


def test_who_may_not_change_the_records_can_only_read(shop):
    c = shop.as_("asha")
    assert c.post(f"{P}/breach", data={"leads": "x y"}).status_code == 403 and not facts("breach")
    r = c.get(f"{P}?topic=breach")
    assert r.status_code == 200 and "You can read this page." in text(r.text) and 'type="submit">Save' not in r.text
    assert all(
        " disabled" in x
        for x in re.findall(r"<input [^>]*>", r.text.split('id="tform"')[1].split("</form>")[0])
        if "hidden" not in x
    )
    assert shop.c.post(f"{P}/nothing", data={}).status_code == 404


@pytest.mark.parametrize("step, to", [
    ("security", "topic=security"), ("retention", "topic=deleting"), ("rights", "topic=requests"), ("contacts", "topic=requests"),
    ("organisation", "/profile"), ("notice", "/records/notices"), ("purposes", "/records/register"), ("processors", "/records/vendors"),
    ("protection", "topic=security#q-tiers"), ("review", P), ("nothing", P),
])  # fmt: skip
def test_a_saved_link_of_the_older_questionnaire_leads_on(shop, step, to):
    assert to in shop.c.get(f"{P}?step={step}", follow_redirects=False).headers["location"]


def test_an_issue_leads_to_its_question(shop):
    older("rights", nomination="No")
    user = {"id": "x", "name": "x", "roles": ["admin"]}
    (i,) = [i for i in issues.every("default", user) if i["lead"] == "POL-010" and i["result"] == "fix"]
    assert f"{P}?topic=requests#q-ways" in shop.c.get(f"/issues/{i['id']}").text


# ---------------------------------------------------------------- nothing is asked twice
def test_every_question_of_the_older_questionnaire_has_one_new_place():
    places = [
        q
        for f in topics.FIELD.values()
        for q in {*f["old"], *([f["same"]] if f["same"] else []), *f.get("gives", {}).values()}
    ]
    places += [*topics.ELSEWHERE, *topics.GONE]
    twice = {q for q in places if places.count(q) > 1} - {"sdf.dpia"}  # an assessment and an audit: two dates, one duty
    assert not twice
    asked = {
        f"{q.get('section') or s['key']}.{q['id']}"
        for s in policy.STEPS
        for q in s["questions"]
        if not q.get("profile")
    }
    asked = {q for q in asked if not q.startswith("protection.tier_")}
    assert asked == {q for q in places if q in asked} and not set(places) - asked


# Every field of every form of the records, and the fact that it asks for in words of this test. A field that is not here
# fails the test, and so does a fact that two fields ask for.
FACTS = {
    "profile": {
        "name": "name of the organisation", "sectors": "what it does", "sectors_other": "", "sector_other": "", "people": "whose data it holds", "people_other": "",
        "people_unsure": "", "users": "how many users", "users_on": "day when users were counted", "abroad": "data abroad", "countries": "countries outside India", "sdf": "significant data fiduciary", "sdf_on": "day of the notification",
        "body": "government body or notified start-up", "body_ref": "the notification for it", "benefits": "benefits of the State", "is_manager": "is a consent manager",
        "manager": "works with a consent manager", "manager_name": "name of the consent manager", "exempt": "work that is exempt", "exempt_what": "", "vendors": "has vendors",
    },
    "activity": {
        "name": "what it does with data", "purpose": "purpose", "people": "people of the activity", "data": "types of the activity", "why-*": "why a delicate type is needed", "allowed_by": "who checked that no law forbids the purpose",
        "basis": "legal reason", "keep_n": "period", "keep_unit": "", "keep_start": "", "own_cat": "another period", "own_n": "", "own_unit": "", "own_start": "",
        "vendors": "who gets the data", "nobody": "", "new_vendor": "", "systems": "systems of the activity", "notice": "notice of the activity",
        "agree_at": "where people agree", "withdraw_at": "where they take it back", "longer": "law for a longer period", "nowhere": "", "law_n": "period of that law", "law_unit": "", "law_start": "",
        "hold": "legal hold", "hold_since": "start of the legal hold", "hold_until": "end of the legal hold", "hold_who": "who decided the legal hold", "decides": "used for decisions",
        "exempt": "exemption for children", "owner_id": "who looks after the entry",
    },
    "vendor": {
        "name": "name of a vendor", "does": "what a vendor does", "gets": "types a vendor gets", "country": "country of a vendor", "contract": "contract",
        "signed_on": "day of signing", "ends_on": "end of the contract", "role": "role of a vendor", "t-safeguards": "contract: safeguards", "t-breach": "contract: breach",
        "t-erase": "contract: deleting", "t-year": "contract: one year", "p-*": "", "contact": "contact at a vendor",
    },
    "notice": {
        "name": "name of a notice", "version": "version of a notice", "valid_from": "start of a notice", "link": "text of a notice", "file": "", "earlier": "people who agreed earlier",
        "earlier_on": "day the notice was sent", "p-*": "", "w-*": "",
    },
    "requests": {
        "contact_name": "who answers questions", "contact_email": "e-mail of the contact", "contact_phone": "phone of the contact", "complaint_email": "e-mail for complaints",
        "complaint_page": "page for complaints", "reply_days": "reply time", "published_at": "page with the contact", "published": "what that page says",
        "in_replies": "contact in each reply", "see": "how people see their data", "see-who": "", "correct": "how data is corrected", "correct-who": "",
        "nominate": "how people name another person", "nominate-who": "", "id_check": "check of who asks",
    },
    "consent": {
        "proof_in": "where the proof of consent is", "proof_in-who": "", "stop_days": "days until everything stops", "stop_who": "who checks that it stops",
        "outside_at": "proof of the form in an app", "outside_shows": "what that form shows", "emergency": "document for emergencies", "loan_app": "access of a loan app",
    },
    "security": {
        "access_checked": "last check of access", "logs_months": "months of logs", "second_step": "second step at sign-in", "trained_on": "last training",
        "backup_tested": "last test of a backup", "security_document": "security document", "government": "who answers the Government", "secret": "who checks what must stay secret", "board_letters": "who handles letters of the Board", "devices": "own phones",
        "accuracy_checked": "last check that data is right", "orders_who": "who watches orders about data abroad", "sector_rule": "stricter rule of the sector",
        "payment_data": "where payment data is", "tier_cat": "stricter rule for a type", "tier_to": "", "seen_tiers": "",
    },
    "breach": {
        "leads": "who leads a breach", "tells_board": "who tells the Board", "tells_people": "who tells the people", "tells_cert": "who tells CERT-In",
        "plan": "the breach plan", "plan_tested": "last test of the plan",
    },
    "deleting": {
        "how-*": "how each system deletes", "on-*": "last deleting in each system", "backups_days": "days until gone from backups", "inactive_years": "years of no contact",
        "warned_by": "warning before deleting",
    },
    "children": {
        "parent_check": "how a parent is checked", "parent_how": "how the check works in the product", "harm_who": "who looked at harm", "harm_on": "when harm was looked at",
        "tracking_who": "who looked at tracking", "tracking_on": "when tracking was looked at", "guardian_paper": "paper of a guardian",
    },
    "sdf": {
        "officer_city": "city of the officer", "officer_since": "officer since", "officer_reports": "officer reports to", "auditor": "the auditor", "auditor_since": "auditor since",
        "dpia_on": "last impact assessment", "audit_on": "last audit", "report_on": "report sent to the Board", "software_on": "last look at deciding software",
        "stays_in_india": "data that must stay in India",
    },
    "benefits": {f"standard_{k}": f"document: {k}" for k in ("lawful", "only_use", "only_needed", "told", "policy", "accountable")},
}  # fmt: skip


def test_no_fact_is_asked_twice_in_the_whole_product(shop):
    profile()
    sid = storage.save_source(None, "database", "Course data", "sqlite:///x.db", {}, "Asha")
    nid = notices.save(NOTICE, "Asha")
    notices.found(
        nid,
        {
            "state": "done",
            "missed": [],
            "points": {"WEB-NOT-005": {"state": "missing", "said": "", "reason": "no_phrase_match"}},
        },
    )
    shop.c.post("/records/register/new", data=good(data=["NAME", "HEALTH"], systems=[sid], decides="decide"))
    (a,) = activities.every()
    vid = vendors.save({"name": "Parcel Co", "contract": "signed"}, "Asha")
    pages = {
        "profile": "/profile",
        "activity": f"/records/register/{a['id']}",
        "vendor": f"/records/vendors/{vid}",
        "notice": f"/records/notices/{nid}",
        **{t["key"]: f"{P}?topic={t['key']}" for t in topics.TOPICS},
    }
    assert set(pages) == set(FACTS)
    asked: dict[str, str] = {}
    for name, url in pages.items():
        page = re.sub(r"<(dialog|template)\b.*?</\1>", "", shop.c.get(url).text, flags=re.S)
        seen = set()
        for tag in re.findall(r"<(?:input|select|textarea)\b[^>]*>", page):
            field = re.search(r'\bname="([^"]*)"', tag)
            if not field or 'type="hidden"' in tag or field[1].endswith("-pick"):
                continue
            key = field[1] if field[1] in FACTS[name] else re.sub(r"-.*", "-*", field[1])
            assert key in FACTS[name], f"{name}: nobody said which fact the field {field[1]} asks for"
            seen.add(key)
        for key in seen:
            if fact := FACTS[name][key]:
                assert fact not in asked, f"{fact} is asked on {asked[fact]} and on {name}"
                asked[fact] = name
        if name in topics.TOPIC:
            left = {k for k in FACTS[name] if k not in seen and FACTS[name][k]}
            assert not left, f"{name}: these fields are not on the page any more: {left}"
    assert len(asked) > 80


def test_no_two_questions_of_the_topics_have_the_same_words():
    words = [(f["group"], f["ask"].lower()) for f in topics.FIELD.values()]
    assert len(words) == len(set(words))
    titles = [g[0].lower() for t in topics.TOPICS for g in t["groups"].values()]
    assert len(titles) == len(set(titles))


_ = (CONSENT, activity_form, as_user)
