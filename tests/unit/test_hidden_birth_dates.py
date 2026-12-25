"""A date of birth under a name that does not say so: inside JSON, or in a field that is only a number. The check for children's
data must not say "not applicable" then. Made-up data only."""

import json
import random
import sqlite3

import pytest

from dpdp_guard import engine
from dpdp_guard.scanners.database import scan_database

rng = random.Random(11)
day = lambda a, b: f"{rng.randint(a, b)}-{rng.randint(1, 12):02}-{rng.randint(1, 28):02}"  # noqa: E731


def scan(tmp_path, column, value, table="customer", person=True):
    db = tmp_path / "s.db"
    who = ("firstname", "email") if person else ("title", "maker")
    with sqlite3.connect(db) as c:
        c.execute(f'CREATE TABLE {table}(id INTEGER PRIMARY KEY, {who[0]} TEXT, {who[1]} TEXT, "{column}" TEXT)')
        c.executemany(
            f"INSERT INTO {table} VALUES(?,?,?,?)",
            [(i, "Asha" if person else "Lamp", f"a{i}@example.org" if person else "Acme", value()) for i in range(60)],
        )
    r = engine.evaluate({"database": scan_database(f"sqlite:///{db}")}, {"database": "s"})
    return r["rule_status"]["DB-CHD-001"], json.dumps(r, default=str)


MIXED = lambda: day(1960, 2016)  # noqa: E731  (adults and children)
ADULTS = lambda: day(1950, 1999)  # noqa: E731
HIDDEN = {
    "JSON, named": ("custom_field", lambda d: json.dumps({"dob": d()})),
    "JSON, a number as name": ("custom_field", lambda d: json.dumps({"1": d()})),
    "JSON, among others": ("custom_field", lambda d: json.dumps({"1": d(), "2": "yes"})),
    "a number as name": ("1", lambda d: d()),
    "cf_7": ("cf_7", lambda d: d()),
}


@pytest.mark.parametrize("where", HIDDEN)
def test_children_are_a_question(tmp_path, where):
    column, make = HIDDEN[where]
    status, _ = scan(tmp_path, column, lambda: make(MIXED))
    assert status == "REVIEW"


@pytest.mark.parametrize("where", HIDDEN)
def test_adults_only_is_no_proof_either(tmp_path, where):
    """The scan read a sample, under a guess about the name: it may not say that the check does not apply."""
    column, make = HIDDEN[where]
    status, _ = scan(tmp_path, column, lambda: make(ADULTS))
    assert status not in ("NOT_APPLICABLE", "PASS")


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("custom_field", lambda: json.dumps({"1": day(2025, 2026)})),  # an order, a visit
        ("custom_field", lambda: json.dumps({"joined": day(1990, 2020)})),  # its name says what it is
        ("cf_7", lambda: day(2015, 2026)),
        ("cf_7", lambda: str(rng.randint(10**9, 10**10 - 1))),
        ("custom_field", lambda: json.dumps({"1": "yes"})),
    ],
)
def test_other_dates_change_nothing(tmp_path, column, value):
    assert scan(tmp_path, column, value)[0] == "NOT_APPLICABLE"


def test_a_table_about_things_changes_nothing(tmp_path):
    assert scan(tmp_path, "cf_7", MIXED, "products", person=False)[0] == "NOT_APPLICABLE"


def test_no_date_is_kept(tmp_path):
    seen = []

    def value():
        seen.append(MIXED())
        return json.dumps({"1": seen[-1]})

    assert not [d for d in seen if d in scan(tmp_path, "custom_field", value)[1]]
