"""Rare values: the database searches every row for the formats of ID, card, UPI and health numbers and gives back only the
few rows that match. A find is judged by the same tests as a sampled value, and must be stronger before it may fail."""

import json
import random
import sqlite3

import pytest
from sqlalchemy import text as sql

from dpdp_guard import engine, places, scenarios
from dpdp_guard.report import coverage_box, render_html
from dpdp_guard.scanners import database, every_row

R = random.Random(9)
WORDS = "the parcel came late and nobody was at home so we called again".split()


def note(r):
    return " ".join(r.choice(WORDS) for _ in range(6))


def make(path, rows, columns, rare):
    """columns: {name: maker(r, i)}; rare: {row: {column: value}} for the few rows that are different."""
    with sqlite3.connect(path) as c:
        c.execute(f"CREATE TABLE zz_7 (id INTEGER PRIMARY KEY, {', '.join(f'{k} TEXT' for k in columns)})")
        r = random.Random(1)
        c.executemany(
            f"INSERT INTO zz_7 VALUES ({','.join('?' * (len(columns) + 1))})",
            [(i, *(rare.get(i, {}).get(k, mk(r, i)) for k, mk in columns.items())) for i in range(rows)],
        )
    return f"sqlite:///{path}"


def result(url, **kw):
    """({(check, column): "Failed" | "Needs Review"}, the scan)"""
    d = database.scan_database(url, max_values=100, time_budget_s=60, **kw)
    out = {}
    for s in d["signals"]:
        if s["rule_id"].startswith("DB-SEC"):
            sure = s.get("confidence", "Confirmed") == "Confirmed"
            out[(s["rule_id"], s["evidence"].get("column"))] = "Failed" if sure else "Needs Review"
    return out, d


def spread(n, rows, values, column):
    """The values in n rows, spread over the table."""
    return {int((k + 0.5) * rows / n): {column: v} for k, v in enumerate(values[:n])}


def sample_is(monkeypatch, where):
    """Fix which rows the random sample meets, so that a test is about the search and never about chance."""

    def fetch(conn, backend, table, columns, _rows, most, _jump):
        q = sql(f"SELECT {', '.join(columns)} FROM {table} WHERE {where} LIMIT {int(most)}")
        return [tuple(x) for x in conn.execute(q)], "random"

    monkeypatch.setattr(database.sampling, "fetch", fetch)


AADHAAR = [scenarios.aadhaar_like(R) for _ in range(40)]
CARD = [scenarios.card_like(R) for _ in range(40)]
PAN = [scenarios.pan_like(R) for _ in range(40)]


@pytest.mark.parametrize(
    "kind, values, text",
    [
        ("alone in the cell", AADHAAR, "{}"),
        ("inside a sentence", AADHAAR, "called, Aadhaar {} wants a refund"),
        ("cards in notes", CARD, "paid with card {} at the shop"),
        ("PAN", PAN, "{}"),
        ("UPI", [f"xq{k}lmno@okhdfcbank" for k in range(40)], "send it to {} please"),
        ("deep inside JSON", PAN, '{{"a": [{{"b": {{"tax": "{}"}}}}]}}'),
    ],
    ids=lambda x: x if isinstance(x, str) and "{" not in x else "",
)
def test_a_value_in_one_of_five_hundred_rows_is_found(tmp_path, monkeypatch, kind, values, text):
    sample_is(monkeypatch, "id < 250")  # the first of the twelve is in row 250
    rare = spread(12, 6000, [text.format(v) for v in values], "f_2")
    got, d = result(make(tmp_path / "a.db", 6000, {"f_1": lambda r, i: "ok", "f_2": lambda r, i: note(r)}, rare))
    assert got.get(("DB-SEC-001", "f_2")) == "Failed", (kind, got)
    assert not [v for v in values if v in json.dumps(d, default=str)]
    e = next(s["evidence"] for s in d["signals"] if s["rule_id"] == "DB-SEC-001")
    assert "every row" in e["snippet"] and "of 100 sampled" not in e["snippet"] and "every row" in e["how_much"]


def test_two_that_the_sample_met_with_their_word_are_a_fix_and_the_text_says_sample(tmp_path, monkeypatch):
    sample_is(monkeypatch, "id between 700 and 799 or id between 1200 and 1299")
    rare = {750: {"f_2": f"paid with card {CARD[0]} at the shop"}, 720: {"f_2": f"card {CARD[1]} declined"}}
    got, d = result(make(tmp_path / "w.db", 6000, {"f_1": lambda r, i: "ok", "f_2": lambda r, i: note(r)}, rare))
    e = next(s["evidence"] for s in d["signals"] if s["rule_id"] == "DB-SEC-001")
    assert got.get(("DB-SEC-001", "f_2")) == "Failed" and "2 of 100 sampled" in e["snippet"]
    assert "every row" not in e["snippet"]


def test_phone_numbers_in_a_log_that_the_sample_did_not_meet(tmp_path):
    path = tmp_path / "l.db"
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE app_logs (id INTEGER PRIMARY KEY, message TEXT)")
        ph = {int(k * 190 + 7): f"OTP sent to {scenarios.mobile_like(R)}" for k in range(30)}
        c.executemany("INSERT INTO app_logs VALUES (?,?)", [(i, ph.get(i, "job done")) for i in range(6000)])
    assert result(f"sqlite:///{path}")[0].get(("DB-SEC-003", None)) == "Failed"


# ---------------------------------------------------------------- luck must never fail a check
def number(r, n, first="23456789"):
    return r.choice(first) + "".join(r.choice("0123456789") for _ in range(n - 1))


@pytest.mark.parametrize("seed", range(12))
@pytest.mark.parametrize("n", [3, 40, 6000])
def test_random_numbers_of_the_same_length_never_fail(tmp_path, seed, n):
    """One in ten passes the check digit by luck. Tracking numbers in 3, in 40 or in all rows."""
    r = random.Random(seed)
    cells = {
        int((k + 0.5) * 6000 / n): {"f_1": f"tracking {number(r, 12)}", "f_2": f"voucher {number(r, 16, '456')}"}
        for k in range(n)
    }
    got, _ = result(make(tmp_path / "n.db", 6000, {"f_1": lambda r, i: note(r), "f_2": lambda r, i: note(r)}, cells))
    assert "Failed" not in got.values(), got


def test_a_few_lucky_numbers_are_a_question_not_a_failure(tmp_path):
    rare = spread(3, 6000, [f"ref {v}" for v in AADHAAR], "f_1")
    got, _ = result(make(tmp_path / "f.db", 6000, {"f_1": lambda r, i: note(r)}, rare))
    assert got.get(("DB-SEC-001", "f_1")) == "Needs Review", "three numbers that pass are worth a look, and no proof"


def test_real_numbers_among_many_order_numbers_stay_out_of_fix(tmp_path):
    r = random.Random(5)
    rare = spread(12, 6000, AADHAAR, "f_1")
    got, _ = result(make(tmp_path / "m.db", 6000, {"f_1": lambda _r, i: number(r, 12)}, rare))
    assert "Failed" not in got.values(), "among 6,000 look-alikes nobody can tell 12 real ones apart"


# ---------------------------------------------------------------- what is said, and the limits
def test_the_result_says_what_was_searched_and_shows_the_count(tmp_path):
    rare = spread(12, 6000, AADHAAR, "f_2")
    _, d = result(make(tmp_path / "s.db", 6000, {"f_1": lambda r, i: "ok", "f_2": lambda r, i: note(r)}, rare))
    assert d["stats"]["every_row"] == {"tables": 1, "left": 0}
    r = engine.evaluate({"database": d}, {"database": "x"})
    r["inventory"], r["stats"], r["meta"] = (
        {"database": d["inventory"]},
        {"database": d["stats"]},
        {"scan_date": "2026-12-23"},
    )
    r = engine.reviewed(r, {})
    p = places.one(r, "zz_7.f_2")
    assert p["title"].startswith("12 ") and "every row" in p["found"]["text"]
    assert any("every row" in x["text"].lower() and "1 table" in x["text"] for x in coverage_box(r))
    assert "every row" in render_html(r, printable=True)


def test_a_table_that_is_too_large_is_said_and_quick_mode_searches_nothing(tmp_path, monkeypatch):
    url = make(tmp_path / "b.db", 3000, {"f_1": lambda r, i: note(r)}, spread(12, 3000, AADHAAR, "f_1"))
    monkeypatch.setattr(database, "SEARCH_ROWS", 2000)
    got, d = result(url)
    assert d["stats"]["every_row"] == {"tables": 0, "left": 1}
    assert not d["executed"].get("DB-SEC-001"), "not searched: no pass"
    d = database.scan_database(url, max_values=0)
    assert d["stats"]["every_row"] == {"tables": 0, "left": 0}
    d = database.scan_database(url, max_values=1000, time_budget_s=60)
    assert d["stats"]["every_row"]["tables"] == 1, "In-depth searches it"


def test_a_password_column_is_never_searched(tmp_path, monkeypatch):
    from dpdp_guard.scanners import sampling

    asked = []
    real = sampling.search
    monkeypatch.setattr(
        sampling,
        "search",
        lambda conn, backend, table, columns, *a, **k: (
            asked.extend(columns) or real(conn, backend, table, columns, *a, **k)
        ),
    )
    result(
        make(
            tmp_path / "p.db",
            3000,
            {"password": lambda r, i: "x1", "otp": lambda r, i: "1234", "f_1": lambda r, i: note(r)},
            {},
        )
    )
    assert asked and not [c for c in asked if "password" in c or "otp" in c]


def test_the_database_is_asked_for_everything_that_is_judged():
    """The faster pattern of the database may bring back more rows than are judged, never fewer."""
    import re

    from dpdp_guard.scanners import every_row

    r = random.Random(2)
    texts = [*AADHAAR, *CARD, *PAN, "a.b@okhdfcbank", "x@ybl", "91-1234-5678-9012", "me@site.example.in"]
    texts += [scenarios.mobile_like(r) for _ in range(20)]
    texts += [f"pay {t}, thanks" for t in texts] + [f"({t})" for t in texts] + ["nothing", "12", "a@b"]
    for cats in (every_row.NUMBERS, every_row.NUMBERS + every_row.CONTACTS):
        asked, judged = re.compile(every_row.in_database(cats)), re.compile(every_row.pattern(cats))
        assert not [t for t in texts if judged.search(t) and not asked.search(t)]
        assert sum(bool(judged.search(t)) for t in texts) > 300


@pytest.mark.parametrize("name", ["PLACES_PG_URL", "PLACES_MYSQL_URL"])
def test_on_a_real_server(name):
    import os

    from sqlalchemy import create_engine, text

    url = os.environ.get(name)
    if not url:
        pytest.skip(f"{name} is not set")
    r, eng, pg = random.Random(4), create_engine(url), "postgresql" in url
    with eng.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS zz_rare"))
        c.execute(
            text(
                f"CREATE TABLE zz_rare(id INT PRIMARY KEY, f1 TEXT, big BIGINT, doc {'JSONB' if pg else 'JSON'}, otp VARCHAR(20))"
            )
        )
        rows = [
            {"i": i, "f": note(r), "b": r.randint(1, 10**6), "d": json.dumps({"a": note(r)}), "o": AADHAAR[0]}
            for i in range(5000)
        ]
        for k in range(12):
            number_ = int(AADHAAR[k + 12].replace(" ", ""))
            rows[k * 400 + 9] |= {"f": f"id {AADHAAR[k]} ok", "b": number_, "d": json.dumps({"x": [{"y": PAN[k]}]})}
        doc = "CAST(:d AS jsonb)" if pg else ":d"
        c.execute(text(f"INSERT INTO zz_rare VALUES(:i, :f, :b, {doc}, :o)"), rows)
    try:
        d = database.scan_database(url, max_values=100, time_budget_s=60)
        hit = {
            s["evidence"]["column"]: s.get("confidence", "Confirmed")
            for s in d["signals"]
            if s["rule_id"] == "DB-SEC-001" and "zz_rare" in s["evidence"]["table"]
        }
        assert hit == dict.fromkeys(("f1", "big", "doc"), "Confirmed"), hit
        assert not [v for v in (*AADHAAR, *PAN) if v in json.dumps(d, default=str)]
    finally:
        with eng.begin() as c:
            c.execute(text("DROP TABLE zz_rare"))


# ---------------------------------------------------------------- numbers that a word names
WORDED = {
    "PASSPORT": ("passport no. {} of the guest", lambda k: f"M{1234567 + k * 7}"),
    "VOTER_ID": ("मतदाता पहचान पत्र {} दिखाया", lambda k: f"ABX{2234567 + k * 7}"),
    "DRIVING_LICENSE": ("driving licence {} checked", lambda k: f"KA05 2019{1234567 + k * 7:07d}"),
    "BANK": ("refund to account no {} of the customer", lambda k: str(502100123450 + k * 7)),
    "HEALTH": ("ABHA {} linked", lambda k: f"91-{1234 + k}-{2345 + k}-{3456 + k}"),
}


@pytest.mark.parametrize("kind", WORDED)
@pytest.mark.parametrize("met", [False, True], ids=["the sample met none", "the sample met one"])
def test_a_rare_number_with_its_word_is_a_fix_whatever_the_sample_met(tmp_path, monkeypatch, kind, met):
    sample_is(monkeypatch, "id between 200 and 299" if met else "id < 200")
    form, value = WORDED[kind]
    values = [value(k) for k in range(12)]
    rare = spread(12, 6000, [form.format(v) for v in values], "f_2")
    got, d = result(make(tmp_path / "w.db", 6000, {"f_1": lambda r, i: "ok", "f_2": lambda r, i: note(r)}, rare))
    assert got == {("DB-SEC-001", "f_2"): "Failed"}
    e = next(s["evidence"] for s in d["signals"] if s["rule_id"] == "DB-SEC-001")
    assert "12 rows, found by searching every row" in e["snippet"] and e["categories"] == [kind]
    assert not [v for v in values if v in json.dumps(d, default=str)]


@pytest.mark.parametrize("kind", ["PASSPORT", "VOTER_ID", "DRIVING_LICENSE", "BANK"])
def test_the_same_forms_beside_a_word_for_a_thing_are_nothing(tmp_path, kind):
    values = [WORDED[kind][1](k) for k in range(40)]
    words = ("order {}", "passport office sent parcel {}", "invoice {} for the driving school", "batch {}")
    cells = [words[k % 4].format(v) for k, v in enumerate(values)]
    url = make(tmp_path / "t.db", 3000, {"f_1": lambda r, i: note(r)}, spread(40, 3000, cells, "f_1"))
    assert "Failed" not in result(url)[0].values()


@pytest.mark.parametrize("met", [False, True], ids=["found by the search", "also in the sample"])
def test_a_single_number_with_its_word_is_a_question(tmp_path, monkeypatch, met):
    url = make(tmp_path / "o.db", 3000, {"f_1": lambda r, i: note(r)}, {1500: {"f_1": "our passport no. M1234567"}})
    sample_is(monkeypatch, "f_1 LIKE '%passport%' OR id < 90" if met else "f_1 NOT LIKE '%passport%'")
    got, d = result(url)
    assert got == {("DB-SEC-001", "f_1"): "Needs Review"}
    assert "the word beside it says what it is" in str(d["signals"])


def test_a_column_that_was_not_searched_to_its_end_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(every_row, "MANY", 400)
    r = random.Random(3)
    cells = {"f_1": lambda _r, i: f"order {number(r, 12)}"}
    _, d = result(make(tmp_path / "m.db", 3000, cells, {}))
    assert d["stats"]["every_row"]["left"] == 1


def test_luck_is_computed_for_thousands_of_numbers():
    assert every_row.by_luck(3000, 300, 0.1) == pytest.approx(0.51, abs=0.02)
    assert every_row.by_luck(3000, 600, 0.1) < 1e-40 and every_row.by_luck(2, 2, 0.1) == pytest.approx(0.01)


def test_other_id_numbers_in_text_are_listed_and_never_fail(tmp_path):
    cells = {"full_name": lambda r, i: "Asha Verma", "f_2": lambda r, i: f"membership no. {88213 + i} renewed"}
    got, d = result(make(tmp_path / "p.db", 60, cells, {}))
    assert not [k for k in got if k[1] == "f_2"]
    col = next(c for t in d["inventory"]["tables"] for c in t["columns"] if c["name"] == "f_2")
    assert "ISSUED_ID" in col["observed"]
