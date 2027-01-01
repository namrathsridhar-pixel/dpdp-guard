"""The same places on real PostgreSQL and MySQL servers: names with a schema, who can read a table, and the queries that
people copy. Runs when PLACES_PG_URL / PLACES_MYSQL_URL point at an empty scratch database."""

import os

import pytest
from sqlalchemy import create_engine, text

from dpdp_guard import engine, place_sql, places, scenarios
from dpdp_guard.scanners.database import scan_database

URLS = [
    pytest.param(os.environ.get(k), id=k, marks=pytest.mark.skipif(not os.environ.get(k), reason=f"{k} is not set"))
    for k in ("PLACES_PG_URL", "PLACES_MYSQL_URL")
]


@pytest.fixture(params=URLS)
def result(request):
    import random

    rng = random.Random(5)
    eng = create_engine(request.param)
    mysql = "mysql" in request.param
    rows = [
        {
            "i": i,
            "n": f"Person {i}",
            "e": f"p{i}@example.in",
            "m": scenarios.mobile_like(rng),
            "a": scenarios.aadhaar_like(rng),
        }
        for i in range(1, 61)
    ]
    with eng.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS learners"))
        c.execute(
            text(
                "CREATE TABLE learners(id INT PRIMARY KEY, full_name VARCHAR(80), email VARCHAR(80), mobile VARCHAR(20), "
                "aadhaar_number VARCHAR(20), last_active_at DATE)"
            )
        )
        c.execute(text("INSERT INTO learners VALUES (:i, :n, :e, :m, :a, '2015-01-01')"), rows)
        if not mysql:
            c.execute(text("GRANT SELECT ON learners TO PUBLIC"))
    d = scan_database(request.param, max_values=50, policy={"retention_days": {"EMAIL": 365}, "declared": ["EMAIL"]})
    r = engine.evaluate({"database": d}, {"database": "demo"})
    r["inventory"], r["meta"] = {"database": d["inventory"]}, {"scan_date": "2026-12-23"}
    yield request.param, eng, d, places.build(engine.reviewed(r, {})), rows
    with eng.begin() as c:
        c.execute(text("DROP TABLE learners"))


def test_places_access_and_queries(result):
    url, eng, d, built, rows = result
    keys = {p["key"].rpartition("learners")[2]: p for p in built["places"]}
    assert keys[".aadhaar_number"]["title"] == "60 full Aadhaar numbers, not masked or encrypted"
    assert "older than the period" in keys[".last_active_at"]["title"]
    groups = {p["group"] for p in built["places"]}
    assert len(groups) == 1, f"one table under one name: {groups}"
    access = places.access_of(keys[".aadhaar_number"], {"inventory": {"database": d["inventory"]}})
    assert access and access["accounts"] >= 1 and access["everyone"] == ("postgresql" in url)
    backend = d["inventory"]["backend"]
    with eng.connect() as c:
        look = place_sql.look(keys[".aadhaar_number"], backend)["sql"].replace("%", "%%").replace("%%", "%")
        shown = [r[0] for r in c.exec_driver_sql(look)]
        assert (
            len(shown) == 20
            and {s[-4:] for s in shown} <= {r["a"][-4:] for r in rows}
            and all(len(s) <= 9 for s in shown)
        )
        assert list(c.exec_driver_sql(place_sql.readers(groups.pop(), backend)))


def test_reading_one_table_only(result):
    url, eng, _d, built, _rows = result
    with eng.begin() as c:
        c.execute(text("CREATE TABLE other_people(id INT, email VARCHAR(80))"))
    try:
        d = scan_database(url, max_values=50, only=built["places"][0]["group"])
        assert [t["name"].rpartition(".")[2] for t in d["inventory"]["tables"]] == ["learners"]
    finally:
        with eng.begin() as c:
            c.execute(text("DROP TABLE other_people"))
