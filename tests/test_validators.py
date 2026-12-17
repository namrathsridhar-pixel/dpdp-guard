from dpdp_guard.validators import find_identifiers, is_aadhaar, is_card, is_indian_mobile, is_pan, verhoeff_valid
from dpdp_guard.masking import mask_text, mask_value


def test_verhoeff():
    assert verhoeff_valid("498756321010")
    assert not verhoeff_valid("498756321011")


def test_aadhaar():
    assert is_aadhaar("4987 5632 1010")
    assert not is_aadhaar("1987 5632 1010")  # cannot start with 0/1
    assert not is_aadhaar("4987 5632 1011")  # bad checksum


def test_pan():
    assert is_pan("ABCPE1234F")
    assert not is_pan("ABCXE1234F")  # invalid holder type
    assert not is_pan("ABCPE12345")


def test_card_and_mobile():
    assert is_card("4111 1111 1111 1111")
    assert not is_card("4111 1111 1111 1112")
    assert is_indian_mobile("+91 98765 43210")
    assert not is_indian_mobile("5876543210")


def test_masking():
    assert mask_value("4987 5632 1010") == "XXXXXXXX1010"
    out = mask_text('aadhaar = "4987 5632 1010" email a.b@x.in')
    assert "4987" not in out and "a.b@x.in" not in out
    assert dict(find_identifiers("PAN ABCPE1234F"))["PAN"] == "ABCPE1234F"
