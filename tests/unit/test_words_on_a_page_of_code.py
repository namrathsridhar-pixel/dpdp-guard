"""Words that people read on a page are no names of fields: an "email address" is an email and no postal address."""

import pytest

from dpdp_guard import report, result


def types(tmp_path, text, name="a.jsx"):
    (tmp_path / name).write_text(text, encoding="utf-8")
    r = report.run_scan(repo_url=str(tmp_path), mode="standard", allow_local=True)
    return {p["category"] for p in r["inventory"]["repo"]["pii_fields"]}


@pytest.mark.parametrize(
    "said, want",
    [
        ("We use your email address to enrol you.", {"EMAIL"}),
        ("Your e-mail address", {"EMAIL"}),
        ("Two email addresses", {"EMAIL"}),
        ("We keep your IP address for a year", {"DEVICE_ID"}),
        ("Your home address", {"ADDRESS"}),
        ("Your email, address and city", {"EMAIL", "ADDRESS"}),
    ],
)
def test_the_word_address_on_a_page(tmp_path, said, want):
    assert types(tmp_path, f"export const P = () => <p>{said}</p>;\n") == want


def test_a_field_with_the_name_address_still_counts(tmp_path):
    assert types(tmp_path, "class L:\n    email = Column(String)\n    address = Column(String)\n", "m.py") == {
        "EMAIL",
        "ADDRESS",
    }


@pytest.mark.parametrize("n, want", [(1, "/a"), (2, "/a and 1 more page"), (3, "/a and 2 more pages")])
def test_one_more_page(n, want):
    assert result.and_more(["/a", "/b", "/c"][:n]) == want
