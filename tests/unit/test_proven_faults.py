"""Faults that were found by trying to trick the scanner, each with the case that showed it."""

import random
import sqlite3

import pytest

from dpdp_guard import categories, scenarios
from dpdp_guard.scanners import database, every_row
from dpdp_guard.validators import detect_all, gstin_ok

R = random.Random(20)
digits = lambda n: "".join(R.choices("0123456789", k=n))  # noqa: E731


def scan(tmp_path, column, values, table="zz_1", **kw):
    path = tmp_path / "x.db"
    c = sqlite3.connect(path)
    c.execute(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, {column} TEXT)")
    c.executemany(f"INSERT INTO {table} VALUES (?,?)", list(enumerate(values)))
    c.commit()
    c.close()
    d = database.scan_database(f"sqlite:///{path}", max_values=100, **kw)
    return next(x for x in d["inventory"]["columns"] if x["column"] == column), d


# ---------------------------------------------------------------- GSTIN
def gstin(state="29", pan=None):
    body = f"{state}{pan or scenarios.pan_like(R)}1Z"
    return body + next(c for c in "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ" if gstin_ok(body + c))


@pytest.mark.parametrize("state", ["01", "29", "37", "38", "97", "99"])
def test_a_gstin_is_told_by_its_last_character(state):
    good = gstin(state)
    assert [h[0] for h in detect_all(good) if h[-1]] == ["GSTIN"]
    wrong = good[:-1] + ("A" if good[-1] != "A" else "B")
    assert not [h for h in detect_all(wrong) if h[0] == "GSTIN"]


def test_the_published_method_of_the_check_character():
    assert gstin_ok("27AAPFU0939F1ZV") and not gstin_ok("27AAPFU0939F1ZX") and not gstin_ok("40AAPFU0939F1ZV")


# ---------------------------------------------------------------- categories
@pytest.mark.parametrize(
    "column, category",
    [
        *((n, "ID_NUMBERS") for n in ("gstin", "gst_no", "vendor_gstin", "vehicle_no", "vehicle_number", "reg_plate")),
        *((n, "ID_NUMBERS") for n in ("number_plate", "car_number", "vehicle_reg_no", "rc_number")),
        *(("own_vehicle", "MONEY"), ("gst_amount", "MONEY"), ("gestation_weeks", "HEALTH")),
    ],
)
def test_categories_of_numbers(column, category):
    assert categories.of_column(column)[0] == category


# ---------------------------------------------------------------- luck is not listed as a find
@pytest.mark.parametrize("length", [13, 14, 15, 16, 17])
def test_random_numbers_are_not_listed_as_cards(tmp_path, length):
    col, d = scan(tmp_path, "f_7", [digits(length) for _ in range(300)])
    assert col["type"] != "CARD" and col["state"] != "Proven", col
    assert not [s for s in d["signals"] if s["rule_id"] == "DB-SEC-001"]


def test_a_real_card_among_other_numbers_is_still_a_question():
    values = [digits(16) for _ in range(3)] + [scenarios.card_like(R)]
    found = every_row.judge(values, "CARD", [], ())
    assert found and not found["sure"]  # too few numbers to tell luck from a find


# ---------------------------------------------------------------- "Proven" means proven
def test_a_few_matches_are_not_called_proven(tmp_path):
    parts = lambda: "".join(R.choices("BCDEGHKLMNQRSUVWXYZ", k=5)) + digits(4) + "X"  # noqa: E731
    col, _ = scan(tmp_path, "part_no", [parts() for _ in range(97)] + ["ABCPK1234L", "BCDPM2345N", "CDEPN3456Q"])
    assert col["state"] != "Proven", col


def test_a_column_of_pans_stays_proven(tmp_path):
    col, _ = scan(tmp_path, "f_3", [scenarios.pan_like(R) for _ in range(60)])
    assert (col["state"], col["type"]) == ("Proven", "PAN")
