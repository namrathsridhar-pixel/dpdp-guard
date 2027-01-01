"""Saved connections v2 (brief §6.5, §8): owners, daily or weekly rescans, consent links, the diff since the last
scan and product readiness."""

import time

from helpers import as_user, member

from dpdp_guard import diff, policy, products, schedule


def rep(cols=(), services=(), checks=None, score=None, mode="standard"):
    return {
        "inventory": {
            "database": {
                "tables": [{"name": t, "columns": [{"name": c, "category": cat, "values": {}}]} for t, c, cat in cols]
            },
            "website": {"trackers": [{"name": s} for s in services]},
        },
        "checks": {k: {"outcome": v} for k, v in (checks or {}).items()},
        "score": score,
        "assessment_snapshot": {"mode": mode},
        "rulepack_version": "1.9.0",
    }


def test_diff_names_new_columns_services_and_result_changes():
    prev = rep(
        [("officials", "email", "EMAIL")], ["Google Analytics"], {"DB-SEC-001": "Failed", "DB-CON-001": "Passed"}, 40
    )
    cur = rep(
        [
            ("officials", "email", "EMAIL"),
            ("leads", "mobile", "PHONE"),
            ("staff", "phone", "PHONE"),
            ("contacts", "mobile_no", "PHONE"),
        ],
        ["Hotjar"],
        {"DB-SEC-001": "Passed", "DB-CON-001": "Failed"},
        55,
    )
    d = diff.changes(cur, prev)
    assert any(w.startswith("3 new columns holding phone number") for w in d["worse"])
    assert (
        "New third-party services: Hotjar" in d["worse"]
        and "Third-party services no longer seen: Google Analytics" in d["better"]
    )
    assert any("DB-SEC-001" in b and "Failed → Passed" in b for b in d["better"])
    assert any("DB-CON-001" in w and "Passed → Failed" in w for w in d["worse"])
    assert d["score"] == (40, 55)
    assert diff.changes(cur, None)["first"] is True
    assert any("Scan mode changed" in l for l in diff.changes(rep(mode="deep"), rep(mode="standard"))["lines"])


STATE = {"Met": "done", "Not met": "fix", "Needs review": "review", "Not checked": "untested"}


def _area(key, *checks):
    items = [{"rule_id": r, "in_k": True, "state": s, "severity": "MAJOR", "issue": r} for r, s in checks]
    return {"key": key, "status": "x", "checks": items}


def test_answers_are_counted_once_and_never_prove_a_duty():
    def entry(name, *areas):
        P = {"score": None, "fixes": [], "criteria": {"criteria": list(areas)}}
        return {"source": {"name": name}, "scan": {"id": name}, "P": P}

    said = _area("breach", ("POL-003", "done"))
    R = products.rollup([entry("Shop", said), entry("App", said)])
    breach = next(a for a in R["areas"] if a["key"] == "breach")
    assert [x["source"] for x in breach["by_source"]] == ["Your answers"]  # no scan can test it, so no system is named
    assert breach["status"] == "Partly checked" and R["met"] == 0


def test_an_area_is_not_met_while_a_system_that_can_test_it_was_not_checked():
    def entry(name, state):
        P = {"score": None, "fixes": [], "criteria": {"criteria": [_area("security", ("DB-SEC-001", state))]}}
        return {"source": {"name": name}, "scan": {"id": name}, "P": P}

    R = products.rollup([entry("A", "done"), entry("B", "untested")])
    assert next(a for a in R["areas"] if a["key"] == "security")["status"] == "Partly checked"


def test_readiness_takes_the_worst_status_per_area():
    def P(statuses, score):
        return {
            "score": score,
            "fixes": [],
            "criteria": {
                "criteria": [
                    {"key": k, "status": v, "checks": [{"rule_id": "WEB-X", "in_k": True, "state": STATE[v]}]}
                    for k, v in statuses.items()
                ]
            },
        }

    site = {"source": {"name": "Site"}, "scan": {"id": "a"}, "P": P({"notice": "Met", "consent": "Not met"}, 70)}
    db = {
        "source": {"name": "DB"},
        "scan": {"id": "b"},
        "P": P({"security": "Met", "consent": "Met", "retention": "Needs review"}, 50),
    }
    R = products.rollup([site, db])
    by = {a["key"]: a["status"] for a in R["areas"]}
    assert by["consent"] == "Not met" and by["notice"] == "Met" and by["retention"] == "Needs review"
    assert (R["met"], R["assessed"], R["readiness"], R["lowest_score"]) == (2, 4, 50, 50)
    assert products.rollup([])["readiness"] is None


def test_owner_schedule_consent_links_and_products(env, monkeypatch):
    _, _, storage = env
    import dpdp_guard.app as app_mod

    monkeypatch.setitem(app_mod.SHOW, "products", True)  # hidden in v3 by default (DPDP_SHOW_PRODUCTS); kept
    admin = member(storage, "asha", [])
    viewer = member(storage, "vik", ["viewer"])
    c = as_user(env, admin["id"])
    storage.add_db_host("db.internal", "", "asha")
    sid = storage.save_source(
        None,
        "database",
        "Academy DB",
        "postgresql://db.internal:5432/academy",
        {
            "db_kind": "postgresql",
            "host": "db.internal",
            "port": "5432",
            "database": "academy",
            "user": "academy_reader",
        },
        "asha",
    )
    assert (
        c.post(
            "/products", data={"name": "Learner portal", "owner": "Product team"}, follow_redirects=False
        ).status_code
        == 303
    )
    pid = storage.products()[0]["id"]
    r = c.post(
        f"/sources/{sid}/meta",
        data={"owner_name": "Ravi", "owner_team": "Data platform", "product_id": pid, "every": "weekly"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    src = storage.get_source(sid)
    assert (src["owner_name"], src["owner_team"], src["product_id"], src["every"]) == (
        "Ravi",
        "Data platform",
        pid,
        "weekly",
    )
    assert src["schedule_uid"] == admin["id"] and float(src["next_at"]) > time.time() + 6 * 86400
    assert c.post(f"/sources/{sid}/meta", data={"every": "hourly"}).status_code == 400

    link = {
        "consent_table": "consent_records",
        "subject": "official_id",
        "withdrawn_at": "withdrawn_at",
        "processing_table": "notification_queue",
        "processing_time": "scheduled_at",
        "purpose": "purpose",
    }
    assert c.post(f"/sources/{sid}/consent-links", data=link, follow_redirects=False).status_code == 303
    assert policy.database_policy(storage.get_source(sid))["consent_links"] == [link]
    assert c.post(f"/sources/{sid}/consent-links", data={**link, "subject": "x; DROP TABLE y"}).status_code == 400
    # Found on the owner's laptop: saving the password in Settings erased the confirmed consent links
    edit = {
        "name": "Academy DB",
        "db_kind": "postgresql",
        "host": "db.internal",
        "port": "5432",
        "database": "academy",
        "user": "academy_reader",
        "secret": "typed-by-owner",
    }
    assert c.post(f"/sources/{sid}/edit", data=edit, follow_redirects=False).status_code == 303
    assert storage.get_source(sid)["has_secret"]
    assert policy.database_policy(storage.get_source(sid))["consent_links"] == [link]
    html = c.get(f"/systems/{sid}").text
    assert "Owner: Ravi" in html and 'id="consent"' in html and "notification_queue" in html
    assert "Scans by the clock are off for this installation" in html and "does not run" in html  # opt-in, explained
    assert "Whoever runs the server can switch them on" in html and "uvicorn" not in html  # no commands
    assert "Learner portal" in c.get("/products").text and "Whole organisation" in c.get("/products").text
    v = as_user(env, viewer["id"])
    assert v.post(f"/sources/{sid}/meta", data={"owner_name": "x"}).status_code == 403

    # the scheduler starts the due source as the person who set the schedule, once per slot
    started = []
    storage.source_meta(sid, "test", next_at="0")
    ids = schedule.tick(lambda user, srcs, kind, mode: started.append((user["id"], srcs[0]["id"], kind)) or ["s1"])
    assert ids == ["s1"] and started == [(admin["id"], sid, "scheduled")]
    assert schedule.tick(lambda *a, **k: ["again"]) == []  # next slot is a week away
    storage.source_meta(sid, "test", next_at="0", schedule_uid="gone")
    assert schedule.tick(lambda *a, **k: ["never"]) == []
    assert any(a["action"] == "schedule.skipped" for a in storage.audit_log())
    assert not schedule.enabled()


def test_sources_page_has_guided_database_setup(env):
    _, _, storage = env
    admin = member(storage, "asha", [])
    html = as_user(env, admin["id"]).get("/systems/new?kind=database").text
    assert "How do I make a read-only account?" in html and "default_transaction_read_only" in html
    assert "GRANT SELECT, SHOW VIEW" in html and "preview" not in html.lower()
    for step in ("ROLE db_datareader ADD MEMBER", "GRANT READ ON", 'role: "read"'):  # SQL Server, Oracle, MongoDB
        assert step in html


def test_the_list_names_the_systems(env):
    _, _, storage = env
    from pathlib import Path

    from dpdp_guard.report import run_scan

    admin = member(storage, "asha", [])
    root = Path(__file__).resolve().parents[2]
    sid = storage.save_source(None, "repo", "Learner portal API", "https://github.com/acme/portal", {}, "asha")
    r = run_scan(repo_url=str(root / "demo/sample-app"), allow_local=True)
    storage.create_scan(
        "n1", "https://github.com/acme/portal", "", "Learner portal API", source_id=sid, scan_type="org"
    )
    storage.update_scan("n1", status="done", report=r, score=r.get("score"))
    html = as_user(env, admin["id"]).get("/systems").text
    assert f'<a href="/systems/{sid}">Learner portal API</a>' in html and "Code" in html


def test_sqlite_sources_only_for_the_demo_copy(env):
    _, _, storage = env
    admin = member(storage, "asha", [])
    c = as_user(env, admin["id"])
    r = c.post(
        "/sources", data={"kind": "database", "name": "Local file", "db_kind": "sqlite", "database": "../../etc/x.db"}
    )
    assert r.status_code == 400 and "only for the sample databases" in r.text
    assert "SQLite (sample database)" not in c.get("/systems").text  # the option exists only in demo mode
