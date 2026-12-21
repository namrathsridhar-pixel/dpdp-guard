"""v3 two-minute scans (brief 2.5): wall-clock budgets on local fixtures only, the demo website and a synthetic
repository. A Quick scan must finish within 45 seconds and an In-depth scan within 120 seconds."""

import importlib
import socket
import time

import pytest

pytestmark = pytest.mark.slow  # real browser and a 1,500-file repository

BUDGET = {"quick": 45, "standard": 120}  # "standard" is the engine name of In-depth


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture()
def demo_site(tmp_path, monkeypatch):
    port = _free_port()
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "budget.db"))
    monkeypatch.setenv("DPDP_DEMO_SITE", "1")
    monkeypatch.setenv("DPDP_DEMO_PORT", str(port))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    import dpdp_guard.app as app_mod

    importlib.reload(app_mod)
    from dpdp_guard import demo

    server = demo._serve_demo_site(port)
    try:
        yield f"http://127.0.0.1:{port}/demo-site"
    finally:
        server.should_exit = True


def _timed(**kw):
    from dpdp_guard.report import run_scan

    t0 = time.monotonic()
    r = run_scan(**kw)
    return time.monotonic() - t0, r


@pytest.mark.parametrize("mode", ["quick", "standard"])
@pytest.mark.parametrize("version", ["before", "after"])
def test_demo_website_scan_meets_its_budget(demo_site, mode, version):
    took, r = _timed(site_url=f"{demo_site}/{version}/", mode=mode, site_settings={"accept_journey": True})
    assert took <= BUDGET[mode], f"{mode} website scan took {took:.1f} s"
    assert r["meta"]["run_state"] != "failed"


def _synthetic_repo(root, n=1500):
    body = "import logging\nlog = logging.getLogger(__name__)\n\n" + "".join(
        f"def handler_{j}(user):\n    email = user.email\n    log.info('done %s', {j})\n    return email\n\n"
        for j in range(25)
    )
    for i in range(n):
        f = root / f"pkg{i % 30}" / f"mod{i}.py"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body, encoding="utf-8")
    return root


@pytest.mark.parametrize("mode", ["quick", "standard"])
def test_synthetic_repository_scan_meets_its_budget(tmp_path, mode):
    took, r = _timed(repo_url=str(_synthetic_repo(tmp_path / "synthetic")), mode=mode, allow_local=True)
    assert took <= BUDGET[mode], f"{mode} code scan took {took:.1f} s"
    assert r["meta"]["run_state"] != "failed"
