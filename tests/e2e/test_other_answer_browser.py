""" "Other, please explain" in a real browser: on a phone, with the keyboard only, and without JavaScript."""

import importlib

import pytest

from dpdp_guard import topics

pytestmark = pytest.mark.slow  # needs a browser
SAYS = "only the support team does this"
BASIS = "contract with the customer"


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from test_demo_seed import free_port

    from dpdp_guard import demo

    port = free_port()
    server = demo._serve_demo_site(port)
    yield f"http://127.0.0.1:{port}", storage
    server.should_exit = True


@pytest.fixture
def phone():
    """phone(js) opens a page 390 px wide."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch()

        def open_(js=True):
            page = b.new_context(viewport={"width": 390, "height": 844}, java_script_enabled=js).new_page()
            page.set_default_timeout(15000)
            return page

        yield open_
        b.close()


def fits(page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_a_topic_without_javascript(site, phone):
    url, storage = site
    page = phone(js=False)
    page.goto(url + "/records/policies")
    page.get_by_role("link", name="Requests and complaints").click()
    page.locator("#q-ways label", has_text="By hand").first.click()
    page.locator("input[name=see-who]").fill(SAYS)
    page.get_by_role("button", name="Save").click()
    assert storage.policy_get()["rights"]["access"] == "Yes"
    page.goto(url + "/records/policies?topic=requests")
    assert page.locator("input[name=see-who]").input_value() == SAYS


def test_a_topic_with_the_keyboard_on_a_phone(site, phone):
    url, storage = site
    page = phone()
    for topic in topics.TOPIC:
        page.goto(f"{url}/records/policies?topic={topic}")
        for more in page.locator("details summary").all():
            more.click()
        assert fits(page), topic
    page.goto(url + "/records/policies?topic=requests")
    who = page.locator("input[name=see-who]")
    assert not who.is_visible()  # "who" is asked only when somebody does it by hand
    page.focus("#q-ways input[name=see][value=product]")
    page.keyboard.press("ArrowRight")
    assert who.is_visible()
    page.keyboard.press("Tab")
    page.keyboard.type(SAYS)
    page.focus("input[name=reply_days]")
    page.keyboard.type("two weeks")
    page.keyboard.press("Enter")
    page.wait_for_selector("[role=alert]")
    assert who.input_value() == SAYS and page.locator("[aria-invalid=true]").get_attribute("name") == "reply_days"
    page.fill("input[name=reply_days]", "14")
    page.keyboard.press("Enter")
    page.wait_for_selector("[role=status]")
    saved = storage.policy_get()
    assert saved["rights"]["access"] == "Yes" and saved["contacts"]["response_days"] == 14


def test_not_yet_and_a_date_take_each_other_away(site, phone):
    url, _ = site
    page = phone()
    page.goto(url + "/records/policies?topic=security")
    day, not_yet = page.locator("[name=access_checked]"), page.locator("[name=access_checked-pick]")
    day.fill("2026-12-01")
    not_yet.check()
    assert day.input_value() == ""
    day.fill("2026-12-02")
    day.blur()
    assert not not_yet.is_checked()


def test_the_legal_basis_in_the_dialog(site, phone):
    url, storage = site
    page = phone()
    page.goto(url + "/records/register/entries")
    page.locator(".reg-actions [data-open=p-new]").click()
    d = page.locator("#p-new")
    d.locator("select[name=category]").select_option("EMAIL")
    d.locator("input[name=collected_at]").press("Enter")  # goes to the next step, it does not send the form
    d.locator("input[name=purpose]").fill("Order updates")
    note = d.locator("textarea[name=basis_note]")
    assert not note.is_visible()
    d.locator("select[name=basis]").select_option("other")
    note.fill("consent")
    d.get_by_role("button", name="Next").click()
    d.locator("input[name=retention]").fill("3 years")
    d.get_by_role("button", name="Next").click()
    d.get_by_role("button", name="Add to register").click()
    page.wait_for_selector("#p-new[open] [role=alert]")
    assert note.is_visible() and note.input_value() == "consent" and "Did you mean Consent (s.6)?" in d.inner_text()
    note.fill(BASIS)
    for _ in range(2):
        d.get_by_role("button", name="Next").click()
    d.get_by_role("button", name="Add to register").click()
    page.wait_for_selector("#todo")
    (row,) = storage.register_rows()
    assert (row["basis"], row["basis_note"], row["retention"]) == ("", BASIS, "3 years") and fits(page)

    storage.register_save({**row, "purpose": "Newsletters"}, "somebody", rid=row["id"])
    page.locator("#todo button").first.click()
    d = page.locator("dialog[open]")
    d.locator("input[name=purpose]").fill("Invoices")
    d.get_by_role("button", name="Save changes").last.click()
    page.wait_for_selector("#exists")
    assert page.locator("#exists h2").bounding_box()["y"] < 844  # seen without scrolling
    assert storage.register_rows()[0]["purpose"] == "Newsletters" and "Newsletters" in page.inner_text("#exists")


# other computers have wider fonts
WIDE = "* { font-family: 'DejaVu Sans' !important; letter-spacing: .09em !important }"


@pytest.mark.parametrize("path, tab", [("/systems/new", t) for t in ("website", "repo", "database", "files")] + [("/records/policies?topic=requests", ""), ("/register", ""), ("/systems", ""), ("/issues", "")])  # fmt: skip
def test_no_page_scrolls_sideways_on_a_phone_with_wide_letters(site, phone, path, tab):
    url, _storage = site
    page = phone()
    page.goto(url + path)
    page.add_style_tag(content=WIDE)
    if tab:
        page.locator(f"label:has(input[name=mode][value={tab}])").click()
    page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
    assert fits(page), page.evaluate("document.documentElement.scrollWidth")
