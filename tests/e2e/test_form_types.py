"""Part G in a real browser: form fields become types from the shared list, and no label or value is kept."""

import pytest
from playwright.sync_api import sync_playwright

from dpdp_guard import rulepack
from dpdp_guard.scanners.website import FORMS_JS, Collector, _launch

# needs a browser: runs in the full suite, not in the fast one
pytestmark = pytest.mark.slow

PAGE = """<form action="/apply"><label for="a:1">Aadhaar number</label><input id="a:1" name="f1" value="SECRET-VALUE">
<label>Gender <select name="g"><option>Prefer not to say</option></select></label>
<input name="acct_no" placeholder="Account number"><input name="mail" autocomplete="email">
<label>Loan reference <input name="loan_ref"></label><input type="hidden" name="pan_number" value="x">
<input type="submit" value="Send"></form><form><input name="q" aria-label="Search courses"></form>"""
OWN = [{"key": "CUSTOM_LOAN", "name": "Loan reference", "words": ["loan_ref"], "pattern": ""}]


def test_form_fields_become_shared_types():
    col = Collector("https://example.com/", {"own_types": OWN})
    with sync_playwright() as p:
        b = _launch(p)
        page = b.new_page()
        page.set_content(PAGE)
        forms = page.evaluate(FORMS_JS, rulepack.load()["website_v1"]["field_categories"])
        b.close()
    assert "SECRET-VALUE" not in str(forms)
    types = [sorted({t for x in f["asks"] if (t := col._asks_for(x))}) for f in forms]
    assert types == [["AADHAAR", "BANK", "CUSTOM_LOAN", "EMAIL", "GENDER"], []]
