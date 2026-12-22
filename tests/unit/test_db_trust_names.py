"""The database checks judge what a column holds, not what it is called. The same faults as in test_db_trust.py under other
names, and clean look-alikes that must not raise an alarm. Synthetic values only."""

import base64
import hashlib
import random
import sqlite3

import pytest

from bench.corpus import aadhaar, pan, phone
from dpdp_guard import engine
from dpdp_guard.scanners import database, db_children, db_consent, db_dates, db_secrets

R = random.Random(77)
DIGITS = {"tamil": "௦௧௨௩௪௫௬௭௮௯", "bengali": "০১২৩৪৫৬৭৮৯", "fullwidth": "０１２３４５６７８９"}


def number():
    return aadhaar(R).replace(" ", "")


def company_pan(kind="C"):
    v = pan(R)
    return v[:3] + kind + v[4:]


def tok(i):
    return "tok_" + hashlib.sha256(str(i).encode()).hexdigest()[:24]


def build(tmp_path, ddl, rows, **opts):
    f = tmp_path / f"d{len(list(tmp_path.iterdir()))}.db"
    with sqlite3.connect(f) as c:
        c.executescript(ddl)
        for table, values in rows.items():
            c.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(values[0]))})", values)
    raw = database.scan_database(f"sqlite:///{f}", **opts)
    out = engine.evaluate({"database": raw}, {"database": "x"})["checks"]
    assert not set(raw["unproven"]) & (set(raw["executed"]) | {s["rule_id"] for s in raw["signals"]})
    return {k: v["outcome"] for k, v in out.items()}, raw


def column(tmp_path, name, make, coltype="text", table="members", n=20, stamp="created_at text", **opts):
    rows = {table: [(i, make(i), "2026-01-01" if "created" in stamp else "M1") for i in range(n)]}
    return build(tmp_path, f"create table {table}(id integer primary key, {name} {coltype}, {stamp})", rows, **opts)


@pytest.mark.parametrize(
    "name", ["member_ref_token", "doc_digest", "uid_hash", "identity_enc", "order_ref", "file_hash"]
)
def test_a_readable_number_fails_whatever_the_column_is_called(tmp_path, name):
    out, _ = column(tmp_path, name, lambda i: number())
    assert out["DB-SEC-001"] == "Failed" and out["DB-SEC-002"] != "Passed"


@pytest.mark.parametrize("coltype", ["decimal(12,0)", "numeric(12)", "bigint", "real", ""])
def test_numbers_are_read_in_every_kind_of_column(tmp_path, coltype):
    assert column(tmp_path, "applicant_no", lambda i: int(number()), coltype)[0]["DB-SEC-001"] == "Failed"


@pytest.mark.parametrize("script", list(DIGITS))
def test_digits_of_other_scripts_are_read(tmp_path, script):
    to = str.maketrans("0123456789", DIGITS[script])
    assert column(tmp_path, "note", lambda i: number().translate(to))[0]["DB-SEC-001"] == "Failed"


@pytest.mark.parametrize(
    "name,make",
    [
        ("pan_hash", lambda i: hashlib.sha1(pan(R).encode()).hexdigest()),
        ("permanent_account_number", lambda i: hashlib.sha256(pan(R).encode()).hexdigest()),
        ("citizen_key_digest2x", lambda i: hashlib.sha256(pan(R).encode()).hexdigest()),
        ("aadhaar_no", lambda i: number().encode().hex()),
        ("aadhaar_no", lambda i: number()[::-1]),
        ("aadhaar_no", lambda i: base64.b64encode(base64.b64encode(number().encode())).decode()),
    ],
)
def test_weak_or_unknown_protection_never_passes(tmp_path, name, make):
    assert column(tmp_path, name, make)[0]["DB-SEC-002"] in ("Needs Review", "Not Tested", "Failed")


@pytest.mark.parametrize(
    "name,make,rule",
    [
        ("aadhaar_token", tok, "DB-SEC-001"),
        ("aadhaar_token", tok, "DB-SEC-002"),
        ("aadhaar_no", lambda i: f"XXXX XXXX {i:04}", "DB-SEC-002"),
        ("aadhaar_no", lambda i: base64.b64encode(random.Random(i).randbytes(48)).decode(), "DB-SEC-002"),
        ("order_no", lambda i: str(R.randint(2 * 10**11, 9 * 10**11)), "DB-SEC-001"),
        ("supplier_pan", lambda i: company_pan(), "DB-SEC-001"),
        ("donee_tax_no", lambda i: company_pan("T"), "DB-SEC-001"),
        ("gst_number", lambda i: f"29{company_pan()}1Z5", "DB-SEC-001"),
        ("note", lambda i: "4111 1111 1111 1111", "DB-SEC-001"),
        ("email", lambda i: f"u{i}x@gmail.com", "DB-SEC-001"),
        ("email", lambda i: f"u{i}x@gmail.com", "DB-SEC-002"),
    ],
)
def test_clean_columns_still_pass(tmp_path, name, make, rule):
    assert column(tmp_path, name, make)[0][rule] == "Passed"


@pytest.mark.parametrize("n", [1, 3])
def test_too_few_numbers_in_a_reference_column_are_asked_about(tmp_path, n):
    out, _ = column(tmp_path, "customer_ref", lambda i: pan(R), n=n)
    assert out["DB-SEC-001"] == "Not Tested" and out["DB-INV-003"] == "Needs Review"


def test_one_number_in_its_own_column_is_enough(tmp_path):
    """The column says PAN and the value is one: a single row is still a person's PAN in the open."""
    assert column(tmp_path, "pan_number", lambda i: pan(R), n=1)[0]["DB-SEC-001"] == "Failed"


@pytest.mark.parametrize("table", ["http_calls", "email_queue", "webhook_deliveries", "sms_outbox", "api_requests"])
def test_copies_of_messages_are_looked_at_like_logs(tmp_path, table):
    out, _ = column(tmp_path, "body", lambda i: f"to {phone(R)}", table=table)
    assert out["DB-SEC-003"] == "Needs Review"


@pytest.mark.parametrize("table", ["leave_requests", "service_calls", "deliveries", "mail_templates"])
def test_ordinary_tables_are_not_logs(table):
    from dpdp_guard import protection

    assert protection.place(table) == "app"


def test_a_column_about_people_that_is_not_understood_blocks_the_pass(tmp_path):
    out, raw = column(tmp_path, "tb_test", lambda i: "positive")
    assert out["DB-INV-003"] == "Not Tested" and "members.tb_test" in raw["unproven"]["DB-INV-003"]


def test_what_was_not_read_is_named(tmp_path):
    out, raw = column(tmp_path, "scan", lambda i: b"\x00\x01", "blob")
    assert out["DB-SEC-001"] == "Not Tested" and "members.scan" in raw["unproven"]["DB-SEC-001"]
    out, raw = column(tmp_path, "body", lambda i: "lorem ipsum " * 7000 + number(), n=3)
    assert out["DB-SEC-001"] == "Not Tested" and "longer than the scan reads" in raw["unproven"]["DB-SEC-001"]
    out, raw = column(tmp_path, "note", lambda i: "ok", n=50, max_values=10)
    assert "10 of about 50 rows of members" in raw["unproven"]["DB-SEC-001"]


# ---------------------------------------------------------------- sign-in secrets
def test_which_names_are_sign_in_secrets():
    secret = "password userPassword password_hash otp mobile_otp mpin pin access_token apiToken token user_token hash salt id_token"
    read = "kyc_token customer_ref_hash uid_hash doc_digest pincode pin_code footprint_notes laptop_options spinning file_hash"
    assert [n for n in secret.split() if not db_secrets.is_secret(n)] == []
    assert [n for n in read.split() if db_secrets.is_secret(n)] == []
    assert not db_secrets.is_secret("card_token", "CARD") and db_secrets.is_secret("phone_auth_token", "PHONE")


# ---------------------------------------------------------------- dates
@pytest.mark.parametrize(
    "name", ["mandate_ref", "last_updated_by", "timezone", "candidate_id", "sentiment", "expiry_date"]
)
def test_letters_in_a_name_are_not_a_date(tmp_path, name):
    value = "2030-01-01" if name == "expiry_date" else "M1"
    out, _ = build(
        tmp_path, f"create table people(email text, {name} text)", {"people": [("asha.k@gmail.com", value)] * 9}
    )
    assert out["DB-RET-001"] == "Needs Review"


@pytest.mark.parametrize(
    "name,value",
    [
        ("joined_on", "2020-05-01"),
        ("order_date", "01/02/2020"),
        ("modified_at", "2020-05-01T10:00:00Z"),
        ("ts", 1700000000),
    ],
)
def test_any_real_date_counts(tmp_path, name, value):
    kind = "integer" if isinstance(value, int) else "text"
    out, _ = build(
        tmp_path, f"create table people(email text, {name} {kind})", {"people": [("asha.k@gmail.com", value)] * 9}
    )
    assert out["DB-RET-001"] == "Passed"


@pytest.mark.parametrize(
    "columns,row,expected",
    [
        ("signup_date text", ("2012-01-01",), "Needs Review"),
        ("created_at text", ("01/02/2012",), "Not Tested"),  # not comparable inside the database
        ("updated_at text", ("2012-01-01",), "Needs Review"),  # an old edit proves an old row
        ("updated_at text", ("today",), "Not Tested"),  # a new edit proves nothing
        ("city text", ("Pune",), "Not Tested"),
    ],
)
def test_age_of_a_row(tmp_path, columns, row, expected):
    from datetime import date

    row = tuple(date.today().isoformat() if v == "today" else v for v in row)
    rows = {"people": [("asha.k@gmail.com", *row)] * 9}
    out, _ = build(
        tmp_path, f"create table people(email text, {columns})", rows, policy={"retention_days": {"EMAIL": 365}}
    )
    assert out["DB-RET-002"] == expected


def test_a_plain_number_is_a_date_only_in_a_date_column():
    assert db_dates.read(1700000000, "created_at") and not db_dates.read(1700000000, "order_no")
    assert not db_dates.read("9876543210", "created_at")  # a phone number is not a date


# ---------------------------------------------------------------- children
@pytest.mark.parametrize(
    "flag,answer,expected",
    [
        ("parent_consent", "Y", "Passed"),
        ("guardian_approval", 1, "Passed"),
        ("parental_consent_at", "2025-01-01", "Passed"),
        ("guardian_consent_given", "false", "Needs Review"),
        ("parent_consent", "N", "Needs Review"),
        ("parental_consent_at", "", "Needs Review"),
        ("marketing_consent", "yes", "Needs Review"),
        ("guardian_name", "Ravi", "Needs Review"),
        ("guardian_consent_id", "c1", "Not Tested"),  # a record exists; nobody read what it says
    ],
)
def test_only_a_parents_yes_counts(tmp_path, flag, answer, expected):
    rows = {"patients": [(i, "2018-02-01", answer, "2026-01-01") for i in range(9)]}
    ddl = f"create table patients(id integer primary key, date_of_birth text, {flag}, created_at text)"
    assert build(tmp_path, ddl, rows)[0]["DB-CHD-001"] == expected


def test_children_beyond_the_sample_are_counted(tmp_path):
    rows = {"people": [(i, "2018-02-01" if i == 777 else "1980-01-01", "2026-01-01") for i in range(1000)]}
    ddl = "create table people(id integer primary key, dob text, created_at text)"
    out, raw = build(tmp_path, ddl, rows, max_values=10)
    assert out["DB-CHD-001"] == "Needs Review"
    assert next(s for s in raw["signals"] if s["rule_id"] == "DB-CHD-001")["evidence"]["count"] == 1
    rows["people"][777] = (777, "1980-01-01", "2026-01-01")
    assert build(tmp_path, ddl, rows, max_values=10)[0]["DB-CHD-001"] == "Not Applicable"  # every row was counted


@pytest.mark.parametrize(
    "table,name,value",
    [("children_books", "title", "Panchatantra"), ("school_buses", "plate", "KA01"), ("materials", "grade", "SS 304")],
)
def test_things_for_children_are_not_children(tmp_path, table, name, value):
    assert column(tmp_path, name, lambda i: value, table=table)[0]["DB-CHD-001"] == "Not Applicable"


def test_pupils_without_ages(tmp_path):
    ddl = "create table pupils(id integer, first_name text, parental_consent text, created_at text)"
    ask = lambda v: build(tmp_path, ddl, {"pupils": [(i, "Asha", v, "2026-01-01") for i in range(5)]})[0]["DB-CHD-001"]
    assert ask("yes") == "Passed" and ask("no") == "Needs Review"
    assert db_children.about_children("kid_profiles", []) and not db_children.about_children(
        "students", [("fee", "INT")]
    )


# ---------------------------------------------------------------- consent
DECISIONS = "create table consents(id integer, user_id integer, purpose text, {state} text, {when} text);"
MESSAGES = "create table messages(id integer, user_id integer, purpose text, sent_at text)"


@pytest.mark.parametrize(
    "said,then,expected",
    [
        ("opted_out", None, "Needs Review"),
        ("Unsubscribed ", None, "Needs Review"),
        ("revoked", "granted", "Passed"),
        ("granted", None, "Passed"),
        ("OFF", None, "Not Tested"),  # a word the scan does not know
    ],
)
def test_history_of_decisions(tmp_path, said, then, expected):
    events = [(1, 7, "Marketing ", said, "2026-01-05")] + ([(2, 7, "marketing", then, "2026-02-01")] if then else [])
    ddl = DECISIONS.format(state="decision", when="recorded_at") + MESSAGES
    out, _ = build(tmp_path, ddl, {"consents": events, "messages": [(1, 7, "MARKETING", "2026-03-01")]})
    assert out["DB-CON-001"] == expected


def test_periods_between_withdrawal_and_new_consent(tmp_path):
    """Withdrawn in January and in May, agreed again in March: only messages in February and June count, once each."""
    ddl = "create table consents(user_id integer, purpose text, given_at text, withdrawn_at text);" + MESSAGES
    events = [(7, "offers", "2025-01-01", "2026-01-10"), (7, "offers", "2026-03-01", "2026-05-01")]
    sent = [(i, 7, "offers", f"2026-{m:02}-15") for i, m in enumerate((1, 2, 3, 4, 6, 7), 1)]
    link = {"consent_table": "consents", "processing_table": "messages", "subject": "user_id", "purpose": "purpose"}
    link |= {"withdrawn_at": "withdrawn_at", "processing_time": "sent_at"}
    out, raw = build(tmp_path, ddl, {"consents": events, "messages": sent}, policy={"consent_links": [link]})
    assert out["DB-CON-001"] == "Failed"
    assert (
        next(s for s in raw["signals"] if s["rule_id"] == "DB-CON-001")["evidence"]["count"] == 4
    )  # Jan, Feb, Jun, Jul


def test_words_another_law_may_stand_behind():
    assert all(
        any(w in p for w in db_consent.OTHER_LAW) for p in ("income tax", "gst invoice", "legal hold", "kyc records")
    )
    assert not any(
        w in p for w in db_consent.OTHER_LAW for p in ("marketing", "course updates", "newsletter", "offers")
    )
