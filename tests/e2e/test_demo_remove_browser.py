"""The "Remove demo data" dialog in a real browser: opened with the keyboard, on a phone, without JavaScript, and on the
Database tab after a demo was loaded without a new page."""

import importlib

import pytest

pytestmark = pytest.mark.slow  # needs a browser


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_DEMO_SITE", "1")
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from test_demo_seed import free_port

    from dpdp_guard import demo, demo_db, scenarios

    monkeypatch.setattr(scenarios, "ROWS", dict.fromkeys(scenarios.ROWS, 40))
    monkeypatch.setattr(demo_db, "tools", lambda: None)
    demo_db.forget()
    port = free_port()
    server = demo._serve_demo_site(port)
    yield f"http://127.0.0.1:{port}", storage
    server.should_exit = True


@pytest.fixture
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def test_the_button_works_right_after_a_demo_was_loaded_on_the_database_tab(site, browser):
    url, storage = site
    page = browser.new_page()
    page.set_default_timeout(15000)
    for first in ("no demo yet", "an older dialog on the page"):
        page.goto(url + "/systems/new")
        page.locator("input[name=mode][value=database]").check(force=True)
        page.click("[data-demo=negative]")
        page.wait_for_selector("#demo-ok:not([hidden])")
        page.click("#demo-rm-open")
        page.wait_for_selector("#demo-rm[open]")
        assert "1 demo database" in page.inner_text("#demo-rm"), first
        if first == "no demo yet":
            page.click("#demo-rm [data-close]")  # the demo stays, so the next page has a dialog of its own
            assert not page.locator("#demo-rm").is_visible()
    page.click("#demo-rm .rm-go")
    assert "Demo data removed: " in page.inner_text("#demo-removed")
    assert not storage.list_sources() and not storage.register_rows()


def test_the_dialog_by_keyboard_on_a_phone_and_without_javascript(site, browser):
    url, storage = site
    from dpdp_guard import demo

    demo.load_demo_data("register", "asha")
    page = browser.new_page(viewport={"width": 390, "height": 800})
    page.goto(url + "/register")
    page.focus("#demo-rm-open")
    page.keyboard.press("Enter")
    inside = "document.getElementById('demo-rm').contains(document.activeElement)"
    assert page.evaluate(inside) and page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    box = page.locator("#demo-rm").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 390
    page.keyboard.press("Escape")
    assert page.evaluate("document.activeElement.id") == "demo-rm-open"

    plain = browser.new_context(java_script_enabled=False).new_page()
    plain.goto(url + "/register")
    plain.click("#demo-rm-open")
    plain.click("#demo-rm .rm-go")
    assert "6 activities, 6 vendors and 2 notices" in plain.inner_text("#demo-removed") and not storage.register_rows()
