"""Connect an account and choose repositories in a real browser (specs/19): with the keyboard alone, on the screen of a
phone. GitHub is a stand-in on this computer (tests/unit/code_host.py)."""

import importlib
import re
import socket
import threading
import time

import pytest
import uvicorn
from code_host import CodeHost
from playwright.sync_api import expect, sync_playwright

from dpdp_guard.scanners.website import _launch

pytestmark = pytest.mark.slow  # needs a browser


@pytest.fixture
def site(tmp_path, monkeypatch):
    (tmp_path / "host").mkdir()
    host = CodeHost(tmp_path / "host", monkeypatch)
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    monkeypatch.setenv("DPDP_GITHUB_CLIENT_ID", f"{host.name}=own-id")
    monkeypatch.delenv("DPDP_CODE_ALLOWED_HOSTS", raising=False)
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    for n in ("dealer-portal", "rider-app", "website"):
        seen = {
            "private": n != "website",
            "branch": "main",
            "branches": ["main", "release", "<img src=x onerror=alert(1)>"],
        }
        host.repos["example-company/" + n] = seen
    app_mod.started = []
    monkeypatch.setattr(app_mod, "_work_connected", lambda *a: app_mod.started.append(a))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app_mod.app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    app_mod.at, app_mod.host = f"http://127.0.0.1:{port}", host
    yield app_mod
    server.should_exit = True
    thread.join(10)
    host.close()


@pytest.fixture
def page():
    with sync_playwright() as p:
        browser = _launch(p)
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.faults = []
        page.on("pageerror", lambda e: page.faults.append(str(e)))
        page.on("dialog", lambda d: (page.faults.append("dialog"), d.dismiss()))
        yield page
        browser.close()


def go_to(page, what, most=110):
    """Press Tab until this is the element that has the keyboard."""
    for _ in range(most):
        if what.count() and what.first.evaluate("e => e === document.activeElement"):
            return
        page.keyboard.press("Tab")
    raise AssertionError(f"the keyboard does not reach {what}")


def to_own_server(site, page):
    page.goto(site.at + "/systems/new#connect-account")
    assert not page.faults
    expect(page.locator("#accbox")).to_be_visible()
    go_to(page, page.locator(".ac-own summary"))
    page.keyboard.press("Enter")
    go_to(page, page.locator("#ac-server"))
    page.keyboard.type(site.host.name)


def test_a_token_and_two_repositories_with_the_keyboard_alone(site, page):
    to_own_server(site, page)
    go_to(page, page.locator("#ac-token"))
    page.keyboard.type(site.host.secret)
    page.keyboard.press("Enter")
    allow = page.locator("#accbox [data-allow-go]")  # this server was never allowed: one press allows it
    expect(allow).to_have_text(f"Allow {site.host.name}")
    assert not site.host.log
    go_to(page, allow)
    page.keyboard.press("Enter")
    expect(page.locator("#accbox [data-account-name]")).to_have_text("example-company")
    assert page.locator("#ac-token").input_value() == ""
    boxes = page.locator("#accbox [data-repos] input")
    expect(boxes).to_have_count(3)
    expect(page.locator("#accbox [data-scan]")).to_be_disabled()
    go_to(page, page.locator("#ac-find"))
    page.keyboard.type("RIDER")
    expect(boxes).to_have_count(1)
    go_to(page, boxes.first)
    page.keyboard.press("Space")
    go_to(page, page.locator("#accbox [data-repos] .ac-branch"))
    page.keyboard.press("Enter")
    choice = page.locator("#accbox [data-repos] select")
    expect(choice).to_be_focused()
    assert choice.locator("option").all_inner_texts() == [
        "main",
        "release",
    ]  # a name that Git does not allow is not shown
    page.keyboard.type("rel")
    page.locator("#ac-find").fill("")
    expect(boxes).to_have_count(3)
    go_to(page, boxes.first)
    page.keyboard.press("Space")
    go = page.locator("#accbox [data-scan]")
    expect(go).to_have_text("Scan 2 repositories")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    go_to(page, go)
    page.keyboard.press("Enter")
    page.wait_for_url(re.compile("/history"))
    assert sorted((a[3].rsplit("/", 1)[1], a[4]) for a in site.started) == [
        ("dealer-portal", ""),
        ("rider-app", "release"),
    ]
    assert not page.faults


def test_sign_in_with_a_code_with_the_keyboard_alone(site, page):
    from dpdp_guard import connections, storage

    storage.add_code_host(site.host.name, "", "Asha")
    site.host.answers = ["authorization_pending", "yes"]
    to_own_server(site, page)
    go_to(page, page.locator("#accbox [data-begin]"))
    page.keyboard.press("Enter")
    expect(page.locator("#accbox [data-code]")).to_have_text("WXYZ-1234")
    expect(page.locator("#accbox [data-wait]")).to_have_text(
        "Waiting for your OK at GitHub … The code is valid for 15 minutes."
    )
    assert page.locator("#accbox [data-page]").get_attribute("href") == f"https://{site.host.name}/login/device"
    expect(page.locator("#accbox [data-account-name]")).to_have_text(
        "example-company", timeout=20000
    )  # 5 seconds, twice
    assert not connections._waiting and not page.faults


def test_after_a_no_there_is_a_new_code(site, page):
    from dpdp_guard import storage

    storage.add_code_host(site.host.name, "", "Asha")
    site.host.answers = ["access_denied"]
    to_own_server(site, page)
    go_to(page, page.locator("#accbox [data-begin]"))
    page.keyboard.press("Enter")
    expect(page.locator("#accbox [data-wait]")).to_have_text(
        "You did not allow access. Nothing was saved.", timeout=12000
    )
    expect(page.locator("#accbox [data-begin]")).to_be_visible()
    # another service: no sign-in there, so only the token way is offered
    page.locator(".ac-tile", has_text="GitLab").click()
    expect(page.locator("#accbox [data-sign-in]")).to_be_hidden()
    expect(page.locator("#accbox [data-token-h]")).to_have_text("Use an access token")
    expect(page.locator("#ac-token-h")).to_contain_text("read_api and read_repository")
    assert not page.faults


def test_start_scan_at_the_bottom_means_the_ticked_repositories(site, page):
    from dpdp_guard import connections, storage

    storage.add_code_host(site.host.name, "", "Asha")
    connections.connect("default", "github", site.host.name, site.host.secret, "token", "Asha")
    page.goto(site.at + "/systems/new#connect-account")
    page.locator("#accbox [data-open]").click()
    page.locator("[data-repos] label", has_text="website").click()
    page.locator("#go").click()
    page.wait_for_url(re.compile(r"/systems/\w{6,}"))
    assert [a[3].rsplit("/", 1)[1] for a in site.started] == ["website"] and not page.faults


def test_the_line_above_the_link_can_be_read(site, page):
    page.goto(site.at + "/systems/new#connect-account")
    assert page.locator("label.hero-l").evaluate("e => getComputedStyle(e).color") == "rgb(255, 255, 255)"
