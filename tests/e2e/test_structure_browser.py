"""The picture of the tables on the Data map, in a real browser: a click or Enter opens that table, and nothing breaks."""

import sqlite3

import pytest

from dpdp_guard import report
from dpdp_guard.scanners.website import _launch

pytestmark = pytest.mark.slow  # browser, benchmark or large-report test


def page_for(tmp_path):
    p = tmp_path / "shop.db"
    c = sqlite3.connect(p)
    c.executescript("""
        create table customers(id integer primary key, full_name varchar(80), email varchar(120));
        create table orders(id integer primary key, customer_id integer references customers(id), total numeric(10,2));
        create table tax_rates(code varchar(8) primary key, percent numeric(4,2));
    """)
    c.executemany("insert into customers values(?,?,?)", [(i, "Asha Verma", f"a{i}@example.in") for i in range(40)])
    c.executemany("insert into orders values(?,?,?)", [(i, i, 10.5) for i in range(40)])
    c.commit()
    out = tmp_path / "r.html"
    out.write_text(report.render_html(report.run_scan(db_url=f"sqlite:///{p}"), "s1"), encoding="utf-8")
    return out.as_uri()


def test_a_table_in_the_picture_opens_its_columns(tmp_path):
    from playwright.sync_api import sync_playwright

    url, errors = page_for(tmp_path), []
    with sync_playwright() as pw:
        b = _launch(pw)
        g = b.new_page(viewport={"width": 1280, "height": 900})
        g.on("pageerror", lambda e: errors.append(str(e)))
        g.goto(url)
        g.get_by_role("tab", name="Data map").click()
        opened = lambda: g.locator(".pl-pane:visible").get_attribute("data-table")  # noqa: E731
        g.locator("#pl-schema > summary").click()  # the drawing is closed at first
        g.locator("#pl-schema g[data-to-table=orders]").click()
        assert opened() == "orders" and g.locator(".pl-pane:visible").get_by_text("customers").count()
        g.locator("#pl-schema g[data-to-table=customers]").focus()
        g.keyboard.press("Enter")
        assert opened() == "customers"
        g.locator("#pl-alone button").click()
        assert opened() == "tax_rates"
        g.fill("#pl-q", "orders")
        g.locator("#pl-schema g[data-to-table=customers]").click()
        assert opened() == "customers" and g.input_value("#pl-q") == ""
        g.set_viewport_size({"width": 390, "height": 844})
        assert g.evaluate("document.documentElement.scrollWidth") <= 390
        b.close()
    assert not errors
