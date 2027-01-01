"""Every check of the demo scans says the same as before the new structure (SPEC 4, A0; tests/safety_net.py). The two websites
need a browser and are in tests/e2e/test_safety_net_websites.py."""

import pytest
import safety_net


@pytest.fixture(autouse=True)
def without_an_extra_program(monkeypatch):
    """Gitleaks is not on every computer, so the scans here run without it. This puts it back after each test."""
    from dpdp_guard.scanners import repo

    monkeypatch.setattr(repo, "run_gitleaks", repo.run_gitleaks)


@pytest.mark.parametrize("name", safety_net.FAST)
def test_every_check_says_the_same_as_before(tmp_path, name):
    assert safety_net.differences(name, safety_net.results(safety_net.scan(name, tmp_path))) == []


def test_a_difference_is_seen():
    import copy
    import json

    saved = json.loads(safety_net.SAVED.read_text(encoding="utf-8"))
    for name in (*safety_net.FAST, *safety_net.WEBSITES):
        assert safety_net.differences(name, saved[name]) == [] and len(saved[name]["checks"]) > 10
    now = copy.deepcopy(saved["database with issues"])
    assert now["checks"]["DB-SEC-001"].startswith("Failed")
    now["checks"]["DB-SEC-001"] = "Passed, HIGH"
    now["locations"].pop("learners.aadhaar_number")
    assert len(safety_net.differences("database with issues", now)) == 2


def test_a_scan_of_the_safety_net_leaves_gitleaks_switched_on(tmp_path):
    from dpdp_guard.scanners import repo

    before = repo.run_gitleaks
    safety_net.scan("files", tmp_path)
    assert repo.run_gitleaks is before
