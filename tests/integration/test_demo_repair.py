"""The repair of the demo database (demo_repair.py). It can reach the app's own made-up data and nothing else."""

import sqlite3
from contextlib import closing

import pytest
from helpers import as_user, member

from dpdp_guard import demo_db, demo_repair, scenarios

AT = "learners.aadhaar_number"


@pytest.fixture
def small(monkeypatch):
    monkeypatch.setenv("DPDP_DEMO_SITE", "1")
    monkeypatch.setattr(scenarios, "ROWS", dict.fromkeys(scenarios.ROWS, 60))


@pytest.fixture
def demo(small, env):
    _, _, storage = env
    member(storage, "first", [])
    ids = {
        n: member(storage, n, [r])["id"]
        for n, r in {"priya": "compliance_manager", "ravi": "engineering_manager", "vik": "viewer"}.items()
    }
    sid = scenarios.load("negative", "asha")["source_id"]
    return env, storage, ids, storage.get_source(sid)


def values(column="aadhaar_number", table="learners"):
    with closing(sqlite3.connect(scenarios.db_file("negative"))) as c:
        return [v for (v,) in c.execute(f"SELECT {column} FROM {table} WHERE {column} <> ''")]


def test_only_the_last_four_digits_stay_and_the_next_load_brings_the_problem_back(demo):
    *_, src = demo
    before = values()
    assert demo_repair.repair(src, AT) == len(before)
    assert values() == ["XXXX XXXX " + v[-4:] for v in before] and demo_repair.repair(src, AT) == 0
    scenarios.load("negative", "asha")
    assert values() == before


@pytest.mark.parametrize(
    "change",
    [
        {"target": "sqlite:///other.db"},
        {"settings": {"db_kind": "sqlite", "database": "other.db"}},
        {"settings": {"db_kind": "sqlite", "database": "../scenario-negative.db"}},
        {"settings": {"db_kind": "postgresql", "host": "db.example.in", "database": "academy_with_problems", "user": "academy_reader", "demo_db": "negative"}},
        {"settings": {"db_kind": "postgresql", "host": "127.0.0.1", "database": "customers", "user": "academy_reader", "demo_db": "negative"}},
        {"settings": {"db_kind": "postgresql", "host": "127.0.0.1", "database": "academy_with_problems", "user": "academy_reader"}},
        {"kind": "files"},
    ],
)  # fmt: skip
def test_no_other_database_can_be_reached(demo, change):
    *_, src = demo
    other, before = {**src, **change}, values()
    assert not demo_repair.can(other, AT)
    with pytest.raises(ValueError):
        demo_repair.repair(other, AT)
    assert values() == before


def test_only_the_known_columns_can_be_changed(demo):
    *_, src = demo
    for place in ("learners.email", "learners", "x; DROP TABLE learners.aadhaar_number", "", "a.b.c"):
        assert not demo_repair.can(src, place)


def test_the_server_is_the_apps_own_and_runs_on_the_saved_port(demo, monkeypatch):
    settings = {
        "db_kind": "postgresql",
        "host": "127.0.0.1",
        "port": "5",
        "user": demo_db.READER,
        "demo_db": "negative",
    }
    src = {**demo[3], "settings": settings | {"database": demo_db.DATABASES["negative"]}}
    monkeypatch.setattr(demo_db, "_connect", lambda *a: pytest.fail("connected to a server that is not ours"))
    for port in (None, 55433):
        monkeypatch.setattr(demo_db, "_running_port", lambda _home, port=port: port)
        with pytest.raises(ValueError):
            demo_repair.repair(src, AT)


def _issue(c):
    import re

    html = c.get("/issues").text
    return re.search(r'href="(/issues/[^"]+)">[^<]*full Aadhaar', html)[1]


def scanned(demo):
    import json
    import time

    env, storage, ids, src = demo
    from dpdp_guard import report

    r = report.run_scan(db_url=f"sqlite:///{scenarios.db_file('negative')}")
    r["meta"]["source_id"] = src["id"]
    storage.create_scan("s1", src["target"], "", src["name"], source_id=src["id"], scan_type="org", db_label="x")
    storage.update_scan("s1", status="done", report=json.loads(json.dumps(r, default=list)), created_at=time.time())
    return as_user(env, ids["priya"]), as_user(env, ids["ravi"]), as_user(env, ids["vik"])


def test_who_may_press_the_button_and_when(demo, monkeypatch):
    priya, ravi, vik = scanned(demo)
    url, before = _issue(priya), values()
    assert 'id="demo-repair"' in ravi.get(url).text
    assert vik.post(f"{url}/demo-repair").status_code in (403, 404) and values() == before
    r = ravi.post(f"{url}/demo-repair", follow_redirects=True)
    assert "Now mark the issue as repaired" in r.text and values() != before
    assert "issue.demo-repair" in [a["action"] for a in demo[1].audit_log(20)]


def test_without_demo_databases_there_is_no_button(demo, monkeypatch):
    priya, *_ = scanned(demo)
    url, before = _issue(priya), values()
    monkeypatch.setenv("DPDP_DEMO_SITE", "0")  # with a company sign-in the demo databases are off
    assert 'id="demo-repair"' not in priya.get(url).text
    assert priya.post(f"{url}/demo-repair").status_code == 404 and values() == before


def test_the_proof_page_offers_the_evidence_pack_to_who_may_take_it(demo):
    priya, ravi, _ = scanned(demo)
    assert "/scan/s1/pack.zip" in priya.get("/prove").text
    assert "/scan/s1/pack.zip" not in ravi.get("/prove").text and ravi.get("/scan/s1/pack.zip").status_code == 403
