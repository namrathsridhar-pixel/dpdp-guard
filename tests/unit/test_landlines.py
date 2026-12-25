"""Numbers that the phone library calls a landline: real landlines and new series of mobile numbers. In a sentence they are a
phone number only where the words say so, they are listed, and they never make a check fail."""

import json
import random
import sqlite3
from pathlib import Path

import phonenumbers as pn
import pytest

from dpdp_guard import engine
from dpdp_guard import validators as v
from dpdp_guard.masking import mask_text
from dpdp_guard.scanners.database import scan_database

LISTS = Path(__file__).resolve().parents[1] / "fixtures"
SENTENCES = [
    json.loads((LISTS / f).read_text(encoding="utf-8"))
    for f in ("landline_sentences.json", "landline_sentences_2.json")
]
rng = random.Random(77)


def landline():
    while True:
        d = str(rng.randint(6 * 10**9, 10**10 - 1))
        n = pn.parse(d, "IN")
        if pn.is_valid_number(n) and pn.number_type(n) == pn.PhoneNumberType.FIXED_LINE and not v.placeholder(d):
            return d


def with_area_code():
    return f"0{rng.choice(['80-2', '22-2', '11-2', '44-2'])}{rng.randint(1000000, 9999999)}"


def filled(sentence):
    return sentence.replace("#", landline()).replace("@", with_area_code())


def is_phone(text):
    return any(cat == "PHONE" for cat, *_ in v.detect_all(text))


@pytest.mark.parametrize(("which", "at_least"), [(0, 45), (1, 37)])
def test_a_word_for_a_phone_makes_it_one(which, at_least):
    assert sum(is_phone(filled(s)) for s in SENTENCES[which]["phone"]) >= at_least


@pytest.mark.parametrize("sentence", [s for one in SENTENCES for s in one["not_phone"]])
def test_an_order_number_stays_an_order_number(sentence):
    assert not is_phone(filled(sentence))


def test_a_bare_number_says_nothing():
    assert not is_phone(landline()) and not is_phone(f"{landline()}, {landline()}")


def scan(tmp_path, texts, table="notes", column="remarks"):
    db = tmp_path / "s.db"
    with sqlite3.connect(db) as c:
        c.execute(f"CREATE TABLE {table}(id INTEGER PRIMARY KEY, {column} TEXT, created_at TEXT)")
        c.executemany(f"INSERT INTO {table} VALUES(?,?,'2026-01-01')", list(enumerate(texts)))
    d = scan_database(f"sqlite:///{db}")
    return d, engine.evaluate({"database": d}, {"database": "s"})


def questions(r):
    """The checks that ask a person about a phone number."""
    asked = {f["rule_id"] for f in r["findings"] if "PHONE" in (f["evidence"].get("categories") or [])}
    return {k for k in asked if r["rule_status"][k] == "REVIEW"}


def failed(r):
    return {k for k, v in r["rule_status"].items() if v == "FAIL"}


@pytest.mark.parametrize("table", ["notes", "app_logs", "customers_backup", "analytics_events"])
def test_a_person_is_asked_and_nothing_fails(tmp_path, table):
    """Also in a log and in a test copy, where a mobile number would be a gap."""
    numbers = [landline() for _ in range(40)]
    d, r = scan(tmp_path, [f"please call on {n}" for n in numbers], table)
    assert questions(r)
    quiet = tmp_path / "quiet"
    quiet.mkdir()
    _, before = scan(quiet, [f"order number {n}" for n in numbers], table)
    assert not questions(before) and failed(r) == failed(before)
    assert not [n for n in numbers if n in json.dumps(r, default=str) + json.dumps(d, default=str)]


def test_one_number_on_every_row_is_a_helpline(tmp_path):
    n = with_area_code()
    assert not questions(scan(tmp_path, [f"Questions? Call {n}. Ticket {i}" for i in range(40)])[1])


def test_the_same_in_a_text_file(tmp_path):
    from dpdp_guard.scanners.files import scan_files

    (tmp_path / "f").mkdir()
    (tmp_path / "f" / "support.log").write_text("\n".join(f"asked us to call on {landline()}" for _ in range(20)))
    r = engine.evaluate({"database": scan_files(str(tmp_path / "f"))}, {"database": "f"})
    assert questions(r) and not failed(r) & {"DB-SEC-003", "DB-SEC-004"}


def test_it_is_hidden_wherever_text_is_shown():
    n = landline()
    assert n not in mask_text(f"please call on {n}")


def test_the_code_scan_keeps_its_own_rule():
    assert v.in_code_line(f'help = "call us on {landline()}"', ["help"]) == ([], [])
