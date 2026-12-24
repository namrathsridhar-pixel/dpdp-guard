"""Ordinary pages that the website scan read wrongly: banners that are drawn late, in a shadow root or without a fixed place,
notices with other names or addresses, pages that hold no notice yet, and forms that ask for a thing. Local Chromium."""

import pytest
from playwright.sync_api import sync_playwright

from dpdp_guard import rulepack
from dpdp_guard.scanners import website

pytestmark = pytest.mark.slow
CFG, CFG1 = rulepack.load()["website"], rulepack.load()["website_v1"]
TEXT = "<p>We use cookies for analytics with your consent.</p>"
BUTTONS = "<button>Reject all</button> <button>Accept all</button>"


@pytest.fixture(scope="module")
def page():
    with sync_playwright() as p:
        with pytest.MonkeyPatch.context() as env:
            env.setenv("DPDP_CHROMIUM_ARGS", "--no-proxy-server||--host-resolver-rules=MAP * ~NOTFOUND")
            browser = website._launch(p)
        try:
            yield browser.new_page()
        finally:
            browser.close()


def banner(page, html):
    page.set_content(html)
    return page.evaluate(website.BANNER_JS, [CFG["consent_banner"], [*CFG1["accept_labels"], *CFG1["reject_labels"]]])


@pytest.mark.parametrize(
    "html",
    [
        f"<h1>Shop</h1><div class=topbar>{TEXT}{BUTTONS}</div>",
        f"<h1>Shop</h1><div style='position:absolute;bottom:0'>{TEXT}{BUTTONS}</div>",
        f"<div style='position:fixed;bottom:0;height:300px;overflow:auto'>{TEXT}{BUTTONS}{'<p>Vendor, measures advertising.</p>' * 200}</div>",
        "<div style='position:fixed;bottom:0'><p>మేము కుకీలను ఉపయోగిస్తాము.</p><button>తిరస్కరించు</button><button>అంగీకరించు</button></div>",
        "<div role=dialog><p>We value your privacy. We and our partners store information on your device.</p><button>Decline</button></div>",
    ],
    ids=["bar in the page", "absolute", "long list of partners", "Telugu", "without the word cookie"],
)
def test_a_banner_is_seen(page, html):
    assert banner(page, html)["buttons"]


def test_a_banner_in_a_shadow_root_is_seen_and_can_be_refused(page):
    found = banner(
        page,
        f"""<div id=host></div><script>const s = document.getElementById('host').attachShadow({{mode: 'open'}});
        s.innerHTML = `<div style="position:fixed;bottom:0">{TEXT}{BUTTONS}</div>`;
        s.querySelector('button').onclick = () => {{ document.title = 'refused' }};</script>""",
    )
    assert found["buttons"] == ["reject all", "accept all"]
    assert page.evaluate(website.CLICK_IN_BANNER_JS, "reject all") == "clicked" and page.title() == "refused"


@pytest.mark.parametrize(
    "html",
    [
        "<footer>We use cookies. <a href=/c>Cookie settings</a></footer>",
        f"<main><h1>How we use cookies</h1>{'<p>We use cookies to remember your cart and to count visits.</p>' * 40}<button>Subscribe</button></main>",
        f"<div style='position:fixed;bottom:0;opacity:0'>{TEXT}{BUTTONS}</div>",
    ],
    ids=["footer", "article about cookies", "faded out"],
)
def test_what_is_no_banner(page, html):
    assert not (banner(page, html) or {}).get("buttons")


def fields(page, html):
    page.set_content(html)
    return [f["category"] for g in page.evaluate(website.FORMS_JS, CFG1["field_categories"]) for f in g["fields"]]


@pytest.mark.parametrize(
    "html",
    [
        "<form action=/search><input type=search name=q placeholder='Search by product name or city'></form>",
        "<input name=q placeholder='Name of a product'>",
        "<form action=/find method=post><label>Hotel <input name=hotel></label><label>Seating capacity <input name=capacity></label></form>",
    ],
)
def test_a_form_that_asks_for_a_thing(page, html):
    assert fields(page, html) == []


@pytest.mark.parametrize(
    "html,kinds",
    [
        ("<form method=post><input name=customeremail></form>", ["email"]),
        ("<form method=post><input name=tel_no><input name=city></form>", ["phone", "address"]),
        ("<form action=/subscribe><input name=email></form>", ["email"]),
        ("<form action=/search><input name=q><input name=mobile></form>", ["phone"]),
    ],
)
def test_a_form_that_asks_for_a_person_is_still_read(page, html, kinds):
    assert fields(page, html) == kinds


def test_a_field_named_method_does_not_stop_the_scan(page):
    page.set_content("<form method=post><select name=method><option>x</select><input name=email></form>")
    forms = page.evaluate(website.FORMS_JS, CFG1["field_categories"])
    assert forms[0]["method"] == "post" and forms[0]["fields"]


def test_a_link_in_a_drawing_is_read_as_text(page):
    page.set_content("<svg><a href='/contact'><circle r=4 /></a></svg><a href='/privacy'>Privacy</a>")
    assert all(isinstance(x["href"], str) for x in page.evaluate(website.LINKS_JS))
