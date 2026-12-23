"""Local Chromium checks. No submission, no public domain resolution."""

import pytest
from playwright.sync_api import sync_playwright

from dpdp_guard import rulepack
from dpdp_guard.scanners import website, website_rules

# needs a browser: runs in the full suite, not in the fast one
pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def page():
    with sync_playwright() as p:
        no_network = "--no-proxy-server||--host-resolver-rules=MAP * ~NOTFOUND"
        with pytest.MonkeyPatch.context() as env:
            env.setenv("DPDP_CHROMIUM_ARGS", no_network)
            browser = website._launch(p)  # the same browser the scans use
        try:
            yield browser.new_page()
        finally:
            browser.close()


def forms(page, html):
    page.set_content(html)
    return page.evaluate(website.FORMS_JS, rulepack.load()["website_v1"]["field_categories"])


@pytest.mark.parametrize("container", ["div", "section", "main"])
def test_noform(page, container):
    grouped = forms(
        page,
        f"<{container}><input type=email name=email><label><input type=checkbox checked>I consent to marketing</label></{container}>",
    )
    assert [x["category"] for f in grouped for x in f["fields"]] == ["email"]
    assert [x["checked"] for f in grouped for x in f["checkboxes"]] == [True]


@pytest.mark.parametrize(
    "yes,no,word", [("Yes", "No", "Receive marketing?"), ("हाँ", "नहीं", "विपणन संदेश"), ("ಹೌದು", "ಇಲ್ಲ", "ಮಾರ್ಕೆಟಿಂಗ್")]
)
@pytest.mark.parametrize("allow", [True, False])
def test_radio_default_direction(page, yes, no, word, allow):
    choices = f"<label><input type=radio name=m {'checked' if allow else ''}>{yes}</label><label><input type=radio name=m {'' if allow else 'checked'}>{no}</label>"
    grouped = forms(page, f"<form><input type=email><p>{word}</p>{choices}</form>")
    ev = website_rules._Eval(
        {
            "start": {"url": "https://acme.example/"},
            "pages": [{"url": "https://acme.example/", "ok": True, "forms": grouped}],
        }
    )
    ev.con003()
    assert website_rules.summarise(ev.out["WEB-CON-003"])["outcome"] == ("Failed" if allow else "Passed")


@pytest.mark.parametrize(
    "label,required",
    [
        ("Non-essential cookies", False),
        ("Non essential", False),
        ("Not necessary", False),
        ("Strictly necessary", True),
        ("Essential", True),
    ],
)
def test_nonessential_switches(page, label, required):
    page.set_content(f"<div role=dialog><label><input type=checkbox checked>{label}</label></div>")
    item = page.evaluate(website.PANEL_JS, [["essential", "necessary"], False])[0]
    assert item["necessary"] is required


def test_field_outside_existing_form(page):
    grouped = forms(page, "<form><input name=email></form><input name=mobile>")
    assert sorted(x["category"] for f in grouped for x in f["fields"]) == ["email", "phone"]


@pytest.mark.parametrize("tag", ["main", "div"])
def test_script_destinations_are_unverified(page, tag):
    grouped = forms(page, f"<{tag}><input name=email></{tag}>")
    assert len(grouped) == 1 and not grouped[0]["action"]


@pytest.mark.parametrize("text", ["सभी अस्वीकार करें", "ಎಲ್ಲವನ್ನೂ ತಿರಸ್ಕರಿಸಿ", "அனைத்தையும் நிராகரி"])
def test_local_refusal_controls(text):
    assert text in rulepack.load()["website_v1"]["reject_labels"]


@pytest.mark.parametrize(
    "script,label", [(website.CLICK_IN_BANNER_JS, "reject"), (website.CLICK_BUTTON_JS, "save")], ids=["banner", "save"]
)
@pytest.mark.parametrize(
    "button",
    ["<button>{}</button>", '<input type="submit" value="{}">', '<button form="order" type="submit">{}</button>'],
)
def test_form_submission_never_clicked(page, script, label, button):
    page.set_content(
        '<form id="order" role="dialog" data-dpdp-banner onsubmit="event.preventDefault(); this.dataset.sent=1">'
        + button.format(label)
        + "</form>"
    )
    answer = page.evaluate(script, label)
    assert answer != "clicked"
    assert not page.locator("form").get_attribute("data-sent")


def test_preferences_cannot_toggle_other_forms(page):
    page.set_content(
        "<form><label><input type=checkbox checked>Marketing</label></form><div role=dialog><label><input type=checkbox checked>Analytics</label></div>"
    )
    items = page.evaluate(website.PANEL_JS, [["essential"], True])
    assert page.locator("form input").is_checked()
    assert len(items) == 1 and not page.locator("div input").is_checked()
