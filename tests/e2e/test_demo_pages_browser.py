"""The website of the demo company in a browser: nothing is cut off at the widths of a computer, a tablet and a phone."""

from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

import dpdp_guard

pytestmark = pytest.mark.slow

SITE = Path(dpdp_guard.__file__).parent / "demo_site"


def test_nothing_is_cut_off():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for width in (1280, 768, 390):
            tab = browser.new_page(viewport={"width": width, "height": 800})
            tab.route("http*://**", lambda r: r.abort())
            for page in sorted(SITE.rglob("*.html")):
                tab.goto(page.as_uri())
                assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, page)
                assert not tab.evaluate(
                    "[...document.querySelectorAll('h1,h2,h3,p,a,b,dd,button')].filter(e => e.scrollWidth > e.clientWidth + 1"
                    " && getComputedStyle(e).display != 'inline').map(e => e.textContent)"
                ), (width, page)
        browser.close()


def test_the_choices_of_the_privacy_settings_work(monkeypatch):
    """Said yes on the home page, seen and taken back on the privacy settings page: the home page follows."""
    from test_demo_seed import free_port

    from dpdp_guard import demo

    monkeypatch.setenv("DPDP_DEMO_SITE", "1")
    port = free_port()
    server = demo._serve_demo_site(port)
    url, asked = f"http://127.0.0.1:{port}/demo-site/after/", []
    try:
        with sync_playwright() as p:
            tab = p.chromium.launch().new_page()
            tab.route("**/analytics.js", lambda r: (asked.append(1), r.fulfill(body="")))
            tab.goto(url)
            tab.click("#accept")
            tab.wait_for_timeout(200)
            assert asked == [1]
            tab.goto(url + "privacy.html")
            tab.click("text=/privacy-settings")
            analytics, news = tab.locator("#analytics"), tab.locator("#recommendations")
            assert analytics.is_checked() and not news.is_checked()
            news.check()
            tab.click("text=Save my choices")
            assert "Saved" in tab.inner_text("[role=status]")
            tab.reload()
            assert analytics.is_checked() and news.is_checked()
            tab.click("text=Withdraw all consent")
            assert (
                not analytics.is_checked() and not news.is_checked() and "withdrawn" in tab.inner_text("[role=status]")
            )
            tab.goto(url)
            tab.wait_for_timeout(200)
            assert asked == [1] and tab.locator("#cookie-banner").count() == 0
    finally:
        server.should_exit = True


def test_the_language_of_the_notice_is_read_from_its_page(env, monkeypatch):
    """The link of version 2 is the privacy page of the demo website. Opening it says in which language people read it."""
    from test_demo_seed import free_port

    from dpdp_guard import demo, demo_company, notices, policy

    monkeypatch.setenv("DPDP_DEMO_SITE", "1")
    port = free_port()
    monkeypatch.setenv("DPDP_DEMO_PORT", str(port))
    lacks = lambda: [  # noqa: E731
        n for x in policy.checks(env[2].policy_get()) if x["rule_id"] == "POL-008" for e in x["evidence"]
        for n in getattr(e, "names", [])
    ]  # fmt: skip
    server = demo._serve_demo_site(port)
    try:
        demo_company.load_register("asha", link=demo.notice_link())
    finally:
        server.should_exit = True
    new = next(n for n in notices.every() if n["version"] == "Version 2")
    assert new["found"]["from"] == "link" and "English" in new["found"]["languages"]
    assert new["link"].endswith("/demo-site/after/privacy.html") and new["file_name"]
    assert all(p["state"] == "found" for p in new["found"]["points"].values())
    assert "English or a Schedule 8 language" not in lacks()


def test_a_notice_page_that_does_not_open_leaves_the_text_of_the_file(env, monkeypatch):
    from dpdp_guard import demo_company, notices

    monkeypatch.setattr(notices, "read_link", lambda url: {"state": "failed", "why": "x", "at": 0, "from": "link"})
    demo_company.load_register("asha", link="https://school.example/privacy")
    new = next(n for n in notices.every() if n["version"] == "Version 2")
    assert new["found"]["from"] == "file" and new["found"]["state"] == "done"
