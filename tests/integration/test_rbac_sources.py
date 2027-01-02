"""RBAC phase 2: data sources, write-only credentials, source-scoped grants, Run / Rescan / Retry."""

import pytest
from helpers import as_user, member

from dpdp_guard import auth, vault


@pytest.fixture
def org(env, monkeypatch):
    TestClient, app, storage = env
    import dpdp_guard.app as app_mod

    queued = []
    monkeypatch.setattr(app_mod.POOL, "submit", lambda fn, *a: queued.append((fn.__name__, a)))
    a = member(storage, "asha", [])
    storage.add_db_host("db.internal", "", "asha")
    site = storage.save_source(None, "website", "Shop site", "https://shop.example.in", {}, "asha")
    repo = storage.save_source(None, "repo", "Checkout repo", "https://github.com/acme/checkout", {}, "asha")
    dbs = storage.save_source(
        None,
        "database",
        "Orders DB",
        "postgresql://db.internal:5432/orders",
        {"db_kind": "postgresql", "host": "db.internal", "port": "", "database": "orders", "user": "reader"},
        "asha",
        vault.seal("S3cret!pw"),
    )
    return {"app": app_mod, "storage": storage, "admin": a, "site": site, "repo": repo, "db": dbs, "queued": queued}


def test_ac03_all_executing_roles_run_rescan_retry(env, org):
    st = org["storage"]
    for i, role in enumerate(["admin", "compliance_manager", "engineering_manager", "contributor"]):
        u = member(st, f"u{i}", [role]) if role != "admin" else org["admin"]
        c = as_user(env, u["id"])
        for sid in (org["site"], org["repo"], org["db"]):
            if role == "contributor":  # "granted" in specs/04-rbac.md: nothing runs before somebody shared the system
                assert c.post(f"/sources/{sid}/run", follow_redirects=False).status_code == 403
                st.grant_on_source(u["id"], role, sid, org["admin"])
            r = c.post(f"/sources/{sid}/run", follow_redirects=False)
            assert r.status_code == 303, (role, sid, r.text)
            scan_id = r.headers["location"].rsplit("/", 1)[1]
            st.update_scan(scan_id, status="error", error="boom")
            r = c.post(f"/scan/{scan_id}/retry", follow_redirects=False)
            assert r.status_code == 303
            retry_id = r.headers["location"].rsplit("/", 1)[1]
            row = st.get_scan(retry_id)
            assert row["parent_id"] == scan_id and row["run_kind"] == "retry" and row["initiator"] == u["name"]
            st.update_scan(retry_id, status="done", report={"meta": {}, "findings": [], "obligations": []})
            r = c.post(f"/scan/{retry_id}/rescan", follow_redirects=False)
            assert st.get_scan(r.headers["location"].rsplit("/", 1)[1])["run_kind"] == "rescan"
            st.update_scan(r.headers["location"].rsplit("/", 1)[1], status="done")
    assert st.get_scan(scan_id)["status"] == "error"  # original run preserved


def test_ac05_contributor_cannot_change_target_or_credentials(env, org):
    st = org["storage"]
    c_user = member(st, "cora", ["viewer"])
    st.grant_on_source(c_user["id"], "contributor", org["repo"], org["admin"])
    c = as_user(env, c_user["id"])
    assert c.post(f"/sources/{org['repo']}/run", follow_redirects=False).status_code == 303  # zero prior runs
    assert c.post("/scan", data={"mode": "repo", "repo_url": "https://github.com/evil/x"}).status_code == 403
    assert (
        c.post(f"/sources/{org['repo']}/edit", data={"name": "x", "url": "https://github.com/evil/x"}).status_code
        == 403
    )
    cm = as_user(env, member(st, "chitra", ["compliance_manager"])["id"])
    assert cm.post(f"/sources/{org['db']}/edit", data={"name": "x", "secret": "new"}).status_code == 403
    assert cm.post("/sources", data={"kind": "website", "name": "x", "url": "example.in"}).status_code == 403


def test_ac07_em_configures_credentials_hidden(env, org):
    st = org["storage"]
    em = as_user(env, member(st, "eshan", ["engineering_manager"])["id"])
    r = em.post("/sources", data={"kind": "website", "name": "Blog", "url": "blog.example.in"}, follow_redirects=False)
    assert r.status_code == 303
    assert (
        em.post(
            f"/sources/{org['db']}/edit",
            data={
                "name": "Orders DB",
                "db_kind": "postgresql",
                "host": "db.internal",
                "database": "orders",
                "user": "reader",
                "secret": "x",
            },
            follow_redirects=False,
        )
        .headers["location"]
        .count("error=")
        == 1
    )  # only Admin sets credentials
    assert (
        em.post(f"/sources/{org['site']}/schedule", data={"every_days": "7"}, follow_redirects=False).status_code == 410
    )
    for path in (f"/sources/{org['db']}", "/sources"):
        assert "S3cret" not in em.get(path).text
    admin = as_user(env, org["admin"]["id"])
    assert "S3cret" not in admin.get(f"/systems/{org['db']}").text
    assert st.get_source(org["db"])["has_secret"] and "secret" not in st.get_source(org["db"])


def test_ac08_multi_target_rejected_whole(env, org):
    st = org["storage"]
    u = member(st, "cora", ["viewer"])
    st.grant_on_source(u["id"], "contributor", org["repo"], org["admin"])
    c = as_user(env, u["id"])
    before = len(st.list_scans())
    r = c.post("/sources/run", data={"source": [org["repo"], org["site"]]})
    assert r.status_code == 403 and len(st.list_scans()) == before


def test_ac09_duplicates_limits_history(env, org, monkeypatch):
    app_mod = org["app"]
    c = as_user(env, org["admin"]["id"])
    a = c.post(f"/sources/{org['site']}/run", follow_redirects=False).headers["location"]
    b = c.post(f"/sources/{org['site']}/run", follow_redirects=False).headers["location"]
    assert a == b and len(org["queued"]) == 1
    monkeypatch.setattr(app_mod, "MAX_PER_DAY", 1)
    assert c.post(f"/sources/{org['repo']}/run").status_code == 429


def test_ac13_source_scope_does_not_leak(env, org):
    st = org["storage"]
    u = member(st, "vik", ["viewer"])
    st.grant_on_source(u["id"], "contributor", org["repo"], org["admin"])
    u = st.get_user(u["id"])
    assert auth.can_source(u, "scan.run", org["repo"]) and not auth.can_source(u, "scan.run", org["site"])
    c = as_user(env, u["id"])
    assert c.post(f"/sources/{org['site']}/run").status_code == 403
    assert c.get(f"/systems/{org['site']}").status_code == 403
    page = c.get("/systems").text
    assert "Checkout repo" in page and "Shop site" not in page
    st.create_scan("x1", "", "https://shop.example.in", "Shop site")
    st.update_scan("x1", status="done", report={"meta": {}, "findings": [], "obligations": []})
    assert c.get("/scan/x1/report.pdf").status_code == 403


def test_ac14_queued_job_rechecks_authority(env, org, monkeypatch):
    st, app_mod = org["storage"], org["app"]
    u = member(st, "cora", ["contributor"])
    st.grant_on_source(u["id"], "contributor", org["site"], org["admin"])
    as_user(env, u["id"]).post(f"/sources/{org['site']}/run")
    fn, args = org["queued"][-1]
    st.set_user_status(u["id"], "suspended", org["admin"])
    ran = []
    monkeypatch.setattr(app_mod, "_work", lambda *a: ran.append(a))
    app_mod._work_source(*args)
    assert not ran and st.get_scan(args[0])["error"].startswith("Not started")


def test_ac19_worker_decrypts_only_in_job(org, monkeypatch):
    app_mod, st = org["app"], org["storage"]
    _, _, _, url = app_mod._source_job(st.get_source(org["db"]))
    assert "S3cret" in url  # decrypted only for the worker
    st.set_source_enabled(org["db"], False, "asha")
    with pytest.raises(app_mod.RunRefused):
        app_mod.launch(org["admin"], [st.get_source(org["db"])])
