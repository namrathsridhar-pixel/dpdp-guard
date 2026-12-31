"""Requests and breaches: who may open it, one organisation at a time, and clocks that say only what the law says."""

import time

import pytest
from helpers import as_user, member

DAY = 86400


@pytest.fixture
def people(env):
    _, _, storage = env
    ids = {r: member(storage, r, [r])["id"] for r in ("admin", "compliance_manager", "engineering_manager", "viewer")}
    return (lambda role: as_user(env, ids[role])), storage


def opened(client, **form):
    r = client.post("/cases", data=form, follow_redirects=False)
    assert r.status_code == 303, r.text[:300]
    return r.headers["location"].rsplit("/", 1)[1]


def test_the_menu_shows_it_to_the_people_who_work_with_it(people):
    login, _ = people
    assert '<a href="/requests">' in login("compliance_manager").get("/home").text
    assert '<a href="/requests">' in login("admin").get("/home").text
    for role in ("engineering_manager", "viewer"):
        assert 'href="/requests"' not in login(role).get("/home").text


def test_others_cannot_read_a_case(people):
    login, _ = people
    cid = opened(login("compliance_manager"), type="grievance", title="Complaint 7")
    for role in ("engineering_manager", "viewer"):
        c = login(role)
        assert c.get("/requests").status_code == 403 and c.get(f"/requests/{cid}").status_code == 403
    assert "Complaint 7" in login("admin").get("/requests").text  # may look, not change
    assert login("admin").post("/cases", data={"type": "grievance"}).status_code == 403


def test_one_organisation_never_sees_the_cases_of_another(people):
    login, storage = people
    now = time.time()
    rec = {"type": "breach", "title": "Secret of B", "opened_at": now, "aware_at": now, "due_at": now + 9, "data": {}}
    cid = storage.add_case(rec, "x", "org-b")
    c = login("compliance_manager")
    assert "Secret of B" not in c.get("/requests").text and c.get(f"/requests/{cid}").status_code == 404
    assert c.post(f"/cases/{cid}/milestone", data={"milestone": "contain"}).status_code == 404
    assert c.post(f"/cases/{cid}/ticket", data={"summary": "chase them"}).status_code == 404
    oid = storage.add_outbox(cid, "ticket", {"summary": "of B"}, "x", "org-b")
    assert c.post(f"/outbox/{oid}/decide", data={"decision": "reject"}).status_code == 404
    assert "Secret of B" not in c.get("/alerts.json").text
    assert storage.get_case(cid, "org-b")["title"] == "Secret of B"


def test_ninety_days_is_law_only_for_a_complaint(people):
    login, storage = people
    c = login("compliance_manager")
    for kind, basis in (("grievance", "law"), ("rights_access", "policy"), ("rights_correction", "policy")):
        cid = opened(c, type=kind)
        cs = storage.get_case(cid)
        assert round((cs["due_at"] - cs["opened_at"]) / DAY) == 90
        html = c.get(f"/requests/{cid}").text
        assert f'data-basis="{basis}"' in html
        assert ("The law sets no number of days" in html) == (basis == "policy")


def test_your_own_published_reply_time_sets_the_clock(people):
    login, storage = people
    c = login("compliance_manager")
    storage.policy_save("contacts", {"response_days": 15}, "cara", "default")
    for kind in ("grievance", "rights_access"):
        cs = storage.get_case(opened(c, type=kind))
        assert round((cs["due_at"] - cs["opened_at"]) / DAY) == 15
    storage.policy_save("contacts", {"response_days": 400}, "cara", "default")  # longer than the law allows
    cs = storage.get_case(opened(c, type="grievance"))
    assert round((cs["due_at"] - cs["opened_at"]) / DAY) == 90


def test_each_notice_of_a_breach_lists_what_rule_7_asks_for(people):
    from dpdp_guard import rulepack

    lists = rulepack.load()["cases"]["types"]["breach"]["checklists"]
    assert "location" not in " ".join(lists["inform_people"]).lower()  # Rule 7(1): not asked for people
    first = " ".join(lists["intimate_board"]).lower()  # Rule 7(2)(a)
    assert all(w in first for w in ("nature", "extent", "timing", "location", "impact"))
    assert len(lists["inform_people"]) == 5 and len(lists["report_board"]) == 6
    login, storage = people
    c = login("compliance_manager")
    cid = opened(c, type="breach")
    assert c.post(f"/cases/{cid}/milestone", data={"milestone": "intimate_board"}).status_code == 400


def test_a_near_miss_has_its_own_entry_with_the_cert_in_clock(people):
    login, storage = people
    c = login("compliance_manager")
    cid = opened(c, type="incident", title="Phishing mail stopped")
    html = c.get(f"/requests/{cid}").text
    assert "CERT-In" in html and "within 6 hours" in html
    assert "not a duty under the DPDP Act" in html


def test_times_are_in_days_when_there_is_time_and_in_hours_when_there_is_not(people):
    login, storage = people
    c = login("compliance_manager")
    opened(c, type="grievance", title="Slow one")
    opened(c, type="breach", title="Fast one")
    html = c.get("/requests").text
    assert "90 days left" in html and "72 hours left" in html
    assert html.index("Fast one") < html.index("Slow one")  # what is due first comes first


def test_the_history_of_a_case_is_in_words(people):
    login, _ = people
    c = login("compliance_manager")
    cid = opened(c, type="grievance", title="Complaint 9")
    c.post(f"/cases/{cid}/milestone", data={"milestone": "ack", "note": "by post"})
    html = c.get(f"/requests/{cid}").text
    assert "Step done" in html and "step.done" not in html and "by post" in html


def test_a_reply_time_that_no_longer_exists_does_not_change_an_open_case(people):
    login, storage = people
    c = login("compliance_manager")
    storage.policy_save("contacts", {"response_days": 20}, "cara", "default")
    cid = opened(c, type="grievance")
    storage.policy_save("contacts", {"response_days": 60}, "cara", "default")
    assert "Your published reply time: 20 days" in c.get(f"/requests/{cid}").text


def test_the_policy_page_shows_the_extra_questions_with_what_they_rest_on(people):
    login, storage = people
    c = login("compliance_manager")
    html = c.get("/records/policies?step=security").text
    assert "Good practice" in html and "second step to sign in" in html and "Good to improve" not in html
    c.post("/policy/security", data={"mfa": "No", "own_devices": "open", "next": "security"})
    html = c.get("/records/policies?step=security").text
    assert "Good to improve" in html and "one stolen password is not enough" in html
    assert "It does not change any result" in html
    assert "clinic_exemption" not in c.get("/records/policies?step=children").text  # only for health services
    c.post("/profile", data={"name": "Clinic", "sectors": "health"})
    assert 'name="clinic_exemption"' in c.get("/records/policies?step=children").text
    assert "ART Act 2021, s.23" in c.get("/records/policies?step=retention").text
