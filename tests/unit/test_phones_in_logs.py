"""A 10-digit number that begins with 6 to 9 is a phone number or an order number: only the nearest word can tell. In a
log this decides between Fix and Check, and the result must not depend on which rows the sample happens to meet."""

import random
import sqlite3

import pytest
from sqlalchemy import text as sql

from dpdp_guard import engine, scenarios
from dpdp_guard.scanners import database, worded

R = random.Random(9)
phone = lambda: scenarios.mobile_like(R)  # noqa: E731
ref = lambda first="6789": R.choice(first) + "".join(R.choices("0123456789", k=9))  # noqa: E731

SAID = [
    "mobile {} verified",
    "OTP sent to {}",
    "sms to {} failed",
    "phone={} ok",
    "calling +91 {} now",
    "मोबाइल नंबर {} पर भेजा",
    "வாட்ஸ்அப் {} அனுப்பப்பட்டது",
    "ফোন নম্বর {} যাচাই",
]
NOT_SAID = ["login ok for {}", "user {} opened the page"]
OTHER = [
    "order {} shipped",
    "txn {} done",
    "finished {} in 3s",
    "call centre ticket {} closed",
    "mobile order {} packed",
    "sms order {} to print",
    "call moved with ticket no {}",
    "otp request {} ok",
]


def logs(path, texts, rows=2000, table="app_logs"):
    c = sqlite3.connect(path)
    c.execute(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, message TEXT, hot INTEGER)")
    at = dict(zip(R.sample(range(rows), len(texts)), texts, strict=True))
    c.executemany(
        f"INSERT INTO {table} VALUES (?,?,?)", [(i, at.get(i, "job done"), int(i in at)) for i in range(rows)]
    )
    c.commit()
    return f"sqlite:///{path}"


def outcome(url, monkeypatch, met):
    """met: does the sample meet these rows?"""

    def fetch(conn, backend, table, columns, _rows, most, _jump):
        q = sql(f"SELECT {', '.join(columns)} FROM {table} WHERE hot = {int(met)} OR id % 97 = 1 LIMIT {int(most)}")
        return [tuple(x) for x in conn.execute(q)], "random"

    monkeypatch.setattr(database.sampling, "fetch", fetch)
    d = database.scan_database(url, max_values=100)
    return engine.evaluate({"database": d}, {"database": "demo"})["checks"]["DB-SEC-003"]["outcome"], d


@pytest.mark.parametrize("met", [True, False], ids=["in the sample", "only in the other rows"])
@pytest.mark.parametrize("many", [4, 60])
@pytest.mark.parametrize("line", SAID)
def test_phone_numbers_that_a_word_names_are_a_fix(tmp_path, monkeypatch, line, many, met):
    got, _ = outcome(logs(tmp_path / "a.db", [line.format(phone()) for _ in range(many)]), monkeypatch, met)
    assert got == "Failed"


@pytest.mark.parametrize("met", [True, False], ids=["in the sample", "only in the other rows"])
@pytest.mark.parametrize("many", [4, 60, 300])
@pytest.mark.parametrize("line", NOT_SAID)
def test_without_such_a_word_a_person_decides(tmp_path, monkeypatch, line, many, met):
    got, d = outcome(logs(tmp_path / "a.db", [line.format(phone()) for _ in range(many)]), monkeypatch, met)
    assert got == "Needs Review" and "order or reference" in str(d["signals"])


@pytest.mark.parametrize("met", [True, False], ids=["in the sample", "only in the other rows"])
@pytest.mark.parametrize("first", ["6789", "9", "123456789"])
@pytest.mark.parametrize("line", OTHER)
def test_order_numbers_never_fail(tmp_path, monkeypatch, line, first, met):
    got, _ = outcome(logs(tmp_path / "a.db", [line.format(ref(first)) for _ in range(80)]), monkeypatch, met)
    assert got != "Failed"


@pytest.mark.parametrize("met", [True, False], ids=["in the sample", "only in the other rows"])
@pytest.mark.parametrize("many", [2, 3, 40])
def test_two_different_email_addresses_are_a_fix_either_way(tmp_path, monkeypatch, many, met):
    lines = [f"signup asha.verma{i}@gmail.com ok" for i in range(many)]
    assert outcome(logs(tmp_path / "a.db", lines), monkeypatch, met)[0] == "Failed"


def test_the_nearest_word_decides():
    say = lambda t: worded.says_phone(t, t.index("98"))  # noqa: E731
    assert all(
        map(say, ["mobile no. 9812345678", "otp was sent to 9812345678", "+91-9812345678", "whatsapp: 9812345678"])
    )
    assert say("Call the venue on 9812345678") and say("sms from the shop to 9812345678")
    assert not say("call for order to 9812345678") and not say("call log of the night batch on 9812345678")
    assert not any(map(say, ["mobile order 9812345678", "phone bill ref 9812345678", "for 9812345678", "9812345678"]))
