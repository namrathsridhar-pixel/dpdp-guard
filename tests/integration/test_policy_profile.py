"""Policy profile and reconciliation (brief §9): policy against the law, declared against found, CSV and Excel
import, purpose suggestions and the one-click Declare from a finding."""

import copy
import io
from datetime import date

from helpers import as_user, member, save_import

from dpdp_guard import policy, register


def states(items):
    return {i["rule_id"]: i["state"] for i in items}


def test_policy_against_the_law():
    empty = states(policy.checks({}))
    assert empty == {
        "POL-001": "review",
        "POL-002": "review",
        "POL-003": "review",
        "POL-004": "review",
        "POL-005": "review",
        "POL-006": "review",
        "POL-007": "review",
        # unanswered duties need review; "does not apply" is only ever an explicit answer
        "POL-008": "review",
        "POL-009": "review",
        "POL-010": "review",
        "POL-011": "review",
        "POL-012": "review",
        "POL-013": "review",
        "POL-014": "review",
        "POL-015": "review",
    }  # nothing declared: nothing passes, nothing fails
    good = {
        "contacts": {
            **{"dpo_name": "A", "dpo_email": "dpo@x.in", "grievance_email": "g@x.in", "response_days": 30},
            **{"published": "Yes", "in_responses": "Yes"},
        },
        "breach": {
            **{"owner": "CISO", "board_report_hours": 72, "board_without_delay": "Yes", "notify_principals": "Yes"},
        },
        "organisation": {"third_schedule": "No"},
        "children": {"processes_children": "Yes", "method": "token", "disability": "No"},
        "processors": [{"name": "AWS", "contract": "Signed", "expires": "2099-01-01", "country": "India"}],
        "purposes": [{"purpose": "Updates", "notice_version": "v2"}],
        "sdf": {"status": "No"},
        **{
            sec: {q["id"]: "Yes" for q in policy.questions(sec) if q["kind"] == "yn"}
            for sec in ("notice", "consent", "rights", "security", "retention", "vendor_terms")
        },
    }
    good["children"].update({"no_tracking": "Yes", "no_detriment": "Yes"})
    got_good = states(policy.checks(good))
    # good answers are stated, never proven: only "is the status declared" can pass
    assert {k for k, v in got_good.items() if v == "done"} == {"POL-007"} and got_good["POL-015"] == "excluded"
    said = [i for i in policy.checks(good) if i["state"] == "review"]
    assert said and all(i["stated"] and i["evidence"][0] == "Stated, not proven" for i in said)
    # one honest No fails that duty's check; Not sure needs review
    no = states(policy.checks({**good, "security": {**good["security"], "logs_one_year": "No"}}))
    unsure = states(policy.checks({**good, "notice": {**good["notice"], "languages": "Not sure"}}))
    assert no["POL-011"] == "fix" and unsure["POL-008"] == "review"
    kids = states(policy.checks({**good, "children": {**good["children"], "no_tracking": "No"}}))
    assert kids["POL-013"] == "fix"  # s.9(3): no tracking or targeted ads directed at children
    bad = {
        **good,
        "contacts": {**good["contacts"], "response_days": 120},
        "breach": {"owner": "", "board_report_hours": 96},
        "children": {"processes_children": "Yes", "method": ""},
        "processors": [
            {"name": "Mailer", "contract": "Signed", "expires": "2020-01-01"},
            {"name": "CRM", "contract": "No contract"},
        ],
        "purposes": [{"purpose": "Offers", "notice_version": ""}],
    }
    got = policy.checks(bad, today=date(2026, 12, 20))
    assert {k: v for k, v in states(got).items() if v == "fix"}.keys() == {
        "POL-001",
        "POL-003",
        "POL-004",
        "POL-005",
        "POL-006",
    }
    pol5 = next(i for i in got if i["rule_id"] == "POL-005")
    assert "Mailer: contract expired 2020-01-01" in pol5["evidence"] and "CRM: No contract" in pol5["evidence"]
    assert states(policy.checks({"children": {"processes_children": "No"}}))["POL-004"] == "excluded"


def test_processors_count_as_declared_services():
    rep = {
        "meta": {"scan_type": "organisation"},
        "inventory": {"website": {"trackers": [{"name": "Google Analytics", "host": "google-analytics.com"}]}},
    }
    rows = [{"category": "EMAIL", "purpose": "x", "basis": "Consent (s.6)", "retention": "1 year", "shared_with": ""}]
    assert states(register.compare(rep, rows))["REG-003"] == "fix"
    assert states(register.compare(rep, rows, ["Google Analytics"]))["REG-003"] == "done"


def test_parse_record_of_processing():
    table = [
        ["Category", "Purpose", "Legal basis", "Retention", "Shared with"],
        ["Email address", "Order updates", "Consent", "3 years", "AWS SES"],
        ["PHONE", "Delivery", "Legitimate use", "1 year", ""],
        ["Favourite colour", "x", "", "", ""],
        ["Name", "Account", "Because we want to", "", ""],
    ]
    rows, problems = register.parse_rows(table)
    assert [r["category"] for r in rows] == ["EMAIL", "PHONE", "NAME"]
    assert rows[0]["basis"] == "Consent (s.6)" and rows[1]["basis"] == "Legitimate use (s.7)" and "basis" not in rows[2]
    assert any("Favourite colour" in p for p in problems) and any("Because we want to" in p for p in problems)
    assert register.parse_rows([["Purpose"], ["x"]])[1][0].startswith("No 'Category' column")


def test_import_csv_and_excel_and_policy_page(env):
    from openpyxl import Workbook

    _, _, storage = env
    admin = member(storage, "asha", [])
    cm = member(storage, "cara", ["compliance_manager"])
    viewer = member(storage, "vik", ["viewer"])
    c = as_user(env, cm["id"])
    csv = b"Category,Purpose,Legal basis,Retention,Shared with\nEmail,Order updates,Consent (s.6),3 years,AWS SES\n"
    r = c.post("/register/import", files={"file": ("rop.csv", csv, "text/csv")}, follow_redirects=False)
    assert r.status_code == 200 and "Nothing is saved yet" in r.text and not storage.register_rows()
    assert "imported=1" in save_import(c, r).headers["location"]
    wb = Workbook()
    ws = wb.active
    ws.append(["Category", "Purpose", "Legal basis", "Retention"])
    ws.append(["Email", "Order updates and receipts", "Consent (s.6)", "2 years"])  # updates the same category
    ws.append(["Mobile number", "Delivery calls", "Legitimate use (s.7)", "1 year"])
    buf = io.BytesIO()
    wb.save(buf)
    r = c.post(
        "/register/import",
        files={"file": ("rop.xlsx", buf.getvalue(), "application/octet-stream")},
        follow_redirects=False,
    )
    assert "<s" in r.text and "3 years" in r.text and "2 years" in r.text  # what is there now, and what comes
    r = save_import(c, r)
    assert "imported=2" in r.headers["location"]
    rows = {x["category"]: x for x in storage.register_rows()}
    assert set(rows) == {"EMAIL", "PHONE"} and rows["EMAIL"]["retention"] == "2 years"
    assert rows["EMAIL"]["shared_with"] == "AWS SES"  # the second file has no such column: nothing is lost
    assert "2 types imported" in c.get(r.headers["location"]).text

    assert (
        c.post(
            "/policy/contacts",
            data={
                "dpo_name": "Priya",
                "dpo_email": "dpo@acad.example",
                "grievance_email": "grievance@acad.example",
                "response_days": "120",
            },
            follow_redirects=False,
        ).status_code
        == 200
    )
    assert "contacts" not in storage.policy_get()  # refused: Rule 14(3) allows at most 90 days
    c.post("/policy/contacts", data={"dpo_name": "Asha", "response_days": "45"})
    c.post(
        "/policy/contacts",
        data={
            "dpo_name": "Priya",
            "dpo_email": "dpo@acad.example",
            "grievance_email": "grievance@acad.example",
            "response_days": "30",
        },
    )
    c.post(
        "/policy/processors",
        data={
            "name": ["AWS", "Mailer", ""],
            "service": ["Hosting", "Email", ""],
            "country": ["India", "Ireland", ""],
            "contract": ["Signed", "No contract", "No contract"],
            "expires": ["2099-01-01", "", ""],
            "categories": ["All", "Email", ""],
        },
    )
    prof = storage.policy_get()
    assert prof["contacts"]["response_days"] == 30 and [p["name"] for p in prof["processors"]] == ["AWS", "Mailer"]
    assert storage.policy_history()[0]["section"] == "contacts"  # the earlier version is kept
    assert any(a["action"] == "policy.save" for a in storage.audit_log())
    html = c.get("/records/policies").text
    # v4: each check sits inside its own section with what to do; the retention schedule lives on the register page
    html = c.get("/records/policies?step=processors").text  # v5: one step at a time
    assert "Every vendor has a signed contract" in html and "Mailer: No contract" in html and "Outside India" in html
    reg = c.get("/records/register/entries").text
    assert "2 years" in reg and "checked as 730 days" in reg

    v = as_user(env, viewer["id"])
    assert v.post("/policy/contacts", data={"dpo_name": "x"}, follow_redirects=False).status_code in (403, 303)
    assert storage.policy_get()["contacts"]["dpo_name"] == "Priya"
    assert as_user(env, admin["id"]).post("/register/import", files={"file": ("a.csv", csv)}).status_code == 403


def test_policy_checks_join_organisation_reports_only(env, tmp_path):
    _, _, storage = env
    from pathlib import Path

    import dpdp_guard.app as app_mod
    from dpdp_guard.report import run_scan

    root = Path(__file__).resolve().parents[2]
    rep = run_scan(repo_url=str(root / "demo/sample-app"), allow_local=True)
    storage.policy_save("contacts", {"response_days": 200}, "test")
    sid = storage.save_source(None, "repo", "Our app", str(root / "demo/sample-app"), {}, "test")
    # only an organisation scan of one of our own saved sources is compared with our policy profile
    for row, expect in (
        ({"scan_type": "org", "source_id": sid}, True),
        ({"scan_type": "org"}, False),
        ({"scan_type": "org", "source_id": "gone"}, False),
        ({"scan_type": "public", "source_id": sid}, False),
    ):
        out = app_mod._reviewed({"id": "x", "report": copy.deepcopy(rep), **row})
        assert any(i["rule_id"] == "POL-001" for i in out["register_checks"]) is expect, row
        assert bool(out["meta"].get("public_check")) is not expect
