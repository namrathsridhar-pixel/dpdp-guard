"""Vendors: who decides about the data, and what each contract says. One weak contract is named, never hidden in one Yes."""

from datetime import date

import pytest

from dpdp_guard import policy, scenarios

TODAY = date(2026, 12, 23)
GOOD = scenarios.POLICY["positive"]
V = {
    "name": "Mailer",
    "service": "e-mail",
    "country": "India",
    "contract": "Signed",
    "expires": "",
    "categories": "Email",
}


def result(rid, *vendors, terms=None):
    p = {**GOOD, "processors": list(vendors)}
    if terms:
        p["vendor_terms"] = {**(GOOD.get("vendor_terms") or {}), **terms}
    return next(c for c in policy.checks(p, TODAY) if c["rule_id"] == rid)


def test_a_vendor_from_before_keeps_its_result():
    assert result("POL-005", V).get("stated") and result("POL-014", V).get("stated")


def test_a_contract_without_safeguards_fails_and_is_named():
    c = result("POL-014", V, {**V, "name": "Cloudy", "t_safeguards": "No"})
    assert (
        c["outcome"] == "Failed" and "Cloudy" in " ".join(c["evidence"]) and "Rule 6(1)(f)" in " ".join(c["evidence"])
    )


@pytest.mark.parametrize("term, word", [("t_breach", "breach"), ("t_erase", "delet")])
def test_what_the_law_does_not_name_for_a_contract_is_a_question(term, word):
    """s.8(6), 8(7) and Rule 7 bind you; they do not say that the contract must repeat it."""
    c = result("POL-014", {**V, term: "No"})
    assert c["outcome"] == "Needs Review" and not c.get("stated") and word in " ".join(c["evidence"]).lower()
    assert result("POL-014", {**V, term: "Yes"}).get("stated")


def test_a_company_that_decides_itself_is_not_a_processor():
    """s.8(2) is about processors. Sharing with another company that decides itself needs its own basis instead."""
    v = {**V, "name": "Insurer", "role": "own", "contract": "No contract"}
    c = result("POL-005", v)
    assert (
        c["outcome"] == "Needs Review" and "Insurer" in " ".join(c["evidence"]) and "decides" in " ".join(c["evidence"])
    )
    assert result("POL-005", {**v, "role": "handles"})["outcome"] == "Failed"


def test_the_form_keeps_role_and_terms_for_each_row():
    form = {
        "name": ["A", "B"],
        "service": ["", ""],
        "country": ["", ""],
        "contract": ["Signed", "Signed"],
        "expires": ["", ""],
    }
    form |= {
        "categories": ["", ""],
        "role": ["handles", "bad"],
        "t_safeguards": ["Yes", "No"],
        "t_breach": ["", "maybe"],
    }
    form |= {"t_erase": ["No", ""]}
    a, b = policy.normalise("processors", form)
    assert (a["role"], a["t_safeguards"], a["t_breach"], a["t_erase"]) == ("handles", "Yes", "", "No")
    assert (b["role"], b["t_safeguards"], b["t_breach"], b["t_erase"]) == ("", "No", "", "")
