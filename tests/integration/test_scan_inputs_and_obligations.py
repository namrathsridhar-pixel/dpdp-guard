import functools
import http.server
import importlib
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("DPDP_PASSWORD", raising=False)
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    from fastapi.testclient import TestClient

    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    return TestClient(app_mod.app), app_mod, storage


def test_scan_type_validation(client):
    c, app_mod, _ = client
    app_mod.POOL.submit = lambda *a, **k: None  # don't run real scans
    assert c.post("/scan", data={"mode": "website", "site_url": ""}).status_code == 400
    assert c.post("/scan", data={"mode": "both", "site_url": "https://x.in"}).status_code == 400
    assert (
        c.post("/scan", data={"mode": "repo", "repo_url": "https://github.com/a/b"}, follow_redirects=False).status_code
        == 303
    )


def test_obligation_detail(client):
    c, app_mod, storage = client
    from dpdp_guard.report import run_scan

    r = run_scan(str(ROOT / "demo/sample-app"), allow_local=True, scan_id="t1")
    storage.create_scan("t1", "x", "", "x")
    storage.update_scan("t1", status="done", report=r)
    page = c.get("/scan/t1/obligation/S1").text
    assert (
        "CODE-SEC-002" in page
        and "FAIL" in page
        and "encryption, obfuscation, masking" in page
        and "G.S.R. 846(E)" in page
    )
    assert "process obligation" in c.get("/scan/t1/obligation/B3").text
    assert c.get("/scan/t1/obligation/ZZ").status_code == 404


@pytest.mark.slow  # starts Chromium against a local fixture site
def test_sitemap_and_iframe_banner(monkeypatch):
    monkeypatch.setenv("DPDP_ALLOW_PRIVATE", "1")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT / "demo/sample-site-iframe"))
    handler.log_message = lambda *a: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8767), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        from dpdp_guard.scanners.website import scan_website

        inv = scan_website("http://localhost:8767/")["inventory"]
        assert inv["privacy_url"].endswith("/legal/data-protection-notice.html")  # only reachable via sitemap
        assert inv["banner_location"] != "main" and "reject all" in inv["banner_buttons"]
        assert inv["reject_flow"]["button"] == "reject all"
    finally:
        srv.shutdown()


def test_url_box_mixups_rejected():
    from fastapi.testclient import TestClient

    from dpdp_guard.app import app

    c = TestClient(app)
    r = c.post("/scan", data={"mode": "website", "site_url": "https://github.com/org/repo"})
    assert r.status_code == 400 and "repository" in r.text
    r = c.post("/scan", data={"mode": "repo", "repo_url": "https://www.example.in"})
    assert r.status_code == 400 and "GitHub repository" in r.text
    r = c.post("/scan", data={"mode": "both", "site_url": "example.in", "repo_url": "https://github.com/org"})
    assert r.status_code == 400
