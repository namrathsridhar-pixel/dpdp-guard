"""Owner decision 4: evidence-backed, independently reviewed false positives and justified Not Applicable decisions."""

import copy
import importlib

import pytest
from test_points import OBS, scan  # noqa: F401

from dpdp_guard import engine, points


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    from fastapi.testclient import TestClient

    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    role = {"r": "compliance_manager"}
    monkeypatch.setattr(app_mod.auth, "local_user", lambda name="local": app_mod.auth.persona_user(role["r"]))
    return TestClient(app_mod.app), storage, app_mod, role


def failing(scan):
    o = copy.deepcopy(OBS)
    o["pages"][-1]["forms"][0]["checkboxes"][0]["checked"] = True  # WEB-CON-003 fails on one form
    return scan(o)


def live(mod, storage, sid="w"):
    return points.compute(mod._reviewed(storage.get_scan(sid)))


def test_false_positive_needs_evidence_and_an_independent_approver(app, scan):
    c, storage, mod, role = app
    r = failing(scan)
    storage.create_scan("w", "", r["meta"]["site_url"], "acme")
    storage.update_scan("w", status="done", report=r)
    item = next(i for i in engine.reviewable(r) if i["rule_id"] == "WEB-CON-003")
    before = live(mod, storage)
    assert any(i["rule_id"] == "WEB-CON-003" for i in before["fixes"])
    body = {
        "kind": "false_positive",
        "rule_id": "WEB-CON-003",
        "instance_id": item["id"],
        "reason": "This checkbox is the terms acceptance, not a consent choice",
        "evidence_ref": "EV-14 form spec",
    }
    assert c.post("/scan/w/resolution", data={**body, "evidence_ref": ""}).status_code == 400  # evidence required
    assert c.post("/scan/w/resolution", data={**body, "evidence_ref": "https://x.example/?a=1"}).status_code == 400
    assert c.post("/scan/w/resolution", data={**body, "reason": "short"}).status_code == 400
    assert c.post("/scan/w/resolution", data=body, follow_redirects=False).status_code == 303
    assert c.post("/scan/w/resolution", data=body).status_code == 409  # one open request per item
    res = storage.resolutions("w")[0]
    assert live(mod, storage)["lost"] == before["lost"]  # pending earns nothing
    assert c.post(f"/scan/w/resolution/{res['id']}/approve").status_code == 403  # the requester cannot approve
    for denied in ("viewer", "contributor", "admin"):
        role["r"] = denied
        assert c.post(f"/scan/w/resolution/{res['id']}/approve").status_code == 403, denied
    role["r"] = "engineering_manager"
    assert c.post(f"/scan/w/resolution/{res['id']}/approve", follow_redirects=False).status_code == 303
    after = live(mod, storage)
    assert not any(i["rule_id"] == "WEB-CON-003" for i in after["fixes"])
    assert not any(i["rule_id"] == "WEB-CON-003" for i in after["passed"])  # agreed to be wrong is not "passed"
    assert after["earned"] == before["earned"]
    assert storage.get_scan("w")["report"]["findings"]  # the stored snapshot is never rewritten
    acts = [a["action"] for a in storage.audit_log()]
    assert acts.count("resolution.request") == 1 and acts.count("resolution.approve") == 1
    assert c.post(f"/scan/w/resolution/{res['id']}/withdraw", follow_redirects=False).status_code == 303
    assert any(i["rule_id"] == "WEB-CON-003" for i in live(mod, storage)["fixes"])  # withdrawal restores the failure


def test_simple_dismissal_never_earns_points(app, scan):
    c, storage, mod, role = app
    r = failing(scan)
    storage.create_scan("w", "", r["meta"]["site_url"], "acme")
    storage.update_scan("w", status="done", report=r)
    item = next(i for i in engine.reviewable(r) if i["rule_id"] == "WEB-CON-003")
    before = live(mod, storage)
    c.post(
        "/scan/w/decision",
        data={
            "rule_id": "WEB-CON-003",
            "instance_id": item["id"],
            "decision": "not_issue",
            "reason": points.DISMISS_REASONS[1],
        },
    )
    after = live(mod, storage)
    assert after["earned"] == before["earned"] and any(i["rule_id"] == "WEB-CON-003" for i in after["untested"])


def test_not_applicable_leaves_the_denominator_only_after_approval(app, scan):
    c, storage, mod, role = app
    r = failing(scan)
    storage.create_scan("w", "", r["meta"]["site_url"], "acme")
    storage.update_scan("w", status="done", report=r)
    before = live(mod, storage)
    body = {
        "kind": "not_applicable",
        "rule_id": "WEB-CON-003",
        "reason": "No optional consent is collected on this site; the box is a statutory terms acceptance",
    }
    assert c.post("/scan/w/resolution", data=body, follow_redirects=False).status_code == 303
    assert live(mod, storage)["available"] == before["available"]
    role["r"] = "engineering_manager"
    rid = storage.resolutions("w")[0]["id"]
    assert c.post(f"/scan/w/resolution/{rid}/reject", follow_redirects=False).status_code == 303
    assert live(mod, storage)["available"] == before["available"]  # rejected: no change
    role["r"] = "compliance_manager"
    c.post("/scan/w/resolution", data=body)
    role["r"] = "engineering_manager"
    rid = [x for x in storage.resolutions("w") if x["state"] == "pending"][0]["id"]
    c.post(f"/scan/w/resolution/{rid}/approve")
    after = live(mod, storage)
    assert after["available"] == before["available"] - 6 and not any(
        i["rule_id"] == "WEB-CON-003" for i in after["todo"]
    )


def test_approved_decision_is_revalidated_when_the_observation_changes(app, scan):
    c, storage, mod, role = app
    r = failing(scan)
    storage.create_scan("w", "", r["meta"]["site_url"], "acme")
    storage.update_scan("w", status="done", report=r)
    item = next(i for i in engine.reviewable(r) if i["rule_id"] == "WEB-CON-003")
    rid = storage.request_resolution(
        "default",
        "w",
        "WEB-CON-003",
        item["id"],
        "false_positive",
        "This box is not an optional consent choice",
        "EV-14",
        "a-different-basis",
        "cm",
    )
    storage.decide_resolution("default", rid, "approve", "em")
    view = mod._reviewed(storage.get_scan("w"))
    assert rid in view["stale_resolutions"]  # observation fingerprint differs: not applied
    assert any(i["rule_id"] == "WEB-CON-003" for i in points.compute(view)["fixes"])
    from dpdp_guard import issues

    assert any("WEB-CON-003" in i["rules"] and i["open"] for i in issues.every())  # so the issue is open again
