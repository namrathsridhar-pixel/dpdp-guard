"""Part I: what the product says it detects is what the scanner does, on the page and in the documentation."""

from pathlib import Path

from helpers import as_user, member

from dpdp_guard import datatypes, protection, rulepack, validators

DOC = Path(__file__).parents[2] / "docs" / "user" / "scanner-limitations.md"


def test_only_types_with_proven_recognisers_are_said_to_fail():
    proven = {
        "PHONE",
        "DOB",
        *(validators.PRESIDIO_TO_CAT[e] for e in validators.proven_entities() if e in validators.PRESIDIO_TO_CAT),
    }
    assert {t["key"] for t in datatypes.catalogue() if t["fails"]} == proven
    assert set(protection.types()) >= {t["key"] for t in datatypes.catalogue()}
    assert not next(t for t in datatypes.catalogue() if t["key"] == "CREDENTIAL")["read"]


def test_the_documentation_table_matches_the_rule_pack():
    text = DOC.read_text(encoding="utf-8")
    table = [r for r in text[text.index("types:start") : text.index("types:end")].splitlines() if r.startswith("| ")][
        1:
    ]
    how = rulepack.load()["protection"]["how_label"]
    assert len(table) == len(datatypes.catalogue())
    for row, t in zip(table, datatypes.catalogue(), strict=True):
        cells = [c.strip() for c in row.strip("|").split("|")]
        value = f"{how[t['how']]}: {t['value']}" if t["how"] else "No" if t["read"] else "Never read"
        assert cells == [
            t["label"],
            value,
            "Yes" if t["names"] else "Your own ID columns",
            t["tier_label"],
            t["when"] if t["fails"] else "No",
        ]


def test_the_controls_page_lists_every_type(env):
    _, _, storage = env
    member(storage, "asha", [])
    html = as_user(env, member(storage, "cara", ["compliance_manager"])["id"]).get("/controls").text
    assert "Personal data types the scans look for" in html
    assert all(t["label"].replace("'", "&#39;") in html for t in datatypes.catalogue())
