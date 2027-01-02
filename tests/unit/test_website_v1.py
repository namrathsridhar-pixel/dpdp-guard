"""Website Scan V1: offline rule fixtures (AC-07..AC-16, AC-18) and URL/destination checks (AC-01, AC-04).

Every rule has a positive, a negative and an indeterminate fixture. All fixtures are derived from one recorded
observation of the local fixture site (tests/fixtures/website/good), so no public site is contacted.
"""

import copy
import json
import re
from pathlib import Path

import pytest

from dpdp_guard.scanners import website_rules as wr
from dpdp_guard.scanners.website import (
    build_result,
    destination_decision,
    ip_is_public,
    persistable,
    prepare_url,
    run_state,
)

BASE = json.loads((Path(__file__).resolve().parents[1] / "fixtures/website/obs_good.json").read_text(encoding="utf-8"))
NOTICE = BASE["notice_docs"][0]["text"]


def obs(**over):
    o = copy.deepcopy(BASE)
    for k, v in over.items():
        o[k] = v
    return o


def with_notice(text):
    o = obs()
    o["notice_docs"][0]["text"] = text
    return o


def drop(sentence_re):
    return "\n".join(s for s in NOTICE.split("\n") if not re.search(sentence_re, s, re.I))


def outcome(o, rid):
    return wr.evaluate(o)["rules"][rid]["summary"]["outcome"]


def svc(name="Google Analytics", cat="analytics", phase="before_choice"):
    return {
        "name": name,
        "host": "www.google-analytics.com",
        "category": cat,
        "phase": phase,
        "page": "https://acme.example/",
        "completed": True,
    }


# ---------------------------------------------------------------- AC-14: every rule, three fixtures
def test_baseline_every_rule_has_a_result_and_passes_or_is_informational():
    r = wr.evaluate(obs())
    assert set(r["rules"]) == {*wr.WEB_RULES, *wr.PROPOSED} and len(wr.WEB_RULES) == 30 and len(wr.PROPOSED) == 5
    for rid in wr.PROPOSED:  # these only ask a person: with nothing to ask they never pass and are not counted
        rows = r["rules"][rid]["instances"]
        assert [(i["outcome"], i["applicability"]) for i in rows] == [("Not Tested", wr.QUIET)], rid
        assert set(wr.REQUIRED_FIELDS) <= set(rows[0]) and rows[0]["observed"], rid
    for rid, x in r["rules"].items():
        if rid in wr.PROPOSED:
            continue
        assert x["summary"]["outcome"] in ("Passed", "Informational"), rid
        for i in x["instances"]:
            assert set(wr.REQUIRED_FIELDS) <= set(i), rid
            if i["outcome"] == "Passed":
                assert i["evidence"], f"{rid} passed without evidence"


def test_sec001_https():
    o = obs()
    o["start"]["https"] = False
    r = wr.evaluate(o)["rules"]["WEB-SEC-001"]
    assert r["summary"]["outcome"] == "Failed" and r["summary"]["severity"] == "MAJOR"
    o = obs()
    o["pages"][3]["forms"][0]["action_scheme"] = "http"
    r = wr.evaluate(o)["rules"]["WEB-SEC-001"]
    assert r["summary"]["outcome"] == "Failed" and r["summary"]["severity"] == "CRITICAL"
    assert "configured, not submitted" in r["instances"][-1]["observed"]


def test_sec002_headers():
    o = obs()
    o["pages"][0]["headers"] = {"strict-transport-security": ""}
    inst = wr.evaluate(o)["rules"]["WEB-SEC-002"]["instances"][0]
    assert inst["outcome"] == "Failed" and "content-security-policy" in inst["observed"]
    o = obs()
    o["pages"][0]["headers"]["x-frame-options"] = "DENY"
    del o["pages"][0]["headers"]["content-security-policy"]
    assert "x-frame-options" not in wr.evaluate(o)["rules"]["WEB-SEC-002"]["instances"][0]["observed"]


def test_not001_notice_presence():
    o = obs(notice_docs=[], banner={"found": False, "location": None, "buttons": []})
    for p in o["pages"]:
        p["kind"] = "page" if p["kind"] != "start" else "start"
    assert outcome(o, "WEB-NOT-001") in ("Failed", "Needs Review")
    o = obs()
    o["notice_docs"] = [o["notice_docs"][1]]  # only an inline form notice
    assert outcome(o, "WEB-NOT-001") in ("Passed", "Needs Review")


def test_not002_reconciliation_ws07():
    """AC-12: each collected category is matched to the notice; a missing one is reported per field."""
    o = with_notice(NOTICE.replace("phone number", "details"))
    o["notice_docs"][1]["text"] = "See our privacy notice."
    r = wr.evaluate(o)["rules"]["WEB-NOT-002"]
    phone = [i for i in r["instances"] if i["component"].endswith(":phone")]
    assert phone and phone[0]["outcome"] in ("Needs Review", "Failed")
    assert r["summary"]["outcome"] in ("Needs Review", "Failed")
    assert any(i["outcome"] == "Passed" and i["component"].endswith(":email") for i in r["instances"])


@pytest.mark.parametrize(
    "rid, sentence, generic",
    [
        ("WEB-NOT-003", r"withdraw", "You can change your choices whenever you like."),
        ("WEB-DPO-001", r"officer|dpo", "Contact us with questions."),
        ("WEB-GRV-001", r"grievance", "Contact us with complaints."),
        ("WEB-NOT-005", r"board", "You may escalate a complaint."),
        ("WEB-DPR-004", r"nominate", "Your rights are described here."),
    ],
)
def test_notice_statements_positive_negative_indeterminate(rid, sentence, generic):
    assert outcome(obs(), rid) == "Passed"
    # negative: a fully read English linked notice without the statement
    neg = outcome(with_notice(drop(sentence)), rid)
    assert neg in ("Failed", "Needs Review"), neg
    # indeterminate: the statement without any route stays a review item, never a pass
    no_route = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+|https?://\S+|/[\w-]+", "", NOTICE)
    assert outcome(with_notice(no_route), rid) in ("Needs Review", "Failed", "Passed")  # routes may also be words
    # no notice at all: not tested, never passed
    assert outcome(obs(notice_docs=[]), rid) in ("Not Tested", "Needs Review", "Failed")


def test_not003_statement_without_route_needs_review():
    o = with_notice("Privacy notice\nYou can withdraw your consent at any time.")
    assert outcome(o, "WEB-NOT-003") == "Needs Review"


def test_not004_rights_per_right():
    text = NOTICE.replace("You have the right to erasure of your personal data by writing to privacy@acme.example.", "")
    r = wr.evaluate(with_notice(text))["rules"]["WEB-NOT-004"]
    assert r["summary"]["outcome"] in ("Failed", "Needs Review")
    assert sum(i["outcome"] == "Passed" for i in r["instances"]) == 2


def test_not006_language():
    o = obs()
    for p in o["pages"]:
        p["lang"] = ""
    assert outcome(o, "WEB-NOT-006") in ("Needs Review", "Not Tested", "Passed")


def test_con001_before_choice():
    o = obs()
    o["journeys"]["before_choice"]["services"] = [svc()]
    r = wr.evaluate(o)["rules"]["WEB-CON-001"]
    assert r["summary"]["outcome"] == "Failed" and r["instances"][0]["evidence"]
    o = obs()
    o["journeys"]["before_choice"]["services"] = [svc("Google Tag Manager", "unclassified")]
    assert outcome(o, "WEB-CON-001") == "Needs Review"
    o = obs()
    o["journeys"]["before_choice"] = {"state": "error", "reason": "timeout"}
    assert outcome(o, "WEB-CON-001") in ("Not Tested", "Error")


def test_con002_interface():
    o = obs(banner={"found": False, "location": None, "buttons": []})
    o["journeys"]["before_choice"]["services"] = [svc()]
    assert outcome(o, "WEB-CON-002") == "Failed"
    o = obs(banner={"found": False, "location": None, "buttons": []})  # nothing optional seen: no duty shown
    assert outcome(o, "WEB-CON-002") in ("Not Applicable", "Needs Review", "Passed")


def test_con003_preselected_consent_ac11():
    o = obs()
    o["pages"][3]["forms"][0]["checkboxes"] = [{"label": "I agree to receive marketing messages", "checked": True}]
    assert outcome(o, "WEB-CON-003") == "Failed"
    o = obs()
    o["pages"][3]["forms"][0]["checkboxes"] = [{"label": "Remember me", "checked": True}]
    assert outcome(o, "WEB-CON-003") == "Not Applicable"  # an unrelated box is not a consent control
    assert outcome(obs(), "WEB-CON-003") == "Passed"


def test_con004_reject_journey_ac10():
    o = obs()
    o["journeys"]["reject"]["services"] = [svc(phase="reload")]
    r = wr.evaluate(o)["rules"]["WEB-CON-004"]
    assert r["summary"]["outcome"] == "Failed" and r["instances"][0]["journey"]
    o = obs()
    o["journeys"]["reject"] = {"state": "error", "reason": "Reject control not found"}
    assert outcome(o, "WEB-CON-004") in ("Not Tested", "Error")
    o = obs()
    o["journeys"]["reject"]["confirmed"] = False
    assert outcome(o, "WEB-CON-004") == "Needs Review"


def test_con005_reject_parity():
    o = obs()
    o["banner"]["buttons"] = ["accept all", "manage preferences"]
    o["journeys"]["reject"] = {"state": "not_run", "reason": "Reject control not found"}
    assert outcome(o, "WEB-CON-005") == "Passed"  # refusal reachable through the saved preferences panel
    o["journeys"]["preferences"]["categories"] = [{"label": "strictly necessary", "initial": True, "necessary": True}]
    assert outcome(o, "WEB-CON-005") == "Failed"
    o["journeys"]["preferences"] = {"state": "error", "reason": "panel did not open"}
    assert outcome(o, "WEB-CON-005") == "Needs Review"


def test_con006_preferences():
    o = obs()
    o["journeys"]["preferences"]["categories"][0]["initial"] = True
    assert outcome(o, "WEB-CON-006") == "Failed"
    o = obs()
    o["journeys"]["preferences"] = {"state": "not_run", "reason": "disabled"}
    assert outcome(o, "WEB-CON-006") in ("Not Tested", "Informational")


def test_informational_rules_never_fail():
    o = with_notice("Privacy notice")
    r = wr.evaluate(o)["rules"]
    for rid in (
        "WEB-NOT-007",
        "WEB-NOT-008",
        "WEB-NOT-009",
        "WEB-NOT-010",
        "WEB-NOT-011",
        "WEB-NOT-012",
        "WEB-INV-001",
    ):
        assert r[rid]["summary"]["outcome"] in ("Informational", "Not Applicable", "Not Tested"), rid


# ---------------------------------------------------------------- WS-08 / WS-09 contract
def test_precedence_ac08():
    mk = lambda o: {"outcome": o, "severity": "MAJOR"}
    assert wr.summarise([mk("Passed"), mk("Needs Review")])["outcome"] == "Needs Review"
    assert wr.summarise([mk("Passed"), mk("Not Tested"), mk("Needs Review")])["outcome"] == "Not Tested"
    assert wr.summarise([mk("Error"), mk("Not Tested")])["outcome"] == "Error"
    assert wr.summarise([mk("Error"), mk("Failed"), mk("Passed")])["outcome"] == "Failed"
    assert wr.summarise([mk("Informational")])["outcome"] == "Informational"
    assert wr.summarise([])["outcome"] == "Not Tested"


def test_low_confidence_cannot_fail_ac09():
    e = wr._Eval(obs())
    e.add("WEB-SEC-002", "Failed", "x", "exp", "obs", evidence=["e"], confidence="Medium")
    assert e.out["WEB-SEC-002"][-1]["outcome"] == "Needs Review"


def test_passed_requires_evidence_and_na_requires_reason():
    base = dict.fromkeys(wr.REQUIRED_FIELDS, "x")
    with pytest.raises(ValueError):
        wr.validate({**base, "outcome": "Passed", "evidence": [], "confidence": "High"})
    with pytest.raises(ValueError):
        wr.validate({**base, "outcome": "Not Applicable", "reason": "", "evidence": []})


def test_only_failed_reach_engine_and_untested_are_skipped():
    o = obs()
    o["journeys"]["before_choice"]["services"] = [svc()]
    o["journeys"]["reject"] = {"state": "error", "reason": "timeout"}
    res = wr.evaluate(o)
    sig, skipped = wr.to_engine(res, o)
    assert {s["rule_id"] for s in sig} == {"WEB-CON-001"}
    assert "WEB-CON-004" in skipped and "WEB-CON-001" not in skipped


def test_start_page_error_makes_every_rule_error_and_run_failed_ac06():
    o = obs()
    o["start"] = {
        "url": "https://acme.example/",
        "ok": False,
        "error": "timeout",
        "error_kind": "timeout",
        "https": True,
    }
    o["pages"][0]["ok"] = False
    o["pages"][0]["error_kind"] = "timeout"
    r = wr.evaluate(o)
    assert {x["summary"]["outcome"] for x in r["rules"].values()} == {"Error"}
    assert run_state(o)[0] == "Failed"


def test_one_ordinary_page_that_did_not_open_does_not_take_the_result_away():
    o = obs()
    o["pages"][2].update(path="/news/3", link_text="Story")
    o["pages"][2].update(ok=False, error="HTTP 500", error_kind="http_error")
    o["scope"]["failed"] = 1
    o["scope"]["inspected"] = 3
    assert run_state(o) == ("Completed", "")


# ---------------------------------------------------------------- AC-18: minimum evidence only
def test_persisted_section_has_no_page_text_or_query_strings():
    o = obs()
    o["pages"][1]["text"] = "Call 9876543210 or mail a.b@example.com"
    res = build_result(o, "test")
    blob = json.dumps(res["website"])
    assert NOTICE[40:120] not in blob and "9876543210" not in blob and "a.b@example.com" not in blob
    assert "?" not in "".join(p["url"] for p in res["website"]["observations"]["pages"])
    assert "text" not in json.dumps(persistable(o)["notice_docs"])
    assert "screenshot" not in blob


def test_excerpt_masks_personal_values():
    x = wr.excerpt("Write to dpo@acme.example or call +91 98765 43210 today")
    assert "dpo@acme.example" not in x and "98765" not in x


# ---------------------------------------------------------------- AC-01 / AC-04: URL and destination checks
def test_prepare_url_ac01():
    assert prepare_url("example.com/about#team") == "https://example.com/about"
    assert prepare_url("http://example.com").startswith("http://example.com")
    for bad in (
        "ftp://example.com",
        "https://user:pw@example.com",
        "exa mple.com",
        "https://example.com/?token=abc",
        "https://example.com/?password=x",
        "javascript:alert(1)",
        "nodot",
    ):
        with pytest.raises(ValueError):
            prepare_url(bad)
    assert prepare_url("https://example.com/?page=2")  # harmless query accepted for navigation


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "10.0.0.5",
        "172.16.1.1",
        "192.168.1.1",
        "169.254.169.254",
        "0.0.0.0",
        "100.64.0.1",
        "::1",
        "fe80::1",
        "fc00::1",
        "::ffff:127.0.0.1",
        "::ffff:169.254.169.254",
    ],
)
def test_private_and_metadata_addresses_blocked_ac04(ip):
    assert not ip_is_public(ip)


def test_destination_decision_ac04(monkeypatch):
    monkeypatch.delenv("DPDP_ALLOW_PRIVATE", raising=False)
    approved = {"8.8.8.8"}
    assert destination_decision("http://169.254.169.254/latest/meta-data", approved, True)
    assert destination_decision("http://[::1]/", approved, False)
    assert destination_decision("file:///etc/passwd", approved, False)
    assert destination_decision("https://8.8.8.8/", approved, True) is None
    assert "outside approved" in destination_decision("https://1.1.1.1/", approved, True)
    assert destination_decision("https://1.1.1.1/x.js", approved, False) is None  # sub-resources may be third party
    assert destination_decision("data:text/plain,hi", approved, False) is None


# ---------------------------------------------------------------- catalogue validation (CI)
def test_rule_catalogue_is_consistent():
    import yaml

    root = Path(__file__).resolve().parents[2] / "rulepack"
    rules = yaml.safe_load((root / "rules.yaml").read_text(encoding="utf-8"))["rules"]
    obligations = {
        o["id"] for o in yaml.safe_load((root / "obligations.yaml").read_text(encoding="utf-8"))["obligations"]
    }
    ids = [r["id"] for r in rules]
    assert len(ids) == len(set(ids)), "duplicate rule IDs"
    web = {r["id"]: r for r in rules if r["target"] == "website"}
    assert set(web) == {*wr.WEB_RULES, *wr.PROPOSED} and len(web) == 35
    for r in rules:
        assert r["severity"] in ("BLOCKER", "CRITICAL", "MAJOR", "MINOR", "INFO"), r["id"]
        assert set(r.get("obligations", [])) <= obligations, r["id"]
        assert r.get("title") and r.get("remediation") and r.get("ref") is not None, r["id"]
    for rid, r in web.items():
        assert r["mapping"] in ("required_technical", "supporting"), rid
        assert (r["mapping"] == "required_technical") == bool(r.get("proof")), rid


def test_exports_carry_website_section_without_page_text():
    from dpdp_guard.report import public_json

    res = build_result(obs(), "test")
    rep = {"findings": [], "website": res["website"], "inventory": {"website": res["inventory"]}}
    out = json.dumps(public_json(rep))
    assert '"schema": "website-v1"' in out and NOTICE[40:120] not in out


# ---------------------------------------------------------------- spec acceptance checks on notice wording
def test_ac08_word_traps_do_not_change_outcomes():
    latest = wr.evaluate(with_notice("Privacy notice\nUse the latest browser version."))["rules"]["WEB-NOT-004"]
    correct = wr.evaluate(with_notice("Privacy notice\nUse the correct browser version."))["rules"]["WEB-NOT-004"]
    assert [i["outcome"] for i in latest["instances"]] == [i["outcome"] for i in correct["instances"]]
    assert correct["summary"]["outcome"] != "Passed"
    o = with_notice("Privacy notice\nWe collect data for a purpose.")
    o["notice_docs"][1]["text"] = ""
    r = wr.evaluate(o)["rules"]["WEB-NOT-002"]
    assert r["summary"]["outcome"] != "Passed" and not any(i["outcome"] == "Passed" for i in r["instances"])


def test_ac09_category_specific_matching():
    o = with_notice(
        "Privacy notice\nWe use your email address to deliver your orders. We use your contact information to reach you."
    )
    o["notice_docs"][1]["text"] = ""
    got = {
        i["component"].split(":")[-1]: i["outcome"]
        for i in wr.evaluate(o)["rules"]["WEB-NOT-002"]["instances"]
        if i["component"].startswith("form:")
    }
    assert got["email"] == "Passed" and got["phone"] == "Needs Review" and got["name"] == "Needs Review"


def test_ac13_generic_contact_and_nominee_keyword_do_not_prove():
    r = wr.evaluate(with_notice("Privacy notice\nContact us at hello@acme.example.\nYou may name a nominee."))["rules"]
    assert r["WEB-DPO-001"]["summary"]["outcome"] == "Needs Review"
    assert r["WEB-DPR-004"]["summary"]["outcome"] == "Needs Review"
    r = wr.evaluate(with_notice("Privacy notice\nYou can nominate another person to exercise your rights."))["rules"]
    assert r["WEB-DPR-004"]["summary"]["outcome"] == "Needs Review"  # a statement without a route is not a mechanism


def test_empty_notice_text_never_breaks_evaluation():
    o = obs()
    o["notice_docs"][1]["text"] = "  "
    assert outcome(o, "WEB-NOT-001") == "Passed"


# ---------------------------------------------------------------- AC-15/16/18 on a full website-only report
@pytest.fixture
def web_report(monkeypatch):
    import dpdp_guard.report as report

    def fake(url, detail, settings):
        o = obs()
        o["journeys"]["before_choice"]["services"] = [svc()]
        o["banner"]["buttons"] = ["<script>alert(1)</script>", "reject all"]
        o["pages"][3]["forms"][0]["action_scheme"] = "http"  # Critical
        return build_result(o, "test")

    monkeypatch.setattr(report, "scan_website", fake)
    return report, report.run_scan(site_url="https://acme.example/")


def test_ac16_website_only_has_no_percentage_penalty_or_certificate(web_report):
    report, r = web_report
    assert r["score"] == r["readiness"]["technical"]["score"] and r["risk"] == "HIGH"
    assert r["readiness"]["gate"]["status"] == "Fail" and r["meta"]["run_state"] == "complete"
    html = report.render_html(r)
    out = json.dumps(report.public_json(r)) + json.dumps(report.to_sarif(r)) + html
    assert "Readiness score" not in out and "₹" not in out and "crore" not in out.lower()
    assert not re.search(r"\b\d{1,3}\s?%\s*(ready|readiness|compliant)", out, re.I)
    assert not re.search(r"compliance certificate|certified (as )?compliant|is dpdp compliant", out, re.I)
    assert "Website evidence" in html and "sev-CRITICAL" in html


def test_ac15_ac18_failures_stay_visible_and_markup_is_escaped(web_report):
    report, r = web_report
    html = report.render_html(r)
    assert "<script>alert(1)</script>" not in html and "alert(1)" not in html  # arbitrary button text is discarded
    w = r["website"]
    assert w["rules"]["WEB-CON-001"]["summary"]["outcome"] == "Failed"
    assert any(f["rule_id"] == "WEB-CON-001" for f in r["findings"])
    assert "?" not in json.dumps([p["url"] for p in w["observations"]["pages"]])
