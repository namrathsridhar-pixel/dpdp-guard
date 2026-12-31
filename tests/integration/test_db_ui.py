"""Database scanning from the web UI: allowed hosts page, structured fields, safe errors."""

import importlib

import pytest


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    for k in ("DPDP_PASSWORD", "DPDP_OIDC_ISSUER", "DPDP_DB_ALLOWED_HOSTS"):
        monkeypatch.delenv(k, raising=False)
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from fastapi.testclient import TestClient

    return TestClient(app_mod.app), storage, app_mod


def test_database_option_shown_without_env(client):
    c, _, _ = client
    html = c.get("/systems/new").text
    assert 'value="database"' in html and "No database hosts are allowed yet" not in html


def test_allow_host_and_errors_never_echo_password(client):
    c, storage, app_mod = client
    r = c.post(
        "/scan",
        data={
            "mode": "database",
            "db_kind": "postgresql",
            "db_host": "db.internal",
            "db_name": "shop",
            "db_user": "reader",
            "db_password": "S3cret@pw",
        },
    )
    assert r.status_code == 400 and "not on the allowed list" in r.text
    assert "S3cret" not in r.text and 'value="db.internal"' in r.text
    assert (
        c.post("/settings/databases", data={"host": "http://x:5432"}, follow_redirects=False)
        .headers["location"]
        .endswith("error=host")
    )
    c.post("/settings/databases", data={"host": "DB.internal", "note": "replica"})
    assert "db.internal" in app_mod.allowed_db_hosts()
    assert any(a["action"] == "dbhost.allow" for a in storage.audit_log())
    r = c.post("/scan", data={"mode": "database", "db_host": "db.internal", "db_name": "", "db_user": ""})
    assert r.status_code == 400 and "Enter the database name" in r.text


def test_url_built_with_quoting(client):
    _, _, app_mod = client
    from sqlalchemy.engine import make_url

    u = make_url(app_mod.build_db_url("mysql", "h", "", "d", "u", "p@:/#x"))
    assert u.password == "p@:/#x" and u.port == 3306 and u.host == "h"
