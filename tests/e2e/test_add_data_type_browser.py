""" "Not in the list? Add a data type" in a real browser, on a phone: the search, the steps, the start page and the removal."""

import pytest
from test_other_answer_browser import fits, phone, site  # noqa: F401  (the same small site and the same phone)

pytestmark = pytest.mark.slow  # needs a browser


def test_record_a_new_type_and_remove_it(site, phone):  # noqa: F811
    url, storage = site
    page, errors = phone(), []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url + "/records/register/entries")
    page.click(".reg-actions [data-open=p-new]")
    box = page.locator("#p-new")
    find, options = box.locator("[data-find]"), box.locator("select[name=category] option")
    for word, name in (("employee number", "Identifier you issue"), ("mobile", "Phone number")):
        find.fill(word)
        assert name in options.first.inner_text()
    find.fill("Loan reference")
    assert not options.count() and box.locator("[data-none]").is_visible()
    box.locator("label.nw").click()
    assert box.locator("[name=type_name]").input_value() == "Loan reference"  # what was typed goes on
    assert not box.locator("[name=type_pattern]").is_visible() and fits(page)
    box.locator("[data-wz-next]").click()
    box.locator("[data-wz-next]").click()  # with "No" the purpose is needed
    assert box.locator("[name=purpose]").is_visible()
    box.locator("[name=purpose]").fill("Repayments")
    box.locator("[name=basis]").select_option("Consent (s.6)")
    box.locator("[data-wz-next]").click()
    box.locator("[name=retention]").fill("5 years")
    box.locator("[data-wz-next]").click()
    box.locator("[data-wz-done]").click()
    page.wait_for_selector("#own-types tbody tr")
    assert "Not searched by scans" in page.locator("#declared tbody").inner_text() and fits(page)

    page.locator("#own-types button.danger").click()
    gone = page.locator("dialog[open]")
    assert "Its entry in the register is removed too." in gone.inner_text() and "Repayments" in gone.inner_text()
    page.keyboard.press("Escape")
    assert "Remove" in page.evaluate("document.activeElement.textContent") and storage.custom_types()
    page.locator("#own-types button.danger").click()
    gone.locator("[name=keep]").check()
    gone.locator(".btn-danger").click()
    page.wait_for_selector("text=None yet.")
    assert [r["purpose"] for r in storage.register_rows()] == ["Repayments"] and not storage.custom_types()
    assert not errors


def test_from_the_start_page_only_the_type(site, phone):  # noqa: F811
    url, storage = site
    page = phone()
    page.goto(url + "/systems/new")
    page.locator("#more > summary").click()
    page.locator("a:visible, summary:visible").filter(has_text="built-in data types").first.click()
    page.locator("a:visible", has_text="Not in the list? Add a data type").first.click()
    box = page.locator("#p-new")
    box.locator("[name=type_words]").wait_for()  # the search is on, so its fields are open
    assert page.evaluate("document.activeElement.name") == "type_name"
    box.locator("[name=type_name]").fill("Loan reference")
    box.locator("[name=type_words]").fill("loan_ref")
    box.locator("[data-wz-next]").click()
    assert box.locator("[data-wz-next]").inner_text() == "Add data type"
    box.locator("[data-wz-next]").click()
    page.wait_for_selector("text=Not recorded yet")
    assert storage.custom_types()[0]["words"] == ["loan_ref"] and not storage.register_rows() and fits(page)
