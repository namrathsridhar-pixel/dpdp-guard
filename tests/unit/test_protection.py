"""Protection tiers (rulepack/dictionaries/protection.yaml): what each type needs, what the values show, and the one
verdict per column. Synthetic values only."""

import hashlib
import random
import sqlite3

import pytest

from bench.corpus import aadhaar, pan, phone
from dpdp_guard import engine, policy, protection, rulepack
from dpdp_guard.scanners.database import is_credential, scan_database

RNG = random.Random(11)
SHA = hashlib.sha256(b"synthetic").hexdigest()


def scan(tmp_path, table, column, values, **pol):
    db = tmp_path / f"{len(list(tmp_path.iterdir()))}.db"
    with sqlite3.connect(db) as c:
        c.execute(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, {column} TEXT, created_at TEXT)")
        c.executemany(f"INSERT INTO {table} VALUES (?,?,'2026-01-01')", list(enumerate(values)))
    res = scan_database(f"sqlite:///{db}", policy=pol)
    rep = engine.evaluate({"database": res}, {"database": "db"})
    cols = {c["name"]: c for t in res["inventory"]["tables"] for c in t["columns"]}
    return {k: v["outcome"] for k, v in rep["checks"].items()}, rep, (cols.get(column) or {}).get("protection") or {}


@pytest.mark.parametrize(
    "value,column,category,expected",
    [
        ("XXXX XXXX 1234", "", "", "masked"),
        ("4111 **** **** 1111", "", "", "masked"),
        ("r***@example.in", "", "", "masked"),
        ("1234", "card_last4", "CARD", "masked"),
        ("1234", "pin", "", ""),
        (SHA, "", "", "hashed"),
        (hashlib.md5(b"x").hexdigest(), "", "", "hashed"),
        ("$2b$12$abcdefghijklmnopqrstuv", "", "", "hashed"),
        ("$argon2id$v=19$m=65536,t=3,p=4$c2FsdA$aGFzaA", "", "", "hashed"),
        ("tok_0123456789abcdef01234567", "", "", "token"),
        ("550e8400-e29b-41d4-a716-446655440000", "", "", "token"),
        ("4111 1111 1111 1112", "", "CARD", "token"),  # card-shaped, wrong checksum
        ("4111 1111 1111 1111", "", "CARD", ""),
        ("vault:v1:8SDd3WHDOjf7mq69CyCqYjBXAiQQAVZRkFM13ok481zoCmHnSeDX9vyf7w==", "", "", "encrypted"),
        ("gAAAAABk0123456789abcdef", "", "", "encrypted"),
        ("/T/rPJJQt5dKm1KLaWNjIaRhtV71W3vq/YCamp6SW3mmNC+g", "", "", "encrypted"),
        (
            "Zm9vYmFyMTIzNDU2Nzg5MGFiY2RlZjEyMzQ1Njc4OTBhYg==",
            "",
            "",
            "",
        ),  # readable text in Base64: anyone can decode it
        ("CourseIntroductionToPython101ForBeginners", "", "", ""),
        ("Max Xavier Fernandes", "", "", ""),
        ("9876543210", "", "", ""),
        ("", "", "", ""),
    ],
)
def test_shape_of_a_value(value, column, category, expected):
    assert protection.shape(value, column, category) == expected


def test_one_readable_value_outweighs_the_rest_and_mixed_columns_are_unclear():
    assert protection.dominant({"token": 99, "readable": 1}) == "readable"
    assert protection.dominant({"token": 9, "unclear": 1}) == "token"
    assert protection.dominant({"token": 5, "unclear": 5}) == "unclear" and protection.dominant({}) == "none"


@pytest.mark.parametrize(
    "table,kind",
    [
        ("customers", "app"),
        ("product_catalog", "app"),
        ("blog_posts", "app"),
        ("login_attempts", "app"),
        ("app_logs", "log"),
        ("auditTrail", "audit"),
        ("import_errors", "error"),
        ("web_analytics", "analytics"),
    ],
)
def test_place_is_read_from_whole_words(table, kind):
    assert protection.place(table) == kind


def test_the_organisation_can_only_make_a_type_stricter():
    assert protection.default_tier("AADHAAR") == "A" and protection.default_tier("PHONE") == "C"
    assert protection.tier("PHONE", {"PHONE": "B"}) == "B" and protection.tier("AADHAAR", {"AADHAAR": "C"}) == "A"
    assert protection.allowed_tiers("PAN") == ["B", "A"] and protection.allowed_tiers("CARD") == ["A"]
    form = {"tier_PHONE": "B", "tier_PAN": "C", "tier_AADHAAR": "C", "tier_NAME": "C"}
    saved = policy.normalise("protection", {"stricter": "Yes", **form})
    assert saved == {"stricter": "Yes", "tier_PHONE": "B"}  # loosening a type, or repeating its default, is not kept
    assert policy.normalise("protection", {"stricter": "No", **form}) == {"stricter": "No"}
    kept = {"stricter": "Yes", "tier_PAN": "C", "tier_NOPE": "A", "tier_EMAIL": "A"}  # an older or edited record
    assert policy.stricter_tiers({"protection": kept}) == {"EMAIL": "A"}
    assert policy.stricter_tiers({"protection": {**kept, "stricter": "No"}}) == {}


def test_every_type_has_a_tier():
    assert set(rulepack.load()["pii"]["categories"]) == set(protection.types())


def test_tier_a_is_critical_tier_b_is_major_and_a_phone_in_an_app_table_is_allowed(tmp_path):
    out, rep, v = scan(tmp_path, "members", "aadhaar_no", [aadhaar(RNG) for _ in range(20)])
    assert out["DB-SEC-001"] == "Failed" and rep["checks"]["DB-SEC-001"]["severity"] == "CRITICAL"
    assert v["state"] == "failed" and v["observed"] == "Readable"
    out, rep, v = scan(tmp_path, "members", "pan_number", [pan(RNG) for _ in range(20)])
    assert out["DB-SEC-001"] == "Failed" and rep["checks"]["DB-SEC-001"]["severity"] == "MAJOR"
    out, rep, v = scan(tmp_path, "members", "mobile", [phone(RNG) for _ in range(20)])
    assert out["DB-SEC-001"] == "Passed" and v["state"] == "ok"
    assert "phone number is allowed in application tables" in rep["checks"]["DB-SEC-001"]["evidence"][0]


def test_a_stricter_policy_makes_a_readable_phone_fail(tmp_path):
    out, rep, v = scan(tmp_path, "members", "mobile", [phone(RNG)] * 20, protection={"PHONE": "B"})
    assert out["DB-SEC-001"] == "Failed" and rep["checks"]["DB-SEC-001"]["severity"] == "MAJOR"
    assert v["tier"] == "B" and v["state"] == "failed"


def test_a_phone_fails_in_logs_audit_errors_and_analytics(tmp_path):
    for table in ("app_logs", "audit_trail", "import_errors", "web_analytics"):
        out, _, v = scan(tmp_path, table, "details", [f"called {phone(RNG)} back" for _ in range(20)])
        assert out["DB-SEC-003"] == "Failed" and v["state"] == "failed", table
    out, _, _ = scan(tmp_path, "course_events", "contact_mobile", [phone(RNG) for _ in range(20)])
    assert out["DB-SEC-003"] == "Needs Review"  # an event's contact number, or a log: a person decides
    out, _, _ = scan(tmp_path, "course_catalog", "helpline", [phone(RNG) for _ in range(20)])
    assert out["DB-SEC-003"] == "Not Tested"  # a catalogue is not a log


def test_non_production_copy(tmp_path):
    out, _, v = scan(tmp_path, "members", "mobile", [phone(RNG) for _ in range(20)], non_production=True)
    assert out["DB-SEC-004"] == "Failed" and v["reason"] == "Readable in a non-production copy"
    out, _, _ = scan(tmp_path, "members", "full_name", ["Learner One"] * 20, non_production=True)
    assert out["DB-SEC-004"] == "Needs Review"  # known by its name only
    out, _, _ = scan(tmp_path, "members", "mobile", ["XXXXXX4321"] * 20, non_production=True)
    assert out["DB-SEC-004"] == "Passed"
    out, _, _ = scan(tmp_path, "members", "mobile", [phone(RNG) for _ in range(20)])
    assert out["DB-SEC-004"] == "Not Applicable"


def test_an_ip_address_in_an_access_log_is_expected(tmp_path):
    out, _, v = scan(tmp_path, "access_log", "ip_address", [f"10.0.0.{i}" for i in range(20)])
    assert out["DB-SEC-003"] == "Passed" and v["state"] == "ok"  # Rule 6(1)(c): logs to detect and investigate access


def test_a_hash_of_an_aadhaar_number_needs_review_and_a_token_is_protected(tmp_path):
    out, _, v = scan(tmp_path, "members", "aadhaar_hash", [SHA] * 20)
    assert out["DB-SEC-002"] == "Needs Review" and v["state"] == "review" and "vault token" in v["reason"]
    out, _, v = scan(tmp_path, "members", "aadhaar_vault_token", [f"tok_{SHA[:24]}1"] * 20)
    assert out["DB-SEC-002"] == "Passed" and v == {**v, "observed": "Token", "state": "ok"}


def test_a_column_named_token_that_holds_real_numbers_fails(tmp_path):
    out, _, v = scan(tmp_path, "members", "aadhaar_token", [aadhaar(RNG) for _ in range(20)])
    assert out["DB-SEC-001"] == "Failed" and v["observed"] == "Readable"


def test_sign_in_secrets_are_never_read():
    for name in ("password", "otp", "mobile_otp", "access_token", "email_reset_token", "phone_auth_token", "api_key"):
        assert is_credential(name, "PHONE" if "mobile" in name or "phone" in name else None), name
    assert is_credential("token") and not is_credential("card_token", "CARD")


def test_an_undeclared_type_is_never_shown_as_fine(tmp_path):
    names = ["Learner One"] * 20
    _, _, v = scan(tmp_path, "members", "full_name", names, declared=["EMAIL"])
    assert v["state"] == "review" and "not declared" in v["reason"]
    _, _, v = scan(tmp_path, "members", "full_name", names, declared=["NAME"])
    assert v["state"] == "ok" and v["reason"].startswith("Held as declared")


def test_a_card_token_column_is_read_to_see_what_it_holds(tmp_path):
    """The name says token; only the values can show it. It used to be skipped as if it were a sign-in secret."""
    import random
    import sqlite3

    from dpdp_guard.report import run_scan
    from dpdp_guard.scenarios import card_like

    r = random.Random(4)
    for name, make, outcome, state in (
        ("good", lambda: f"tok_{r.getrandbits(96):024x}", "Passed", "ok"),
        ("bad", lambda: card_like(r), "Failed", "failed"),
    ):
        with sqlite3.connect(tmp_path / f"{name}.db") as c:
            c.execute("CREATE TABLE payments (id INTEGER PRIMARY KEY, card_token TEXT, created_at TEXT)")
            c.executemany("INSERT INTO payments VALUES (?,?,'')", [(i, make()) for i in range(60)])
        rep = run_scan(db_url=f"sqlite:///{tmp_path / name}.db")
        col = next(c for t in rep["inventory"]["database"]["tables"] for c in t["columns"] if c["name"] == "card_token")
        assert rep["checks"]["DB-SEC-001"]["outcome"] == outcome and col["protection"]["state"] == state


@pytest.mark.parametrize("size", [32, 48, 64, 96])
def test_cipher_text_is_recognised_almost_always(size):
    """One value that looks unclear makes a whole column doubtful, so chance must not decide."""
    import base64

    r = random.Random(size)
    values = [base64.b64encode(r.randbytes(size)).decode() for _ in range(4000)]
    assert sum(protection.shape(v) != "encrypted" for v in values) <= 2


@pytest.mark.parametrize(
    "text", ["Documents/Reports/FinalVersion", "https/www/Example/PathToSomething", "Asha+Verma+Bengaluru+Kar"]
)
def test_words_with_slashes_are_not_cipher_text(text):
    assert protection.shape(text) == ""
