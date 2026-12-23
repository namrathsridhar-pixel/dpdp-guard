"""Attacks that worked before: a page of another site that changes settings, a saved password that is sent to a server of
someone who may not see it, and formulas in the files for a spreadsheet."""

import csv
import io

import pytest
from helpers import as_user, member

HOST = {"host": "db.internal", "note": ""}


@pytest.fixture
def local(tmp_path, monkeypatch):
    """The app as one person runs it on their own computer: no sign-in."""
    import importlib

    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from fastapi.testclient import TestClient

    return TestClient(app_mod.app), storage


# ---------------------------------------------------------------- another website in the same browser
@pytest.mark.parametrize(
    "headers",
    [
        {"sec-fetch-site": "cross-site", "origin": "https://cats.example"},
        {"sec-fetch-site": "same-site", "origin": "https://other.company.example"},
        {"origin": "https://cats.example"},
        {"origin": "null"},
    ],
)
def test_another_site_cannot_change_anything(local, headers):
    c, storage = local
    r = c.post("/settings/databases", data=HOST, headers=headers, follow_redirects=False)
    assert r.status_code == 403 and "another website" in r.text and not storage.list_db_hosts()


@pytest.mark.parametrize(
    "headers", [{"sec-fetch-site": "same-origin"}, {"origin": "http://testserver"}, {"sec-fetch-site": "none"}, {}]
)
def test_the_apps_own_pages_and_programs_still_can(local, headers):
    c, storage = local
    r = c.post("/settings/databases", data=HOST, headers=headers, follow_redirects=False)
    assert r.status_code == 303 and [h["host"] for h in storage.list_db_hosts()] == ["db.internal"]


def test_a_member_is_protected_too(env):
    admin = member(env[2], "asha", ["dpdp_admin"])
    c = as_user(env, admin["id"])
    assert c.post("/settings/databases", data=HOST, headers={"sec-fetch-site": "cross-site"}).status_code == 403


@pytest.mark.parametrize("host,code", [("rebind.cats.example", 403), ("127.0.0.1:8000", 200), ("localhost:8000", 200)])
def test_without_a_sign_in_the_app_answers_only_under_its_own_address(local, host, code):
    assert local[0].get("/", headers={"host": host}).status_code == code


def test_a_name_of_your_own_can_be_allowed(local, monkeypatch):
    monkeypatch.setenv("DPDP_ALLOWED_HOSTS", "dpdp.mycompany.example")
    assert local[0].get("/", headers={"host": "dpdp.mycompany.example"}).status_code == 200


def test_the_public_demo_and_a_health_check_still_answer(local, monkeypatch):
    c, _ = local
    assert c.get("/healthz", headers={"host": "probe.somewhere.example"}).status_code == 200
    assert c.get("/", headers={"host": "owner-demo.hf.space"}).status_code == 403
    monkeypatch.setenv("SPACE_HOST", "owner-demo.hf.space")
    assert c.get("/", headers={"host": "owner-demo.hf.space"}).status_code == 200


def test_no_other_site_can_show_the_app_in_its_page(local):
    h = local[0].get("/").headers
    assert h["content-security-policy"] == "frame-ancestors 'self'" and h["x-content-type-options"] == "nosniff"


# ---------------------------------------------------------------- the saved password
def _source(env, who):
    c = as_user(env, who["id"])
    for h in ("db.real.internal", "db.mine.internal"):
        c.post("/settings/databases", data={"host": h, "note": ""})
    form = {"kind": "database", "name": "Shop", "db_kind": "postgresql", "host": "db.real.internal", "database": "shop"}
    form |= {"user": "reader", "secret": "Admin-Only-91"}
    c.post("/sources", data=form)
    return env[2].list_sources()[0]["id"], {k: v for k, v in form.items() if k != "secret"}


@pytest.mark.parametrize("change", [{"host": "db.mine.internal"}, {"port": "6000"}, {"db_kind": "mysql"}])
def test_a_saved_password_never_follows_to_another_server(env, change):
    storage = env[2]
    admin, eng = member(storage, "asha", ["dpdp_admin"]), member(storage, "eshan", ["engineering_manager"])
    sid, form = _source(env, admin)
    before = storage.get_source(sid)["settings"]
    for who, words in ((eng, "Only%20an%20Admin"), (admin, "enter%20it%20again")):
        r = as_user(env, who["id"]).post(f"/sources/{sid}/edit", data=form | change, follow_redirects=False)
        assert words in r.headers["location"], r.headers["location"]
        assert storage.get_source(sid)["settings"] == before
    r = as_user(env, admin["id"]).post(
        f"/sources/{sid}/edit", data=form | change | {"secret": "New-1"}, follow_redirects=False
    )
    assert "error" not in r.headers["location"]


def test_other_edits_keep_the_saved_password(env):
    storage = env[2]
    admin, eng = member(storage, "asha", ["dpdp_admin"]), member(storage, "eshan", ["engineering_manager"])
    sid, form = _source(env, admin)
    r = as_user(env, eng["id"]).post(f"/sources/{sid}/edit", data=form | {"name": "Shop 2"}, follow_redirects=False)
    assert "error" not in r.headers["location"] and storage.get_source(sid)["has_secret"]


# ---------------------------------------------------------------- spreadsheets
def test_the_register_file_holds_no_formula(local):
    c, _ = local
    bad = ["=1+1", "+cmd|'/c calc'!A0", "@SUM(A1)", "-2+3"]
    form = dict(zip(("purpose", "shared_with", "collected_at", "retention"), bad, strict=True))
    c.post("/register", data={"category": "EMAIL", "basis": "", **form})
    rows = list(csv.reader(io.StringIO(c.get("/register/export.csv").text)))
    assert not [v for line in rows for v in line if v[:1] in ("=", "+", "-", "@")] and "'=1+1" in str(rows)
