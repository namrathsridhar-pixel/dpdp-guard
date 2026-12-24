"""Database checks added in v2 (brief §7): use after withdrawal, retention breach, issued identifiers, error tables
as logs and the parental-consent link. Local SQLite fixtures only; every check is an aggregate COUNT."""

import sqlite3
from datetime import date, timedelta

import pytest

from dpdp_guard import engine, policy
from dpdp_guard.scanners.database import consent_links, issued_identifier, scan_database

OLD = (date.today() - timedelta(days=1200)).isoformat()
NEW = (date.today() - timedelta(days=10)).isoformat()


def make(path, *, cancelled=False, purpose=True):
    c = sqlite3.connect(path)
    c.executescript(f"""
    CREATE TABLE members (id INTEGER PRIMARY KEY, member_code TEXT, full_name TEXT, email TEXT, created_at DATE);
    CREATE TABLE consent_records (id INTEGER PRIMARY KEY, member_id INTEGER, {"purpose TEXT," if purpose else ""}
                                  decision TEXT, recorded_at DATE, withdrawn_at DATE);
    CREATE TABLE campaign_queue (id INTEGER PRIMARY KEY, member_id INTEGER, {"purpose TEXT," if purpose else ""}
                                 scheduled_at DATE, status TEXT);
    CREATE TABLE support_tickets (id INTEGER PRIMARY KEY, member_id INTEGER, created_at DATE, status TEXT);
    CREATE TABLE import_errors (id INTEGER PRIMARY KEY, diagnostic TEXT, created_at DATE);
    """)
    for i in range(1, 41):
        c.execute(
            "INSERT INTO members VALUES (?,?,?,?,?)",
            (i, f"M-{1000 + i}", f"Person {i}", f"p{i}@example.org", OLD if i <= 15 else NEW),
        )
        p = ("Offers",) if purpose else ()
        c.execute(
            f"INSERT INTO consent_records VALUES (?,?,{'?,' if purpose else ''}?,?,?)",
            (i, i, *p, "Withdrawn" if i <= 6 else "Granted", "2024-01-01", "2024-03-01" if i <= 6 else None),
        )
        c.execute(
            f"INSERT INTO campaign_queue VALUES (?,?,{'?,' if purpose else ''}?,?)",
            (i, i, *p, "2024-04-01", "Cancelled" if cancelled and i <= 6 else "Queued"),
        )
        c.execute("INSERT INTO support_tickets VALUES (?,?,?,?)", (i, i, "2024-05-01", "Open"))
    c.execute("INSERT INTO import_errors VALUES (1, 'Rejected row: mobile 9876543219 for Person 3', ?)", (NEW,))
    c.commit()
    c.close()
    return f"sqlite:///{path}"


def outcomes(res):
    rep = engine.evaluate({"database": res}, {"database": "db"})
    return {k: v for k, v in rep["checks"].items() if k.startswith("DB-")}, rep


def test_use_after_withdrawal_auto_detected_is_needs_review(tmp_path):
    res = scan_database(make(tmp_path / "a.db"))
    checks, rep = outcomes(res)
    assert checks["DB-CON-001"]["outcome"] == "Needs Review"  # an automatic link is Likely, never a failure
    assert "6 rows in campaign_queue" in checks["DB-CON-001"]["evidence"][0]
    # support tickets after a marketing withdrawal are lawful: no purpose column, no link
    assert [l["processing"] for l in res["stats"]["consent_links"]] == ["campaign_queue"]


def test_use_after_withdrawal_confirmed_link_fails_and_cancelled_rows_pass(tmp_path):
    link = [
        {
            "consent_table": "consent_records",
            "subject": "member_id",
            "withdrawn_at": "withdrawn_at",
            "processing_table": "campaign_queue",
            "processing_time": "scheduled_at",
            "purpose": "purpose",
        }
    ]
    checks, rep = outcomes(scan_database(make(tmp_path / "b.db"), policy={"consent_links": link}))
    assert checks["DB-CON-001"]["outcome"] == "Failed"
    f = next(f for f in rep["findings"] if f["rule_id"] == "DB-CON-001")
    assert f["confidence"] == "Confirmed" and f["evidence"]["count"] == 6
    checks, _ = outcomes(scan_database(make(tmp_path / "c.db", cancelled=True), policy={"consent_links": link}))
    assert checks["DB-CON-001"]["outcome"] == "Passed"


def test_no_purpose_means_no_inferred_link_and_not_tested(tmp_path):
    res = scan_database(make(tmp_path / "d.db", purpose=False))
    checks, _ = outcomes(res)
    assert res["stats"]["consent_links"] == []
    assert checks["DB-CON-001"]["outcome"] == "Not Tested"


def test_unknown_configured_link_is_ignored(tmp_path):
    bad = [
        {
            "consent_table": "nope",
            "subject": "x",
            "withdrawn_at": "y",
            "processing_table": "campaign_queue",
            "processing_time": "scheduled_at",
        }
    ]
    res = scan_database(make(tmp_path / "e.db"), policy={"consent_links": bad})
    assert res["stats"]["consent_links"] == []


def test_retention_breach_against_declared_period(tmp_path):
    url = make(tmp_path / "f.db")
    checks, rep = outcomes(scan_database(url, policy={"retention_days": {"EMAIL": 365}}))
    assert checks["DB-RET-002"]["outcome"] == "Needs Review"
    assert "15 rows in members are older than the declared retention of 365 days" in checks["DB-RET-002"]["evidence"][0]
    # import_errors holds a phone number, and nobody said how long phone numbers are kept
    checks, _ = outcomes(raw := scan_database(url, policy={"retention_days": {"EMAIL": 5000}}))
    assert checks["DB-RET-002"]["outcome"] == "Not Tested"
    assert raw["unproven"]["DB-RET-002"].startswith("import_errors holds personal data of a type without")
    checks, _ = outcomes(scan_database(url, policy={"retention_days": {"EMAIL": 5000, "PHONE": 5000}}))
    assert checks["DB-RET-002"]["outcome"] == "Passed"
    checks, _ = outcomes(scan_database(url))  # nothing declared: nothing to compare
    assert checks["DB-RET-002"]["outcome"] == "Not Tested"


def test_quick_mode_runs_no_aggregate(tmp_path):
    res = scan_database(make(tmp_path / "g.db"), max_values=0, policy={"retention_days": {"EMAIL": 1}})
    checks, _ = outcomes(res)
    assert checks["DB-CON-001"]["outcome"] == "Not Tested" and checks["DB-RET-002"]["outcome"] == "Not Tested"


def test_issued_identifiers_and_error_tables(tmp_path):
    res = scan_database(make(tmp_path / "h.db"))
    members = next(t for t in res["inventory"]["tables"] if t["name"] == "members")
    assert any(c["name"] == "member_code" and c["category"] == "ISSUED_ID" for c in members["columns"])
    assert any(s["rule_id"] == "DB-INV-002" for s in res["signals"])
    # an error table is a log: a readable phone number there is DB-SEC-003
    assert any(s["rule_id"] == "DB-SEC-003" and s["evidence"]["table"] == "import_errors" for s in res["signals"])
    assert issued_identifier("employee_code", "TEXT") and issued_identifier("enrolment_no", "VARCHAR(20)")
    assert not issued_identifier("enrolment_id", "INTEGER")  # a foreign key to a row, not issued to a person
    assert not issued_identifier("order_number", "TEXT")


def test_child_data_linked_to_parental_consent(tmp_path):
    p = tmp_path / "k.db"
    c = sqlite3.connect(p)
    c.executescript("""CREATE TABLE students (id INTEGER PRIMARY KEY, student_name TEXT, date_of_birth DATE, created_at DATE);
                       INSERT INTO students VALUES (1, 'A', '2015-01-01', '2024-01-01');""")
    c.commit()
    checks, _ = outcomes(scan_database(f"sqlite:///{p}"))
    assert checks["DB-CHD-001"]["outcome"] == "Needs Review"
    c.executescript("""CREATE TABLE guardian_consents (id INTEGER PRIMARY KEY, student_id INTEGER, guardian_email TEXT,
                       verified_at DATE); INSERT INTO guardian_consents VALUES (1, 1, 'g@example.org', '2024-01-01');""")
    c.commit()
    c.close()
    checks, _ = outcomes(scan_database(f"sqlite:///{p}"))
    assert checks["DB-CHD-001"]["outcome"] != "Needs Review"


def test_no_values_leave_the_scanner(tmp_path):
    res = scan_database(make(tmp_path / "v.db"), policy={"retention_days": {"EMAIL": 365}})
    blob = repr(res)
    for raw in ("p3@example.org", "Person 3", "9876543219", "M-1003"):
        assert raw not in blob


@pytest.mark.parametrize(
    "text,days",
    [
        ("3 years", 1095),
        ("90 days after closure", 90),
        ("24 months", 720),
        ("2 weeks", 14),
        ("as long as needed", None),
        ("", None),
    ],
)
def test_retention_text(text, days):
    assert policy.retention_days(text) == days


def test_consent_links_ignore_tables_without_withdrawal_time():
    cols = {
        (None, "consents"): [("member_id", "INT"), ("purpose", "TEXT"), ("recorded_at", "DATE")],
        (None, "queue"): [("member_id", "INT"), ("purpose", "TEXT"), ("scheduled_at", "DATE")],
    }
    assert consent_links(cols) == []
