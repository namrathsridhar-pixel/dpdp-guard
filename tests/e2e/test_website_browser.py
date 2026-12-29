"""Website Scan V1 end to end against local fixture sites only (no public site is contacted).

Covers AC-02, AC-03, AC-05, AC-06, AC-10, AC-11, AC-17, AC-19 and AC-20. Trackers are simulated by mapping the
tracker host name to the local fixture server inside Chromium (DPDP_CHROMIUM_ARGS host-resolver rule).
"""

import functools
import http.server
import importlib
import json
import socket
import threading
from pathlib import Path

import pytest

from dpdp_guard.scanners.website import scan_website

pytestmark = pytest.mark.slow  # browser, benchmark or large-report test

FIX = Path(__file__).resolve().parents[1] / "fixtures/website"


def _port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Site:
    """A local fixture site. `routes` overrides paths with (status, headers, body)."""

    def __init__(self, directory, routes=None):
        self.port = _port()
        routes = routes or {}
        self.posts = posts = []

        class H(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):  # AC-12: the scanner must never submit a form
                posts.append(self.path)
                self.send_response(405)
                self.end_headers()

            def do_GET(self):
                path = self.path.split("?")[0]
                if path in routes:
                    status, headers, body = routes[path]
                    self.send_response(status)
                    for k, v in headers.items():
                        self.send_header(k, v)
                    self.send_header("Content-Type", headers.get("Content-Type", "text/html"))
                    self.end_headers()
                    self.wfile.write(body.encode())
                    return
                super().do_GET()

        self.srv = http.server.ThreadingHTTPServer(
            ("127.0.0.1", self.port), functools.partial(H, directory=str(directory))
        )
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://localhost:{self.port}/"

    def close(self):
        self.srv.shutdown()


@pytest.fixture
def local(monkeypatch):
    monkeypatch.setenv("DPDP_ALLOW_PRIVATE", "1")
    sites = []

    def make(directory, routes=None, tracker=True):
        s = Site(directory, routes)
        if tracker:
            monkeypatch.setenv(
                "DPDP_CHROMIUM_ARGS",
                f"--no-proxy-server||--host-resolver-rules=MAP www.google-analytics.com 127.0.0.1:{s.port}",
            )
        sites.append(s)
        return s

    yield make
    for s in sites:
        s.close()


def rules(res):
    return {k: v["summary"]["outcome"] for k, v in res["website"]["rules"].items()}


# ---------------------------------------------------------------- consent journeys (AC-10, AC-11)
def test_compliant_fixture_reject_accept_preferences(local):
    s = local(FIX / "good")
    progress = []
    res = scan_website(s.url, progress.append, {"accept_journey": True})
    w = res["website"]
    assert w["run_state"] == "Completed" and w["schema"] == "website-v1"
    o = rules(res)
    for rid in (
        "WEB-NOT-001",
        "WEB-NOT-003",
        "WEB-CON-001",
        "WEB-CON-002",
        "WEB-CON-003",
        "WEB-CON-004",
        "WEB-CON-005",
        "WEB-CON-006",
        "WEB-DPO-001",
        "WEB-GRV-001",
    ):
        assert o[rid] == "Passed", (rid, o[rid])
    assert o["WEB-SEC-001"] == "Failed"  # the fixture is served over plain HTTP
    j = w["observations"]["journeys"]
    assert j["reject"]["confirmed"] and not j["reject"]["services"]
    assert any(x["name"] == "Google Analytics" for x in j["accept"]["services"])  # Accept loads it: the probe works
    assert j["preferences"]["saved"]
    assert w["observations"]["scope"]["attempted"] == 4  # AC-05: consent replays do not inflate coverage
    assert not s.posts  # AC-12: no form or unrelated control was submitted
    # progress comes from real worker events, in order
    assert progress[0].startswith("Opening") and "Testing Reject on the homepage" in progress
    assert progress.index("Testing Reject on the homepage") < progress.index("Comparing form fields with disclosures")


def test_accept_journey_runs_only_when_approved(local):
    s = local(FIX / "good")
    res = scan_website(s.url, settings={})
    assert res["website"]["observations"]["journeys"]["accept"]["state"] == "not_run"


def test_noncompliant_fixture(local):
    s = local(FIX / "bad")
    res = scan_website(s.url)
    o = rules(res)
    assert o["WEB-CON-001"] == "Failed" and o["WEB-CON-003"] == "Failed" and o["WEB-NOT-001"] == "Failed"
    assert o["WEB-CON-004"] in ("Not Tested", "Error")  # no Reject control: never a pass
    sig = {x["rule_id"] for x in res["signals"]}
    assert {"WEB-CON-001", "WEB-CON-003"} <= sig and "WEB-CON-004" not in sig
    assert "WEB-CON-004" in res["skipped"]


# ---------------------------------------------------------------- scope (AC-05) and run states (AC-06)
def _many_pages(tmp_path, n):
    links = "".join(f'<a href="/p{i}.html">Page {i}</a> ' for i in range(1, n))
    (tmp_path / "index.html").write_text(f"<!doctype html><html lang=en><title>Home</title><body>{links}</body></html>")
    for i in range(1, n):
        (tmp_path / f"p{i}.html").write_text(
            f"<!doctype html><html lang=en><title>P{i}</title><body>Page {i}</body></html>"
        )
    return tmp_path


def test_page_limit_counts_start_page_and_reports_omitted(local, tmp_path):
    s = local(_many_pages(tmp_path, 18), tracker=False)
    res = scan_website(s.url, settings={"page_limit": 10})
    sc = res["website"]["observations"]["scope"]
    assert sc["attempted"] == 10 and sc["inspected"] == 10
    assert sc["discovered"] == 18 and len(sc["omitted"]) == 8
    assert res["website"]["run_state"] == "Completed"


def test_file_downloads_are_not_failed_page_attempts(local, tmp_path):
    """Found on the owner's laptop (a public website): links to .chm help files were opened as pages, each download
    aborted the navigation and counted as a network failure, so the scan ended partial with no score."""
    links = "".join(f'<a href="/ftp/help{i}.chm">Help {i}</a> ' for i in range(6)) + '<a href="/export.dat">Export</a>'
    (tmp_path / "index.html").write_text(f"<!doctype html><html lang=en><title>Home</title><body>{links}</body></html>")
    attachment = (
        200,
        {"Content-Type": "application/octet-stream", "Content-Disposition": 'attachment; filename="export.dat"'},
        "x" * 2048,
    )
    s = local(tmp_path, routes={"/export.dat": attachment}, tracker=False)
    res = scan_website(s.url)
    w = res["website"]
    pages = {p["path"]: p for p in w["observations"]["pages"]}
    assert not any(p.endswith(".chm") for p in pages)  # never opened: a known download type
    assert pages["/export.dat"]["error_kind"] == "not_html"  # opened, recognised as a download
    assert not any(p.get("error_kind") == "network" for p in pages.values())
    assert w["run_state"] == "Completed"


def test_exclusions_are_reported(local, tmp_path):
    s = local(_many_pages(tmp_path, 4), tracker=False)
    res = scan_website(s.url, settings={"exclude_paths": ["/p2.html"]})
    obs = res["website"]["observations"]
    assert "/p2.html" not in res["website"]["inspected_paths"] and obs["excluded"]


def test_one_broken_page_is_listed_and_the_result_stands(local, tmp_path):
    root = _many_pages(tmp_path, 3)
    s = local(root, {"/p2.html": (500, {}, "oops")}, tracker=False)
    res = scan_website(s.url)
    assert res["website"]["run_state"] == "Completed"
    failed = [p for p in res["website"]["observations"]["pages"] if not p["ok"]]
    assert failed and failed[0]["error_kind"] == "http_error"


def test_unreachable_site_is_failed_and_every_rule_errors(monkeypatch):
    monkeypatch.setenv("DPDP_ALLOW_PRIVATE", "1")
    res = scan_website(f"http://localhost:{_port()}/")
    assert res["website"]["run_state"] == "Failed" and not res["signals"]
    assert set(rules(res).values()) == {"Error"}
    st = res["website"]["observations"]["start"]
    assert st["error_code"] == "ERR_CONNECTION_REFUSED" and st["tries"] == 2
    assert res["errors"] == ["Website scan failed: The website refused the connection (ERR_CONNECTION_REFUSED)"]


def test_a_website_that_hangs_up_is_explained_in_plain_words(monkeypatch):
    import socket
    import threading

    from dpdp_guard.report import render_html, run_scan

    monkeypatch.setenv("DPDP_ALLOW_PRIVATE", "1")
    srv = socket.create_server(("127.0.0.1", 0))

    def hang_up():
        while True:
            try:
                srv.accept()[0].close()
            except OSError:
                return

    threading.Thread(target=hang_up, daemon=True).start()
    try:
        page = render_html(run_scan(site_url=f"http://127.0.0.1:{srv.getsockname()[1]}/"))
    finally:
        srv.close()
    assert 'id="why-failed"' in page and "closed the connection without showing a page" in page
    assert "section.panel{display:none!important}" in page  # no "0 issues" under a scan that checked nothing
    assert "We tried twice" in page and "Page request failed" not in page and "(network)" not in page


def test_redirect_outside_approved_hosts_is_not_the_intended_page(local, tmp_path):
    (tmp_path / "index.html").write_text("<html><body>home</body></html>")
    s = local(tmp_path, tracker=False)
    s2 = local(FIX / "good", tracker=False)
    s.srv.RequestHandlerClass  # noqa: B018 (server built)
    s3 = local(tmp_path, {"/": (302, {"Location": f"http://127.0.0.1:{s2.port}/"}, "")}, tracker=False)
    res = scan_website(s3.url)
    st = res["website"]["observations"]["start"]
    assert not st["ok"] and st["error_kind"] in ("scope", "blocked")
    assert res["website"]["run_state"] == "Failed"


# ---------------------------------------------------------------- combined runs, CLI and comparison
def test_repo_plus_failing_website_is_partial_ac20(monkeypatch):
    monkeypatch.setenv("DPDP_ALLOW_PRIVATE", "1")
    from dpdp_guard.report import exit_code, run_scan

    root = Path(__file__).resolve().parents[2]
    r = run_scan(str(root / "demo/sample-app"), site_url=f"http://localhost:{_port()}/", allow_local=True)
    assert r["meta"]["run_state"] == "partial" and r["score"] is None
    assert r["meta"]["target_status"]["website"]["state"] == "failed"
    assert r["meta"]["target_status"]["repo"]["state"] == "complete"
    assert exit_code(r, "MAJOR") == 2


def test_cli_exit_codes_ac19(local, tmp_path):
    import os
    import subprocess
    import sys

    s = local(FIX / "good")
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src")}
    run = lambda url, *extra: subprocess.run(
        [
            sys.executable,
            "-m",
            "dpdp_guard.cli",
            "scan",
            "--url",
            url,
            "--out",
            str(tmp_path / "o"),
            "--no-pdf",
            *extra,
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=240,
    )
    ok = run(s.url, "--fail-on", "BLOCKER")  # this HTTP fixture has a Critical HTTP form
    assert run(s.url).returncode == 1  # default release gate
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert "not a statement of compliance" in ok.stdout and "Website (Completed)" in ok.stdout
    gate = run(s.url, "--fail-on", "MAJOR")  # WEB-SEC-001 fails: the fixture is plain HTTP
    assert gate.returncode == 1
    down = run(f"http://localhost:{_port()}/")
    assert down.returncode == 2


def test_comparison_needs_the_page_rechecked_ac17():
    from dpdp_guard import engine

    f = {
        "rule_id": "WEB-CON-004",
        "target": "website",
        "evidence": {"url": "https://acme.example/", "component": "service:X"},
    }
    seen = {
        "website": {
            "inspected_paths": ["/"],
            "rules": {
                "WEB-CON-004": {
                    "summary": {"outcome": "Passed"},
                    "instances": [{"page": "https://acme.example/", "component": "banner", "outcome": "Passed"}],
                }
            },
        }
    }
    assert engine._website_rechecked(seen, f)
    lost = {"website": {"inspected_paths": ["/about"], "rules": seen["website"]["rules"]}}
    assert not engine._website_rechecked(lost, f)
    untested = {
        "website": {
            "inspected_paths": ["/"],
            "rules": {
                "WEB-CON-004": {
                    "summary": {"outcome": "Not Tested"},
                    "instances": [{"page": "https://acme.example/", "component": "banner", "outcome": "Not Tested"}],
                }
            },
        }
    }
    assert not engine._website_rechecked(untested, f)


# ---------------------------------------------------------------- web app: validation, idempotency, roles
@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("DPDP_PASSWORD", raising=False)
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    from fastapi.testclient import TestClient

    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    calls = []
    app_mod.POOL.submit = lambda *a, **k: calls.append(a)
    return TestClient(app_mod.app), storage, calls


def test_field_errors_ac01(client):
    c, _, calls = client
    r = c.post("/scan", data={"mode": "website", "site_url": "https://user:pw@example.com"})
    assert r.status_code == 400 and "credentials" in r.text.lower()
    r = c.post("/scan", data={"mode": "website", "site_url": "example.com", "page_limit": "999"})
    assert r.status_code == 400 and "Choose between 1 and" in r.text and 'value="example.com"' in r.text
    r = c.post("/scan", data={"mode": "website", "site_url": "example.com/?token=x"})
    assert r.status_code == 400
    assert not calls


def test_idempotent_submit_and_settings_saved_ac03(client):
    c, storage, calls = client
    data = {
        "mode": "website",
        "site_url": "example.com/shop#top",
        "idem": "k1",
        "page_limit": "5",
        "skip_preferences": "on",
    }
    a = c.post("/scan", data=data, follow_redirects=False)
    b = c.post("/scan", data=data, follow_redirects=False)
    assert a.status_code == b.status_code == 303 and a.headers["location"] == b.headers["location"]
    assert len(calls) == 1
    sid = a.headers["location"].rstrip("/").split("/")[-1]
    row = storage.get_scan(sid)
    assert row["site_url"] == "https://example.com/shop"
    import json

    cfg = json.loads(row["config_version"])
    assert cfg["page_limit"] == 5 and cfg["preferences_journey"] is False and cfg["accept_journey"] is False
    assert c.get(f"/scan/{sid}/status").json().get("detail", "") == ""


def test_viewer_cannot_start_website_scan_ac02(tmp_path, monkeypatch):
    from helpers import SECRET, as_user, member

    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    monkeypatch.setenv("DPDP_OIDC_ISSUER", "https://sso.example.in/realms/dpdp")
    monkeypatch.setenv("DPDP_OIDC_CLIENT_ID", "dpdp-guard")
    monkeypatch.setenv("DPDP_OIDC_CLIENT_SECRET", "test-secret")
    monkeypatch.setenv("DPDP_SESSION_SECRET", SECRET)
    monkeypatch.setenv("DPDP_SESSION_HTTPS_ONLY", "0")
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from fastapi.testclient import TestClient

    env = (TestClient, app_mod.app, storage)
    member(storage, "asha", [])  # first member becomes Admin
    v = member(storage, "vik", ["viewer"])
    app_mod.POOL.submit = lambda *a, **k: None
    r = as_user(env, v["id"]).post("/scan", data={"mode": "website", "site_url": "example.com"}, follow_redirects=False)
    assert r.status_code == 403


def test_ac07_inline_notice_pdf_and_unrelated_long_page(local, tmp_path):
    (tmp_path / "index.html").write_text(
        "<!doctype html><html lang=en><title>Home</title><body><a href='/notice.pdf'>Privacy policy (PDF)</a> "
        "<a href='/about.html'>About us</a><form method=post action='/join'><label>Email <input type=email name=email></label>"
        "<p>We use your email address only to send the newsletter you ask for.</p><button>Join</button></form></body></html>"
    )
    (tmp_path / "about.html").write_text(
        "<!doctype html><html lang=en><title>About</title><body>" + "We love tea. " * 400 + "</body></html>"
    )
    s = local(tmp_path, {"/notice.pdf": (404, {"Content-Type": "application/pdf"}, "")}, tracker=False)
    res = scan_website(s.url)
    docs = res["website"]["observations"]["notice_docs"]
    assert any(d["kind"] == "pdf" and not d["inspected"] for d in docs)
    assert any(d["kind"] == "inline" for d in docs)
    assert not any(d["kind"] == "linked" and d["url"].endswith("/about.html") for d in docs)
    o = rules(res)
    assert o["WEB-NOT-003"] != "Passed" and o["WEB-NOT-004"] != "Passed"
    assert not s.posts


def test_ac04_invalid_certificate_never_passes_transport(local, tmp_path):
    (tmp_path / "index.html").write_text("<html><body>hi</body></html>")
    s = local(tmp_path, tracker=False)
    res = scan_website(f"https://localhost:{s.port}/")  # plain HTTP server: the TLS handshake fails
    assert res["website"]["run_state"] == "Failed"
    assert rules(res)["WEB-SEC-001"] == "Error"
    assert res["website"]["observations"]["start"]["error_kind"] in ("tls", "network")


def _pdf(text: str) -> bytes:
    """A minimal valid one-page PDF with real text (no external library)."""
    lines = [text[i : i + 90] for i in range(0, len(text), 90)]
    ops = "BT /F1 9 Tf 40 800 Td 11 TL " + " ".join(f"({l.replace('(', '').replace(')', '')}) '" for l in lines) + " ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(ops)} >>\nstream\n{ops}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(
        f"{o:010} 00000 n \n".encode() for o in offs
    )
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


def test_pdf_privacy_notice_is_read_locally_and_bounded(local, tmp_path):
    import shutil

    root = tmp_path / "site"
    shutil.copytree(FIX / "good", root)
    html = (root / "index.html").read_text().replace('href="/privacy.html"', 'href="/privacy.pdf"')
    (root / "index.html").write_text(html)
    notice = (root / "privacy.html").read_text()
    import re as _re

    words = _re.sub(r"<[^>]+>", " ", notice)
    (root / "privacy.pdf").write_bytes(_pdf(" ".join(words.split())))
    (root / "scan.pdf").write_bytes(b"%PDF-1.4\n%%EOF")
    s = local(root, tracker=False)
    res = scan_website(s.url)
    docs = [d for d in res["website"]["observations"]["notice_docs"] if d["kind"] == "pdf"]
    assert docs and docs[0]["inspected"], docs
    assert "text" not in json.dumps(res["website"]["observations"]["notice_docs"])  # extracted text is never persisted
    rules = {rid: g["summary"]["outcome"] for rid, g in res["website"]["rules"].items()}
    assert rules["WEB-NOT-001"] == "Passed" and rules["WEB-NOT-003"] in ("Passed", "Needs Review")
    from dpdp_guard.scanners.website import pdf_text

    assert pdf_text(b"%PDF-1.4\n%%EOF")[2] and pdf_text(b"not a pdf")[2]  # unreadable: a reason, never text
