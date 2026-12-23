"""Stage C1 of specs/16-every-column.md on PostgreSQL as well as SQLite. Runs when EVERY_COLUMN_PG_URL points at a
PostgreSQL database the test may create tables in (for example a local server started for the test); skipped
otherwise. Made-up values only; the tables are dropped afterwards."""

import os
import random

import pytest
from every_column_helpers import person_name, phone

URL = os.environ.get("EVERY_COLUMN_PG_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set EVERY_COLUMN_PG_URL to a PostgreSQL database for this test")


@pytest.fixture(scope="module")
def pg():
    from sqlalchemy import create_engine, text

    r = random.Random(4)
    eng = create_engine(URL.replace("postgresql://", "postgresql+pg8000://", 1))
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA IF EXISTS ec CASCADE"))
        c.execute(text("CREATE SCHEMA ec"))
        c.execute(
            text(
                "CREATE TABLE ec.customers (id INT PRIMARY KEY, full_name TEXT, mobile TEXT, religion TEXT, monthly_salary INT, row_hash TEXT)"
            )
        )
        c.execute(
            text(
                "CREATE TABLE ec.orders (order_id INT PRIMARY KEY, customer_id INT REFERENCES ec.customers(id), total INT)"
            )
        )
        c.execute(text("CREATE TABLE ec.kyc_queue (id INT PRIMARY KEY, liveness REAL, decision TEXT)"))
        c.execute(text("CREATE TABLE ec.fld_t001 (fld_01 TEXT, fld_02 INT)"))
        for i in range(1, 61):
            c.execute(
                text("INSERT INTO ec.customers VALUES (:i, :n, :m, :r, :s, md5(CAST(:h AS text)))"),
                {
                    "i": i,
                    "n": person_name(r),
                    "m": phone(r),
                    "r": r.choice(["Hindu", "Sikh", "Muslim"]),
                    "s": r.randint(9000, 90000),
                    "h": str(i),
                },
            )
            c.execute(
                text("INSERT INTO ec.orders VALUES (:i, :c, :t)"),
                {"i": i, "c": r.randint(1, i), "t": r.randint(10, 900)},  # an existing customer
            )
            c.execute(text("INSERT INTO ec.kyc_queue VALUES (:i, :l, 'ok')"), {"i": i, "l": r.random()})
            c.execute(text("INSERT INTO ec.fld_t001 VALUES (:a, :b)"), {"a": f"X{i}", "b": i % 9})
    eng.dispose()
    from dpdp_guard.scanners.database import scan_database

    yield scan_database(URL, max_values=100, time_budget_s=120)
    eng = create_engine(URL.replace("postgresql://", "postgresql+pg8000://", 1))
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA IF EXISTS ec CASCADE"))
    eng.dispose()


def test_every_column_on_postgres(pg):
    s = {f"{c['table']}.{c['column']}": c["state"] for c in pg["inventory"]["columns"] if c["table"].startswith("ec.")}
    assert len(s) == 6 + 3 + 3 + 2
    assert s["ec.customers.mobile"] == "Proven" and s["ec.customers.religion"] == "Likely"
    assert s["ec.customers.monthly_salary"] == "Likely"  # "income or salary" is a known type since 23 December 2026
    assert s["ec.customers.row_hash"] == "Not personal"
    assert s["ec.orders.total"] == "About a person, type not known"
    assert s["ec.kyc_queue.decision"] == "Not checked" and s["ec.fld_t001.fld_02"] == "Not checked"
    t = pg["inventory"]["totals"]
    assert t["personal"] + t["not_personal"] + t["not_checked"] == t["columns"]
