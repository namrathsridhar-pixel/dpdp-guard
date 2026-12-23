"""One random 12- or 16-digit number in ten passes its check digit. Two that pass in the sample are no proof: they were
called sure in 2 of 100 columns of random references. The sample is now judged like the search of every row."""

import random

import pytest
from test_every_row import AADHAAR, CARD, PAN, make, note, number, result

from dpdp_guard import datatypes
from dpdp_guard.scanners import database


def few(tmp_path, values, rows=40, column="f_1"):
    cells = {k * 3 + 1: {column: v} for k, v in enumerate(values)}
    return result(make(tmp_path / "a.db", rows, {column: lambda r, i: note(r)}, cells))


@pytest.mark.parametrize("values", [AADHAAR[:2], AADHAAR[:4], CARD[:2], CARD[:4], PAN[:2]], ids=lambda v: str(len(v)))
def test_a_few_numbers_that_pass_are_a_question(tmp_path, values):
    got, d = few(tmp_path, [f"tracking {v}" for v in values])
    assert got == {("DB-SEC-001", "f_1"): "Needs Review"}
    why = next(s["evidence"]["reason"] for s in d["signals"] if s["rule_id"] == "DB-SEC-001")
    assert f"{len(values)} of {len(values)} different numbers of this shape pass" in why


def test_a_small_column_that_holds_nothing_else_is_proof_and_one_other_value_makes_it_a_question(tmp_path):
    clf = datatypes.ColumnClassifier()
    sure = lambda values: [  # noqa: E731
        database._is_sure(c, h, "zz_7")
        for c, h in database.read_column("f_1", None, values, [], clf, {})["hits"].items()
    ]
    assert sure(AADHAAR[:2]) == [True]
    assert sure([*AADHAAR[:2], "ORD-1"]) == [False] and sure([*AADHAAR[:2], None]) == [False]


def test_many_that_pass_are_proof(tmp_path):
    assert few(tmp_path, [f"seen {v}" for v in AADHAAR[:8]])[0] == {("DB-SEC-001", "f_1"): "Failed"}


@pytest.mark.parametrize("text", ["Aadhaar {}", "aadhar no: {}", "UID {}"])
def test_the_word_before_the_number_is_proof(tmp_path, text):
    assert few(tmp_path, [text.format(v) for v in AADHAAR[:2]])[0] == {("DB-SEC-001", "f_1"): "Failed"}


def test_a_telling_column_name_is_proof(tmp_path):
    assert few(tmp_path, AADHAAR[:2], column="aadhaar_no")[0] == {("DB-SEC-001", "aadhaar_no"): "Failed"}


def test_the_search_of_every_row_decides_when_the_sample_cannot(tmp_path):
    """Forty in 6,000 rows: whatever the sample met, the column is a Fix, and the text says what was searched."""
    cells = {k * 150 + 7: {"f_1": f"seen {v}"} for k, v in enumerate(AADHAAR)}
    for seed in range(4):
        got, _ = result(make(tmp_path / f"{seed}.db", 6000, {"f_1": lambda r, i: note(r)}, cells))
        assert got == {("DB-SEC-001", "f_1"): "Failed"}


@pytest.mark.parametrize("seed", range(150))
def test_random_numbers_in_the_sample_are_never_sure(seed):
    """The sample alone, without the search: 150 columns of each kind, 2 to 60 look-alikes among notes."""
    r = random.Random(seed)
    clf = datatypes.ColumnClassifier()
    for size, first in ((12, "23456789"), (16, "456")):
        n = r.choice((2, 3, 5, 8, 20, 60))
        values = [f"tracking {number(r, size, first)}" for _ in range(n)] + ["nothing to add"] * (100 - n)
        got = database.read_column("f_1", None, values, [], clf, {})
        assert not [c for c, h in got["hits"].items() if database._is_sure(c, h, "zz_7")], (size, n)
