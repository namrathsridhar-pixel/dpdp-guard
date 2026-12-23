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
    assert raw["stats"]["values_sampled"] == 6  # id and created_at only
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


def test_another_childs_consent_record_does_not_count(tmp_path):
    raw, checks = inspect_db(
        tmp_path,
        "create table pupils(id int,dob text);create table guardian_consents(pupil_id int,verified_at date)",
        {"pupils": [(1, "2017-02-03"), (3, "2018-02-03")], "guardian_consents": [(2, "2020-05-01"), (3, "2020-05-01")]},
    )
    assert checks["DB-CHD-001"] == "Needs Review"
    assert next(s for s in raw["signals"] if s["rule_id"] == "DB-CHD-001")["evidence"]["count"] == 1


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


def withdrawal_fixture(
    tmp_path, purpose, next_date=None, *, other="Marketing", configured=True, status=False, without=False
):
    ddl = (
        "create table consents(user_id integer,purpose text,"
        + ("status text, changed_at text" if status else "given_at text,withdrawn_at text")
        + ");"
    )
    ddl += "create table messages(user_id integer," + ("" if without else "purpose text,") + "sent_at text)"
    events = [(1, purpose, "withdrawn" if status else "2025-01-01", "2026-01-01")]
    if next_date:
        events.append((1, other, "granted" if status else next_date, next_date if status else None))
    link = {
        "consent_table": "consents",
        "processing_table": "messages",
        "withdrawn_at": "withdrawn_at",
        "subject": "user_id",
        "purpose": "purpose",
        "processing_time": "sent_at",
    }
    return inspect_db(
        tmp_path,
        ddl,
        {"consents": events, "messages": [(1, "2026-03-01") if without else (1, purpose.title(), "2026-03-01")]},
        policy={"consent_links": [link]} if configured else {},
    )


@pytest.mark.parametrize("cfg", [True, False])
@pytest.mark.parametrize(
    "renewed,other,count",
    [
        (None, "Marketing", 1),
        ("2026-02-01", "Marketing", 0),
        ("2026-04-01", "Marketing", 1),
        ("2026-02-01", "Billing", 1),
    ],
)
def test_withdrawal_interval(tmp_path, cfg, renewed, other, count):
    raw, checks = withdrawal_fixture(tmp_path, "marketing", renewed, other=other, configured=cfg)
    assert checks["DB-CON-001"] == (("Failed" if cfg else "Needs Review") if count else "Passed")
    assert sum(x["evidence"]["count"] for x in raw["signals"] if x["rule_id"] == "DB-CON-001") == count


@pytest.mark.parametrize(
    "renewed,expected", [(None, "Needs Review"), ("2026-02-01", "Passed"), ("2026-04-02", "Needs Review")]
)
def test_status_withdrawal(tmp_path, renewed, expected):
    _, checks = withdrawal_fixture(tmp_path, "marketing", renewed, configured=False, status=True)
    assert checks["DB-CON-001"] == expected


def test_legalhold_and_missing_purpose(tmp_path):
    raw, checks = withdrawal_fixture(tmp_path, "tax_records")
    assert checks["DB-CON-001"] == "Needs Review"
    assert any("law" in s["evidence"].get("reason", "") for s in raw["signals"] if s["rule_id"] == "DB-CON-001")
    for cfg in [True, False]:
        raw, checks = withdrawal_fixture(tmp_path, "marketing", configured=cfg, without=True)
        assert checks["DB-CON-001"] == "Not Tested"
        assert raw["unproven"]["DB-CON-001"]


@pytest.mark.parametrize(
    "table,column,text,rule",
    [
        ("api_requests", "body", "reply to asha.member@gmail.com", "DB-SEC-003"),
        ("sms_outbox", "body", "reply to asha.member@gmail.com", "DB-SEC-003"),
        ("webhook_deliveries", "body", "reply to asha.member@gmail.com", "DB-SEC-003"),
        ("app_log", "message", "order for Asha Verma, 12 MG Road, Pune 411001", "DB-SEC-003"),
        ("visits", "remarks", "Asha Verma has diabetes", "DB-SEC-004"),
        ("visits", "remarks", "has diabetes, on insulin, pregnant", "DB-INV-003"),
        ("visits", "hiv_result", "positive", "DB-SEC-002"),  # a known type: asked once, by the check on protection
        ("feedback", "comments", "spoke to Asha Verma", "DB-INV-003"),
    ],
)
def test_text_is_a_clue(tmp_path, table, column, text, rule):
    raw, checks = sample(
        tmp_path, column, [text, "queued", "done"], table=table, policy={"non_production": rule == "DB-SEC-004"}
    )
    assert checks[rule] == "Needs Review"
    ev = next(s["evidence"] for s in raw["signals"] if s["rule_id"] == rule)
    assert ev["weak"] and ev["reason"]
    assert text not in json.dumps(raw, default=str, ensure_ascii=False)


@pytest.mark.parametrize(
    "value", ["course schedule updated", "insulinpumpitem in catalogue", "office address pending", "आशा वर्मा"]
)
def test_unstructured_limits(tmp_path, value):
    raw, checks = sample(tmp_path, "remarks", [value] * 3, table="app_log", policy={"non_production": True})
    for rule in ("DB-SEC-003", "DB-SEC-004", "DB-INV-003"):
        assert checks[rule] == "Not Tested"
        assert "free text" in raw["unproven"][rule]


@pytest.mark.parametrize("kind", ["account", "upi", "repeated", "pan"])
def test_only_one_match(tmp_path, kind):
    rng = random.Random(133)
    value = {"account": aadhaar(rng), "upi": "fixturestore@okaxis", "repeated": aadhaar(rng), "pan": pan(rng)}[kind]
    raw, checks = sample(tmp_path, "value", [value, value if kind == "repeated" else "unset"], table="settings")
    assert checks["DB-SEC-001"] == "Needs Review"
    ev = next(s["evidence"] for s in raw["signals"] if s["rule_id"] == "DB-SEC-001")
    assert ev["weak"] and "2" in ev["how_much"]
    assert raw["inventory"]["tables"][0]["columns"][0]["protection"]["state"] == "review"


@pytest.mark.parametrize("kind", ["C", "F", "H", "arn", "card1", "card2", "card3"])
def test_non_personal_examples(tmp_path, kind):
    rng = random.Random(151)

    def value():
        if kind == "arn":
            return "arn:aws:iam::" + aadhaar(rng) + ":role/sample"
        if kind.startswith("card"):
            return {"card1": "4242" * 4, "card2": "4" + "1" * 15, "card3": "5555" * 3 + "4444"}[kind]
        v = pan(rng)
        return v[:3] + kind + v[4:]

    raw, checks = sample(tmp_path, "value", [value() for i in range(12)], table="suppliers")
    assert not any(s["rule_id"] == "DB-SEC-001" for s in raw["signals"])


@pytest.mark.parametrize("kind", ["aadhaar", "pan"])
def test_two_personal_identifiers(tmp_path, kind):
    rng = random.Random(34)
    raw, checks = sample(tmp_path, "value", [(pan if kind == "pan" else aadhaar)(rng) for _ in range(2)])
    assert checks["DB-SEC-001"] == "Failed"


@pytest.mark.parametrize(
    "table,expected", [("events", "Needs Review"), ("error_log", "Failed"), ("access_log", "Failed")]
)
def test_venue_is_ambiguous(tmp_path, table, expected):
    from bench.corpus import phone

    rng = random.Random(560)
    raw, checks = sample(
        tmp_path, "details", ["Call the venue on " + phone(rng) + " for parking" for _ in range(12)], table=table
    )
    assert checks["DB-SEC-003"] == expected
    if expected == "Needs Review":
        assert raw["inventory"]["tables"][0]["columns"][0]["protection"]["state"] == "review"


@pytest.mark.parametrize(
    "purpose,expected",
    [
        ("course offers", "Failed"),
        ("shop offers", "Failed"),
        ("statutory tax", "Needs Review"),
        ("regulatory filing", "Needs Review"),
    ],
)
def test_promotional_purpose(tmp_path, purpose, expected):
    _, checks = withdrawal_fixture(tmp_path, purpose)
    assert checks["DB-CON-001"] == expected


@pytest.mark.parametrize(
    "dates,expected",
    [
        (["2001-01-01", "2002-01-01"], "Failed"),
        (["2001-01-01"], "Needs Review"),
        (["2001-01-01", "2001-01-01"], "Needs Review"),
    ],
)
def test_log_birth_dates(tmp_path, dates, expected):
    _, checks = sample(tmp_path, "dob", dates, table="error_log")
    assert checks["DB-SEC-003"] == expected


@pytest.mark.parametrize(
    "purpose,when", [("news", None), ("news", ""), ("news", "2025-02-30"), (None, "2026-01-01"), (" ", "2026-01-01")]
)
def test_unreadable_processing_event(tmp_path, purpose, when):
    raw, checks = inspect_db(
        tmp_path,
        "create table consents(user_id integer,purpose text,withdrawn_at text);create table messages(user_id integer, purpose text,sent_at text)",
        {"consents": [(1, "news", "2026-02-01")], "messages": [(1, purpose, when)]},
    )
    assert checks["DB-CON-001"] == "Not Tested"
    assert raw["unproven"]["DB-CON-001"]


@pytest.mark.parametrize("age,other", [(9, None), (12, "not known")])
def test_unclear_age_does_not_hide_missing_consent(tmp_path, age, other):
    raw, checks = sample(tmp_path, "age", [age, other], table="pupils")
    assert checks["DB-CHD-001"] == "Needs Review"
    assert next(s for s in raw["signals"] if s["rule_id"] == "DB-CHD-001")["evidence"]["count"] == 1


@pytest.mark.parametrize(
    "field,match",
    [
        ("aadhaar_vid", True),
        ("aadhaar_virtual_id", True),
        ("video_id", False),
        ("provider_id", False),
        ("virtual_order_id", False),
    ],
)
def test_virtual_id_requires_context(tmp_path, field, match, monkeypatch):
    from dpdp_guard import rulepack

    values = [str(8800000000000000 + i) for i in range(4)]
    raw, _ = sample(tmp_path, field, values)
    assert not any(s["rule_id"] == "DB-UID-001" for s in raw["signals"])
    assert "DB-UID-001" in database.PENDING_RULES
    rules = rulepack.load()["rules"]
    monkeypatch.setitem(rules, "DB-UID-001", {**rules["DB-SEC-001"], "id": "DB-UID-001", "confidence": "Possible"})
    raw, checks = sample(tmp_path, field, values)
    assert (checks["DB-UID-001"] == "Needs Review") == match
    if match:
        ev = next(s["evidence"] for s in raw["signals"] if s["rule_id"] == "DB-UID-001")
        assert ev["weak"] and ev["count"] == 4
        assert all(v not in str(raw) for v in values)


@pytest.mark.parametrize("size", [5, 8, 15])
def test_sampling_counts_in_evidence(tmp_path, size):
    rng = random.Random(315)
    raw, _ = sample(tmp_path, "aadhaar", [aadhaar(rng) for _ in range(size)], max_values=4)
    ev = next(s["evidence"] for s in raw["signals"] if s["rule_id"] == "DB-SEC-001")
    assert "4 of 4 sampled values matched" in ev["how_much"] and f"(4 of {size} rows read)" in ev["how_much"]


@pytest.mark.parametrize("ty", ["DATE", "DATETIME", "TIMESTAMP"])
@pytest.mark.parametrize(
    "value,expected", [("2026-01-15", "Passed"), ("unavailable", "Needs Review"), ("", "Needs Review")]
)
def test_sqlite_affinity_needs_a_usable_date(tmp_path, ty, value, expected):
    _, checks = inspect_db(
        tmp_path, f"create table members(email text,created_at {ty})", {"members": [("member@example.test", value)]}
    )
    assert checks["DB-RET-001"] == expected


@pytest.mark.parametrize("field,table", [("pan_number", "people"), ("details", "audit_log"), ("payload", "people")])
def test_repeated_explicit_disclosure(tmp_path, field, table):
    value = pan(random.Random(23))
    if field == "payload":
        value = json.dumps({"pan": value})
    raw, checks = sample(tmp_path, field, [value] * 20, table=table)
    assert checks["DB-SEC-001"] == "Failed"
    assert raw["inventory"]["tables"][0]["columns"][0]["protection"]["state"] == "failed"
