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
