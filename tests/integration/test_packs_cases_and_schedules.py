"""Steps 19-20: signed packs, honest comparisons, schedules, alerts, cases and clocks."""

import importlib
import io
import time
import zipfile
from pathlib import Path

import pytest

from dpdp_guard import engine
from dpdp_guard.report import run_scan

ROOT = Path(__file__).resolve().parents[2]
DEMO = str(ROOT / "demo/sample-app")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    for k in ("DPDP_PASSWORD", "DPDP_OIDC_ISSUER", "DPDP_SIGNING_KEY"):
        monkeypatch.delenv(k, raising=False)
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from fastapi.testclient import TestClient

    return TestClient(app_mod.app), storage, app_mod


@pytest.fixture(scope="module")
def demo():
    return run_scan(repo_url=DEMO, allow_local=True)


def test_pack_signed_and_tamper_evident(client, demo, tmp_path):
    from dpdp_guard import pack

    c, storage, _ = client
    storage.create_scan("s1", DEMO, "", "demo")
    storage.update_scan("s1", status="done", report=demo)
    storage.add_evidence(
        {
            "obligation_id": "G2",
            "kind": "document",
            "status": "accepted",
            "title": "DPA",
            "filename": "dpa.pdf",
            "media_type": "application/pdf",
            "sha256": "x",
            "content": b"%PDF-1.4 test",
        },
        "t",
    )
    data = c.get("/scan/s1/pack.zip").content
    key = c.get("/pack/public-key").content
    ok = pack.verify(data, key)
    assert ok["ok"] and ok["trusted_key"] and "evidence/G2/" in " ".join(ok["manifest"]["files"])
    zin = zipfile.ZipFile(io.BytesIO(data))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zout:
        for n in zin.namelist():
            zout.writestr(n, zin.read(n) + (b" " if n == "report.json" else b""))
    bad = pack.verify(buf.getvalue(), key)
    assert not bad["ok"] and "Changed file: report.json" in bad["problems"]
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    other = (
        Ed25519PrivateKey.generate()
        .public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    )
    assert not pack.verify(data, other)["ok"]
    import os

    if os.name != "nt":  # Windows has no POSIX mode bits: there the user profile's access list protects the key
        assert (tmp_path / "signing-key.pem").stat().st_mode & 0o077 == 0  # private key not readable by others


def test_lost_scope_is_not_a_fix(demo):
    lost = {
        **demo,
        "findings": [],
        "suppressed": [],
        "meta": {**demo["meta"], "target_status": {"repo": {"state": "failed", "reason": "x"}}},
    }
    c = engine.compare(lost, demo)
    assert c["fixed"] == [] and len(c["not_rechecked"]) == len(demo["findings"])
    missing = {**demo, "findings": []}
    assert engine.compare(missing, demo)["fixed"] == []  # disappearance alone proves nothing
    confirmed = next(f for f in demo["findings"] if f["confidence"] == "Confirmed")
    fixed = {**missing, "rule_status": {confirmed["rule_id"]: "PASS"}}
    assert engine.compare(fixed, demo)["fixed"]


def test_scheduling_is_retired_and_old_rows_never_run(client, demo, monkeypatch):
    """T03: manual scans only. No new schedules, no background thread, no replay of legacy rows."""
    c, storage, app_mod = client
    storage.create_scan("s1", "https://github.com/acme/app", "", "acme/app")
    storage.update_scan("s1", status="done", report=demo)
    started = []
    monkeypatch.setattr(app_mod.POOL, "submit", lambda *a, **k: started.append(a))
    n = len(storage.list_scans())
    assert c.post("/scan/s1/schedule", data={"every_days": 7}, follow_redirects=False).status_code == 410
    assert storage.list_schedules() == []
    storage.add_schedule("https://github.com/acme/app", "", "acme/app", 1, "legacy")  # a row from an older version
    storage._exec("UPDATE schedules SET next_at=0")
    assert not hasattr(app_mod, "run_due_schedules") and not hasattr(app_mod, "_start_scheduler")
    import threading

    assert not any(t.name == "dpdp-scheduler" for t in threading.enumerate())
    c.get("/systems/new")  # loading pages never starts a scan
    assert not started and len(storage.list_scans()) == n
    web = storage.save_source(None, "website", "Shop", "https://shop.example/", {}, "Owner")
    assert "Only when someone starts it" in c.get(f"/systems/{web}").text
    sid = storage.list_schedules()[0]["id"]
    assert (
        c.post(f"/schedules/{sid}/delete", follow_redirects=False).status_code == 303 and storage.list_schedules() == []
    )


def test_alerts_expiry_and_drift(client, demo):
    c, storage, app_mod = client
    storage.add_evidence(
        {"obligation_id": "B2", "kind": "risk", "status": "accepted", "note": "x", "expires_at": "2000-01-01"}, "t"
    )
    storage.add_evidence({"obligation_id": "G2", "kind": "document", "status": "submitted", "title": "DPA"}, "t")
    finding = {"rule_id": "X", "severity": "MAJOR", "confidence": "Possible"}
    rep = {**demo, "comparison": {"comparable": True, "new": [finding], "not_rechecked": [{"rule_id": "Y"}]}}
    storage.create_scan("s1", DEMO, "", "demo")
    storage.update_scan("s1", status="done", report=rep)
    assert "drift" not in {a["kind"] for a in c.get("/alerts.json").json()}
    finding["confidence"] = "Confirmed"
    rep["comparison"]["comparable"] = False
    storage.update_scan("s1", status="done", report=rep)
    assert "drift" not in {a["kind"] for a in c.get("/alerts.json").json()}
    rep["comparison"]["comparable"] = True
    storage.update_scan("s1", status="done", report=rep)
    kinds = {a["kind"] for a in c.get("/alerts.json").json()}
    assert {"expired", "review", "drift", "scope"} <= kinds


def test_breach_clock_and_checklist(client):
    c, storage, _ = client
    aware = time.strftime("%Y-%m-%dT%H:%M", time.localtime(time.time() - 3600))
    r = c.post("/cases", data={"type": "breach", "title": "Test breach", "aware_at": aware}, follow_redirects=False)
    cid = r.headers["location"].rsplit("/", 1)[1]
    cs = storage.get_case(cid)
    assert abs((cs["due_at"] - cs["aware_at"]) - 72 * 3600) < 1
    future = time.strftime("%Y-%m-%dT%H:%M", time.localtime(time.time() + 7200))
    assert c.post("/cases", data={"type": "breach", "aware_at": future}).status_code == 400
    assert (
        c.post(f"/cases/{cid}/milestone", data={"milestone": "inform_people"}).status_code == 400
    )  # checklist not confirmed
    page = c.get(f"/requests/{cid}").text
    assert "71 hours left" in page or "70 hours left" in page
    for m in ("contain", "inform_people", "intimate_board"):
        c.post(f"/cases/{cid}/milestone", data={"milestone": m, **{f"check__{i}": "on" for i in range(1, 7)}})
    assert storage.get_case(cid)["status"] == "open"
    c.post(f"/cases/{cid}/milestone", data={"milestone": "report_board", **{f"check__{i}": "on" for i in range(1, 7)}})
    assert storage.get_case(cid)["status"] == "closed"  # optional CERT-In step not required


def test_processor_receipts_and_ticket_approval(client, monkeypatch):
    c, storage, app_mod = client
    r = c.post(
        "/cases",
        data={"type": "processor_stop", "title": "Withdrawal 42", "processors": "Acme Cloud, MailCo"},
        follow_redirects=False,
    )
    cid = r.headers["location"].rsplit("/", 1)[1]
    c.post(f"/cases/{cid}/receipt", data={"processor": "MailCo", "note": "email 3 Jan"})
    assert storage.get_case(cid)["data"]["processors"]["MailCo"]["by"]
    assert c.post(f"/cases/{cid}/receipt", data={"processor": "Nobody"}).status_code == 400
    c.post(f"/cases/{cid}/ticket", data={"summary": "Chase Acme Cloud for stop receipt"})
    ob = storage.list_outbox(cid)[0]
    assert ob["status"] == "pending"
    assert (
        c.post(f"/outbox/{ob['id']}/decide", data={"decision": "approve"}).status_code == 400
    )  # no webhook configured
    monkeypatch.setenv("DPDP_TICKET_WEBHOOK_URL", "https://tickets.example.in/hook")
    sent = []

    class R:
        status_code, is_success = 201, True

    import httpx

    monkeypatch.setattr(httpx, "post", lambda url, **k: sent.append((url, k["json"])) or R())
    c.post(f"/outbox/{ob['id']}/decide", data={"decision": "approve"})
    assert sent and sent[0][1]["case_id"] == cid and storage.get_outbox(ob["id"])["status"] == "sent"
