"""The structure of a database on the Data map: data types in plain words, keys, links, and the picture."""

import json
import sqlite3
import time

import pytest

from dpdp_guard import places, places_schema, report
from dpdp_guard.scanners import database, structure


@pytest.mark.parametrize(
    "ty,said",
    [
        ("VARCHAR(12)", "text, up to 12"),
        ("CHARACTER VARYING(80)", "text, up to 80"),
        ("NVARCHAR(40) COLLATE utf8", "text, up to 40"),
        ("VARCHAR", "text"),
        ("TEXT", "long text"),
        ("BIGINT", "whole number"),
        ("TINYINT(1)", "yes or no"),
        ("TINYINT(4)", "whole number"),
        ("BOOLEAN", "yes or no"),
        ("NUMERIC(10, 2)", "number"),
        ("DATE", "date"),
        ("TIMESTAMP WITHOUT TIME ZONE", "date and time"),
        ("DATETIME", "date and time"),
        ("TIME", "time"),
        ("JSONB", "JSON"),
        ("UUID", "ID (UUID)"),
        ("BYTEA", "file or binary"),
        ("VARCHAR(20)[]", "list"),
        ("INET", "network address"),
        ("SOMETHING_NEW", "other"),
        ("NULL", ""),
        ("", ""),
        (None, ""),
    ],
)
def test_data_types_in_plain_words(ty, said):
    assert structure.plain_type(ty) == said


def test_the_values_of_a_list_type_are_never_kept():
    assert structure.plain_type("ENUM('Asha Verma','Hindu','b')") == "one of a list"
    assert structure.plain_type("SET('INT','VARCHAR(5)')") == "one of a list"


def test_no_connection_stays_open_after_a_scan(tmp_path, monkeypatch):
    """The search for links between tables runs after the reading ended: it left one session on the database."""
    import sqlalchemy

    p = tmp_path / "c.db"
    c = sqlite3.connect(p)
    c.execute("create table customers(code text primary key, email text)")
    c.execute("create table visits(id integer primary key, seen_by text, place text)")
    c.executemany("insert into customers values(?,?)", [(f"C{i * 37 + 4001}", f"a{i}@example.in") for i in range(60)])
    c.executemany("insert into visits values(?,?,?)", [(i, f"C{i * 37 + 4001}", "x") for i in range(60)])
    c.commit()
    held, make = set(), sqlalchemy.create_engine

    def counted(*a, **kw):
        eng = make(*a, **kw)
        sqlalchemy.event.listen(eng, "connect", lambda con, _r: held.add(id(con)))
        sqlalchemy.event.listen(eng, "close", lambda con, _r: held.discard(id(con)))
        return eng

    for where in (sqlalchemy, database):
        if hasattr(where, "create_engine"):
            monkeypatch.setattr(where, "create_engine", counted)
    d = database.scan_database(f"sqlite:///{p}", max_values=100, time_budget_s=60)
    assert d["stats"]["value_links"]["compared"] and not held


def test_a_list_type_is_named_as_one():
    import sqlalchemy

    assert database._is_list(sqlalchemy.Enum("Asha", "b", name="mood")) and not database._is_list(sqlalchemy.String(4))


@pytest.fixture(scope="module")
def shop(tmp_path_factory):
    p = tmp_path_factory.mktemp("s") / "shop.db"
    c = sqlite3.connect(p)
    c.executescript("""
        create table customers(id integer primary key, full_name varchar(80), email varchar(120));
        create table orders(id integer primary key, customer_id integer references customers(id), total numeric(10,2));
        create table order_items(id integer primary key, order_id integer references orders(id), sku varchar(20));
        create table shipments(id integer primary key, order_id integer, address text);
        create table tax_rates(code varchar(8) primary key, percent numeric(4,2));
    """)
    for i in range(60):
        c.execute("insert into customers values(?,?,?)", (i, "Asha Verma", f"a{i}@example.in"))
        c.execute("insert into orders values(?,?,?)", (i, i, 10.5))
        c.execute("insert into order_items values(?,?,?)", (i, i, f"S{i}"))
        c.execute("insert into shipments values(?,?,?)", (i, i, "12 MG Road"))
    c.execute("insert into tax_rates values('A', 5)")
    c.commit()
    return report.run_scan(db_url=f"sqlite:///{p}")


def test_the_scan_keeps_the_structure(shop):
    s = shop["inventory"]["database"]["structure"]
    assert s["orders"] == {
        "key": ["id"],
        "links": [{"column": "customer_id", "to": "customers", "how": "declared"}],
        "steps": 1,
        "about": "BEHAVIOUR",
    }
    assert s["shipments"]["links"] == [{"column": "order_id", "to": "orders", "how": "name"}]
    assert {t: x["steps"] for t, x in s.items()} == {
        **{"customers": 0, "orders": 1, "order_items": 2, "shipments": s["shipments"]["steps"], "tax_rates": None}
    }
    types = {(c["table"], c["column"]): c["data_type"] for c in shop["inventory"]["database"]["columns"]}
    assert types["customers", "email"] == "text, up to 120" and types["orders", "total"] == "number"
    assert all(types.values())
    assert "Asha" not in json.dumps(s) and "example.in" not in json.dumps(s)


def test_the_data_map_shows_it(shop):
    html = report.render_html(shop, "s1")
    assert "How the tables connect to a person" in html and "About a person (" in html
    assert 'data-to-table="tax_rates"' in html and "Not linked to a person (1)" in html
    assert "<th>Data type</th>" in html and "text, up to 120" in html
    assert "(found by its name)" in html and "is not a key in the database" in html
    assert 'Primary key: <span class="mono">id</span>' in html and "Used by" in html


def test_every_table_is_drawn_counted_or_named(shop):
    m = places.data_map(shop, [], {t["name"]: t for t in shop["inventory"]["database"]["tables"]})
    p = m["picture"]
    assert {b["name"] for b in p["boxes"]} | {a["name"] for a in p["alone"]} == {t["name"] for t in m["tables"]}
    assert {(x["from"], x["to"]) for x in p["lines"]} >= {("orders", "customers"), ("order_items", "orders")}


def test_an_older_report_without_the_structure_still_opens(shop):
    old = json.loads(json.dumps(shop, default=list))
    del old["inventory"]["database"]["structure"]
    for c in old["inventory"]["database"]["columns"]:
        del c["data_type"]
    html = report.render_html(old, "s1")
    assert 'id="pl-map"' in html and "How the tables connect" not in html and "<th>Data type</th>" not in html


def table(name, steps, to=None, fix=0):
    links = [{"column": "x_id", "to": to, "how": "declared"}] if to else []
    return {"name": name, "short": name, "steps": steps, "links": links, "counts": {"fix": fix, "check": 0}}


def test_a_thousand_tables_stay_small_and_nothing_is_dropped_silently():
    tables = [table(f"p{i}", 0) for i in range(30)] + [table(f"c{i}", 1, f"p{i % 30}", i == 799) for i in range(800)]
    tables += [table(f"t{i}", None) for i in range(170)]
    began = time.monotonic()
    p = places_schema.picture(tables)
    assert time.monotonic() - began < 1
    assert len(p["boxes"]) == 24 and [x["n"] for x in p["more"]] == [18, 788] and len(p["alone"]) == 170
    assert "c799" in {b["name"] for b in p["boxes"]}, "a table with something to fix is always drawn first"
    assert [t["n"] for t in p["titles"]] == [30, 800]


def test_links_beside_each_other_are_said_not_drawn():
    p = places_schema.picture([table("a", 0), table("b", 0, "a")])
    assert p["beside"] and not p["lines"]
    assert not places_schema.picture([table("a", 0), table("b", 1, "a")])["beside"]
    assert places_schema.picture([{"name": "old", "short": "old", "counts": {"fix": 0, "check": 0}}]) is None
