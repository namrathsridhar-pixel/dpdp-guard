"""A3. Synthetic SQLite regressions for claims about data the scanner actually read."""

import base64
import json
import random
import sqlite3

import pytest

from bench.corpus import aadhaar, pan
from dpdp_guard import engine, protection
from dpdp_guard.scanners import database


def inspect_db(tmp_path, ddl, tables, **opts):
    path = tmp_path / f"db{len(list(tmp_path.iterdir()))}.sqlite"
    with sqlite3.connect(path) as conn:
        conn.executescript(ddl)
        for table, rows in tables.items():
            conn.executemany(f"INSERT INTO {table} VALUES ({','.join('?' for _ in rows[0])})", rows)
    raw = database.scan_database(f"sqlite:///{path}", **opts)
    assert not raw["errors"]
    assert not set(raw.get("unproven", {})).intersection(raw["executed"])
    checks = engine.evaluate({"database": raw}, {"database": "fixture"})["checks"]
    return raw, {k: v["outcome"] for k, v in checks.items()}


def sample(tmp_path, column, values, ty="text", table="members", **opts):
    return inspect_db(
        tmp_path,
        f"create table {table}(id integer primary key,{column} {ty},created_at text)",
        {table: [(i, v, "2025-01-01") for i, v in enumerate(values)]},
        **opts,
    )


@pytest.mark.parametrize(
    "column,ty,kind",
    [
        ("kyc_token", "text", "id"),
        ("customer_ref_hash", "text", "pan"),
        ("footprint_notes", "text", "id"),
        ("kyc_ref", "decimal(12,0)", "numeric"),
        ("kyc_ref", "numeric", "numeric"),
        ("vivaran", "text", "devanagari"),
        ("body", "text", "long"),
        ("aadhaar", "text", "b64"),
    ],
)
def test_read_disguised_identifiers(tmp_path, column, ty, kind):
    rng = random.Random(21)

    def make():
        n = aadhaar(rng)
        if kind == "numeric":
            return int(n.replace(" ", ""))
        if kind == "pan":
            return pan(rng)
        if kind == "devanagari":
            return "आशा वर्मा " + n.translate(str.maketrans("0123456789", "०१२३४५६७८९"))
        if kind == "b64":
            return base64.b64encode(f"aadhaar={n}&v=1".encode()).decode()
        if kind == "long":
            return "ordinary prose " * 310 + " aadhaar " + n
        return n if column == "kyc_token" else "aadhaar " + n

    values = [make() for _ in range(12)]
    raw, checks = sample(tmp_path, column, values, ty)
    assert checks["DB-SEC-001"] == "Failed"
    assert checks["DB-SEC-002"] != "Passed"
    assert not any(str(v) in json.dumps(raw, default=str, ensure_ascii=False) for v in values)


@pytest.mark.parametrize(
    "name", ["password_hash", "access_token", "pin", "mobile_otp", "user_secret", "api_key", "refreshToken"]
)
def test_auth_data_never_read_or_approved(tmp_path, name):
    assert database.is_credential(name)
    raw, checks = sample(tmp_path, name, ["private fixture"] * 3)
    assert raw["stats"]["values_sampled"] == 6
    assert checks["DB-SEC-002"] not in {"Passed", "Not Applicable"}
    assert checks["DB-SEC-001"] != "Passed"


def test_pan_hash_is_weak(tmp_path):
    raw, checks = sample(tmp_path, "pan_number", ["a7" * 16] * 4)
    assert checks["DB-SEC-002"] == "Needs Review"
    assert raw["inventory"]["tables"][0]["columns"][0]["protection"]["state"] == "review"


@pytest.mark.parametrize("size,limit", [(20000, 100), (25, 10), (12, 1)])
def test_rare_sample_cannot_clear_table(tmp_path, size, limit):
    # Guarantee that a clean partial sample never clears the unsampled rows.
    raw, checks = sample(tmp_path, "notes", ["Printer is broken"] * size, max_values=limit)
    assert checks["DB-SEC-001"] == "Not Tested"
    why = raw["unproven"]["DB-SEC-001"]
    assert str(limit) in why and f"{size:,}" in why


def test_real_token_and_truncation_are_distinct(tmp_path):
    for v in ["tok_01abcdef0123456789", "XXXX XXXX 8888"]:
        _, checks = sample(tmp_path, "aadhaar_ref", [v] * 10)
        assert checks["DB-SEC-002"] == "Passed"
    assert protection.shape(base64.b64encode(b"ordinary printable message 00001234").decode()) != "encrypted"


@pytest.mark.parametrize(
    "flag,values,missing",
    [
        ("cookie_consent", ["yes"] * 3, 2),
        ("parental_consent", ["no"] * 3, 2),
        ("guardian_consent", ["yes", None, "no"], 1),
        ("parent_consent", ["yes", "true", "no"], 0),
        ("parental_consent", ["pending", "revoked", "yes"], 2),
    ],
)
def test_consent_is_per_minor(tmp_path, flag, values, missing):
    raw, checks = inspect_db(
        tmp_path,
        f"create table pupils(id integer,dob text,{flag} text)",
        {"pupils": list(zip(range(3), ["2015-01-02", "2016-10-05", "1990-01-01"], values, strict=True))},
    )
    if missing:
        assert checks["DB-CHD-001"] == "Needs Review"
        ev = next(s["evidence"] for s in raw["signals"] if s["rule_id"] == "DB-CHD-001")
        assert ev["count"] == missing and ev["weak"] and ev["reason"]
    else:
        assert checks["DB-CHD-001"] == "Passed"
        assert "2" in raw["executed"]["DB-CHD-001"]


@pytest.mark.parametrize(
    "field,values,table,expected",
    [
        ("email", ["a@example.org"], "users", "Not Applicable"),
        ("dob", ["1990-01-01"], "people", "Not Applicable"),
        ("grade", ["Std 3", "Std 4"], "pupils", "Needs Review"),
        ("dob", ["unknown"], "users", "Not Tested"),
    ],
)
def test_child_scope(tmp_path, field, values, table, expected):
    raw, checks = sample(tmp_path, field, values, table=table)
    assert checks["DB-CHD-001"] == expected
    if expected == "Not Tested":
        assert "DB-CHD-001" in raw["unproven"]


def test_unchecked_guardian_table_does_not_prove_consent(tmp_path):
    raw, checks = inspect_db(
        tmp_path,
        "create table pupils(id int,dob text);create table guardian_consents(pupil_id int,verified_at date)",
        {"pupils": [(1, "2017-02-03")], "guardian_consents": [(2, "2020-05-01")]},
    )
    assert checks["DB-CHD-001"] == "Not Tested"
    assert raw["unproven"]["DB-CHD-001"]


@pytest.mark.parametrize(
    "name", ["candidate_id", "sentiment", "mandate_ref", "is_updated", "email_attempts", "last_login_at", "dob"]
)
def test_retention_needs_real_date(tmp_path, name):
    _, checks = inspect_db(
        tmp_path, f"create table people(email text,{name} text)", {"people": [("a@example.org", "not a date")]}
    )
    assert checks["DB-RET-001"] == "Needs Review"


@pytest.mark.parametrize(
    "created,activity,expected",
    [
        ("2012-01-01", None, "Needs Review"),
        (1325376000, None, "Needs Review"),
        (1325376000000, None, "Needs Review"),
        ("2012-01-01", "2026-12-01", "Passed"),
        ("2012-01-01", "", "Needs Review"),
        ("broken", None, "Not Tested"),
        (None, None, "Not Tested"),
        ("2026-12-01", None, "Passed"),
    ],
)
def test_retention_precedence(tmp_path, created, activity, expected):
    from datetime import date

    today = date.today().isoformat()
    created = today if created == "2026-12-01" else created
    activity = today if activity == "2026-12-01" else activity
    raw, checks = inspect_db(
        tmp_path,
        "create table users(email text,created_at numeric,last_login_at text,updated_at text)",
        {"users": [("a@example.org", created, activity, today)]},
        policy={"retention_days": {"EMAIL": 365}},
    )
    assert checks["DB-RET-002"] == expected
    if expected == "Not Tested":
        assert raw["unproven"]["DB-RET-002"]


def test_modified_time_does_not_reset_retention(tmp_path):
    from datetime import date

    _, checks = inspect_db(
        tmp_path,
        "create table people(email text,created_at text,updated_at text)",
        {"people": [("a@example.org", "2012-01-01", date.today().isoformat())]},
        policy={"retention_days": {"EMAIL": 365}},
    )
    assert checks["DB-RET-002"] == "Needs Review"
