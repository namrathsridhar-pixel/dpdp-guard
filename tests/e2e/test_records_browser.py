"""The records in a real browser: an activity with the keyboard alone, and every form on a phone without a sideways scroll.
Every name here is made up."""

import importlib
import socket
import threading
import time

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from dpdp_guard.scanners.website import _launch

pytestmark = pytest.mark.slow  # needs a browser
ADDRESSES = [
    "register",
    "register/typical",
    "register/new",
    "register/older",
    "register/import",
    "vendors",
    "vendors/new",
    "notices",
    "notices/new",
]


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app_mod.app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True


@pytest.fixture
def browser():
    with sync_playwright() as p:
        b = _launch(p)
        yield b
        b.close()


def _tab_to(page, selector: str, most: int = 90):
    """Press Tab until this field has the focus, as somebody without a mouse does."""
    for _ in range(most):
        if page.evaluate("s => document.activeElement.matches(s)", selector):
            return
        page.keyboard.press("Tab")
    raise AssertionError(f"{selector} cannot be reached with the keyboard")


def test_an_activity_with_the_keyboard_alone(site, browser):
    page = browser.new_page()
    faults = []
    page.on("pageerror", lambda e: faults.append(str(e)))
    page.goto(site + "/records/register")
    _tab_to(page, "a[href$='/typical']")
    page.keyboard.press("Enter")
    page.wait_for_url("**/typical")
    _tab_to(page, "a[href*='typical=general-0']")
    page.keyboard.press("Enter")
    page.wait_for_url("**/new?typical=*")
    expect(page.locator("[name=name]")).to_have_value("Answer questions")
    assert page.locator("[name=basis]").input_value() == "" and page.locator("[name=keep_n]").input_value() == ""
    _tab_to(page, "[data-find]")
    page.keyboard.type("salary")
    expect(page.locator("label[data-w]:has-text('Income or salary')")).to_be_visible()
    expect(page.locator("#f-why-INCOME")).to_be_hidden()
    expect(page.locator("label[data-w]:has-text('Passport number')")).to_be_hidden()
    _tab_to(page, "[name=data][value=INCOME]")
    page.keyboard.press("Space")
    _tab_to(page, "#f-why-INCOME")
    page.keyboard.type("To check the discount for low incomes")
    _tab_to(page, "[name=basis]")
    page.keyboard.type("They agreed")
    _tab_to(page, "[name=keep_n]")
    page.keyboard.type("2")
    _tab_to(page, "[name=keep_start]")
    page.keyboard.type("the last message")
    _tab_to(page, "[name=nobody]")
    page.keyboard.press("Space")
    _tab_to(page, "#aform button[type=submit]")
    page.keyboard.press("Enter")
    expect(page.get_by_role("status")).to_have_text("Saved.")
    expect(page.locator(".st").first).to_have_text("Complete")
    page.goto(site + "/records/register")
    row = page.locator("tbody tr").first
    expect(row).to_contain_text("Income or salary")
    expect(row).to_contain_text("2 years after the last message")
    assert not faults


def test_nobody_and_a_vendor_exclude_each_other(site, browser):
    page = browser.new_page()
    page.goto(site + "/records/vendors/new")
    page.fill("[name=name]", "Parcel Co")
    expect(page.locator("#dates")).to_be_hidden()
    page.check("[name=contract][value=signed]")
    expect(page.locator("#dates")).to_be_visible()
    page.click("text=Save vendor")
    page.goto(site + "/records/register/new")
    page.check("[name=nobody]")
    page.check("#q-others label:has-text('Parcel Co') input")
    expect(page.locator("[name=nobody]")).not_to_be_checked()
    page.check("[name=nobody]")
    expect(page.locator("#q-others label:has-text('Parcel Co') input")).not_to_be_checked()


@pytest.mark.parametrize("width", [1360, 768, 390])
def test_no_form_scrolls_sideways_and_every_field_has_a_name(site, browser, width):
    page = browser.new_page(viewport={"width": width, "height": 800})
    for at in ADDRESSES:
        page.goto(f"{site}/records/{at}")
        page.evaluate("document.querySelectorAll('main details:not(.menu)').forEach(x => x.open = true)")
        assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0, at
        bare = page.evaluate(
            """() => [...document.querySelectorAll('main input:not([type=hidden]), main select, main textarea')]
            .filter(x => !(x.labels && x.labels.length) && !x.getAttribute('aria-label')).map(x => x.outerHTML.slice(0, 90))"""
        )
        assert not bare, (at, bare)


@pytest.mark.parametrize("width", [1280, 768, 390])
def test_no_list_breaks_a_word_in_the_middle(site, browser, width):
    """The lists of the demo company: "Customers" stays one word, also in a narrow column."""
    from dpdp_guard import demo_company

    demo_company.load_register("asha")
    page = browser.new_page(viewport={"width": width, "height": 900})
    for at in ("register", "vendors", "notices"):
        page.goto(f"{site}/records/{at}")
        broken = page.evaluate(
            """() => {const out = [], walk = document.createTreeWalker(document.querySelector('.lst tbody'), NodeFilter.SHOW_TEXT);
            while (walk.nextNode()) for (const m of walk.currentNode.data.matchAll(/[A-Za-z]+/g)) {
              const r = document.createRange(); r.setStart(walk.currentNode, m.index); r.setEnd(walk.currentNode, m.index + m[0].length);
              if (new Set([...r.getClientRects()].map(x => Math.round(x.top))).size > 1) out.push(m[0]);}
            return out}"""
        )
        assert not broken, (at, broken)
        assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0, at
        wide = page.evaluate("(x => x.scrollWidth - x.clientWidth)(document.querySelector('.lst').parentElement)")
        assert wide <= 1, (at, wide)  # one pixel is the rounding of the column widths


def test_a_notice_is_read_from_its_page(tmp_path):
    """The demo website on this computer: its good notice and its bad one."""
    import safety_net

    from dpdp_guard import notices

    address, stop = safety_net.served(tmp_path)
    try:
        good, bad = (notices.read_link(f"{address}/{x}/privacy.html") for x in ("after", "before"))
        gone = notices.read_link(f"{address}/no-such-page.html")
    finally:
        stop()
    assert good["languages"] == ["English", "Hindi"] and {p["state"] for p in good["points"].values()} == {"found"}
    assert bad["points"]["WEB-NOT-003"]["state"] == "missing" and "@" not in str(good["points"])
    assert gone["state"] == "failed" and "points" not in gone
