"""Part E: random rows, counts made by the database, JSON fields and stored files. Synthetic values only."""

import json
import random
import re
import sqlite3

import pytest
from sqlalchemy import create_engine

from bench.corpus import aadhaar, phone
from dpdp_guard.report import personal_data_view, render_html, run_scan
from dpdp_guard.scanners import jsonwalk, sampling
from dpdp_guard.scanners.database import scan_database

R = random.Random(8)
PNG, JPG = b"\x89PNG\r\n\x1a\n" + bytes(30), b"\xff\xd8\xff\xe0" + bytes(30)


@pytest.fixture(scope="module")
def big(tmp_path_factory):
    """20,000 rows where the problem starts late: a scan of the first rows would call this log clean."""
    db = tmp_path_factory.mktemp("s") / "big.db"
    phones = [phone(R) for _ in range(6000)]
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE app_logs (id INTEGER PRIMARY KEY, message TEXT, created_at TEXT)")
        rows = [
            (i, "job done" if i < 14000 else f"OTP sent to {phones[i - 14000]}", "2026-01-01") for i in range(20000)
        ]
        c.executemany("INSERT INTO app_logs VALUES (?,?,?)", rows)
        c.execute("CREATE TABLE members (id INTEGER PRIMARY KEY, aadhaar_no TEXT, created_at TEXT)")
        bad = "2345 6789 0123"  # right format, wrong checksum: counted by nobody
        c.executemany("INSERT INTO members VALUES (?,?,'')", [(i, aadhaar(R) if i % 4 else bad) for i in range(4000)])
        c.execute("CREATE TABLE tiny (id INTEGER PRIMARY KEY, email TEXT, created_at TEXT)")
        c.executemany("INSERT INTO tiny VALUES (?,?,'')", [(i, f"learner{i}@gmail.in") for i in range(20)])
    return db, phones


def test_random_rows_find_a_problem_that_starts_late_and_the_count_is_exact(big):
    db, phones = big
    r = run_scan(db_url=f"sqlite:///{db}")
    assert r["checks"]["DB-SEC-003"]["outcome"] == "Failed"
    st = r["stats"]["database"]
    assert st["sampling_methods"] == {"every row": 1, "random rows": 2}
    cols = {f"{t['name']}.{c['name']}": c for t in r["inventory"]["database"]["tables"] for c in t["columns"]}
    assert cols["app_logs.message"]["values"]["PHONE"]["exact"] == 6000
    assert cols["members.aadhaar_no"]["values"]["AADHAAR"]["exact"] == 3000  # the checksum is applied in SQLite
    assert cols["tiny.email"]["values"]["EMAIL"]["exact"] == 20  # every row was read
    html = render_html(r, scan_id="x")
    assert "random rows (2 tables)" in html and "6,000 log lines contain phone numbers" in html
    assert "6,000 rows match in the whole table" in render_html(r, printable=True)
    assert not any(p in str(r) + html for p in phones[:200])


def test_when_the_database_cannot_count_the_sample_gives_an_estimate(big, monkeypatch):
    monkeypatch.setattr(sampling, "exact_count", lambda *a, **k: None)
    r = run_scan(db_url=f"sqlite:///{big[0]}")
    cols = {f"{t['name']}.{c['name']}": c for t in personal_data_view(r)["tables"] for c in t["columns"]}
    assert "estimated from the sample" in cols["app_logs.message"]["exact"]
    assert r["checks"]["DB-SEC-003"]["outcome"] == "Failed" and not r.get("errors")


def test_a_count_stops_at_its_time_limit(big):
    eng = create_engine(f"sqlite:///{big[0]}")
    with eng.connect() as c:
        assert sampling.exact_count(c, "sqlite", '"app_logs"', '"message"', "PHONE", 5) == 6000
        assert sampling.exact_count(c, "sqlite", '"app_logs"', '"message"', "PHONE", 0) is None
        assert sampling.exact_count(c, "sqlite", '"app_logs"', '"message"', "PHONE", 1e-9) is None  # stopped midway
        assert sampling.exact_count(c, "sqlite", '"nothing"', '"message"', "PHONE", 5) is None
        assert sampling.exact_count(c, "sqlite", '"app_logs"', '"message"', "RELIGION", 5) is None  # no format to count
        assert sampling.exact_count(c, "sqlite", '"app_logs"', '"message"', "PHONE", 5) == 6000  # still usable after


class Fake:
    """A connection that records its statements and fails on chosen words."""

    def __init__(self, rows, fail=()):
        self.sql, self.rows, self.fail, self.rolled = [], rows, fail, 0

    def execute(self, stmt, params=None):
        self.sql.append(str(stmt))
        if any(w in str(stmt) for w in self.fail):
            raise RuntimeError("not allowed")
        self.last = [(1, 900_000)] if "MIN(" in str(stmt) else self.rows
        return self

    def fetchall(self):
        return self.last

    def fetchone(self):
        return self.last[0]

    def rollback(self):
        self.rolled += 1


@pytest.mark.parametrize(
    "backend,estimate,fail,method,words",
    [
        ("postgresql", 900, (), "random", "ORDER BY random()"),
        ("postgresql", 500_000, (), "random", "TABLESAMPLE BERNOULLI"),
        ("postgresql", 9_000_000, (), "blocks", "TABLESAMPLE SYSTEM"),
        ("postgresql", 500_000, ("TABLESAMPLE",), "first", "LIMIT 100"),
        ("mysql", 900, (), "random", "ORDER BY RAND()"),
        ("mariadb", 900_000, (), "ranges", 'WHERE "id" >= :start'),
        ("mysql", 900_000, ("MIN(",), "first", "LIMIT 100"),
        ("postgresql", 0, (), "first", "LIMIT 100"),  # size not known
        ("sqlite", 5_000_000, (), "ranges", 'WHERE "id" >= :start'),
    ],
)
def test_the_method_fits_the_database_and_falls_back(backend, estimate, fail, method, words):
    c = Fake([("x",)] * 100, fail)
    rows, used = sampling.fetch(c, backend, '"t"', ['"a"'], estimate, 100, '"id"')
    assert used == method and len(rows) == 100 and any(words in s for s in c.sql)
    assert all(re.search(r"LIMIT \d+$|MAX", s) for s in c.sql)  # every read is bounded
    assert c.rolled == bool(fail)


def test_json_fields_are_walked_and_reported_by_path(tmp_path):
    db = tmp_path / "j.db"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE sessions_data (id INTEGER PRIMARY KEY, payload TEXT, created_at TEXT)")
        for i in range(20):
            doc = {
                "profile": {"full_name": f"Learner {i}", "contact": {"phone": phone(R)}, "password": "9876543210"},
                "ids": [{"pan": "ABCPE1234F"}],
                f"asha{i}@gmail.com": {"mobile": phone(R)},  # a key can be personal data too
            }
            c.execute("INSERT INTO sessions_data VALUES (?,?,'')", (i, json.dumps(doc)))
    res = scan_database(f"sqlite:///{db}")
    col = res["inventory"]["tables"][0]["columns"][0]
    assert col["json"] == {
        "profile.full_name": ["NAME"],
        "profile.contact.phone": ["PHONE"],
        "ids[].pan": ["PAN"],
        "*.mobile": ["PHONE"],
        "*": ["EMAIL"],  # the key itself, shown only as a star
    }
    assert col["values"]["PAN"]["count"] == 20 and col["protection"]["state"] == "failed"
    assert "asha" not in str(res) and "ABCPE" not in str(res) and "9876543210" not in str(res)


def test_a_json_key_seen_once_is_hidden_unless_it_is_a_known_field():
    counts = jsonwalk.key_counts([{"ravi": {"phone": "1"}}])
    known = lambda k: k == "phone"
    assert jsonwalk.shown(("ravi", "phone"), counts, known) == "*.phone"
    assert (
        jsonwalk.parse("{not json}") is None and jsonwalk.parse("hello") is None and jsonwalk.parse("[1,2]") == [1, 2]
    )
    deep = "[" * 5000 + "]" * 5000
    assert jsonwalk.parse(deep) is None or jsonwalk.leaves(jsonwalk.parse(deep)) == []


@pytest.mark.parametrize(
    "head,kind",
    [
        (JPG[:16], "JPEG image"),
        (PNG[:16], "PNG image"),
        (b"%PDF-1.7\n", "PDF document"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "WebP image"),
        (b"\x00\x00\x00\x18ftypheic", "HEIC image"),
        (b"\x8f\x11\x02random cipher", None),
        (b"", None),
        ("%PDF", None),
    ],
)
def test_file_type_from_the_first_bytes(head, kind):
    assert sampling.file_type(head) == kind


def test_stored_files_ask_a_person_and_are_never_opened(tmp_path, monkeypatch):
    db = tmp_path / "f.db"
    with sqlite3.connect(db) as c:
        c.execute(
            "CREATE TABLE applicants (id INTEGER PRIMARY KEY, full_name TEXT, id_proof BLOB, face_key BLOB, created_at TEXT)"
        )
        c.executemany(
            "INSERT INTO applicants VALUES (?,?,?,?,'')",
            [(i, "Learner", JPG if i % 2 else b"%PDF-1.4" + bytes(20), b"\x01" * 40) for i in range(10)],
        )
        c.execute("CREATE TABLE banners (id INTEGER PRIMARY KEY, art BLOB, created_at TEXT)")
        c.execute("INSERT INTO banners VALUES (1,?,'')", (PNG,))
    r = run_scan(db_url=f"sqlite:///{db}")
    assert r["checks"]["DB-INV-003"]["outcome"] == "Needs Review"
    cols = {f"{t['name']}.{c['name']}": c for t in personal_data_view(r)["tables"] for c in t["columns"]}
    assert (
        "may be ID scans" in cols["applicants.id_proof"]["label"]
        and "JPEG image, PDF document" in cols["applicants.id_proof"]["how"]
    )
    assert "banners.art" not in cols and "applicants.face_key" not in cols  # artwork, and bytes that are no known file
    assert r["stats"]["database"]["binary_columns"] == 3 and r["stats"]["database"]["file_columns"] == 2


def test_a_table_with_only_a_secret_and_a_file_is_not_sampled(tmp_path):
    db = tmp_path / "k.db"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE vault (password TEXT, blob_data BLOB)")
        c.execute("INSERT INTO vault VALUES ('9876543210', ?)", (PNG,))
    res = scan_database(f"sqlite:///{db}")
    assert res["stats"]["values_sampled"] == 0 and "9876543210" not in str(res)
