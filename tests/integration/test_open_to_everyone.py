"""DB-SEC-006: a table with personal data that every account of the database may read (SPEC 6, B6). Made-up tables."""

import pytest

from dpdp_guard import report
from dpdp_guard.scanners import access


def scan(tmp_path, monkeypatch, tables, everyone):
    import sqlite3

    at = tmp_path / "x.db"
    with sqlite3.connect(at) as c:
        for name, columns in tables.items():
            c.execute(f"CREATE TABLE {name} ({', '.join(x + ' TEXT' for x in columns)})")
            c.executemany(f"INSERT INTO {name} VALUES ({','.join('?' * len(columns))})", [[f"{x} {i}" for x in columns] for i in range(40)])  # fmt: skip
    right = lambda t: {"accounts": 3, "admins": 1, "everyone": t in everyone}  # noqa: E731
    monkeypatch.setattr(access, "who_can_read", lambda conn, kind, ts: {(s, t): right(t) for s, t in ts})
    r = report.run_scan(db_url=f"sqlite:///{at}", mode="standard")
    c = r["checks"]["DB-SEC-006"]
    return c["outcome"], sorted({f["evidence"]["table"] for f in r["findings"] if f["rule_id"] == "DB-SEC-006"})


PEOPLE = {"learners": ["full_name", "email", "mobile"], "staff": ["full_name", "pan_number"]}


def test_a_table_about_people_that_everybody_may_read(tmp_path, monkeypatch):
    outcome, tables = scan(tmp_path, monkeypatch, PEOPLE, {"learners"})
    assert outcome == "Needs Review" and tables == ["learners"]


def test_rights_for_some_accounts_are_no_question(tmp_path, monkeypatch):
    assert scan(tmp_path, monkeypatch, PEOPLE, set())[1] == []


# Tables that are often open to everybody on purpose, and hold nothing of a person
OPEN = {
    "countries": ["country_code", "title"], "currencies": ["code", "symbol"], "products": ["product_name", "price"],
    "categories": ["category_name", "parent"], "courses": ["course_name", "level"], "holidays": ["day", "title"],
    "app_settings": ["setting_key", "setting_value"], "tax_rates": ["rate", "region"], "languages": ["lang", "title"],
    "units": ["unit", "factor"], "branches": ["branch_code", "opening_hours"], "warehouses": ["code", "capacity"],
    "stock": ["sku", "amount"], "prices": ["sku", "price"], "versions": ["version", "released"], "faq": ["question", "answer"],
    "news": ["headline", "body"], "banners": ["image", "link"], "colours": ["colour", "hex"], "sizes": ["size", "label"],
    "time_slots": ["starts", "ends"], "shipping_zones": ["zone", "price"], "coupons": ["coupon", "percent"],
    "reports_daily": ["day", "orders"], "metrics": ["metric", "amount"], "exchange_rates": ["currency", "rate"],
    "page_views": ["page", "views"], "feature_flags": ["flag", "enabled"], "translations": ["text_key", "text"],
    "grades": ["grade", "minimum"], "subjects": ["subject", "credits"], "rooms": ["room", "seats"], "plans": ["plan", "price"],
    "brands": ["brand_name", "origin"], "suppliers_rating": ["rating", "weight"], "jobs_queue": ["job", "state"],
    "schema_migrations": ["version", "done"], "spare_parts": ["part", "weight"], "recipes": ["recipe", "minutes"],
    "lessons": ["lesson", "minutes"], "quiz_questions": ["question", "points"], "badges": ["badge", "points"],
    "invoice_types": ["type_code", "title"], "payment_methods": ["method", "fee"], "order_states": ["state", "title"],
    "seasons": ["season", "starts"], "tags": ["tag", "uses"], "menu_items": ["item", "price"], "vehicles_types": ["kind", "wheels"],
    "weather": ["day", "rain"], "routes": ["route", "distance"], "stations": ["station_code", "lines"],
}  # fmt: skip


def test_open_tables_without_personal_data_are_no_question(tmp_path, monkeypatch):
    assert len(OPEN) >= 50
    assert scan(tmp_path, monkeypatch, OPEN, set(OPEN))[1] == []


def test_a_database_that_does_not_say_who_can_read(tmp_path, monkeypatch):
    monkeypatch.setattr(access, "who_can_read", lambda *a: {})
    import sqlite3

    at = tmp_path / "x.db"
    with sqlite3.connect(at) as c:
        c.execute("CREATE TABLE learners (email TEXT)")
    r = report.run_scan(db_url=f"sqlite:///{at}", mode="standard")
    assert not [f for f in r["findings"] if f["rule_id"] == "DB-SEC-006"]
    assert r["checks"].get("DB-SEC-006", {"outcome": "Not Tested"})["outcome"] not in ("Passed", "Failed")


@pytest.mark.slow
def test_the_rights_of_a_real_postgresql(tmp_path):
    """Open to PUBLIC, open but in a schema that is closed, and open to one account only. Skipped where PostgreSQL does not start."""
    import os
    import subprocess

    import sqlalchemy as sa

    from dpdp_guard import demo_db

    tools = demo_db.tools()
    if not tools or (hasattr(os, "geteuid") and os.geteuid() == 0):
        pytest.skip("needs PostgreSQL and an ordinary user")
    from test_demo_seed import free_port

    data, port, env = tmp_path / "pg", free_port(), {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    subprocess.run(
        [tools / "initdb", "-D", data, "-U", "boss", "-A", "trust"], check=True, capture_output=True, env=env
    )
    go = [tools / "pg_ctl", "-D", data, "-w", "-o", f"-p {port} -k {tmp_path}"]
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "env": env}
    subprocess.run([*go, "start"], check=True, timeout=60, **quiet)
    try:
        with sa.create_engine(f"postgresql+pg8000://boss@127.0.0.1:{port}/postgres").begin() as c:
            for s in (
                "CREATE ROLE one LOGIN", "CREATE SCHEMA closed",
                "CREATE TABLE public.open_one (email text)", "GRANT SELECT ON public.open_one TO PUBLIC",
                "CREATE TABLE closed.open_two (email text)", "GRANT SELECT ON closed.open_two TO PUBLIC",
                "CREATE TABLE public.single (email text)", "GRANT SELECT ON public.single TO one",
            ):  # fmt: skip
                c.execute(sa.text(s))
            may = access.who_can_read(c, "postgresql", [])
        assert {t: may[t]["everyone"] for t in may} == {("public", "open_one"): True, ("closed", "open_two"): False, ("public", "single"): False}  # fmt: skip
    finally:
        subprocess.run([*go, "-m", "immediate", "stop"], timeout=60, **quiet)
