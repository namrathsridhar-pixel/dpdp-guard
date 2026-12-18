"""RBAC phase 1: five roles, members, grants, invitations, immediate revocation. Maps to AC IDs in the RBAC spec."""
import base64
import importlib
import json

import itsdangerous
import pytest

from dpdp_guard import auth

SECRET = "s" * 32


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    monkeypatch.setenv("DPDP_OIDC_ISSUER", "https://sso.example.in/realms/dpdp")
    monkeypatch.setenv("DPDP_OIDC_CLIENT_ID", "dpdp-guard")
    monkeypatch.setenv("DPDP_OIDC_CLIENT_SECRET", "test-secret")
    monkeypatch.setenv("DPDP_SESSION_SECRET", SECRET)
    monkeypatch.setenv("DPDP_SESSION_HTTPS_ONLY", "0")
    import dpdp_guard.storage as storage, dpdp_guard.app as app_mod
    importlib.reload(storage)
    importlib.reload(app_mod)
    from fastapi.testclient import TestClient
    return TestClient, app_mod.app, storage


def as_user(env, uid):
    """A browser signed in as this member (Starlette session cookie)."""
    TestClient, app, _ = env
    c = TestClient(app)
    data = base64.b64encode(json.dumps({"uid": uid}).encode())
    c.cookies.set("session", itsdangerous.TimestampSigner(SECRET).sign(data).decode())
    return c


def member(storage, sub, roles, email=None):
    return storage.sign_in(sub, email or f"{sub}@x.in", sub.title(), roles)[0]


def test_ac01_first_user_admin_and_last_admin_guard(env):
    _, _, storage = env
    a = member(storage, "asha", [])
    assert a["roles"] == ["admin"]                                     # BR-01
    b = member(storage, "ben", ["contributor"])
    with pytest.raises(storage.AccessError, match="last active Admin"):
        storage.set_user_status(a["id"], "suspended", b)               # BR-03, actor irrelevant
    with pytest.raises(storage.AccessError, match="own roles"):
        storage.set_user_roles(a["id"], ["viewer"], a)                 # BR-07
    storage.set_user_roles(b["id"], ["admin"], a)                      # BR-02 second Admin
    storage.set_user_roles(a["id"], ["compliance_manager"], storage.get_user(b["id"]))
    with pytest.raises(storage.AccessError, match="last active Admin"):
        storage.set_user_roles(b["id"], ["viewer"], storage.get_user(a["id"]))


def test_ac02_invitations(env):
    _, _, storage = env
    a = member(storage, "asha", [])
    iid = storage.invite("New@X.in", ["engineering_manager"], a)
    storage.update_invitation(iid, "resend", a)
    u, how = storage.sign_in("nina", "new@x.in", "Nina", [])
    assert how == "invitation" and u["roles"] == ["engineering_manager"]
    iid2 = storage.invite("late@x.in", ["contributor"], a)
    storage.update_invitation(iid2, "revoke", a)
    with pytest.raises(storage.AccessError, match="no access"):
        storage.sign_in("late", "late@x.in", "Late", [])               # revoked invitation cannot be used
    with pytest.raises(storage.AccessError):
        storage.update_invitation(iid2, "resend", a)


def test_ac04_viewer_read_only_no_side_effects(env):
    _, _, storage = env
    member(storage, "asha", [])
    v = member(storage, "vik", ["viewer"])
    storage.create_scan("s1", "https://github.com/a/b", "", "demo")
    storage.update_scan("s1", status="done", report={"meta": {}, "findings": [], "obligations": []})
    c = as_user(env, v["id"])
    home = c.get("/").text
    assert 'id="scanform"' not in home and "Readiness overview" in home
    n = len(storage.list_scans())
    for path, data in [("/scan", {"mode": "website", "site_url": "example.in"}), ("/scan/s1/schedule", {"every_days": "7"}),
                       ("/setup", {"sdf": "yes"}), ("/scan/s1/exclude", {"rule_id": "X", "reason": "because"}),
                       ("/admin/users/invite", {"email": "a@b.in", "role__admin": "on"})]:
        assert c.post(path, data=data).status_code == 403, path
    for path in ("/scan/s1/report.pdf", "/scan/s1/report.json", "/scan/s1/report.sarif", "/scan/s1/pack.zip", "/audit", "/admin/users"):
        assert c.get(path).status_code == 403, path
    assert len(storage.list_scans()) == n and storage.list_invitations() == [] and storage.list_schedules() == []


def test_ac12_admin_cannot_approve_evidence(env):
    _, _, storage = env
    a = member(storage, "asha", [])
    assert not auth.can(a, "evidence.review") and not auth.can(a, "risk.accept") and auth.can(a, "users.manage")
    cm = member(storage, "chitra", ["compliance_manager", "contributor"])
    assert auth.can(cm, "evidence.review") and not auth.can(cm, "users.manage")


def test_ac14_suspension_and_role_change_apply_immediately(env):
    _, _, storage = env
    a = member(storage, "asha", [])
    e = member(storage, "eshan", ["engineering_manager"])
    c = as_user(env, e["id"])
    assert c.get("/settings/databases").status_code == 200
    assert c.post("/settings/databases", data={"host": "db.internal"}, follow_redirects=False).status_code == 303
    storage.set_user_roles(e["id"], ["viewer"], a)
    assert c.post("/settings/databases", data={"host": "db2.internal"}).status_code == 403
    storage.set_user_status(e["id"], "suspended", a)
    assert c.get("/").status_code == 403
    with pytest.raises(storage.AccessError, match="suspended"):
        storage.sign_in("eshan", "eshan@x.in", "Eshan", ["engineering_manager"])


def test_ac18_admin_ui_and_audit(env):
    _, _, storage = env
    a = member(storage, "asha", [])
    c = as_user(env, a["id"])
    r = c.post("/admin/users/invite", data={"email": "ravi@x.in", "role__contributor": "on"}, follow_redirects=False)
    assert r.status_code == 303
    page = c.get("/admin/users").text
    assert "ravi@x.in" in page and "You cannot change your own roles" in page
    r = c.post(f"/admin/users/{a['id']}/status", data={"status": "removed"}, follow_redirects=False)
    assert "error=" in r.headers["location"]
    actions = {x["action"] for x in storage.audit_log()}
    assert {"user.joined", "invitation.sent"} <= actions


def test_legacy_role_names_map_to_five_roles():
    u = auth.user_from_claims({"sub": "x", "realm_access": {"roles": ["dpdp-dpo", "security_lead", "executive"]}})
    assert set(u["roles"]) == {"compliance_manager", "engineering_manager", "viewer"}
