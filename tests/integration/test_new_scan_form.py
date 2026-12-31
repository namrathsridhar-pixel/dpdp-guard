"""v3 New scan form: Website, Code repository, Database and Saved source. Website and code have two modes, Quick and
In-depth, shown by time only (no page or file counts); a database keeps its own options without value counts.
Old stored "standard" scans of websites and code read as In-depth."""

import importlib
import re

import pytest
from fastapi.testclient import TestClient

from dpdp_guard import modes


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    started = []
    monkeypatch.setattr(app_mod.POOL, "submit", lambda *a, **k: started.append(a))
    return TestClient(app_mod.app), storage, started


def test_mode_names_for_website_code_and_database():
    assert [modes.label(m, "website") for m in ("quick", "standard", "deep")] == ["Quick", "In-depth", "In-depth"]
    assert [modes.label(m, "repo") for m in ("quick", "standard", None)] == ["Quick", "In-depth", "In-depth"]
    assert [modes.label(m, "database") for m in ("quick", "standard", "deep")] == [
        "Schema only",
        "Standard",
        "In-depth",
    ]


def test_plans_and_form_show_time_never_page_file_or_value_counts(app):
    c, _, _ = app
    for key in modes.MODES:
        for kinds in (["website"], ["repo"], ["database"]):
            text = " ".join(modes.plan(key, kinds)["read"])
            assert not re.search(r"\b\d[\d,]*\s*(pages?|files?|values?)\b", text), (key, kinds, text)
            assert "Up to" not in text
    html = c.get("/systems/new").text
    for gone in (
        "Up to 50 pages",
        "Up to 250 pages",
        "Up to 10,000 files",
        "Up to 100,000 files",
        "values per column",
        "For your organisation",
        "Scan depth",
    ):
        assert gone not in html, gone
    assert "About 30 seconds" in html and "Usually 1 to 2 minutes, up to 5" in html  # website
    assert "Up to 2 minutes" in html  # code
    assert re.search(r"<b data-label>Quick</b>", html) and re.search(r"<b data-label>In-depth</b>", html)
    assert not re.search(r"<b data-label>Standard</b>", html)  # Standard is not offered for website or code


def test_what_to_scan_offers_website_code_database_and_saved_source(app):
    c, storage, _ = app
    assert 'value="source"' not in c.get("/systems/new").text  # nothing saved yet: no Saved source choice
    sid = storage.save_source(None, "website", "Acme website", "https://acme.example/", {}, "Owner")
    off = storage.save_source(None, "website", "Old site", "https://old.example/", {}, "Owner")
    storage.set_source_enabled(off, False, "Owner")
    html = c.get("/systems/new").text
    for label in (">Website</label>", ">Code repository</label>", ">Database</label>", ">Saved source</label>"):
        assert label in html, label
    options = re.findall(r'<option value="([^"]+)" data-kind="([^"]+)" data-target="([^"]+)"', html)
    assert (sid, "website", "https://acme.example/") in options
    assert all(o[0] != off for o in options)  # only enabled sources
    assert 'id="source_target" readonly' in html


def test_saved_source_scan_uses_the_saved_target(app):
    c, storage, started = app
    sid = storage.save_source(None, "website", "Acme website", "https://acme.example/", {}, "Owner")
    r = c.post(
        "/scan",
        data={"mode": "source", "source_id": sid, "scan_mode": "quick", "site_url": "https://evil.example/"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    scan = storage.get_scan(r.headers["location"].rsplit("/", 1)[1])
    assert scan["source_id"] == sid and scan["site_url"] == "https://acme.example/"  # the typed address is ignored
    assert scan["scan_mode"] == "quick" and len(started) == 1


def test_saved_source_scan_refuses_unknown_disabled_and_unconfirmed_deep(app):
    c, storage, started = app
    sid = storage.save_source(None, "database", "Shop DB", "postgresql://db.internal:5432/shop", {}, "Owner")
    assert c.post("/scan", data={"mode": "source", "source_id": "nope"}).status_code == 400
    assert c.post("/scan", data={"mode": "source", "source_id": sid, "scan_mode": "deep"}).status_code == 400
    storage.set_source_enabled(sid, False, "Owner")
    assert c.post("/scan", data={"mode": "source", "source_id": sid}).status_code == 400
    assert not started


def test_old_standard_scans_read_as_in_depth_in_history(app):
    c, storage, _ = app
    storage.create_scan("w1", "", "https://acme.example/", "acme.example", scan_mode="standard", scan_type="org")
    storage.create_scan("d1", "", "", "shop", db_label="shop", scan_mode="standard", scan_type="org")
    html = c.get("/history").text
    row = dict(re.findall(r'data-scan="([^"]+)">(.*?)(?=data-scan=|</main>)', html, re.S))
    assert "In-depth" in row["w1"] and "Standard" not in row["w1"]
    assert "Standard" in row["d1"]  # a database keeps its own mode names
