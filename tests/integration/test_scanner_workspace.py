"""Scanner workspace regression tests, using only local fixtures."""

import importlib
import sqlite3
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from dpdp_guard import auth, jobs, report
from dpdp_guard.scanners import database


def test_single_local_persona(tmp_path, monkeypatch):
    from dpdp_guard import app, storage

    with monkeypatch.context() as m:
        m.setenv("DPDP_SINGLE_USER", "0")  # the local sign-in screen exists only with single-user mode off
        m.setenv("DPDP_LOCAL_LOGIN", "1")
        m.delenv("DPDP_DEMO_ROLES", raising=False)
        m.setenv("DPDP_DB", str(tmp_path / "workspace.db"))
        importlib.reload(storage)
        importlib.reload(app)
        client = TestClient(app.app)
        assert client.get("/login").text.count('name="role"') == 1
        for role in auth.ROLES:
            assert (
                client.post("/login/local", data={"role": role}, follow_redirects=False).headers["location"] == "/login"
            )
        client.post("/login/local", data={"role": "full"})
        page = client.get("/systems/new").text
        for label in ["Full access", "Test connection", "Schema only", "In-depth", "Code repository"]:
            assert label in page
        assert "Paperwork" not in page and "12 profile questions" not in page
        assert client.post("/database/test", data={"db_host": "invalid.example"}).status_code == 400
    importlib.reload(storage)
    importlib.reload(app)


def test_credentials_are_bound_expiring_and_single_use(monkeypatch):
    key = jobs.issue("a", "canary", None)
    assert jobs.take(key, "b") is None
    assert jobs.take(key, "a") == ("canary", None)
    assert jobs.take(key, "a") is None
    key = jobs.issue("b", None, "canary")
    now = jobs.time.monotonic()
    monkeypatch.setattr(jobs.time, "monotonic", lambda: now + 601)
    assert jobs.take(key, "b") is None
    assert key not in jobs._handles
    assert jobs.phase({"status": "error", "error": "Interrupted by server restart"}) == "Interrupted"


def test_connection_probe_checks_session_and_disposes(monkeypatch):
    import pytest

    from dpdp_guard import app

    engine = MagicMock()
    query = engine.connect.return_value.__enter__.return_value.execute
    monkeypatch.setattr(app, "allowed_db_hosts", lambda: {"lab"})
    monkeypatch.setattr(database, "_engine", lambda url: (engine, "postgresql"))
    url = "postgresql://reader:canary@lab/academy"
    query.return_value.scalar.return_value = "on"
    assert "verified" in app._test_database(url)["message"]
    assert str(query.call_args.args[0]) == "SHOW transaction_read_only"
    query.return_value.scalar.return_value = "off"
    with pytest.raises(app.HTTPException) as exc:
        app._test_database(url)
    assert "canary" not in exc.value.detail and engine.dispose.call_count == 2


def test_related_data_and_email_are_inventory_only(tmp_path):
    db = tmp_path / "training.db"
    with sqlite3.connect(db) as c:
        c.executescript("""CREATE TABLE people(id INTEGER PRIMARY KEY, email TEXT, created_at DATE);
        CREATE TABLE marks(person_ref INTEGER REFERENCES people(id), score INTEGER);
        CREATE TABLE notes(payload JSON);
        INSERT INTO people VALUES (1, 'first@example.org', '2025-01-01');
        INSERT INTO marks VALUES (1, 59);""")
        c.execute("INSERT INTO notes VALUES (?)", ('{"notes":"' + "word " * 120 + ' sample@example.org"}',))
    url = f"sqlite:///{db}"
    result = database.scan_database(url)
    tables = {t["name"]: t["columns"] for t in result["inventory"]["tables"]}
    assert tables["marks"][0]["related"] == "people"
    assert tables["notes"][0]["observed"] == {"EMAIL": 1}
    assert "@example.org" not in str(result)
    assert not [f for f in result["signals"] if f["rule_id"] != "DB-INV-001"]
    limited = database.scan_database(url, max_cells=1)
    assert limited["stats"]["values_sampled"] <= 1
    assert limited["stats"]["cells_capped"] and not limited["executed"]


def test_pinned_source_location():
    sha = "a" * 40
    meta = {"repo_url": "https://github.com/acme/store", "repo_commit": sha}
    assert report.src_link(meta, {"file": "src/a b.py", "line": 17}).endswith(f"/{sha}/src/a%20b.py#L17")
    assert report.src_link(meta, {"file": "../secret"}) is None


def test_private_clone_does_not_pass_secrets_in_arguments(monkeypatch):
    from dpdp_guard.scanners import repo

    run = MagicMock()
    run.return_value.returncode = 0
    monkeypatch.setattr(repo.subprocess, "run", run)
    repo.clone("https://github.com/acme/demo", "test-canary", "checkout")
    assert "test-canary" not in str(run.call_args.args)
    assert run.call_args.kwargs["env"]["GIT_CONFIG_KEY_0"] == "http.https://github.com/.extraHeader"
