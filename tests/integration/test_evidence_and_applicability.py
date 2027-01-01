"""Steps 15, 16, 18: evidence model, applicability profile, roles, guided evidence."""

import importlib
from datetime import date
from pathlib import Path

import pytest

from dpdp_guard import assurance, auth
from dpdp_guard.report import exit_code, run_scan

ROOT = Path(__file__).resolve().parents[2]
DEMO = str(ROOT / "demo/sample-app")
ALL_YES = {
    "in_scope": "yes",
    "sdf": "no",
    "children": "yes",
    "disability_guardian": "no",
    "sector": "ecommerce",
    "users_in_india": "under_50_lakh",
    "processors": "yes",
    "consent_manager": "no",
    "transfers_abroad": "no",
    "exemptions": "no",
    "research_only": "no",
    "state_or_notified": "no",
    "state_benefits": "no",
}


@pytest.fixture(scope="module")
def demo():
    return run_scan(repo_url=DEMO, allow_local=True)


def test_applicability_by_profile(demo):
    a = assurance.assess(demo, ALL_YES, today=date(2027, 6, 1))
    d = a["duties"]
    assert d["F1"]["status"] == "Not applicable" and d["F1"]["applicability"]["ref"] == "s.10, Rule 13"
    assert d["R2"]["status"] == "Not applicable"  # e-commerce under 2 crore users
    assert d["C6"]["status"] == "Not applicable" and d["K1"]["status"] != "Not applicable"
    assert a["coverage"]["profile_complete"]
    big = assurance.assess(demo, {**ALL_YES, "users_in_india": "over_2_crore"}, today=date(2027, 6, 1))
    assert big["duties"]["R2"]["status"] != "Not applicable"


def test_unknown_when_unanswered_and_out_of_scope(demo):
    a = assurance.assess(demo, {}, today=date(2027, 6, 1))
    assert a["duties"]["F1"]["status"] == "Applicability unknown"
    assert "sdf" in a["duties"]["F1"]["applicability"]["missing"]
    out = assurance.assess(demo, {**ALL_YES, "in_scope": "no"}, today=date(2027, 6, 1))
    assert all(v["status"] == "Not applicable" for v in out["duties"].values())


def test_research_keeps_security_duties(demo):
    a = assurance.assess(demo, {**ALL_YES, "research_only": "yes"}, today=date(2027, 6, 1))
    assert a["duties"]["N1"]["status"] == "Not applicable"
    assert a["duties"]["S1"]["status"] != "Not applicable"


def test_statuses_and_coverage(demo):
    ev = [
        {"obligation_id": "G2", "kind": "document", "status": "accepted"},
        {"obligation_id": "B1", "kind": "attestation", "status": "submitted"},
        {"obligation_id": "B2", "kind": "risk", "status": "accepted", "expires_at": "2099-01-01"},
        {"obligation_id": "B3", "kind": "risk", "status": "accepted", "expires_at": "2000-01-01"},
    ]
    a = assurance.assess(demo, ALL_YES, ev, today=date(2027, 6, 1))
    d = a["duties"]
    assert d["G2"]["status"] == "Proved (document)"
    assert d["B1"]["status"] == "Attested" and d["B2"]["status"] == "Risk accepted"
    assert d["B3"]["status"] == "Needs evidence"  # expired risk acceptance no longer counts
    assert d["S1"]["status"] == "Failing"
    cv = a["coverage"]
    assert cv["proved"] == sum(v["status"].startswith("Proved") for v in d.values())
    assert 0 < cv["proved"] < cv["due_applicable"]


def test_upcoming_not_counted(demo):
    a = assurance.assess(demo, ALL_YES, today=date(2026, 12, 17))
    assert a["duties"]["N1"]["upcoming"] and a["coverage"]["due_applicable"] < a["coverage"]["applicable"]


def test_contradiction_children(tmp_path):
    import subprocess
    import sys

    db = tmp_path / "shop.sqlite"
    subprocess.run([sys.executable, str(ROOT / "demo/sample-db/make_db.py"), str(db)], check=True, capture_output=True)
    r = run_scan(db_url=f"sqlite:///{db}")
    a = assurance.assess(r, {**ALL_YES, "children": "no"}, today=date(2027, 6, 1))
    assert a["contradictions"] and a["duties"]["K1"]["status"] == "Applicability unknown"


def test_gate_blocks_only_confirmed(demo):
    assert all("confidence" in f for f in demo["findings"])
    crit = [f for f in demo["findings"] if f["severity"] in ("BLOCKER", "CRITICAL")]
    assert any(f["confidence"] == "Possible" for f in crit)
    only_possible = {**demo, "findings": [f for f in crit if f["confidence"] == "Possible"]}
    assert exit_code(only_possible, "CRITICAL") == 0
    assert exit_code(only_possible, "CRITICAL", include_possible=True) == 1
    confirmed = {**demo, "findings": [{**crit[0], "confidence": "Confirmed"}]}
    assert exit_code(confirmed, "CRITICAL") == 1


def test_roles_from_keycloak_claims():
    u = auth.user_from_claims({"preferred_username": "asha", "realm_access": {"roles": ["dpdp-dpo", "offline_access"]}})
    assert u["roles"] == ["compliance_manager"] and auth.can(u, "evidence.review") and auth.can(u, "scan.database")
    dev = auth.user_from_claims({"sub": "x", "realm_access": {"roles": ["developer"]}})  # legacy name -> Contributor
    assert auth.can(dev, "scan.run") and not auth.can(dev, "evidence.review") and not auth.can(dev, "finding.exclude")
    aud = auth.user_from_claims({"sub": "y", "realm_access": {"roles": ["dpdp_viewer"]}})
    assert not auth.can(aud, "scan.run") and not auth.can(aud, "report.pdf") and not auth.can(aud, "audit.view")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    for k in ("DPDP_PASSWORD", "DPDP_OIDC_ISSUER"):
        monkeypatch.delenv(k, raising=False)
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from fastapi.testclient import TestClient

    return TestClient(app_mod.app), storage, app_mod


def test_profile_and_evidence_flow(client, demo):
    c, storage, app_mod = client
    profile = {
        "name": "Made-up Shop",
        "sectors": ["shop"],
        "users": "under_50_lakh",
        "people": ["customers", "children"],
    }
    profile |= dict.fromkeys(("abroad", "sdf", "body", "benefits", "is_manager", "manager", "exempt"), "no")
    assert c.post("/profile", data=profile, follow_redirects=False).status_code == 303
    assert storage.policy_get()["profile"]["sectors"] == ["shop"]
    assert c.post("/profile", data={"sdf": "perhaps"}).status_code == 400
    assert storage.policy_get()["profile"]["sdf"] == "no"  # a form that is refused changes nothing
    storage.create_scan("s1", DEMO, "", "demo")
    storage.update_scan("s1", status="done", report=demo)
    pdf = b"%PDF-1.4\n% synthetic test document\n"
    r = c.post(
        "/evidence/G2",
        data={"kind": "document", "title": "DPA", "back": "/scan/s1/obligation/G2"},
        files={"file": ("dpa.pdf", pdf, "application/pdf")},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert (
        c.post(
            "/evidence/G2",
            data={"kind": "document"},
            files={"file": ("x.exe", b"MZ\x90\x00\x03", "application/octet-stream")},
        ).status_code
        == 415
    )
    ev = storage.list_evidence("G2")[0]
    assert ev["status"] == "submitted" and len(ev["sha256"]) == 64
    assert (
        c.post(f"/evidence/{ev['id']}/review", data={"decision": "accepted"}).status_code == 400
    )  # checklist not ticked
    n = len(app_mod.evidence_guide("G2")["items"])
    ticks = {f"check__{i}": "on" for i in range(1, n + 1)}
    assert (
        c.post(
            f"/evidence/{ev['id']}/review", data={"decision": "accepted", **ticks}, follow_redirects=False
        ).status_code
        == 303
    )
    page = c.get("/scan/s1/obligation/G2").text
    assert "Proof added" in page and "in order" in page.lower() or "Done" in page
    assert c.get(f"/evidence/{ev['id']}/file").content == pdf
    assert c.post("/evidence/B1", data={"kind": "risk", "note": "short"}).status_code == 400
    j = c.get("/scan/s1/report.json").json()
    assert j["assessment"]["duties"]["G2"]["status"] == "Proved (document)"
    log = c.get("/audit").text
    assert "Organisation profile" in log and "evidence.accepted" in log


def test_permissions_enforced(client, monkeypatch, demo):
    c, storage, app_mod = client
    dev = auth.user_from_claims({"sub": "d", "name": "Dev", "realm_access": {"roles": ["developer"]}})
    monkeypatch.setattr(auth, "local_user", lambda name="local": dev)
    storage.create_scan("s2", DEMO, "", "demo")
    storage.update_scan("s2", status="done", report=demo)
    assert c.post("/profile", data={"sdf": "yes"}).status_code == 403
    assert c.post("/scan/s2/exclude", data={"rule_id": "CODE-SEC-001", "reason": "test data only"}).status_code == 403
    assert c.get("/audit").status_code == 403
    assert c.get("/admin/users").status_code == 404  # hidden in local mode by default (DPDP_SHOW_USERS)
    monkeypatch.setitem(app_mod.SHOW, "users", True)
    assert c.get("/admin/users").status_code == 403
    assert (
        c.post(
            "/evidence/B1", data={"kind": "risk", "note": "long enough reason", "expires_at": "2099-01-01"}
        ).status_code
        == 403
    )


def test_oidc_mode_requires_sign_in(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_OIDC_ISSUER", "https://sso.example.in/realms/dpdp")
    monkeypatch.setenv("DPDP_OIDC_CLIENT_ID", "dpdp-guard")
    monkeypatch.setenv("DPDP_OIDC_CLIENT_SECRET", "test-secret")
    monkeypatch.setenv("DPDP_SESSION_SECRET", "s" * 32)
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from fastapi.testclient import TestClient

    c = TestClient(app_mod.app)
    assert app_mod.AUTH_MODE == "oidc"
    r = c.get("/systems/new", headers={"accept": "text/html"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert c.post("/scan", data={"mode": "website", "site_url": "example.in"}).status_code == 401
    assert c.get("/healthz").status_code == 200
    for k in ("DPDP_OIDC_ISSUER", "DPDP_OIDC_CLIENT_ID", "DPDP_OIDC_CLIENT_SECRET", "DPDP_SESSION_SECRET"):
        monkeypatch.delenv(k)
    importlib.reload(app_mod)
