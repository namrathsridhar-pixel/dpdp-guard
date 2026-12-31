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


def test_the_list_has_one_row_for_each_system_with_its_last_scan(two_sources):
    c, _, acme, shop = two_sources
    html = c.get("/systems").text
    table = re.search(r'id="systems".*?</table>', html, re.S)[0]
    assert re.findall(r'<a href="/systems/(\w+)">', table) == [acme, shop] and "2 systems" in html
    assert "Scan again" in table and "https://third.example/" not in html  # a quick check is in no list
    for gone in ("What changed", "Top risks", "% ready", "DPDP readiness", "Get set up", 'class="trend"'):
        assert gone not in html, gone


def test_every_kept_scan_can_be_opened(two_sources):
    """The newest one at the system, the earlier ones under "All scans", and the scan without a system in its own list."""
    c, _, acme, _ = two_sources
    assert "All scans (2)" in c.get(f"/systems/{acme}").text and "?scan=acme-old" in c.get(f"/systems/{acme}").text
    listed = c.get("/systems").text
    assert "Older scans without a system" in listed and "/systems/scan/adhoc" in listed and "/scan/quick" not in listed
    for scan in ("acme-new", "acme-old", "shop-1", "adhoc"):
        assert c.get(f"/scan/{scan}").status_code == 200
    page = c.get('/history?source="><script>x</script>').text  # an older address with odd words is never echoed
    assert "<script>x" not in page


def test_the_download_knows_the_filters(two_sources):
    c, _, acme, _ = two_sources
    ids = lambda q: re.findall(r"\b(acme-new|acme-old|shop-1|adhoc|quick)\b(?=,)", c.get("/history.csv" + q).text)
    assert set(ids("")) == {"acme-new", "acme-old", "shop-1", "adhoc"}
    assert set(ids(f"?source={acme}")) == {"acme-new", "acme-old"} and set(ids("?source=none")) == {"adhoc"}
    assert ids("?kind=repo") == [] and set(ids("?kind=website")) == {"acme-new", "acme-old", "shop-1", "adhoc"}
