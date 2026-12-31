"""New scan, v5: "Owned by our organisation" decides, for a website, a repository and a database alike, whether the
target is added to Data sources (in scope, compared with the register and policy) or is an external check with DPDP
rules only.

Found by the owner (22 Dec 2026): only websites asked "is this ours?", so a typed repository or database could never be
compared with the register and policy without first going to Data sources.
"""

import importlib

import pytest

PASSWORD = "Typed-Once-7731"


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    monkeypatch.setenv("DPDP_DB_ALLOWED_HOSTS", "db.internal")
    from fastapi.testclient import TestClient

    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    monkeypatch.setattr(app_mod.POOL, "submit", lambda *a, **k: None)  # never start a browser or a connection
    return TestClient(app_mod.app), storage, tmp_path


def post(c, **form):
    return c.post("/scan", data=form, follow_redirects=False)


def scan_of(storage, r):
    assert r.status_code == 303, r.text[:400]
    return storage.get_scan(r.headers["location"].rsplit("/", 1)[-1])


def test_ticked_website_and_repository_are_saved_and_compared(local):
    c, storage, _ = local
    row = scan_of(storage, post(c, mode="website", site_url="www.shop.example.in", scan_type="org"))
    src = storage.get_source(row["source_id"])
    assert (row["scan_type"] or "org", src["kind"], src["name"]) == ("org", "website", "shop.example.in")
    row = scan_of(
        storage,
        post(c, mode="repo", repo_url="https://github.com/acme/portal", scan_type="org", source_name="Portal API"),
    )
    src = storage.get_source(row["source_id"])
    assert (src["kind"], src["name"], src["target"]) == ("repo", "Portal API", "https://github.com/acme/portal")
    # asked for as ours again later: the same address is that saved source, not a second one
    again = scan_of(storage, post(c, mode="repo", repo_url="https://github.com/acme/portal", scan_type="org"))
    assert again["source_id"] == src["id"] and (again["scan_type"] or "org") == "org"
    assert len(storage.list_sources()) == 2
    assert any(a["action"] == "source.create" for a in storage.audit_log(50))


def test_not_ticked_is_an_external_check_for_every_kind(local):
    c, storage, _ = local
    for form in (
        {"mode": "website", "site_url": "other.example.in"},
        {"mode": "repo", "repo_url": "https://github.com/someone/else"},
        {
            "mode": "database",
            "db_kind": "postgresql",
            "db_host": "db.internal",
            "db_name": "shop",
            "db_user": "reader",
            "db_password": PASSWORD,
        },
    ):
        row = scan_of(storage, post(c, **form))
        assert (row["scan_type"], row["source_id"] or "") == ("public", ""), form["mode"]
    assert storage.list_sources() == []
    # In-depth is for our own sources: a one-off database check cannot use it
    r = post(
        c,
        mode="database",
        db_kind="postgresql",
        db_host="db.internal",
        db_name="shop",
        db_user="reader",
        db_password=PASSWORD,
        scan_mode="deep",
        confirm_deep="on",
    )
    assert r.status_code == 400 and "Owned by our organisation" in r.text


def test_ticked_database_is_saved_with_a_sealed_password(local):
    c, storage, tmp = local
    db = {
        "mode": "database",
        "db_kind": "postgresql",
        "db_host": "db.internal",
        "db_port": "5432",
        "db_name": "academy",
        "db_user": "academy_reader",
        "db_password": PASSWORD,
        "scan_type": "org",
    }
    row = scan_of(storage, post(c, **db))
    src = storage.get_source(row["source_id"])
    assert (row["scan_type"] or "org", src["kind"], src["has_secret"]) == ("org", "database", True)
    assert src["name"] == "academy on db.internal" and PASSWORD not in src["target"]
    assert PASSWORD.encode() not in (tmp / "t.db").read_bytes()  # sealed, never stored readable
    # the same database again: choose the saved source instead of saving a second copy
    r = post(c, **{**db, "idem": "second"})
    assert r.status_code == 400 and "already saved" in r.text and PASSWORD not in r.text
    # a pasted connection string is saved the same way
    r = post(
        c,
        mode="database",
        db_input="url",
        db_url=f"mysql://reader:{PASSWORD}@db.internal:3306/shop",
        scan_type="org",
        source_name="Shop DB",
    )
    src = storage.get_source(scan_of(storage, r)["source_id"])
    assert (src["name"], src["settings"]["db_kind"], src["has_secret"]) == ("Shop DB", "mysql", True)
    # a ticked database without a password cannot be saved: it could never run again
    r = post(c, **{**db, "db_name": "other", "db_password": "", "idem": "third"})
    assert r.status_code == 400 and "password" in r.text.lower()


def test_new_scan_explains_both_choices(local):
    c, *_ = local
    html = c.get("/systems/new").text
    assert "Owned by our organisation: add to Data sources (in scope)" in html
    assert 'data-for="website repo database"' in html  # one tick box for every kind
    assert "External check · DPDP Act and Rules only" in html
    assert "Organisation source · in scope: compared with your data register and DPDP questionnaire" in html
    assert "External check · DPDP Act and Rules only: not compared" in html


def test_pages_say_what_they_do(local):
    """Found in the v5 label audit: text that promised more than the app does."""
    c, storage, _ = local
    hosts = c.get("/settings/databases").text
    assert "typed at scan time" not in hosts and "sealed in the vault" in hosts
    assert "External checks</option>" in c.get("/history").text
    reg = c.get("/register").text
    assert "Every scan is compared" not in reg and "external checks never are" in reg
    assert "External checks do not count here" in c.get("/readiness").text
    assert "can be tested in part by a scan" in c.get("/controls").text
