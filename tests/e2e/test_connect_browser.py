"""Connect a database in a real browser (specs/18): with the keyboard alone, on the screen of a phone. The database is a
stand-in: the answer of the connection test is made up. Real servers: tests/integration/test_line_live.py."""

import importlib
import re
import socket
import threading
import time

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from dpdp_guard.scanners.website import _launch

pytestmark = pytest.mark.slow  # needs a browser
ODD = "<img src=x onerror=alert(1)>"
TABLES = [["public", "customers", True, True], ["public", "old_list", True, True], ["sales", ODD, False, True]]
TABLES += [["sales", "secret_pay", False, False]]
POINTS = [{"point": "server", "state": "good", "text": "Server answers"}]


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    monkeypatch.delenv("DPDP_DB_ALLOWED_HOSTS", raising=False)
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    app_mod.tested, app_mod.queued = [], []
    answer = {"ok": True, "points": POINTS, "tables": TABLES, "more": 0}
    monkeypatch.setattr(app_mod.connect, "test", lambda url, how, *a: app_mod.tested.append((url, how)) or answer)
    monkeypatch.setattr(app_mod, "_queue_ad_hoc", lambda *a: app_mod.queued.append(a))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app_mod.app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    app_mod.at = f"http://127.0.0.1:{port}"
    yield app_mod
    server.should_exit = True
    thread.join(10)


@pytest.fixture
def page():
    with sync_playwright() as p:
        browser = _launch(p)
        page = browser.new_page(viewport={"width": 390, "height": 844})
        faults = []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.on("dialog", lambda d: (faults.append("dialog"), d.dismiss()))
        yield page
        browser.close()
        assert not faults


def go_to(page, what, most=90):
    """Press Tab until the focus is on it: a thing that the keyboard cannot reach fails here."""
    for _ in range(most):
        if page.evaluate("s => document.activeElement?.matches(s) || false", what):
            return
        page.keyboard.press("Tab")
    raise AssertionError(f"the keyboard does not reach {what}")


def fill(page, names, host):
    for name, value in zip(names, (host, "shop", "reader", "Made-up_pw_77"), strict=True):
        go_to(page, f'[name="{name}"]')
        page.keyboard.press("Control+a")
        page.keyboard.type(value)


def leave_out(page, box):
    expect(box.locator(".cx-tables li")).to_have_count(4)
    go_to(page, ".cx-tables li:nth-child(2) input")
    page.keyboard.press("Space")
    expect(box.locator(".cx-tables li").nth(1)).to_contain_text("Left out by you")
    expect(box.locator(".cx-tables li").nth(3)).to_contain_text("this account cannot read it")


def fits(page):
    assert page.evaluate("document.documentElement.scrollWidth") <= 390


def test_a_scan_from_the_first_page_with_the_keyboard_alone(site, page):
    page.goto(site.at + "/systems/new")
    page.locator("input[name=mode][value=database]").focus()
    page.keyboard.press("Space")
    box = page.locator("#dbbox")
    go_to(page, "[name=db_service]")
    page.keyboard.press("ArrowRight")  # MySQL
    expect(page.locator("#db_port")).to_have_value("3306")
    fill(page, ("db_host", "db_name", "db_user", "db_password"), "db.example.in")
    go_to(page, "#db-test")
    page.keyboard.press("Enter")
    allow = box.locator("[data-allow-go]")
    expect(allow).to_have_text("Allow db.example.in")
    assert not site.tested  # not contacted before a person allowed it
    expect(allow).to_be_focused()
    page.keyboard.press("Enter")
    page.wait_for_selector("#dbbox .cx-tables li")
    assert len(site.tested) == 1
    leave_out(page, box)
    expect(page.locator("#go")).to_have_text("Start scan of 3 tables")
    fits(page)
    go_to(page, "#go")
    page.keyboard.press("Enter")
    page.wait_for_url(re.compile(r"/(scan|quick)/\w+"))
    assert site.queued[0][-1] == {"tables": {"out": ["public.old_list"], "known": None}}


def test_nothing_ticked_starts_nothing(site, page):
    page.goto(site.at + "/systems/new")
    page.locator("input[name=mode][value=database]").check(force=True)
    for name, value in (("db_host", "localhost"), ("db_name", "shop"), ("db_user", "reader")):
        page.fill(f"#{name}", value)
    page.click("#db-test")
    page.click("#dbbox [data-none]")
    expect(page.locator("#go")).to_have_text("Start scan of 0 tables")
    page.click("#go")
    page.wait_for_timeout(300)
    assert not site.queued and page.url == site.at + "/systems/new"
    page.fill("#dbbox [data-find]", "old")
    page.click("#dbbox [data-all]")
    expect(page.locator("#go")).to_have_text("Start scan of 1 table")
    page.fill("#db_name", "other")  # another database: the old choice does not fit any more
    expect(page.locator("#go")).to_have_text("Start scan")
    assert page.locator("#dbbox [name=tables_out]").input_value() == ""


def test_a_saved_source_keeps_the_choice_and_shows_it_again(site, page):
    page.goto(site.at + "/sources")
    page.get_by_role("button", name=re.compile("Add")).first.click()
    dialog = page.locator("#new-source")
    dialog.locator("[name=kind]").select_option("database")
    dialog.locator("[name=name]").fill("Shop")
    dialog.locator("[name=db_service]").first.focus()
    fill(page, ("host", "database", "user", "secret"), "localhost")
    go_to(page, "#new-source [data-test]")
    page.keyboard.press("Enter")
    leave_out(page, dialog)
    go_to(page, "#new-source [name=tables_new]")
    page.keyboard.press("Space")
    fits(page)
    dialog.locator("button[type=submit]").click()
    page.wait_for_url(re.compile(r"/sources/\w+"))
    src = site.storage.get_source(page.url.split("?")[0].rsplit("/", 1)[1])
    assert src["settings"]["tables_out"] == ["public.old_list"] and len(src["settings"]["tables_known"]) == 4
    expect(page.locator("#what-is-read")).to_contain_text("Left out by you: public.old_list")
    # Settings: the saved access is used, and the choice comes back
    page.locator("summary", has_text="Settings").last.click()
    form = page.locator("form[action$='/edit']")
    form.locator("[data-test]").click()
    expect(form.locator(".cx-tables li").nth(1)).to_contain_text("Left out by you")
    expect(form.locator("[name=tables_new]")).not_to_be_checked()
    form.get_by_role("button", name=re.compile("Save as version")).click()
    page.wait_for_load_state()
    again = site.storage.get_source(src["id"])
    assert again["settings"] == src["settings"]
    fits(page)
