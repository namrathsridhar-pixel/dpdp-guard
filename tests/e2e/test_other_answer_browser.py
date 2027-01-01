""" "Other, please explain" in a real browser: on a phone, with the keyboard only, and without JavaScript."""

import importlib

import pytest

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


def test_a_question_without_javascript(site, phone):
    url, storage = site
    page = phone(js=False)
    page.goto(url + "/policy?step=rights")
    box = page.locator("textarea[name=access_other]")
    assert not box.is_visible()
    page.locator("#q-access label.o").click()
    assert box.is_visible()
    box.fill(SAYS)
    page.get_by_role("button", name="Save and continue").click()
    assert storage.policy_get()["rights"]["access_other"] == SAYS
    page.goto(url + "/policy?step=rights")
    assert box.is_visible() and box.input_value() == SAYS


def test_a_question_with_the_keyboard_on_a_phone(site, phone):
    url, storage = site
    page = phone()
    for step in ("organisation", "rights", "processors", "purposes", "review"):
        page.goto(f"{url}/records/policies?step={step}")
        assert fits(page), step
    page.goto(url + "/policy?step=rights")
    page.focus("#q-access input[value=Yes]")
    for _ in range(3):
        page.keyboard.press("ArrowRight")  # Yes, No, Not sure, Other
    page.keyboard.press("Tab")
    page.keyboard.type("yes")
    assert page.locator("#q-access .own [data-n]").inner_text() == "3 of 300 characters"
    page.get_by_role("button", name="Save and continue").click()
    page.wait_for_selector("[role=alert]")
    assert page.evaluate("document.activeElement.name") == "access_other"  # the place to correct
    page.get_by_role("button", name="Choose Yes").click()
    page.wait_for_selector("[role=alert]", state="detached")
    assert storage.policy_get()["rights"]["access"] == "Yes"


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


@pytest.mark.parametrize("path, tab", [("/systems/new", t) for t in ("website", "repo", "database", "files")] + [("/policy?step=rights", ""), ("/register", ""), ("/systems", ""), ("/issues", "")])  # fmt: skip
def test_no_page_scrolls_sideways_on_a_phone_with_wide_letters(site, phone, path, tab):
    url, _storage = site
    page = phone()
    page.goto(url + path)
    page.add_style_tag(content=WIDE)
    if tab:
        page.locator(f"label:has(input[name=mode][value={tab}])").click()
    page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
    assert fits(page), page.evaluate("document.documentElement.scrollWidth")
