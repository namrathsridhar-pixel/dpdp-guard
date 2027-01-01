"""v5: the policy profile is a guided questionnaire and the data register a guided record of processing.

Asked by the owner (22 Dec 2026): a step-by-step questionnaire a compliance officer fills, covering every DPDP duty,
with Load demo data in the top-right corner that fills it all for a scenario.
"""

import importlib

import pytest

from dpdp_guard import demo, policy, rulepack, scenarios


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    from fastapi.testclient import TestClient

    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    return TestClient(app_mod.app), storage


def test_every_dpdp_duty_is_asked_or_checked():
    duties = {o["id"] for o in rulepack.load()["obligations"]}
    asked = {o for st in policy.STEPS for q in st["questions"] for o in q.get("ob", [])}
    assert asked <= duties  # every question cites a real, gazette-verified duty
    assert duties - asked == set(), "a duty no questionnaire step asks about"
    for st in policy.STEPS:
        for q in st["questions"]:
            if q["kind"] == "yn" and not q.get("info"):
                # shown in results, and linked to a DPDP duty or marked with what else it rests on
                assert q.get("short") and (q.get("ob") or q.get("tag")), q["id"]
    assert all(rid in policy.CHECKS for st in policy.STEPS for rid in st["checks"])


def test_scenarios_answer_the_whole_questionnaire():
    def outcome(p):
        return {c["rule_id"]: c["outcome"] for c in policy.checks(p)}

    good = outcome(scenarios.POLICY["positive"])
    assert good.pop("POL-007") == "Passed" and set(good.values()) <= {"Needs Review", "Not Applicable"}, good
    items = policy.checks(scenarios.POLICY["positive"])
    assert all(c.get("stated") for c in items if c["outcome"] == "Needs Review")  # all answered, none proven
    bad = outcome(scenarios.POLICY["negative"])
    for rid in ("POL-008", "POL-009", "POL-010", "POL-011", "POL-012", "POL-014"):
        assert bad[rid] == "Failed", rid
    academy = outcome(demo.POLICY)  # the Academy: mostly prepared, a few honest gaps
    assert academy["POL-011"] == "Failed" and academy["POL-010"] == "Needs Review"
    assert academy["POL-009"] == "Needs Review" and policy.checks(demo.POLICY)[8]["stated"]


def test_follow_up_questions_and_not_applicable():
    retention = {q["id"]: q for q in policy.questions("retention")}
    assert not policy.applies(retention["notice_48h"], {}, {"organisation": {"third_schedule": "No"}})
    assert policy.applies(retention["notice_48h"], {}, {"organisation": {"third_schedule": "Yes"}})
    base = {
        "retention": {
            "erase_when_done": "Yes",
            "processors_erase": "Yes",
            "keep_logs": "Yes",
            "erase_after_minimum": "Yes",
        }
    }
    stated = lambda third: next(
        bool(c.get("stated"))
        for c in policy.checks({**base, "organisation": {"third_schedule": third}})
        if c["rule_id"] == "POL-012"
    )
    assert stated("No") and not stated("Yes")  # in the Third Schedule, the 48-hour warning is still to be answered
    assert not stated("Not sure") and not stated("")  # nobody knows yet whether the warning applies
    sdf = {c["rule_id"]: c["outcome"] for c in policy.checks({"sdf": {"status": "Yes", "dpo_india": "No"}})}
    assert sdf["POL-015"] == "Failed"


def test_policy_steps_save_and_continue_and_review(local):
    c, storage = local
    html = c.get("/records/policies").text
    assert "Step 1 of 12" in html and "About your organisation" not in html and 'id="demo-open"' not in html
    r = c.post(
        "/policy/security",
        data={"encryption": "Yes", "access_control": "No", "monitoring": "Maybe", "next": "breach"},
        follow_redirects=False,
    )
    assert r.headers["location"] == "/records/policies?step=breach&saved=security"
    saved = storage.policy_get()["security"]
    assert saved["encryption"] == "Yes" and saved["access_control"] == "No" and saved["monitoring"] == ""
    page = c.get("/records/policies?step=security").text
    assert "No: Access control" in page and "Needs attention" in page and 'href="/prove#S2"' in page
    review = c.get("/records/policies?step=review").text
    assert (
        "Check your answers" in review
        and 'href="/records/policies?step=security"' in review
        and "Not answered" in review
    )
    assert "/records/policies?step=security" in c.get("/prove/S2").text  # every duty says where it is answered


def test_scenario_fills_both_pages_from_the_top_right_button(local, monkeypatch):
    c, storage = local
    monkeypatch.setenv("DPDP_DEMO_SITE", "1")
    for page in ("/register", "/policy"):
        html = c.get(page).text
        head = html.split('class="guide"')[0] if page == "/register" else html.split('class="pq"')[0]
        assert 'id="demo-open"' in head  # in the page header, not further down
    r = c.post("/demo/scenario", data={"scenario": "negative", "back": "/records/policies"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/records/policies?scenario=negative")
    prof = storage.policy_get()
    assert prof["security"]["encryption"] == "No" and prof["profile"]["sectors"] == ["education"]
    assert "Negative scenario loaded" in c.get(r.headers["location"]).text


def test_register_is_guided(local):
    c, _ = local
    html = c.get("/records/register/entries").text
    assert "Declare what scans found" in html and "Complete every entry" in html and "Add what scans cannot see" in html
    assert (
        "Step 1 of 4" in html and "Step 4 of 4" in html and "data-wz-next" in html
    )  # the "Record data we hold" wizard
    assert "Your record of processing" in html
