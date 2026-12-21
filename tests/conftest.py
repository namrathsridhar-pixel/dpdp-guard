"""Shared fixtures. Tests run in open mode without the local sign-in screen unless a test turns it on."""

import importlib
import os

import pytest
from helpers import SECRET

os.environ.setdefault("DPDP_LOCAL_LOGIN", "0")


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
