"""Pictures of public pages: taken by the scan, with every personal value masked before the picture (local site only)."""

import json

import pytest
from test_website_browser import FIX, local  # noqa: F401

from dpdp_guard.scanners.website import PREPARE_PICTURE_JS, scan_website

pytestmark = pytest.mark.slow  # browser test

PAGE = """<!doctype html><html lang="en"><head><title>Privacy notice</title></head><body>
<div id="bar" style="position:fixed;bottom:0">Call +91 98450 12345</div>
<h1>Privacy notice</h1><p>Write to asha.rao@acme.example or call 9845012345. PAN ABCPK1234F. Founded in 2019, order 12345.</p>
<p>Aadhaar 4987 5632 1010.</p>
<form><input name="email" value="ravi@acme.example" placeholder="like meera@acme.example">
<textarea>My number is 9845012345</textarea><input type="checkbox" checked></form></body></html>"""


def test_every_value_is_masked_before_a_picture(tmp_path):
    from playwright.sync_api import sync_playwright

    from dpdp_guard.scanners.website import _launch

    with sync_playwright() as p:
        b = _launch(p)
        page = b.new_page()
        page.set_content(PAGE)
        page.evaluate(PREPARE_PICTURE_JS, False)
        text = page.inner_text("body") + page.input_value("[name=email]") + page.input_value("textarea")
        text += page.get_attribute("[name=email]", "placeholder") + page.text_content("#bar")
        hidden = page.evaluate("getComputedStyle(document.getElementById('bar')).visibility")
        ticked = page.is_checked("[type=checkbox]")
        b.close()
    for value in ("asha", "ravi", "meera", "98450", "12345 ", "ABCPK1234F", "4987", "5632", "My number"):
        assert value not in text, value
    assert "a…@acme.example" in text and "2019" in text and "12345" in text  # still readable; short numbers stay
    assert hidden == "hidden" and ticked  # bars do not cover the passage; a pre-ticked box is the evidence


def test_a_scan_takes_pictures_and_keeps_them_out_of_its_result(local):  # noqa: F811
    s = local(FIX / "good")
    got = []
    res = scan_website(s.url, picture=got.append)
    keys = [g["key"] for g in got]
    assert "home" in keys and "top" in keys and "rights" in keys and len(keys) == len(set(keys)) <= 9
    assert all(g["jpeg"].startswith(b"\xff\xd8") and 0 < len(g["jpeg"]) <= 300_000 for g in got)
    assert all(g["page"].startswith(s.url.rstrip("/")) for g in got)
    assert "jpeg" not in json.dumps(res, default=str).lower()
    assert not s.posts  # nothing was typed or sent


def test_pictures_never_change_a_result(local):  # noqa: F811
    s = local(FIX / "good")
    outcomes = lambda r: {k: v["summary"]["outcome"] for k, v in r["website"]["rules"].items()}
    assert outcomes(scan_website(s.url)) == outcomes(scan_website(s.url, picture=lambda p: None))
