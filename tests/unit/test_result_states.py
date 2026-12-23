"""A pass needs proof: what could not be followed, what is only a sign, and what a reviewer set aside never pass."""

from dpdp_guard import engine, points


def repo(**more):
    return {"repo": {"signals": [], "skipped": set(), "executed": {}, **more}}


def test_what_could_not_be_followed_is_never_a_pass():
    why = "The MoEngage library is installed, but the scan could not follow how it is called."
    r = engine.evaluate(repo(executed={"CODE-TP-002": "ok"}, unproven={"CODE-TP-002": why}), {"repo": "x"})
    c = r["checks"]["CODE-TP-002"]
    assert c["outcome"] == "Not Tested" and c["evidence"] == [why] and c["unproven"]
    item = next(i for i in points._technical(r) if i["rule_id"] == "CODE-TP-002")
    assert item["state"] == "untested" and item["how"] == "Could not confirm"


def test_a_sign_is_shown_as_a_sign():
    ev = {
        "file": "a.js",
        "line": 1,
        "snippet": "consent",
        "weak": True,
        "reason": "A yes/no field. No version or time.",
    }
    r = engine.evaluate(repo(signals=[{"rule_id": "CODE-CON-001", "evidence": ev}]), {"repo": "x"})
    c = r["checks"]["CODE-CON-001"]
    assert c["outcome"] == "Needs Review" and c["weak"] == "A yes/no field. No version or time."


def test_setting_no_notice_aside_does_not_hide_what_the_notice_should_say():
    def states(outcome):
        checks = {
            "WEB-NOT-001": {"outcome": outcome, "evidence": ["x"], "severity": "MAJOR"},
            "WEB-NOT-003": {"outcome": "Not Tested", "evidence": [], "severity": "MAJOR"},
        }
        return {i["rule_id"]: i["state"] for i in points._technical({"checks": checks})}

    assert states("Failed")["WEB-NOT-003"] == "fix"
    assert states("Excluded")["WEB-NOT-003"] == "review"
