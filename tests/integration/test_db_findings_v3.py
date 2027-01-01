"""v3 (brief 2.7): database findings say what, where (database and table.column), how much (counts only) and why
in plain words, and the report has a "Personal data found" table. No database value ever reaches HTML, CSV, JSON or
PDF. Local SQLite fixture (demo/sample-db/make_db.py) only."""

import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from helpers import as_user, member, whole

from dpdp_guard.report import public_json, render_html, run_scan

ROOT = Path(__file__).resolve().parents[2]
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}([ T][\d:.]+)?$")


@pytest.fixture(scope="module")
def shop(tmp_path_factory):
    db = tmp_path_factory.mktemp("shop") / "shop.sqlite"
    subprocess.run([sys.executable, str(ROOT / "demo/sample-db/make_db.py"), str(db)], check=True, capture_output=True)
    return db, run_scan(db_url=f"sqlite:///{db}", mode="standard")


def _values(db):
    """Every identifier-like value stored in the fixture: text with a digit or an @, as stored and digits-only."""
    con = sqlite3.connect(db)
    out = set()
    for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        for row in con.execute(f'SELECT * FROM "{t}"'):
            for v in row:
                s = str(v) if v is not None else ""
                if len(s) >= 6 and (re.search(r"\d", s) or "@" in s) and not DATE.match(s) and not s.isdigit():
                    out.add(s)
                    d = re.sub(r"\D", "", s)
                    if len(d) >= 8:
                        out.add(d)
    con.close()
    assert len(out) > 10  # the fixture really holds identifier-like values to look for
    return out


def test_database_findings_say_what_where_how_much_and_why(shop):
    _, r = shop
    db = [f for f in r["findings"] if f["rule_id"].startswith("DB-")]
    assert db
    for f in db:
        e = f["evidence"]
        assert e["database"] == "sqlite:///shop.sqlite"
        assert e["what"] and e["why"].endswith(".") and e["how_much"]
        assert isinstance(e["where"], list) and all(re.fullmatch(r"[A-Za-z0-9_.]+", w) for w in e["where"])
        assert "example" not in json.dumps(e)
    sec = next(f["evidence"] for f in db if f["rule_id"] == "DB-SEC-001")
    assert re.fullmatch(r"[\d,]+ of [\d,]+ sampled values matched", sec["how_much"])
    assert all("." in w for w in sec["where"])  # table.column


def test_personal_data_found_table(shop):
    _, r = shop
    rows = r["inventory"]["database"]["personal_data_found"]
    assert rows and {"type", "where", "count", "checks"} == set(rows[0])
    customers = [x for x in rows if x["where"].startswith("customers.")]
    assert any("DB-SEC-001" in x["checks"] for x in customers)
    live = render_html(r, scan_id="x")
    assert ">customers<" in live and 'id="pl-fixlist"' in live and "What was found" in live
    html = render_html(r, printable=True)
    # v4: one table per database table, each column with its type, how it was found, rows, protection and issue
    assert 'class="table pdv-tbl"' in html and "<h2>Personal data</h2>" in html
    assert "Values are never stored or shown: only names and counts." in html
    assert ">customers<" in html and "Readable personal identifiers" in html
    assert "What was found" in html and "Why it is not passed" in html


def test_no_database_value_in_html_json_or_csv(shop, env):
    db, r = shop
    _, _, storage = env
    admin = member(storage, "asha", [])
    storage.create_scan("d1", "", "", "shop", db_label="sqlite:///shop.sqlite", scan_type="org")
    storage.update_scan("d1", status="done", report=r, score=r.get("score"))
    c = as_user(env, admin["id"])
    blobs = {
        "html": render_html(r, scan_id="x"),
        "pdf page": render_html(r, printable=True),
        "json": json.dumps(public_json(r), default=list),
        "csv": c.get("/scan/d1/findings.csv").content.decode("utf-8-sig"),
        "live page": whole(c, "d1"),
        "json download": c.get("/scan/d1/report.json").text,
    }
    for value in _values(db):
        for name, blob in blobs.items():
            assert value not in blob, (name, "a database value leaked")


@pytest.mark.slow
def test_no_database_value_in_the_pdf(shop):
    from dpdp_guard.report import render_pdf
    from dpdp_guard.scanners.website import pdf_text

    db, r = shop
    text, _pages, reason = pdf_text(render_pdf(r))
    assert (
        not reason and "data found" in text.lower() and "Not checked:" in text
    )  # the data and the checks are in the PDF
    flat = re.sub(r"\s+", "", text)
    for value in _values(db):
        assert re.sub(r"\s+", "", value) not in flat
