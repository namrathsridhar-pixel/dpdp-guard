"""Criteria report (specs/08-criteria.md) and the data register (declared vs found)."""

from helpers import as_user, member

from dpdp_guard import criteria, points, register


def _c(rid, outcome, sev="MAJOR"):
    return points.control(rid, "website", outcome, sev, title=rid)


def test_every_rule_has_a_criterion():
    from dpdp_guard import rulepack

    keys = {k for k, *_ in criteria.CRITERIA}
    assert len(keys) == 10
    for rid in rulepack.load()["rules"]:
        assert criteria.criterion_of(rid) in keys, rid
    assert criteria.criterion_of("REG-001") == "inventory"


def test_status_and_verdict():
    assert criteria.status([]) is None
    built = criteria.build([_c("WEB-NOT-001", "Failed"), _c("WEB-SEC-001", "Passed")])
    by = {c["key"]: c for c in built["criteria"]}
    assert by["notice"]["status"] == "Not met" and by["notice"]["failed"] == 1
    assert (
        built["verdict"]["tone"] == "bad"
        and built["verdict"]["text"] == f"Not met in 1 of the {built['total']} areas this scan tests"
    )
    good = criteria.build([_c("WEB-NOT-001", "Passed")])
    assert good["verdict"] == {
        "tone": "good",
        "text": "All 1 areas checked meet the requirements",
        "label": "Met in the areas checked",  # v3: never "Compliant"
    }
    warn = criteria.build([_c("WEB-NOT-001", "Needs Review")])
    assert warn["verdict"]["tone"] == "warn" and "1 area still needs" in warn["verdict"]["text"]
    assert criteria.build([])["verdict"]["tone"] == "none"
    for txt in (built, good, warn):
        assert "certif" not in txt["verdict"]["text"].lower()


def _report(scan_type="organisation"):
    return {
        "meta": {"scan_type": scan_type},
        "inventory": {
            "website": {
                "forms": [{"url": "https://shop.in/signup?x=1", "pii": ["email", "phone"]}],
                "trackers": [{"name": "Google Analytics", "host": "google-analytics.com"}],
            }
        },
    }


def test_register_compare_declared_vs_found():
    assert register.compare(_report("public"), []) == []
    out = {i["rule_id"]: i for i in register.compare(_report(), [])}
    assert out["REG-001"]["state"] == "fix"
    ev = " ".join(out["REG-001"]["evidence"])
    assert "Email" in ev and "?x=1" not in ev  # no query strings
    assert out["REG-003"]["state"] == "fix" and "Google Analytics" in out["REG-003"]["evidence"][0]
    rows = [
        {
            "category": c,
            "purpose": "Orders",
            "basis": "Consent (s.6)",
            "retention": "2 years",
            "shared_with": "Google Analytics",
        }
        for c in ("EMAIL", "PHONE")
    ]
    out = {i["rule_id"]: i for i in register.compare(_report(), rows)}
    assert [out[k]["state"] for k in ("REG-001", "REG-002", "REG-003")] == ["done", "done", "done"]
    rows[0]["retention"] = ""
    assert {i["rule_id"]: i for i in register.compare(_report(), rows)}["REG-002"]["state"] == "fix"


def test_register_checks_do_not_change_the_score():
    items = [_c("WEB-NOT-001", "Passed")]
    reg = register.compare(_report(), [])
    built = criteria.build(items, extra=reg)
    inv = next(c for c in built["criteria"] if c["key"] == "inventory")
    assert inv["status"] == "Not met"


def test_register_routes_and_roles(env):
    _, _, st = env
    admin = member(st, "asha", [])
    cm = member(st, "cora", ["compliance_manager"])
    ctb = member(st, "carl", ["contributor"])
    assert as_user(env, ctb["id"]).get("/records/register").status_code in (403, 303)
    c = as_user(env, cm["id"])
    assert c.get("/records/register").status_code == 200
    r = c.post(
        "/register",
        data={"category": "EMAIL", "purpose": "Orders", "basis": "Consent (s.6)", "retention": "2 years"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    again = c.post("/register", data={"category": "EMAIL", "purpose": "Billing"}, follow_redirects=False)
    rows = st.register_rows(cm.get("org_id", "default"))
    assert len(rows) == 1 and rows[0]["purpose"] == "Orders"  # already declared: never overwritten without a choice
    assert "Email is already declared" in again.text and 'value="Billing"' in again.text  # both texts are shown
    c.post("/register", data={"category": "EMAIL", "purpose": "Billing", "rid": rows[0]["id"]}, follow_redirects=False)
    rows = st.register_rows(cm.get("org_id", "default"))
    assert len(rows) == 1 and rows[0]["purpose"] == "Billing"  # one row per category
    assert c.post("/register", data={"category": "NOPE"}, follow_redirects=False).status_code in (400, 422)
    assert as_user(env, admin["id"]).post(
        "/register", data={"category": "PHONE"}, follow_redirects=False
    ).status_code in (403, 303)
    c.post(f"/register/{rows[0]['id']}/delete", follow_redirects=False)
    assert st.register_rows(cm.get("org_id", "default")) == []


def test_register_sees_identifiers_found_in_database_values():
    rep = {
        "meta": {"scan_type": "organisation"},
        "inventory": {
            "database": {
                "tables": [
                    {
                        "name": "training_claims",
                        "columns": [
                            {
                                "name": "payment_reference",
                                "category": None,
                                "values": {"CARD": {"count": 3, "example": "XXXX-1111"}},
                            }
                        ],
                    }
                ]
            }
        },
    }
    cats, _ = register.observed(rep)
    assert cats == {"CARD": ["Database · training_claims.payment_reference"]}
    out = {i["rule_id"]: i for i in register.compare(rep, [])}
    assert out["REG-001"]["state"] == "fix" and "XXXX" not in " ".join(out["REG-001"]["evidence"])
