"""The two demo websites say the same as before the new structure (SPEC 4, A0; tests/safety_net.py)."""

import pytest
import safety_net

pytestmark = pytest.mark.slow  # a real browser


@pytest.mark.parametrize("name", safety_net.WEBSITES)
def test_every_check_of_the_demo_websites_says_the_same(tmp_path, monkeypatch, name):
    from dpdp_guard.scanners import repo

    monkeypatch.setattr(repo, "run_gitleaks", repo.run_gitleaks)
    for key in ("DPDP_DEMO_SITE", "DPDP_DEMO_PORT", "DPDP_SCHEDULER", "DPDP_DB"):
        monkeypatch.setenv(key, "")  # put back after the test
    address, stop = safety_net.served(tmp_path)
    try:
        now = safety_net.results(safety_net.scan(name, tmp_path / "scan", address))
    finally:
        stop()
    assert safety_net.differences(name, now) == []
