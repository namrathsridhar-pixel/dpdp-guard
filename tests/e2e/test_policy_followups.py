"""Policy profile in a real browser: follow-up questions stay closed until the answer they depend on is given."""

import importlib
import socket
import threading
import time

import pytest
import uvicorn
from playwright.sync_api import sync_playwright

from dpdp_guard.scanners.website import _launch

# needs a browser: runs in the full suite, not in the fast one
pytestmark = pytest.mark.slow


def test_the_list_of_types_opens_only_after_yes(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    app = app_mod.app
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    try:
        with sync_playwright() as p:
            browser = _launch(p)
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{port}/records/policies?step=protection")
            rows = page.locator(".q-row:visible")
            assert rows.count() == 0  # nothing answered yet
            page.locator("label:has(input[name=stricter][value=Yes])").click()
            assert rows.count() == page.locator(".q-row").count() > 10
            page.locator("label:has(input[name=stricter][value=No])").click()
            assert rows.count() == 0
            browser.close()
    finally:
        server.should_exit = True
