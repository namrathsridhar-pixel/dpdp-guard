"""Protection policy section, non-production sources, and Required → Observed in the Personal data tab."""

import sqlite3

import pytest
from helpers import as_user, member

from dpdp_guard import policy
from dpdp_guard.report import personal_data_view, render_html, run_scan


@pytest.fixture
def owner(env):
    _, _, storage = env
    member(storage, "asha", [])
    return as_user(env, member(storage, "cara", ["compliance_manager"])["id"]), storage


def test_protection_policy_can_be_tightened_but_not_loosened(owner):
    c, storage = owner
    html = c.get("/policy").text
    assert (
        '<section class="card pol-sec" id="protection"' in html and "you can make a type stricter, never looser" in html
    )
    assert 'name="tier_PHONE"' in html and 'name="tier_AADHAAR"' not in html  # Aadhaar is already the strictest
    assert "RBI (Digital Payments" in html  # the sector rule behind the card tier
    c.post("/policy/protection", data={"tier_PHONE": "B", "tier_PAN": "C", "tier_EMAIL": "C"})
    assert storage.policy_get("default")["protection"] == {"PHONE": "B"}
    assert "Stricter than default" in c.get("/policy").text
    assert policy.database_policy({"settings": {"non_production": True}})["protection"] == {"PHONE": "B"}


def test_scan_inputs_come_from_the_register_and_the_source(owner):
    c, _ = owner
    assert policy.database_policy({"settings": {}}) == {
        "retention_days": {},
        "consent_links": [],
        "declared": None,  # an empty register: nothing is compared
        "protection": {},
        "custom_types": [],
        "non_production": False,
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
    assert "Required → Observed" in html and "Log table" in html and "Rule 6(1)(a)" in html
    for value in ("ABCPE1234F", "9845012345", "Learner One"):
        assert value not in html and value not in str(r)
