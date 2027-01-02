"""Shared fixtures. Tests run in open mode without the local sign-in screen unless a test turns it on."""

import importlib
import os

import pytest
from helpers import SECRET

os.environ.setdefault("DPDP_LOCAL_LOGIN", "0")
# Scans run inside the test, so that it can put made-up parts into them. test_scan_process.py and the demo path use the process
os.environ.setdefault("DPDP_SCAN_PROCESS", "0")
_AT_START = {k: os.environ[k] for k in ("DPDP_LOCAL_LOGIN", "DPDP_SCAN_PROCESS")}


@pytest.fixture(autouse=True)
def clean_settings(monkeypatch):
    """No test inherits a DPDP_* setting from the shell or from an earlier test (e.g. DPDP_DEMO_SITE on a laptop)."""
    for name in [n for n in os.environ if n.startswith("DPDP_")]:
        if name not in _AT_START:
            monkeypatch.delenv(name)
    for name, value in _AT_START.items():
        monkeypatch.setenv(name, value)


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A fresh app and database in tmp_path, with OIDC sign-in configured (no identity provider is contacted).

    Returns (TestClient class, FastAPI app, storage module).
    """
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    monkeypatch.setenv("DPDP_OIDC_ISSUER", "https://sso.example.in/realms/dpdp")
    monkeypatch.setenv("DPDP_OIDC_CLIENT_ID", "dpdp-guard")
    monkeypatch.setenv("DPDP_OIDC_CLIENT_SECRET", "test-secret")
    monkeypatch.setenv("DPDP_SESSION_SECRET", SECRET)
    monkeypatch.setenv("DPDP_SESSION_HTTPS_ONLY", "0")
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from fastapi.testclient import TestClient

    return TestClient, app_mod.app, storage
