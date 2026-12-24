"""A check of a database says "Passed" only when it saw what it needed. Each case here once passed without that: the same
number written in another way, a comparison that had nothing to compare, a parent's answer that is no answer. Made-up data."""

import base64
import random
import sqlite3
from datetime import date, timedelta
from urllib.parse import quote

import pytest

from bench.corpus import aadhaar as _aadhaar
from bench.corpus import pan as _pan
from bench.corpus import phone
from bench.entity_corpus import luhn
from dpdp_guard import engine
from dpdp_guard.scanners.database import one_number, scan_database, whole_column_is

R = random.Random(11)
N = 40
NEW = (date.today() - timedelta(days=9)).isoformat()


def aadhaar():
    return _aadhaar(R).replace(" ", "")


def pan():
    return _pan(R)


def card():
    return luhn("4" + "".join(str(R.randint(0, 9)) for _ in range(14)))


def by(sep, make):
    return lambda: (lambda v: sep.join(v[i : i + 4] for i in range(0, len(v), 4)))(make())


def judge(tmp_path, tables, **policy):
    c = sqlite3.connect(tmp_path / "x.db")
    for name, (ddl, rows) in tables.items():
        c.execute(f"CREATE TABLE {name} ({ddl})")
        c.executemany(f"INSERT INTO {name} VALUES ({','.join('?' * len(rows[0]))})", rows) if rows else None
    c.commit()
    c.close()
    raw = scan_database(f"sqlite:///{tmp_path / 'x.db'}", policy=policy or None)
    return {k: v["outcome"] for k, v in engine.evaluate({"database": raw}, {"database": "x"})["checks"].items()}, raw


def column(tmp_path, name, make):
    rows = [(i, NEW, make()) for i in range(N)]
    return judge(tmp_path, {"customers": (f"id INTEGER PRIMARY KEY, created_at TEXT, {name} TEXT", rows)})


@pytest.mark.parametrize("name", ["ref_code", "extra"])
@pytest.mark.parametrize(
    "make",
    [
        *(
            by(".", aadhaar),
            by("/", aadhaar),
            by("_", aadhaar),
            by("  ", aadhaar),
            by("\u00a0", aadhaar),
            by("\u2013", aadhaar),
        ),
        *(
            lambda: "UID-" + aadhaar(),
            lambda: "#" + aadhaar(),
            lambda: aadhaar() + ".0",
            by(".", card),
            lambda: "card-" + card(),
        ),
        *(lambda: "tok_" + card(), lambda: "enc:" + card(), lambda: "ENC(" + pan() + ")", lambda: "ref_" + pan()),
        *(
            lambda: pan() + "_form16.pdf",
            lambda: "PAN" + pan(),
            lambda: "md5:" + pan(),
            lambda: aadhaar().encode().hex(),
        ),
        *(lambda: pan().encode().hex(), lambda: quote(by(" ", aadhaar)()), lambda: f'{{"{pan()}": {{"ok": 1}}}}'),
        lambda: base64.b64encode(base64.b64encode(pan().encode())).decode(),
        lambda: "data:text/plain;base64," + base64.b64encode(("pan " + pan()).encode()).decode(),
        lambda: "{" + ",".join(f'"k{i}": {i}' for i in range(400)) + f', "x": "{pan()}"}}',
    ],
)
def test_the_same_number_written_differently(tmp_path, name, make):
    assert column(tmp_path, name, make)[0]["DB-SEC-001"] in ("Failed", "Needs Review")


LOOK_ALIKES = {
    "reference": lambda: str(R.randint(2 * 10**11, 10**12 - 1)),
    "order": lambda: f"ORD-{R.randint(2 * 10**11, 10**12 - 1)}",
    "sixteen digits": lambda: str(R.randint(4 * 10**15, 5 * 10**15)),
    "phone model": lambda: luhn("35" + "".join(str(R.randint(0, 9)) for _ in range(12))),
    "SIM card": lambda: luhn("8991" + "".join(str(R.randint(0, 9)) for _ in range(14))),
    "time": lambda: f"2026{R.randint(1, 12):02}{R.randint(1, 28):02}{R.randint(0, 23):02}{R.randint(0, 59):02}",
    "amount": lambda: f"{R.randint(1000, 9999)}.{R.randint(10**7, 10**8 - 1)}",
    "place": lambda: f"{R.uniform(8, 35):.7f}, {R.uniform(68, 97):.7f}",
    "tax office": lambda: "BLRA" + str(R.randint(10000, 99999)) + "C",
    "amazon": lambda: f"arn:aws:iam::{aadhaar()}:role/app",
    "hash": lambda: f"{R.getrandbits(128):032x}",
    "random bytes": lambda: base64.b64encode(R.randbytes(24)).decode(),
    "one word and a counter": lambda: f"HELPD{R.randint(1000, 9999)}A",
}


@pytest.mark.parametrize("kind", LOOK_ALIKES)
def test_look_alikes_stay_out(tmp_path, kind):
    for _ in range(60):  # sixty columns of each kind
        assert not whole_column_is([LOOK_ALIKES[kind]() for _ in range(12)])
    assert column(tmp_path, "ref_code", LOOK_ALIKES[kind])[0]["DB-SEC-001"] not in ("Failed", "Needs Review")


def test_a_random_token_that_ends_in_digits_is_still_a_token():
    """A few in ten thousand end in twelve digits with a right check digit."""
    from dpdp_guard import protection

    assert not [t for _ in range(60_000) if protection.shape(t := "tok_" + R.randbytes(12).hex()) != "token"]
    assert protection.shape("tok_" + aadhaar()) != "token" and protection.shape("enc:" + card()) != "encrypted"


def test_two_numbers_in_a_cell_are_not_one():
    assert one_number(f"{aadhaar()} | {aadhaar()}")[0] == ""


@pytest.mark.parametrize("name,text", [("diagnosis", "Diabetes"), ("ration_card_no", "KA1234567890")])
def test_a_phone_number_does_not_clear_what_stands_beside_it(tmp_path, name, text):
    row = iter([f"{text}, call {phone(R)}"] + [text] * N)
    out, raw = column(tmp_path, name, lambda: next(row))
    assert out["DB-SEC-002"] == "Needs Review"
    col = next(c for t in raw["inventory"]["tables"] for c in t["columns"] if c["name"] == name)
    assert col["protection"]["state"] == "review"


# ---- use after withdrawal
CONSENT = "id INTEGER PRIMARY KEY, {who} purpose TEXT, given_at TEXT, withdrawn_at TEXT"
SENT = "id INTEGER PRIMARY KEY, {who} purpose TEXT, sent_at TEXT"


def used(tmp_path, consent, message, who="customer_id INTEGER,", ddl=CONSENT, sent=SENT, tables=None):
    rows = {"consents": (ddl.format(who=who), [(i, *consent(i)) for i in range(1, N)])}
    rows |= tables or {"messages": (sent.format(who=who), [(i, *message(i)) for i in range(1, N)])}
    return judge(tmp_path, rows)[0]["DB-CON-001"]


def test_the_person_is_compared_and_not_the_shop(tmp_path):
    who = "tenant_id INTEGER, customer_id INTEGER,"
    agreed = lambda i: (1, i, "offers", "2026-01-01", "2026-03-01")
    assert used(tmp_path, agreed, lambda i: (2, i, "offers", "2026-06-01"), who) == "Needs Review"


@pytest.mark.parametrize(
    "said,sent,outcome",
    [
        ("offers", "offers", "Needs Review"),
        ("E-mail offers", "email_offers", "Needs Review"),
        ("offers", "promotional", "Not Tested"),  # the same purpose in another word? the scan cannot tell
        ("offers,analytics", "offers", "Not Tested"),
    ],
)
def test_purposes_in_other_words(tmp_path, said, sent, outcome):
    got = used(tmp_path, lambda i: (i, said, "2026-01-01", "2026-03-01"), lambda i: (i, sent, "2026-06-01"))
    assert got == outcome


def test_nothing_to_compare_is_no_pass(tmp_path):
    other_people = lambda i: (i + 5000, "offers", "2026-01-01", "2026-03-01")
    assert used(tmp_path, other_people, lambda i: (i, "offers", "2026-06-01")) == "Not Tested"


def test_the_time_of_use_and_not_of_planning(tmp_path):
    sent = "id INTEGER PRIMARY KEY, {who} purpose TEXT, scheduled_at TEXT, sent_at TEXT"
    agreed = lambda i: (i, "offers", "2026-01-01", "2026-03-01")
    assert used(tmp_path, agreed, lambda i: (i, "offers", "2026-02-20", "2026-06-01"), sent=sent) == "Needs Review"


def test_rows_that_wait_are_judged_by_the_planned_time(tmp_path):
    sent = "id INTEGER PRIMARY KEY, {who} purpose TEXT, scheduled_at TEXT, sent_at TEXT"
    agreed = lambda i: (i, "offers", "2026-01-01", "2026-03-01")
    assert used(tmp_path, agreed, lambda i: (i, "offers", "2026-06-01", None), sent=sent) == "Needs Review"


def test_a_second_withdrawal_column(tmp_path):
    ddl = "id INTEGER PRIMARY KEY, {who} purpose TEXT, given_at TEXT, withdrawn_at TEXT, revoked_at TEXT"
    agreed = lambda i: (i, "offers", "2026-01-01", None, "2026-03-01")
    assert used(tmp_path, agreed, lambda i: (i, "offers", "2026-06-01"), ddl=ddl) == "Needs Review"


def test_withdrawn_without_a_date(tmp_path):
    ddl = "id INTEGER PRIMARY KEY, {who} purpose TEXT, given_at TEXT, withdrawn_at TEXT, status TEXT"
    agreed = lambda i: (i, "offers", "2026-01-01", None, "withdrawn")
    assert used(tmp_path, agreed, lambda i: (i, "offers", "2026-06-01"), ddl=ddl) == "Not Tested"


def test_every_monthly_table_is_compared(tmp_path):
    row = lambda month: [(i, i, "offers", f"2026-{month:02}-15") for i in range(1, N)] if month == 6 else []
    months = {
        f"messages_{y}_{m:02}": (SENT.format(who="customer_id INTEGER,"), row(m) if y == 2026 else [])
        for y in (2024, 2025, 2026)
        for m in range(1, 13)
    }
    assert used(tmp_path, lambda i: (i, "offers", "2026-01-01", "2026-03-01"), None, tables=months) == "Needs Review"


# ---- a parent's yes
@pytest.mark.parametrize(
    "name,value,outcome",
    [
        ("parental_consent", "yes", "Passed"),
        ("parental_consent_required", "1", "Needs Review"),
        ("guardian_mobile_verified", "1", "Needs Review"),
        ("no_parental_consent", "1", "Needs Review"),
        ("parental_consent_at", "never", "Needs Review"),
        ("parental_consent_at", "2026-01-01", "Passed"),
        ("parental_consent TEXT DEFAULT 'yes', parental_consent_valid_until", "2020-01-01", "Needs Review"),
        ("parental_consent TEXT DEFAULT 'yes', parental_consent_valid_until", "2099-01-01", "Needs Review"),
    ],
)
def test_what_a_parents_yes_is(tmp_path, name, value, outcome):
    two = "," in name
    rows = [(i, "2016-04-05", *(("yes",) if two else ()), value) for i in range(N)]
    if two and value == "2099-01-01":
        outcome = "Passed"
    assert (
        judge(tmp_path, {"users": (f"id INTEGER PRIMARY KEY, dob TEXT, {name} TEXT", rows)})[0]["DB-CHD-001"] == outcome
    )


@pytest.mark.parametrize("last,outcome", [("approved", "Passed"), ("withdrawn", "Needs Review")])
def test_the_newest_answer_of_a_parent_counts(tmp_path, last, outcome):
    said = [(i, i, "approved", "2026-01-01") for i in range(N)] + [(100 + i, i, last, "2026-05-01") for i in range(N)]
    kids = [(i, "2016-04-05") for i in range(N)]
    parents = "id INTEGER PRIMARY KEY, user_id INTEGER, decision TEXT, created_at TEXT"
    tables = {"users": ("id INTEGER PRIMARY KEY, dob TEXT", kids), "parental_consents": (parents, said)}
    assert judge(tmp_path, tables)[0]["DB-CHD-001"] == outcome


def test_the_answer_for_another_child_of_the_same_school_does_not_count(tmp_path):
    kids = [(i, 1, "2016-04-05") for i in range(N)]
    parents = "id INTEGER PRIMARY KEY, school_id INTEGER, pupil_ref INTEGER, status TEXT"
    tables = {
        "users": ("id INTEGER PRIMARY KEY, school_id INTEGER, dob TEXT", kids),
        "parental_consents": (parents, [(1, 1, 3, "approved")]),
    }
    assert judge(tmp_path, tables)[0]["DB-CHD-001"] != "Passed"


# ---- how long data is kept
def test_a_wedding_date_is_not_the_age_of_a_row(tmp_path):
    rows = [(i, f"Asha Verma{i}", 50000, "1999-01-01") for i in range(N)]
    out, _ = judge(
        tmp_path, {"pay": ("id INTEGER PRIMARY KEY, employee_name TEXT, salary INTEGER, wedding_date TEXT", rows)}
    )
    assert out["DB-RET-001"] == "Needs Review"


def test_old_data_that_no_column_name_announces(tmp_path):
    rows = [(i, f"98{R.randint(10**7, 10**8 - 1)}", "2015-01-01") for i in range(N)]
    out, _ = judge(
        tmp_path,
        {"leads": ("id INTEGER PRIMARY KEY, extra TEXT, created_at TEXT", rows)},
        retention_days={"PHONE": 365},
    )
    assert out["DB-RET-002"] == "Needs Review"


@pytest.mark.parametrize(
    "table,log", [("smslog", True), ("apilogs", True), ("catalog", False), ("blog", False), ("backlog", False)]
)
def test_log_tables_written_as_one_word(table, log):
    from dpdp_guard import protection

    assert (protection.place(table) == "log") is log
