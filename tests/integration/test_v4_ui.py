"""v4 screens: Personal data tab grouped by table, Data register with to-do and side panels, Policy profile with
sections and one save bar. Local fixtures only; no database value may appear anywhere."""

import subprocess
import sys
from pathlib import Path

import pytest
from helpers import as_user, member

from dpdp_guard.report import personal_data_view, render_html, run_scan

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def shop_report(tmp_path_factory):
    db = tmp_path_factory.mktemp("shop") / "shop.sqlite"
    subprocess.run([sys.executable, str(ROOT / "demo/sample-db/make_db.py"), str(db)], check=True, capture_output=True)
    return run_scan(db_url=f"sqlite:///{db}", mode="standard")


def test_personal_data_view_has_a_real_type_and_an_honest_state_per_column(shop_report):
    v = personal_data_view(shop_report)
    cols = [c for t in v["tables"] for c in t["columns"]]
    assert cols and v["summary"]["columns"] == len(cols)
    assert all(c["label"] and c["label"] != "personal data" for c in cols)  # never the vague label
    assert all(c["state"] in {"readable", "review", "protected", "inventory", "not_sampled"} for c in cols)
    assert not any("0 of" in c["rows"] and "matched" in c["rows"] for c in cols)  # no misleading "0 of 100 matched"
    readable = [c for c in cols if c["state"] == "readable"]
    assert readable and all(c["issues"] for c in readable)  # every readable column names the check it fails
    # tables with a problem come first
    assert v["tables"][0]["worst"] in ("readable", "review")


def test_personal_data_tab_renders_without_values(shop_report):
    html = render_html(shop_report, scan_id="x")
    assert 'id="pl-map"' in html and "How this was checked" in html and 'data-show="fix"' in html
    printable = render_html(shop_report, printable=True)
    assert 'class="pdv-sum"' in printable
    assert 'class="table pdv-tbl"' in printable and 'id="pdv-q"' not in printable  # no filters in the PDF


def test_register_page_to_do_panels_and_export(env):
    _, _, storage = env
    member(storage, "asha", [])  # the first person to sign in becomes Admin
    cm = member(storage, "cara", ["compliance_manager"])
    c = as_user(env, cm["id"])
    html = c.get("/records/register").text
    assert (
        "Record data we hold" in html and 'dialog class="panel" id="p-new"' in html and "Nothing declared yet" in html
    )
    c.post(
        "/register",
        data={"category": "EMAIL", "purpose": "Order updates", "basis": "Consent (s.6)", "retention": "3 years"},
    )
    c.post("/register", data={"category": "PHONE", "purpose": "OTP", "basis": "Consent (s.6)", "retention": ""})
    html = c.get("/records/register").text
    assert "checked as 1095 days" in html  # how the scan checks the retention period
    assert "Retention missing" in html and ">To do <" in html and "missing how long you keep it" in html
    assert 'id="p-r' in html and "Save changes" in html  # each row edits in its own side panel
    csv = c.get("/register/export.csv").content.decode("utf-8-sig")
    assert csv.splitlines()[0] == "Category,Purpose,Legal basis,Legal basis: note,Retention,Shared with,Where collected"
    assert "Email,Order updates,Consent (s.6),,3 years" in csv


def test_policy_page_sections_status_and_save_bar(env):
    """v5: the policy profile is a guided questionnaire: a task list of steps, one step at a time, Save and
    continue, and Check your answers at the end."""
    _, _, storage = env
    member(storage, "asha", [])  # the first person to sign in becomes Admin
    cm = member(storage, "cara", ["compliance_manager"])
    c = as_user(env, cm["id"])
    html = c.get("/records/policies").text
    for sec in (
        "contacts",
        "notice",
        "consent",
        "purposes",
        "rights",
        "security",
        "breach",
        "retention",
        "children",
        "processors",
        "sdf",
        "review",
    ):
        assert f'data-step="{sec}"' in html
    assert "steps complete" in html and "Step 1 of 12" in html and "Not started" in html
    assert "Retention schedule" not in html.split("<nav")[0]  # the schedule lives on the register page now
    assert "No vendors yet" in c.get("/records/policies?step=processors").text
    r = c.post(
        "/policy/processors",
        data={
            "name": ["Mailer"],
            "service": ["Email"],
            "country": ["India"],
            "contract": ["No contract"],
            "expires": [""],
            "categories": ["Email"],
            "contract_safeguards": "No",
            "next": "sdf",
        },
        follow_redirects=False,
    )
    assert r.headers["location"].startswith("/records/policies?step=sdf")  # Save and continue goes to the next step
    assert storage.policy_get()["vendor_terms"]["contract_safeguards"] == "No"
    c.post(
        "/policy/breach",
        data={"owner": "CISO", "board_report_hours": "72", "plan": "BR v1", "tested": "2026-03-09", "next": "breach"},
    )
    html = c.get("/records/policies?step=processors").text
    assert "Mailer: No contract" in html and 'chip bad">No contract' in html and "What to do:" in html
    assert "No: Contracts require the security safeguards" in html  # the honest No fails POL-014
    html = c.get("/records/policies?step=breach").text
    assert "9 March 2026" in html  # dates shown the Indian way


def test_summary_names_the_personal_data_found(shop_report):
    from dpdp_guard import engine, findings, points

    r = engine.reviewed(shop_report, {})
    s = findings.build(r, points.compute(r))
    cols = [c for t in personal_data_view(shop_report)["tables"] for c in t["columns"]]
    split = findings.types_in
    assert {x["label"] for x in s["found"]} == {x for c in cols for x in split(c["label"])} - {"Link to a person"}
    assert all(x["columns"] == sum(x["label"] in split(c["label"]) for c in cols) for x in s["found"])
    assert split("Phone number, UPI ID") == ["Phone number", "UPI ID"]
    from dpdp_guard import datatypes

    assert all(split(x["label"]) == [x["label"]] for x in datatypes.catalogue())  # a comma in brackets is not a split
    html = render_html(shop_report, scan_id="x")
    assert "What this database knows about a person" in html
