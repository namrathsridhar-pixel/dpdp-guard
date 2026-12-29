"""What our documents say about accuracy is what was measured: the number of different cases (not the same case once for each
scan mode), the false alarms, the problems found and the problems missed. And the law is named in full."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
A = json.loads((ROOT / "src/dpdp_guard/accuracy.json").read_text(encoding="utf-8"))
DOCS = ("README.md", "docs/user/how-it-works.md", "docs/dev/scanner-accuracy.md")
SCREENS = [p for p in (ROOT / "src/dpdp_guard").rglob("*") if p.suffix in (".html", ".py", ".json", ".yaml")]


def text(name):
    return " ".join((ROOT / name).read_text(encoding="utf-8").split())


def test_the_published_numbers_count_each_case_once():
    from bench.accuracy import all_scenarios

    ids = [s.id for s in all_scenarios()]
    assert A["overall"]["n"] == len(ids) == len(set(ids))


@pytest.mark.parametrize("name", DOCS)
def test_the_documents_say_all_four_numbers_with_date_and_version(name):
    o, said = A["overall"], text(name)
    for part in (
        f"{o['n']} different made-up cases",
        f"{o['FP']} false alarms",
        f"{o['TP']} of {o['TP'] + o['FN']} planted problems found",
        f"{o['FN']} missed",
        "not real clients",
        f"rule pack {A['rulepack_version']}",
    ):
        assert part in said, (name, part)
    assert re.search(r"Measured on \d{1,2} \w+ 20\d\d", said)


@pytest.mark.parametrize("name", DOCS)
def test_no_document_counts_a_case_three_times(name):
    said = text(name)
    assert "1,938" not in said and "2,193" not in said and "no false passes. It finds" not in said


def test_the_numbers_were_measured_with_the_rule_pack_of_today():
    from dpdp_guard import rulepack

    assert A["rulepack_version"] == rulepack.load()["version"]


def test_the_law_is_named_with_its_rules():
    short = re.compile(r"DPDP rules only|As per the DPDP Act(?! and Rules)")
    users = [ROOT / "README.md", *(ROOT / "docs/user").glob("*.md")]
    assert not [str(p) for p in [*SCREENS, *users] if short.search(" ".join(p.read_text(encoding="utf-8").split()))]
