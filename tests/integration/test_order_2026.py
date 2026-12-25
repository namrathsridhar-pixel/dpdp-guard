"""The Removal of Difficulties Order, 2026 changed words in two places of the Act. Our copy of the Act is the one of 2023, so the
duties that rest on these places say what the words are now, and link to the Order."""

import re
import sqlite3
import uuid

import pytest
from fastapi.testclient import TestClient

from dpdp_guard import app as app_mod
from dpdp_guard import rulepack, storage
from dpdp_guard.report import run_scan

CHANGED = {"K2": ("s.9(1)", "child or of a person with disability"), "F4": ("s.10(2)(c)(ii)", "data audit")}
plain = lambda t: re.sub(r"[^a-z0-9]", "", t.lower())  # noqa: E731


@pytest.fixture(scope="module")
def duties():
    return {o["id"]: o for o in rulepack.load()["obligations"]}


def test_exactly_the_two_changed_places_say_so(duties):
    assert {k for k, o in duties.items() if o.get("changed")} == set(CHANGED)
    for k, (place, now) in CHANGED.items():
        assert place in duties[k]["ref"] and duties[k]["changed"]["now"] == now


def test_the_old_and_the_new_words_are_in_the_gazette(duties):
    from pypdf import PdfReader

    order = plain(" ".join(p.extract_text() or "" for p in PdfReader(rulepack.ROOT / "legal" / "order.pdf").pages))
    for k in CHANGED:
        for words in ("was", "now"):
            assert plain(duties[k]["changed"][words]) in order


@pytest.fixture
def scan(tmp_path):
    """A stored report from before the Order: its duties do not know the change."""
    db = tmp_path / "s.db"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE people(id INTEGER, email TEXT)")
    report = run_scan(db_url=f"sqlite:///{db}")
    for o in report["obligations"]:
        o.pop("changed", None)
    sid = uuid.uuid4().hex[:10]
    storage.create_scan(sid, "", "", "people", scan_type="org")
    storage.update_scan(sid, status="done", report=report)
    return sid


@pytest.mark.parametrize("duty", CHANGED)
def test_the_pages_show_the_new_words_and_open_the_order(duty, scan):
    c = TestClient(app_mod.app, base_url="http://127.0.0.1")
    for url in ("/controls", f"/scan/{scan}/obligation/{duty}"):
        html = c.get(url).text
        assert f"“{CHANGED[duty][1]}”" in html and "S.O. 5458(E)" in html and 'href="/legal/order.pdf' in html
    assert "S.O. 5458(E)" not in c.get(f"/scan/{scan}/obligation/K1").text
    pdf = c.get("/legal/order.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
