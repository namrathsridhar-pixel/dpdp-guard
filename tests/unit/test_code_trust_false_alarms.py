"""Stage A1, row 7, code half (specs/14-trustworthy-checks.md): numbers that only look like identifiers never fail.

About one random 12-digit number in ten passes the Aadhaar checksum, so a number needs a word nearby that says what
it is; cloud account numbers, published test cards, company PANs and the organisation's own contact lines are not a
person's data. Real identifiers must still fail. Made-up values only (specs/probes/code2.py.txt #fa_*)."""

import random

import pytest
from code_trust_helpers import outcome, scan

from dpdp_guard.validators import luhn_ok, verhoeff_ok

RNG = random.Random(11)
APP = "email = 1; aadhaar_number = 2\n"


def aad(first="7"):
    while True:
        s = first + "".join(RNG.choice("0123456789") for _ in range(11))
        if verhoeff_ok(s) and len(set(s)) > 4:
            return s


SPACED = aad()


def card():
    while True:
        s = "4" + "".join(RNG.choice("0123456789") for _ in range(15))
        if luhn_ok(s) and len(set(s)) > 5:
            return s


def phone():
    return RNG.choice("6789") + "".join(RNG.choice("0123456789") for _ in range(9))


@pytest.mark.parametrize(
    "files",
    [
        {"m.tf": f'role = "arn:aws:iam::{aad("4")}:role/deploy"\n'},
        {"m.tf": f'topic = "arn:aws:sns:ap-south-1:{aad("5")}:alerts"\n'},
        {"c.py": 'SELLER_TAX_ID = "AAKCS4821L"\n'},
        {"c.py": 'FIRM_PAN = "AABFR1234K"\n'},
        {"c.py": 'SUPPORT_LINE = "+91 98204 61735"\n'},
        {"c.py": f'HELPLINE = "+91 {phone()}"\nTOLL_FREE = "+91 {phone()}"\n'},
        {"c.js": 'const hint = "Test mode: use 4242 4242 4242 4242";\n'},
        {"c.js": "const card = '5555555555554444'; // sandbox\n"},
        {"c.py": f'LAST_TXN = "{aad("5")}"\n'},
        {"c.py": f'ORDER_REF = "{aad("3")}"\n'},
    ],
)
def test_numbers_that_are_not_a_persons_data_never_fail(files):
    r = scan(files, base={"main_mod.py": APP})
    assert outcome(r, "CODE-SEC-001") != "Failed", r["checks"]["CODE-SEC-001"]


@pytest.mark.parametrize(
    "files",
    [
        {"c.py": f'CUSTOMER_AADHAAR = "{aad()}"\n'},
        {"c.py": f'aadhaar_no = "{SPACED[:4]} {SPACED[4:8]} {SPACED[8:]}"\n'},
        {"c.py": 'pan_number = "ABCPE1234F"\n'},
        {"c.ts": f"export const customerContact = {{ mobile: '+91 {phone()}' }};\n"},
        {"c.py": f'card_number = "{card()}"\n'},
        {"data/kyc.csv": "id,aadhaar\n" + "\n".join(f"{i},{aad()}" for i in range(5))},
    ],
)
def test_real_identifiers_still_fail(files):
    r = scan(files, base={"main_mod.py": APP})
    assert outcome(r, "CODE-SEC-001") == "Failed", r["checks"]["CODE-SEC-001"]


def test_an_aadhaar_like_number_without_a_word_needs_review_not_failed():
    r = scan({"c.py": f'x = "{aad()}"\n'}, base={"main_mod.py": APP})
    assert outcome(r, "CODE-SEC-001") == "Needs Review", r["checks"]["CODE-SEC-001"]
    f = [x for x in r["findings"] if x["rule_id"] == "CODE-SEC-001"]
    assert f and "word" in f[0]["evidence"]["reason"]


def test_a_bare_ten_digit_number_needs_review_not_failed():
    r = scan({"c.py": f'x = "{phone()}"\n'}, base={"main_mod.py": APP})
    assert outcome(r, "CODE-SEC-001") in ("Needs Review", "Passed"), r["checks"]["CODE-SEC-001"]


@pytest.mark.parametrize(
    "line,expected",
    [
        ("export const patientContact = { mobile: '+91 67832 41905' };", "Needs Review"),
        ("export const patientContact = { mobile: '+91 98204 61735' };", "Failed"),
        ("export const supportHelpline = { mobile: '+91 67832 41905' };", "Passed"),
        ("export const orderRef = '+91 67832 41905';", "Passed"),
    ],
)
def test_a_number_outside_the_mobile_ranges_is_asked_about(line, expected):
    assert outcome(scan({"src/a.ts": line + "\n"}), "CODE-SEC-001") == expected
