"""v3 single-user mode (DPDP_SINGLE_USER, default on): no sign-in in local mode, one full-access "Administrator".

The role picker and its permissions stay available with DPDP_SINGLE_USER=0 (tests/integration/test_points.py,
test_scanner_workspace.py, tests/e2e/test_demo_seed.py). SSO is never affected (the `env` fixture).
"""

import importlib

import pytest
from fastapi.testclient import TestClient
from helpers import whole


@pytest.fixture
def owner_app(tmp_path, monkeypatch):
    monkeypatch.delenv("DPDP_SINGLE_USER", raising=False)  # the default
    monkeypatch.setenv("DPDP_LOCAL_LOGIN", "1")  # ignored while single-user mode is on
    monkeypatch.setenv("DPDP_DEMO_ROLES", "1")
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    yield TestClient(app_mod.app), storage, app_mod
    monkeypatch.undo()
    importlib.reload(storage)
    importlib.reload(app_mod)


def test_no_sign_in_and_one_full_access_owner(owner_app):
    c, storage, app_mod = owner_app
    assert app_mod.SINGLE_USER and not app_mod.LOCAL_LOGIN
    home = c.get("/systems/new", headers={"accept": "text/html"}, follow_redirects=False)
    assert home.status_code == 200
    assert "Administrator" in home.text and "Full access · single user" in home.text
    assert 'id="scanform"' in home.text  # full access: the scan form is there
    assert 'href="/logout"' not in home.text and "Switch role" not in home.text and "Choose a role" not in home.text
    for path in ("/login", "/logout"):
        r = c.get(path, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/"
    assert c.post("/login/local", data={"role": "viewer"}).status_code in (404, 405)


def test_local_mode_warning_is_shown(owner_app):
    """v5: not a banner on every page (it read as a developer build); a hint on the user block, and the full warning
    on the Audit log, where an administrator looks after access."""
    c, _, _ = owner_app
    home = c.get("/systems/new").text
    assert 'id="local-note"' not in home and "Local mode" not in home
    assert "anyone who can reach this server can use it" in home  # the user block's hint
    audit = c.get("/audit").text
    assert 'id="local-note"' in audit and "anyone who can reach this server can use DPDP Guard" in audit


def test_actions_are_audited_as_owner(owner_app):
    c, storage, _ = owner_app
    assert (
        c.post("/settings/databases", data={"host": "db.internal", "note": "lab"}, follow_redirects=False).status_code
        == 303
    )
    actors = {e["actor"] for e in storage.audit_log()}
    assert "Administrator" in actors


def test_reports_show_no_sharing_with_viewers(owner_app, monkeypatch):
    """One Owner and no viewers: the "Shared with viewers" label and the Share / Stop sharing button are hidden.
    With DPDP_SINGLE_USER=0 they are there (tests/integration/test_sharing.py)."""
    import copy
    import json
    from pathlib import Path

    from dpdp_guard import report
    from dpdp_guard.scanners.website import build_result

    c, storage, _ = owner_app
    obs = json.loads((Path(__file__).resolve().parents[1] / "fixtures/website/obs_good.json").read_text("utf-8"))
    monkeypatch.setattr(report, "scan_website", lambda *a: build_result(copy.deepcopy(obs), "fixture"))
    r = report.run_scan(site_url="https://acme.example/")
    storage.create_scan("s1", "", "https://acme.example/", "s1", scan_type="org")
    storage.update_scan("s1", status="done", step="Done", report=r)
    storage.set_shared("s1", True)  # even a report shared earlier (with roles on) shows no sharing label
    page = whole(c, "s1")
    assert "Shared with viewers" not in page and "Share with viewers" not in page
    assert "Stop sharing with viewers" not in page and 'action="/scan/s1/share"' not in page
    assert "What was checked" in page or "Passed: " in page  # the report itself is there


def test_a_database_on_this_computer_needs_no_permission_and_another_server_still_does(owner_app):
    c, _, app_mod = owner_app
    assert app_mod.db_url_error("postgresql://u:p@127.0.0.1:5432/shop") is None
    assert app_mod.db_url_error("postgresql://u:p@localhost:5432/shop") is None
    assert "Allow it once" in app_mod.db_url_error("postgresql://u:p@db.internal:5432/shop")
    home = c.get("/systems/new").text
    assert "Allow it once" in home and "Database hosts</a>" not in home
    assert c.get("/systems/servers").status_code == 200  # still there for another server


def test_several_users_keep_the_list_for_every_server(owner_app, monkeypatch):
    _, _, app_mod = owner_app
    monkeypatch.setattr(app_mod, "SINGLE_USER", False)
    assert "An Admin can allow it under Allowed servers" in app_mod.db_url_error("postgresql://u:p@127.0.0.1:5432/shop")
