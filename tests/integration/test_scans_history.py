"""v3 Scans page (home) and History page, with local fixtures only.

Scans: the New scan form, then one row per source with its latest scan only (areas met out of 10, open issues by
severity, last scan time, Run). No "what changed", trend, top risks or readiness percentage.
History: every scan newest first, filterable by source and type; each row opens its report as stored.
"""

import copy
import importlib
import json
import re
from pathlib import Path

import pytest

from dpdp_guard.scanners.website import build_result

OBS = json.loads((Path(__file__).resolve().parents[1] / "fixtures/website/obs_good.json").read_text(encoding="utf-8"))


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    from fastapi.testclient import TestClient

    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    return TestClient(app_mod.app), storage


@pytest.fixture
def website(monkeypatch):
    from dpdp_guard import report

    def run(url="https://acme.example/"):
        monkeypatch.setattr(report, "scan_website", lambda *a: build_result(copy.deepcopy(OBS), "fixture"))
        return report.run_scan(site_url=url)

    return run


def add(storage, scan_id, rep, at, **run):
    run.setdefault("scan_type", "org")
    storage.create_scan(scan_id, rep["meta"].get("repo_url") or "", rep["meta"].get("site_url") or "", scan_id, **run)
    storage.update_scan(scan_id, status="done", step="Done", report=rep)
    storage._exec("UPDATE scans SET created_at=? WHERE id=?", (at, scan_id))


@pytest.fixture
def two_sources(app, website):
    c, storage = app
    acme = storage.save_source(None, "website", "Acme website", "https://acme.example/", {}, "Owner")
    shop = storage.save_source(None, "website", "Shop website", "https://shop.example/", {}, "Owner")
    add(storage, "acme-old", website(), 1_000, source_id=acme, scan_mode="quick")
    add(storage, "acme-new", website(), 2_000, source_id=acme)
    add(storage, "shop-1", website("https://shop.example/"), 1_500, source_id=shop)
    add(storage, "adhoc", website("https://other.example/"), 1_200)
    add(storage, "quick", website("https://third.example/"), 1_300, scan_type="public")  # never in the history
    return c, storage, acme, shop


def rows(html, table_id):
    body = re.search(rf'<table class="table" id="{table_id}">.*?<tbody>(.*?)</tbody>', html, re.S).group(1)
    return re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S)


def test_scans_page_shows_the_form_then_one_row_per_source_with_its_latest_scan(two_sources):
    c, _, _, _ = two_sources
    html = c.get("/systems/new").text
    assert html.index('id="scanform"') < html.index('id="latest"')  # New scan first
    latest = rows(html, "latest")
    acme = [r for r in latest if "Acme website" in r]
    assert len(acme) == 1 and "/scan/acme-new" in acme[0] and "/scan/acme-old" not in html
    assert re.search(r"\d+ of \d+</b>", acme[0])  # areas met out of the areas that scan tests
    assert 'action="/sources/' in acme[0] and ">Run<" in acme[0]
    assert any("Shop website" in r for r in latest)


def test_scans_page_has_no_change_box_trend_top_risks_or_readiness(two_sources):
    c, _, _, _ = two_sources
    html = c.get("/systems/new").text
    text = re.sub(r"<[^>]+>", " ", re.sub(r"<(style|script)[^>]*>.*?</\1>", " ", html, flags=re.S))
    for gone in ("What changed", "Top risks", "% ready", "DPDP readiness</h2>", "Get set up", 'class="trend"'):
        assert gone not in html and gone not in text, gone
    # v4: the organisation-wide view has its own page, out of the 10 areas
    page = c.get("/readiness").text
    assert "DPDP readiness" in page and re.search(r"\d+ of 10</b>", page)


def test_history_lists_every_scan_newest_first_and_opens_each_report(two_sources):
    c, _, _, _ = two_sources
    html = c.get("/history").text
    ids = re.findall(r'data-scan="([^"]+)"', html)
    assert ids == ["acme-new", "shop-1", "adhoc", "acme-old"]
    assert "4 scans" in html
    for sid in ids:  # old reports stay readable exactly as stored
        assert c.get(f"/scan/{sid}").status_code == 200


def test_history_filters_by_source_and_type(two_sources):
    c, _, acme, _ = two_sources
    assert re.findall(r'data-scan="([^"]+)"', c.get(f"/history?source={acme}").text) == ["acme-new", "acme-old"]
    assert re.findall(r'data-scan="([^"]+)"', c.get("/history?source=none").text) == ["adhoc"]
    assert re.findall(r'data-scan="([^"]+)"', c.get("/history?kind=repo").text) == []
    assert len(re.findall(r'data-scan="', c.get("/history?kind=website").text)) == 4
    page = c.get('/history?source="><script>x</script>').text  # unknown filters are ignored, never echoed
    assert "<script>x" not in page and len(re.findall(r'data-scan="', page)) == 4


def test_history_pages_through_many_scans(app, website, monkeypatch):
    c, storage = app
    import dpdp_guard.app as app_mod

    monkeypatch.setattr(app_mod, "HISTORY_PAGE", 2)
    rep = website()
    for i in range(5):
        add(storage, f"s{i}", copy.deepcopy(rep), 1_000 + i)
    first = c.get("/history").text
    assert re.findall(r'data-scan="([^"]+)"', first) == ["s4", "s3"] and "Page 1 of 3" in first
    assert re.findall(r'data-scan="([^"]+)"', c.get("/history?p=3").text) == ["s0"]
