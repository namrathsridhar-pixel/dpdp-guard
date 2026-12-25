"""The same made-up shop on SQL Server, Oracle and MongoDB gives the same result as on SQLite. Runs when MORE_MSSQL_URL,
MORE_ORACLE_URL or MORE_MONGO_URL point at an empty scratch database whose account may create tables."""

import json
import os
import random
import time
from datetime import date, datetime, timedelta

import pytest
import sqlalchemy as sa

from dpdp_guard import engine, scenarios
from dpdp_guard.scanners import dialects, mongo
from dpdp_guard.scanners.database import _engine, scan_database

URLS = [
    pytest.param(os.environ.get(k), id=k, marks=pytest.mark.skipif(not os.environ.get(k), reason=f"{k} is not set"))
    for k in ("MORE_MSSQL_URL", "MORE_ORACLE_URL", "MORE_MONGO_URL")
]
NOW = datetime(2026, 12, 1)
POLICY = {"retention_days": {"PHONE": 365}}
SECRET = "never-read-this-9"


def shop(n=1500) -> dict:
    """{table: rows}. The rare numbers stand in 3 of 3,000 notes: a sample misses them, the search of every row does not."""
    r = random.Random(5)
    ago = lambda i: NOW - timedelta(days=i % 900)  # noqa: E731
    say = {
        400: "passport no. M1234567 of the guest",
        1100: "our passport no. K7654321 again",
        2300: f"paid with card {scenarios.card_like(r)}",
        2900: f"card {scenarios.card_like(r)} on file",
    }
    return {
        "customers": [
            {
                "id": i,
                "full_name": r.choice(["Asha Verma", "Ravi Rao", "Meena Iyer"]),
                "mobile": scenarios.mobile_like(r),
                "aadhaar_no": scenarios.aadhaar_like(r),
                "date_of_birth": date(1960 + i % 55, 1 + i % 12, 1 + i % 28),
                "password": SECRET,
                "created_at": ago(i),
            }
            for i in range(n)
        ],
        "orders": [
            {"id": i, "customer_id": i % n, "remarks": say.get(i, "leave at the door please"), "created_at": ago(i)}
            for i in range(2 * n)
        ],
        "consent_records": [
            {
                "id": i,
                "customer_id": i,
                "purpose": "marketing",
                "withdrawn_at": NOW - timedelta(days=100) if i % 10 == 0 else None,
            }
            for i in range(n)
        ],
        "campaign_messages": [
            {"id": i, "customer_id": i, "purpose": "marketing", "sent_at": NOW - timedelta(days=30)} for i in range(n)
        ],
    }


def tables() -> sa.MetaData:
    m, num = sa.MetaData(), lambda n, *a, **k: sa.Column(n, sa.Integer, *a, autoincrement=False, **k)
    text = lambda n: sa.Column(n, sa.Unicode(200))  # noqa: E731
    who = lambda: num("customer_id", sa.ForeignKey("customers.id"))  # noqa: E731
    day = lambda n: sa.Column(n, sa.DateTime)  # noqa: E731
    key = lambda: num("id", primary_key=True)  # noqa: E731
    people = [
        text("full_name"),
        text("mobile"),
        text("aadhaar_no"),
        sa.Column("date_of_birth", sa.Date),
        text("password"),
    ]
    sa.Table("customers", m, key(), *people, day("created_at"))
    sa.Table("orders", m, key(), who(), text("remarks"), day("created_at"))
    sa.Table("consent_records", m, key(), who(), text("purpose"), day("withdrawn_at"))
    sa.Table("campaign_messages", m, key(), who(), text("purpose"), day("sent_at"))
    return m


def fill(url: str, rows: dict, meta: sa.MetaData | None = None):
    """Returns what removes it again."""
    if mongo.is_address(url):
        from pymongo import MongoClient

        db = MongoClient(url)[mongo.database_of(url)]
        for name, docs in rows.items():
            db[name].drop()
            as_doc = lambda k, v: datetime(v.year, v.month, v.day) if type(v) is date else v  # noqa: E731
            db[name].insert_many(
                [{("_id" if k == "id" else k): as_doc(k, v) for k, v in d.items() if v is not None} for d in docs]
            )
        return lambda: [db[name].drop() for name in rows]
    eng, m = sa.create_engine(dialects.address(sa.engine.make_url(url))), meta or tables()
    with eng.begin() as c:
        m.drop_all(c)
        m.create_all(c)
        for name, docs in rows.items():
            for i in range(0, len(docs), 500):
                c.execute(m.tables[name].insert(), docs[i : i + 500])
    if eng.dialect.name == "oracle":  # a read-only transaction refuses a table made a moment ago (ORA-01466)
        for _ in range(20):
            try:
                with _engine(url)[0].connect() as c:
                    [c.execute(sa.text(f"SELECT COUNT(*) FROM {name}")).scalar() for name in rows]
                break
            except sa.exc.DatabaseError:
                time.sleep(1)
    return lambda: m.drop_all(eng)


def told(d: dict) -> tuple:
    """What a person reads, without what may differ: the name of the schema and the kind of the sample."""
    short = lambda t: str(t or "").rpartition(".")[2]  # noqa: E731
    r = engine.evaluate({"database": d}, {"database": "demo"})
    findings = {
        (s["rule_id"], short(s["evidence"].get("table")), s["evidence"].get("column"), s.get("confidence"))
        for s in d["signals"]
        if s["rule_id"] != "DB-INV-001"
    }
    counted = {
        (short(t["name"]), c["name"], k, v["exact"])
        for t in d["inventory"]["tables"]
        for c in t["columns"]
        for k, v in c["values"].items()
    }
    return {k: v["outcome"] for k, v in r["checks"].items() if k.startswith("DB-")}, findings, counted


@pytest.fixture(scope="module")
def expected(tmp_path_factory):
    url = f"sqlite:///{tmp_path_factory.mktemp('shop')}/shop.db"
    fill(url, shop())
    return scan_database(url, max_values=100, policy=POLICY)


@pytest.mark.parametrize("url", URLS)
def test_the_same_shop_gives_the_same_result(url, expected):
    remove = fill(url, shop())
    try:
        d = scan_database(url, max_values=100, policy=POLICY)
        mine = {t["name"].rpartition(".")[2] for t in d["inventory"]["tables"]}
        assert {"customers", "orders"} <= mine and not d["errors"]
        assert d["stats"]["every_row"] == {"tables": 4, "left": 0}
        got, want = told(d), told(expected)
        assert got[0] == want[0]
        assert got[1] == want[1]
        assert got[2] == want[2]
        assert SECRET not in json.dumps(d, default=str)
    finally:
        remove()


@pytest.mark.parametrize("url", URLS)
def test_a_large_collection_is_searched_and_counted_on_the_server(url, monkeypatch, expected):
    if not mongo.is_address(url):
        pytest.skip("only MongoDB is read from a copy")
    monkeypatch.setattr(mongo, "WHOLE", 500)
    monkeypatch.setattr(mongo, "PART", 300)
    remove = fill(url, shop())
    try:
        d = scan_database(url, max_values=100, policy=POLICY)
        assert {(t, c, k, n) for t, c, k, n in told(d)[2] if c == "remarks"} == {
            x for x in told(expected)[2] if x[1] == "remarks"
        }
        old = [s["evidence"]["snippet"] for s in d["signals"] if s["rule_id"] == "DB-RET-002"]
        assert old == [s["evidence"]["snippet"] for s in expected["signals"] if s["rule_id"] == "DB-RET-002"]
        assert "DB-CON-001" not in d["executed"]  # the copy is not the whole collection: never a pass
        assert not [s for s in d["signals"] if s["rule_id"] == "DB-CON-001"]
    finally:
        remove()


@pytest.mark.skipif(not os.environ.get("MORE_ORACLE_URL"), reason="MORE_ORACLE_URL is not set")
def test_oracle_refuses_a_change():
    remove = fill(url := os.environ["MORE_ORACLE_URL"], shop(20))
    eng, _ = _engine(url)
    try:
        with eng.connect() as c, pytest.raises(sa.exc.DatabaseError, match="READ ONLY"):
            c.execute(sa.text("DELETE FROM orders"))
    finally:
        eng.dispose()
        remove()


@pytest.mark.parametrize("last,outcome", [("approved", "Passed"), ("withdrawn", "Needs Review")])
@pytest.mark.parametrize("url", URLS[:2])
def test_the_newest_answer_of_a_parent_is_counted_for_every_child(url, last, outcome):
    """SQL Server refuses a question about another table inside COUNT: this check once never ran there."""
    m, n = sa.MetaData(), 40
    number = lambda c, **k: sa.Column(c, sa.Integer, autoincrement=False, **k)  # noqa: E731
    sa.Table("users", m, number("id", primary_key=True), sa.Column("dob", sa.Date))
    answers = [number("user_id"), sa.Column("decision", sa.Unicode(40)), sa.Column("created_at", sa.DateTime)]
    sa.Table("parental_consents", m, number("id", primary_key=True), *answers)
    said = [(i, "approved", datetime(2026, 1, 1)) for i in range(n)] + [
        (i, last, datetime(2026, 5, 1)) for i in range(n)
    ]
    rows = {
        "users": [{"id": i, "dob": date(2016, 4, 5)} for i in range(n)],
        "parental_consents": [
            {"id": k, "user_id": i, "decision": d, "created_at": t} for k, (i, d, t) in enumerate(said)
        ],
    }
    clear = fill(url, rows, m)
    try:
        r = engine.evaluate({"database": scan_database(url)}, {"database": "x"})
        assert r["checks"]["DB-CHD-001"]["outcome"] == outcome
    finally:
        clear()
