"""Protection by data type step, non-production sources, and Required → Observed in the Personal data tab."""

import re
import sqlite3

import pytest
from helpers import as_user, member

from dpdp_guard import policy
from dpdp_guard.report import personal_data_view, render_html, render_place, run_scan


@pytest.fixture
def owner(env):
    _, _, storage = env
    member(storage, "asha", [])
    return as_user(env, member(storage, "cara", ["compliance_manager"])["id"]), storage


def test_protection_policy_can_be_tightened_but_not_loosened(owner):
    c, storage = owner
    html = c.get("/records/policies?topic=security").text
    form = html.split('id="q-tiers"')[1].split("</fieldset>")[0]
    assert "Stricter rules for a data type" in form and 'value="PHONE"' in form and "Good practice" in form
    assert 'value="AADHAAR"' not in form  # Aadhaar is already the strictest
    assert html.index('<details class="mo"') < html.index('id="q-tiers"')  # behind "More details", empty for most
    answers = {"tier_cat": ["PHONE", "PAN", "EMAIL", "AADHAAR"], "tier_to": ["B", "C", "C", "C"]}
    seen = lambda: re.search(r'name="seen_tiers" value="([^"]*)"', c.get("/records/policies?topic=security").text)[1]  # noqa: E731
    r = c.post("/records/policies/security", data={**answers, "seen_tiers": seen()}, follow_redirects=False)
    assert r.status_code == 303
    assert storage.policy_get("default")["protection"] == {"stricter": "Yes", "tier_PHONE": "B"}
    assert policy.database_policy({"settings": {"non_production": True}})["protection"] == {"PHONE": "B"}
    c.post(
        "/records/policies/security", data={"tier_cat": "", "tier_to": "", "seen_tiers": seen()}
    )  # back to the default
    assert storage.policy_get("default")["protection"] == {"stricter": "No"}
    assert policy.database_policy({"settings": {}})["protection"] == {}


def test_both_demo_fills_answer_the_protection_step():
    from dpdp_guard import demo, scenarios

    for profile in (demo.POLICY, *scenarios.POLICY.values()):
        assert policy.step_state("protection", profile, {}) == "done"
    assert policy.stricter_tiers(scenarios.POLICY["positive"]) == {"PAN": "A"}
    assert policy.stricter_tiers(scenarios.POLICY["negative"]) == policy.stricter_tiers(demo.POLICY) == {}


def test_scan_inputs_come_from_the_register_and_the_source(owner):
    c, _ = owner
    assert policy.database_policy({"settings": {}}) == {
        "retention_days": {},
        "consent_links": [],
        "declared": None,  # an empty register: nothing is compared
        "protection": {},
        "custom_types": [],
        "non_production": False,
        "column_answers": [],  # nobody has answered a question about a table yet
    }
    c.post(
        "/register", data={"category": "NAME", "purpose": "Account", "basis": "Consent (s.6)", "retention": "1 year"}
    )
    pol = policy.database_policy({"settings": {"non_production": True}})
    assert pol["declared"] == ["NAME"] and pol["non_production"] is True


def test_a_source_can_be_marked_non_production():
    from dpdp_guard.app import _source_from_form

    form = {
        "kind": "database",
        "name": "Staging",
        "db_kind": "postgresql",
        "host": "db.example.in",
        "database": "x",
        "user": "u",
    }
    _, _, _, settings, _, _ = _source_from_form({**form, "non_production": "on"}, False)
    assert settings["non_production"] is True
    assert "non_production" not in _source_from_form(form, False)[3]


def test_personal_data_tab_shows_required_observed_and_a_verdict(tmp_path):
    db = tmp_path / "x.db"
    with sqlite3.connect(db) as c:
        c.executescript("""CREATE TABLE people (id INTEGER PRIMARY KEY, full_name TEXT, pan_number TEXT, mobile TEXT,
                             aadhaar_vault_token TEXT, password TEXT, created_at TEXT);
                           CREATE TABLE app_logs (id INTEGER PRIMARY KEY, message TEXT, created_at TEXT);""")
        for i in range(30):
            c.execute(
                "INSERT INTO people VALUES (?,?,?,?,?,?,'2026-01-01')",
                (i, "Learner One", "ABCPE1234F", "9845012345", f"tok_{i:024x}", "x"),
            )
            c.execute("INSERT INTO app_logs VALUES (?,?,'2026-01-01')", (i, "OTP sent to 9845012345"))
    r = run_scan(db_url=f"sqlite:///{db}")
    cols = {f"{t['name']}.{c['name']}": c for t in personal_data_view(r)["tables"] for c in t["columns"]}
    assert {k: v["verdict"] for k, v in cols.items()} == {
        "people.full_name": "OK",
        "people.mobile": "OK",
        "people.pan_number": "Failed",
        "people.aadhaar_vault_token": "OK",
        "people.password": "Needs review",
        "app_logs.message": "Failed",
    }
    assert cols["people.aadhaar_vault_token"]["protection"] == "Token"
    assert cols["people.pan_number"]["required"] == "Encrypted, masked or tokenised"
    assert cols["people.pan_number"]["label"] == "PAN"
    assert [i["rule_id"] for i in cols["app_logs.message"]["issues"]] == ["DB-SEC-003"]
    html = render_html(r, scan_id="x")
    assert "Log table" in html and "Rule 6(1)(a)" in html
    assert "Required → Observed" in render_html(r, printable=True)
    page = render_place(r, "x", "people.pan_number", "x", user=None, can=lambda _p: True)
    assert (
        "Needed: encrypted, masked or tokenised. We saw: readable." in page
        and "30 full PANs, not masked or encrypted" in page
    )
    html += page
    for value in ("ABCPE1234F", "9845012345", "Learner One"):
        assert value not in html and value not in str(r)
