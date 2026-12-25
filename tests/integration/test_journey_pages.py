"""The pages "Journey of your data" and "What's new": only the organisation's own sources, only for who may see them."""

import copy
import importlib

import pytest
from fastapi.testclient import TestClient


def report(columns, name="people", state="failed"):
    cols = [
        {"name": c, "category": t, "values": {}, "protection": {"type": t, "state": state}} for c, t in columns.items()
    ]
    return {
        "meta": {"scan_mode": "standard", "run_state": "complete"},
        "rulepack_version": "1",
        "findings": [
            {
                "rule_id": "DB-SEC-001",
                "target": "database",
                "title": "Readable",
                "severity": "CRITICAL",
                "confidence": "Confirmed",
                "fingerprint": c,
                "evidence": {"table": name, "column": c, "category": t},
            }
            for c, t in columns.items()
            if state == "failed"
        ],
        "checks": {},
        "inventory": {
            "database": {
                "backend": "sqlite",
                "tables": [{"name": name, "columns": cols}],
                "columns": [{"table": name, "column": c} for c in columns],
            }
        },
    }


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    n = iter(range(100))

    def scan(source, rep, **more):
        sid = f"scan{next(n):06d}"
        storage.create_scan(sid, "", "", source, **{"source_id": source, "scan_type": "org"} | more)
        storage.update_scan(sid, status="done", report=copy.deepcopy(rep))
        storage._exec("UPDATE scans SET created_at=created_at+? WHERE id=?", (next(n), sid))

    def source(name):
        return storage.save_source(None, "database", name, "db.example/x", {"db_kind": "postgresql"}, "me")

    yield TestClient(app_mod.app), storage, source, scan
    monkeypatch.undo()
    importlib.reload(storage)
    importlib.reload(app_mod)


def test_empty_pages_say_what_to_do(app):
    c, *_ = app
    for url in ("/journey", "/whats-new"):
        r = c.get(url)
        assert r.status_code == 200 and "/sources" in r.text


def test_the_latest_scan_counts_and_the_change_is_news(app):
    c, _, source, scan = app
    s = source("Orders")
    scan(s, report({"aadhaar_no": "AADHAAR"}))
    scan(s, report({"aadhaar_no": "AADHAAR", "pan": "PAN"}))
    html = c.get("/journey?type=PAN").text
    assert "Where does “PAN” go?" in html and "people.pan" in html and "Must be fixed" in html
    assert "Not looked at yet" in html  # no website, no code
    html = c.get("/whats-new").text
    assert "1 new thing since" in html and "people.pan" in html and "people.aadhaar_no" not in html


def test_an_unknown_type_is_not_echoed(app):
    c, _, source, scan = app
    scan(source("Orders"), report({"pan": "PAN"}))
    r = c.get("/journey", params={"type": "<script>alert(1)</script>"})
    assert r.status_code == 200 and "alert(1)" not in r.text and "people.pan" in r.text


def test_names_from_a_scanned_system_stay_text(app):
    c, _, source, scan = app
    s = source("<img src=x onerror=alert(2)>")
    scan(s, report({"pan": "PAN"}))
    scan(s, report({"pan": "PAN", "<b onclick=alert(3)>": "PHONE"}, "people"))
    for url in ("/journey?type=PHONE", "/whats-new"):
        html = c.get(url).text
        assert "<img src=x" not in html and "<b onclick" not in html


def test_external_checks_and_switched_off_sources_stay_out(app):
    c, storage, source, scan = app
    a, b = source("Old"), source("Partner")
    scan(a, report({"pan": "PAN"}, "old_table"))
    storage.set_source_enabled(a, False, "me")
    scan(b, report({"pan": "PAN"}, "their_table"), scan_type="public")
    for url in ("/journey", "/whats-new"):
        assert "_table" not in c.get(url).text


def test_a_person_without_the_right_sees_nothing(env):
    make, app_, storage = env
    c = make(app_)
    for url in ("/journey", "/whats-new"):
        assert c.get(url, follow_redirects=False).status_code in (302, 303, 307, 401, 403)


def test_allowed_is_not_called_protected(app):
    """A readable phone number in an application table is allowed there. That does not make it protected."""
    c, _, source, scan = app
    scan(source("Orders"), report({"phone": "PHONE"}, state="ok"))
    html = c.get("/journey").text
    assert "No problem found here" in html and "Protected" not in html
