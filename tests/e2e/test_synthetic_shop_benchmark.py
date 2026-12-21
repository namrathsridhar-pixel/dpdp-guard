"""Step 21 benchmark: synthetic shop end to end.

Scenario
  1. Synthetic shop: code (demo/sample-app) + database (demo/sample-db).
  2. A processor contract is uploaded but lacks the security-safeguards clause: the reviewer cannot tick every
     checklist item, rejects it, and G2/S6 stay unproved.
  3. A customer withdraws the marketing purpose: a processor-stop case is opened; while a receipt is missing the
     case stays open and is flagged before its deadline.
Expected: the right findings, honest coverage, nothing counted as proved without accepted evidence.
"""

import importlib
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.slow  # browser, benchmark or large-report test

ROOT = Path(__file__).resolve().parents[2]
PROFILE = {
    "in_scope": "yes",
    "sdf": "no",
    "children": "no",
    "disability_guardian": "no",
    "sector": "ecommerce",
    "users_in_india": "under_50_lakh",
    "processors": "yes",
    "consent_manager": "no",
    "transfers_abroad": "no",
    "exemptions": "no",
    "research_only": "no",
    "state_or_notified": "no",
}


def test_synthetic_shop(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    for k in ("DPDP_PASSWORD", "DPDP_OIDC_ISSUER"):
        monkeypatch.delenv(k, raising=False)
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from fastapi.testclient import TestClient

    from dpdp_guard.report import run_scan

    c = TestClient(app_mod.app)

    db = tmp_path / "shop.sqlite"
    subprocess.run([sys.executable, str(ROOT / "demo/sample-db/make_db.py"), str(db)], check=True, capture_output=True)
    r = run_scan(repo_url=str(ROOT / "demo/sample-app"), allow_local=True, db_url=f"sqlite:///{db}")
    assert r["meta"]["run_state"] == "complete"
    rules = {f["rule_id"] for f in r["findings"]}
    assert {"CODE-SEC-001", "CODE-SEC-002", "DB-SEC-001", "DB-SEC-003"} <= rules
    storage.create_scan("b1", "https://github.com/acme/shop", "", "shop", db_label="sqlite:///shop.sqlite")
    storage.update_scan("b1", status="done", report=r)
    c.post("/setup", data=PROFILE)

    # 2. contract without the safeguards clause
    c.post(
        "/evidence/S6",
        data={"kind": "document", "title": "DPA with MailCo (no security clause)"},
        files={"file": ("dpa.txt", b"Data processing agreement. Scope: e-mail delivery. Term: 2 years.", "text/plain")},
    )
    ev = storage.list_evidence("S6")[0]
    n = len(app_mod.evidence_guide("S6")["items"])
    partial = {f"check__{i}": "on" for i in range(1, n + 1) if i != 3}  # item 3 = security safeguards
    assert c.post(f"/evidence/{ev['id']}/review", data={"decision": "accepted", **partial}).status_code == 400
    c.post(
        f"/evidence/{ev['id']}/review", data={"decision": "rejected", "review_note": "No Rule 6(1) safeguards clause"}
    )
    j = c.get("/scan/b1/report.json").json()["assessment"]
    assert j["duties"]["S6"]["status"] == "Needs evidence"
    assert j["duties"]["S1"]["status"] == "Failing"
    assert j["duties"]["F1"]["status"] == "Not applicable"
    assert j["coverage"]["proved_all"] < j["coverage"]["applicable"]
    assert all(not d["status"].startswith("Proved") or d["status"] == "Proved (system)" for d in j["duties"].values())

    # 3. withdrawn marketing purpose
    loc = c.post(
        "/cases",
        data={"type": "processor_stop", "title": "Marketing consent withdrawn (REQ-77)", "processors": "MailCo, AdNet"},
        follow_redirects=False,
    ).headers["location"]
    cid = loc.rsplit("/", 1)[1]
    c.post(f"/cases/{cid}/milestone", data={"milestone": "stop_own"})
    c.post(f"/cases/{cid}/milestone", data={"milestone": "notify_processors"})
    c.post(f"/cases/{cid}/receipt", data={"processor": "MailCo", "note": "confirmed by e-mail"})
    storage._exec("UPDATE cases SET due_at=? WHERE id=?", (time.time() + 3600, cid))
    assert storage.get_case(cid)["status"] == "open"
    assert any(a["kind"] == "case" for a in c.get("/alerts.json").json())
