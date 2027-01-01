"""The demo's private PostgreSQL server, for real: created, filled, scanned read-only and stopped. Skipped where
PostgreSQL is not installed or the tests run as root (PostgreSQL refuses to)."""

import os

import pytest

from dpdp_guard import demo_db, scenarios

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(not demo_db.tools(), reason="PostgreSQL is not installed"),
    pytest.mark.skipif(getattr(os, "geteuid", lambda: 1)() == 0, reason="PostgreSQL refuses to run as root"),
]


def test_both_demo_databases_are_served_read_only_and_the_server_stops(tmp_path, monkeypatch):
    import importlib

    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setattr(scenarios, "ROWS", dict.fromkeys(scenarios.ROWS, 60))
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    from dpdp_guard import app, policy, report

    try:
        ready = {s: demo_db.prepare(s, "tester") for s in ("negative", "positive")}
        assert all(r["where"].startswith("PostgreSQL") and not r["note"] for r in ready.values()), ready
        for r in ready.values():
            assert r["fields"]["host"] == "127.0.0.1" and r["fields"]["user"] == demo_db.READER
            assert demo_db._password("reader") not in str(r)
        outcomes = {}
        for s, r in ready.items():  # the first one still works after the second was prepared
            src = storage.get_source(r["source_id"])
            url = app._source_job(src)[3]
            res = report.run_scan(db_url=url, mode="standard", db_policy=policy.database_policy(src))
            assert res["meta"]["run_state"] == "complete", res["errors"]
            outcomes[s] = {k: v["outcome"] for k, v in res["checks"].items()}
        assert outcomes["negative"]["DB-SEC-001"] == "Failed" and "Failed" not in outcomes["positive"].values()
        import pg8000.dbapi
        from sqlalchemy.engine import make_url

        u = make_url(url)
        con = pg8000.dbapi.connect(u.username, password=u.password, host=u.host, port=u.port, database=u.database)
        with pytest.raises(pg8000.dbapi.DatabaseError):
            con.cursor().execute("UPDATE learners SET city = 'x'")
        con.close()
        # the repair of the demo writes with the key of this server, and the next load brings the problem back
        from dpdp_guard import demo_repair

        src = storage.get_source(ready["negative"]["source_id"])
        check = lambda: report.run_scan(db_url=app._source_job(src)[3])["inventory"]["database"]["tables"]  # noqa: E731
        state = lambda: next(
            c["protection"]["state"]
            for t in check()
            if t["name"] == "public.payments"  # as the scan names it on PostgreSQL
            for c in t["columns"]
            if c["name"] == "card_number"
        )  # noqa: E731
        from dpdp_guard import issues

        found = {i["k"] for i in issues.locations(report.run_scan(db_url=app._source_job(src)[3]))["at"]}
        can = {
            p.removeprefix("public.") for p in found if demo_repair.can(src, p)
        }  # the places as the issues name them
        assert can == {"learners.aadhaar_number", "payments.card_number", "kyc_records.bank_account_no"}
        assert state() == "failed" and demo_repair.repair(src, "public.payments.card_number") == 60 and state() == "ok"
        demo_db.prepare("negative", "tester")
        assert state() == "failed"
    finally:
        demo_db.stop()
    assert demo_db._running_port(demo_db.folder()) is None


def test_removing_the_demo_stops_the_server_and_deletes_its_folder(tmp_path, monkeypatch):
    """Also when the server was started by an earlier run of the app, as `dpdp-guard demo clear` finds it."""
    import importlib

    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setattr(scenarios, "ROWS", dict.fromkeys(scenarios.ROWS, 60))
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    from dpdp_guard import demo_data

    try:
        load = lambda: demo_db._run("negative", "tester", "default", True) or demo_db.state()["where"]
        assert load().startswith("PostgreSQL")
        home = demo_db.folder()
        assert demo_db._running_port(home) and storage.list_db_hosts()
        demo_db._started.clear()
        done = demo_data.remove("tester")
        assert not done["files_left"] and not home.exists() and not scenarios.db_file("negative").exists()
        assert not storage.list_sources() and not storage.list_db_hosts() and not storage.register_rows()
        assert load().startswith("PostgreSQL")  # and it can be loaded again
    finally:
        demo_db.stop_for_good()  # also when this test failed half-way
