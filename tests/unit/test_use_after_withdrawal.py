"""Data used after consent was withdrawn (DB-CON-001). Times were compared as text, so a message sent before the withdrawal,
or a person who never withdrew, came out as Failed. Proof is now: used on a later day, and nothing unclear in between."""

import sqlite3

import pytest

from dpdp_guard.engine import evaluate
from dpdp_guard.scanners.database import scan_database

PEOPLE = range(1, 31)
LINK = {
    "consent_table": "consents",
    "subject": "user_id",
    "withdrawn_at": "withdrawn_at",
    "processing_table": "messages",
    "processing_time": "sent_at",
    "purpose": "purpose",
}


def result(tmp_path, consents, messages, history=False, ty="TEXT"):
    """The outcome with a saved consent link."""
    path = tmp_path / "c.db"
    con = sqlite3.connect(path)
    kept = f"decision TEXT, changed_at {ty}" if history else f"given_at {ty}, withdrawn_at {ty}"
    con.execute(f"CREATE TABLE consents (id INTEGER PRIMARY KEY, user_id INTEGER, purpose TEXT, {kept})")
    con.execute(
        f"CREATE TABLE messages (id INTEGER PRIMARY KEY, user_id INTEGER, purpose TEXT, sent_at {ty}, status TEXT)"
    )
    for table, rows in (("consents", consents), ("messages", messages)):
        con.executemany(f"INSERT INTO {table} VALUES (?,?,?,?,?)", [(i + 1, *row) for i, row in enumerate(rows)])
    con.commit()
    con.close()
    link = LINK | ({"withdrawn_at": "changed_at"} if history else {})
    d = scan_database(f"sqlite:///{path}", policy={"consent_links": [link]})
    return evaluate({"database": d}, {"database": "demo"})["checks"]["DB-CON-001"]["outcome"]


def withdrew(when, given="2025-01-01", purpose="offers"):
    return [(u, purpose, given, when) for u in PEOPLE]


def sent(when, status="sent", purpose="offers"):
    return [(u, purpose, when, status) for u in PEOPLE]


@pytest.mark.parametrize(
    "consents,messages",
    [
        (withdrew("2026-01-05"), sent("2026-02-01")),
        (withdrew("2026-01-05 23:00:00"), sent("2026-01-06 09:00:00")),
        (withdrew("2026-01-05T09:00:00+00:00"), sent("2026-01-07T12:00:00+05:30", None)),
        (
            withdrew("2026-01-05") + [(99, "offers", None, "not a date")],
            sent("2026-02-01"),
        ),  # one bad row hides nothing
    ],
)
def test_used_on_a_later_day_is_a_fix(tmp_path, consents, messages):
    assert result(tmp_path, consents, messages) == "Failed"


@pytest.mark.parametrize(
    "consents,messages,ty",
    [
        (withdrew(None), sent("2026-02-01"), "TEXT"),
        (withdrew(""), sent("2026-02-01"), "TEXT"),
        (withdrew(0, 1735689600), sent(1769904000), "INTEGER"),
        (withdrew("0000-00-00 00:00:00"), sent("2026-02-01 10:00:00"), "TEXT"),
        (withdrew("1970-01-01 00:00:00", None), sent("2026-02-01 10:00:00"), "TEXT"),
        (withdrew("9999-12-31"), sent("2026-02-01"), "TEXT"),
        (withdrew("2026-01-05 20:00:00"), sent("2026-01-05T08:00:00"), "TEXT"),
        (withdrew("2026-01-05T09:00:00+00:00"), sent("2026-01-05T12:00:00+05:30"), "TEXT"),
        (withdrew("05/03/2026", "01/01/2025"), sent("28/01/2026"), "TEXT"),
        (withdrew(1769904000, 1735689600), sent(1767225600000), "INTEGER"),
        (withdrew("2026-01-05"), sent("2026-02-01", "no_consent"), "TEXT"),
        (withdrew("2026-01-05") + [(u, "all", "2026-01-20", None) for u in PEOPLE], sent("2026-02-01"), "TEXT"),
    ],
    ids="null empty zero zero-date 1970 9999 morning time-zones indian-dates milliseconds stopped agreed-to-all".split(),
)
def test_nobody_withdrew_or_the_use_was_before_it(tmp_path, consents, messages, ty):
    assert result(tmp_path, consents, messages, ty=ty) in ("Passed", "Not Tested")


@pytest.mark.parametrize(
    "consents,messages",
    [
        (withdrew("2026-01-05"), sent("2026-01-05 08:00:00")),  # the withdrawal has no hour
        (withdrew("2026-01-05 09:00:00"), sent("2026-01-05 20:00:00")),  # within a day: "a reasonable time", s.6(6)
        (withdrew("2026-01-05"), sent("2026-02-01", "bounced")),
        (
            [(0, "offers", "2025-01-01", "2026-01-05")],
            [(0, "offers", "2026-02-01", "sent")] * 30,
        ),  # 0 stands for guests
        (withdrew("2026-01-05", purpose="order delivery"), sent("2026-02-01", purpose="order delivery")),  # s.6(5)
        (withdrew("2026-01-05", purpose="all"), sent("2026-02-01")),  # withdrawn for everything
    ],
    ids="same-day same-day-later unknown-status guests paid-order withdrawn-for-all".split(),
)
def test_a_person_has_to_decide(tmp_path, consents, messages):
    assert result(tmp_path, consents, messages) == "Needs Review"


@pytest.mark.parametrize(
    "decisions,outcome",
    [
        ([("withdrawn", "2026-01-05")], "Failed"),
        ([("granted", "2025-01-01")], "Passed"),
        ([("withdrawn", "2025-06-01"), ("granted", "2026-01-10")], "Passed"),
        (
            [("withdrawn", "2025-06-01"), ("renewed", "2026-01-10")],
            "Needs Review",
        ),  # a word that the scan does not know
    ],
)
def test_a_history_with_one_row_for_each_decision(tmp_path, decisions, outcome):
    rows = [(u, "offers", word, when) for word, when in decisions for u in PEOPLE]
    assert result(tmp_path, rows, sent("2026-02-01"), history=True) == outcome
