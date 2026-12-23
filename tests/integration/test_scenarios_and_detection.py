"""Demo scenarios (positive and negative, 300,000+ rows) and v4 detection: more data types by value, column context,
no false card or IP matches, the DPDP controls page. Synthetic data only."""

import pytest
from helpers import as_user, member

from dpdp_guard import policy, scenarios
from dpdp_guard.report import run_scan
from dpdp_guard.validators import context_words, find_identifiers


def cats(text, context=None):
    return [c for c, _ in find_identifiers(text, include_mask_only=True, context=context)]


def test_new_types_are_found_by_value_and_stay_inventory_only():
    assert cats("ravi.kumar@okaxis") == ["UPI"] and cats("user@gmail.com") == ["EMAIL"]
    assert cats("SBIN0001234") == ["BANK"] and cats("KA0120190012345") == ["DRIVING_LICENSE"]
    assert cats("12-3456-7890-1234") == ["HEALTH"] and cats("12.9716, 77.5946", context_words("location")) == [
        "LOCATION"
    ]
    assert cats("00:1A:2B:3C:4D:5E") == ["DEVICE_ID"] and cats("192.168.10.25") == ["DEVICE_ID"]
    # inventory only: never in the default (reported) list, so they never fail a check on their own
    assert [c for c, _ in find_identifiers("ravi.kumar@okaxis SBIN0001234 192.168.10.25")] == []


def test_no_false_card_or_ip_and_column_context_helps():
    assert "CARD" not in cats("490154203237518", context_words("imei"))  # a 15-digit IMEI is not a card
    assert cats("3782 822463 10005") == ["CARD"]  # Amex is
    assert cats("version 1.2.3.4") == [] and cats("ravi@notabank") == []
    assert context_words("customerPanNo") == ["customer", "pan", "no"]


@pytest.mark.slow
@pytest.mark.parametrize("kind", ["positive", "negative"])
def test_scenario_databases_give_the_intended_result(tmp_path, kind):
    path = scenarios.write_database(tmp_path / f"{kind}.db", kind)
    assert scenarios.rows_in(path) >= 300_000
    days = {r["category"]: policy.retention_days(r["retention"]) for r in scenarios.register_rows(kind)}
    pol = {"retention_days": {c: d for c, d in days.items() if d}, "consent_links": [scenarios.CONSENT_LINK]}
    r = run_scan(db_url=f"sqlite:///{path}", mode="standard", db_policy=pol)
    out = {k: v["outcome"] for k, v in r["checks"].items() if k.startswith("DB-")}
    if kind == "positive":
        assert out.pop("DB-SEC-004") == "Not Applicable"  # not a non-production copy
        assert out.pop("DB-UID-001") == "Not Applicable"  # no column named like a Virtual ID
        assert out.pop("DB-CHD-001") == "Not Applicable"  # no birth date, no age and no table of children
        # 100 of 30,000 rows were read: nothing wrong was found, and that is not proof for the other rows
        sampled = {k: out.pop(k) for k in ("DB-SEC-001", "DB-SEC-002", "DB-SEC-003", "DB-INV-003")}
        assert set(sampled.values()) == {"Not Tested"}, sampled
        for rid in ("DB-INV-004", "DB-SEC-005"):  # they only ask
            assert out.pop(rid) == "Not Tested" and r["checks"][rid]["nothing_to_ask"], rid
        assert set(out.values()) == {"Passed"} and {"DB-RET-001", "DB-RET-002", "DB-CON-001"} <= set(out), out
    else:
        assert {out["DB-SEC-001"], out["DB-SEC-003"], out["DB-CON-001"]} == {"Failed"}, out
        assert out["DB-SEC-002"] == "Needs Review" and out["DB-RET-001"] == "Needs Review"


def test_every_register_entry_of_a_scenario_is_complete():
    for kind in scenarios.SCENARIOS:
        rows = scenarios.register_rows(kind)
        assert rows and all(r["purpose"] and r["basis"] and policy.retention_days(r["retention"]) for r in rows)
    pos = {c["rule_id"]: c["state"] for c in policy.checks(scenarios.POLICY["positive"])}
    neg = {c["rule_id"]: c["state"] for c in policy.checks(scenarios.POLICY["negative"])}
    said = {c["rule_id"] for c in policy.checks(scenarios.POLICY["positive"]) if c.get("stated")}
    assert {k for k, v in pos.items() if v not in ("done", "excluded")} == said, pos  # good answers, none of them proof
    assert "fix" in neg.values()


def test_controls_page_lists_every_requirement_with_its_section(env):
    _, _, storage = env
    member(storage, "asha", [])
    cm = member(storage, "cara", ["compliance_manager"])
    html = as_user(env, cm["id"]).get("/controls").text
    assert "DPDP controls" in html and "G.S.R. 846(E)" in html and "58 duties" in html
    assert html.count('class="req"') == 58 and "Read the law" in html
