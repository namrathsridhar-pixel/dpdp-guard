"""Identifier detection (Presidio + phonenumbers) and masking."""

import logging

import pytest

from dpdp_guard import validators
from dpdp_guard.masking import mask_text, mask_value
from dpdp_guard.validators import find_identifiers


def cats(text, **kw):
    return dict(find_identifiers(text, **kw))


def test_aadhaar_checksum():
    assert cats('aadhaar = "4987 5632 1010"')["AADHAAR"] == "4987 5632 1010"
    assert "AADHAAR" not in cats('x = "4987 5632 1011"')  # bad Verhoeff checksum
    assert "AADHAAR" not in cats('x = "1987 5632 1010"')  # cannot start with 0/1


def test_pan():
    assert cats('pan = "ABCPE1234F"')["PAN"] == "ABCPE1234F"
    assert "PAN" not in cats('code = "ABCXE1234F"')  # invalid holder type
    assert "PAN" not in cats('code = "ABCPE12345"')


def test_card_and_mobile():
    assert "CARD" in cats("card 4111 1111 1111 1111")
    assert "CARD" not in cats("card 4111 1111 1111 1112")  # bad Luhn
    assert cats("call +91 98765 43210")["PHONE"] == "+91 98765 43210"
    assert "PHONE" not in cats("id 5876543210")
    assert "PHONE" not in cats("tel 080-2345 6789")  # landline is not reported


def test_new_indian_ids_need_context():
    assert "PASSPORT" in cats('passport_no = "A1234567"')
    assert "PASSPORT" not in cats('code = "A1234567"')
    assert "VOTER_ID" in cats('epic = "ABC1234567"')
    assert "GSTIN" not in cats("gst 27AAPFU0939F1ZV")  # business ID: masked only
    assert "GSTIN" in cats("gst 27AAPFU0939F1ZV", include_mask_only=True)


def test_plain_code_has_no_identifiers():
    for line in [
        "const PANEL_HEIGHT = 1234",
        'logger.info("user %s", user.id)',
        "print(123456789012)",
        'version = "2026-12-17"',
    ]:
        assert not cats(line, include_mask_only=True), line


def test_masking():
    assert mask_value("4987 5632 1010") == "XXXXXXXX1010"
    out = mask_text("send to a.b@example.com, aadhaar 4987 5632 1010, gst 27AAPFU0939F1ZV")
    assert "example.com" not in out and "4987 5632" not in out and "27AAPFU0939" not in out


def test_the_recogniser_writes_no_word_of_the_text_to_the_log(caplog):
    """Its library writes the words around a match to its own log: they are values of the scanned data."""
    with caplog.at_level(logging.DEBUG):
        assert "PAN" in cats("Asha Verma from Nagpur, pan card ABCPE1234F, bank account 123456789012")
    assert not [w for w in ("Asha", "asha", "Nagpur", "nagpur", "ABCPE1234F", "123456789012") if w in caplog.text]


@pytest.mark.parametrize("signs", ["=", "[", "[]", "._", "=-*"])
def test_a_long_row_of_signs_does_not_hold_up_a_scan(signs):
    """One line with a phone number and 5,000 "=" took five seconds, and 60,000 took a quarter of an hour."""
    import time

    row = signs * (60_000 // len(signs))
    line = f"call 9812345678 {row} mail asha@acme.in"
    start = time.monotonic()
    found = [(cat, line[s:e]) for cat, _, s, e in validators.detect(line)]
    assert time.monotonic() - start < 10
    assert sorted(found) == [("EMAIL", "asha@acme.in"), ("PHONE", "9812345678")]  # found at their own places


def test_signs_around_a_number_change_nothing():
    for signs in ("=" * 70, "[" * 63, "*" * 64 + " ", "-" * 200):
        line = f"{signs}ABCPE1234F{signs}"
        assert [(c, line[s:e]) for c, _, s, e in validators.detect(line)] == [
            (c, raw) for c, raw, *_ in validators.detect(signs[:20] + "ABCPE1234F" + signs[-20:])
        ], signs[:5]
