"""Benchmark cases for the database checks of stage A3 (specs/14-trustworthy-checks.md, rows 5, 6, 7, 13, 14 and 19).

Tuning cases, written after the audit's attack cases were seen. Each fault has a clean look-alike. Made-up values only. The
reviewer connects them to the corpus (bench/corpus.py, all_scenarios); nothing here is in the blind set."""

from __future__ import annotations

import base64
import hashlib
import random

from bench.corpus import Scenario, _db, aadhaar, pan, phone

RETENTION = {"retention_days": {"EMAIL": 365}}


def cases() -> list[Scenario]:
    rng = random.Random(14_003)
    number = lambda: aadhaar(rng).replace(" ", "")
    company = lambda: (v := pan(rng))[:3] + "C" + v[4:]
    sha = lambda text: hashlib.sha256(text.encode()).hexdigest()

    def one(key, rule, expected, column, make, table="members", kind="TEXT", policy=None):
        ddl = f"CREATE TABLE {table} (id INTEGER, {column} {kind}, created_at TEXT)"
        return key, rule, expected, [(ddl, [(i, make(i), "2026-01-01") for i in range(30)])], policy

    def people(key, rule, expected, columns, row, policy=None):
        ddl = f"CREATE TABLE people (id INTEGER, email TEXT, {columns})"
        return key, rule, expected, [(ddl, [(i, f"asha{i}@gmail.com", *row) for i in range(30)])], policy

    def pupils(key, expected, flag, answer):
        ddl = f"CREATE TABLE pupils (id INTEGER, dob TEXT, {flag} TEXT, created_at TEXT)"
        return key, "DB-CHD-001", expected, [(ddl, [(i, "2018-04-02", answer, "2026-01-01") for i in range(30)])], None

    def sent(key, expected, events, purpose="offers"):
        return (
            *(key, "DB-CON-001", expected),
            [
                ("CREATE TABLE consents (user_id INTEGER, purpose TEXT, given_at TEXT, withdrawn_at TEXT)", events),
                ("CREATE TABLE messages (user_id INTEGER, purpose TEXT, sent_at TEXT)", [(1, purpose, "2026-03-01")]),
            ],
            None,
        )

    rows = [
        one("token-readable", "DB-SEC-001", "Failed", "kyc_token", lambda i: number()),
        one("token-real", "DB-SEC-001", "Passed", "aadhaar_token", lambda i: f"tok_{sha(str(i))[:24]}"),
        one("digest-readable", "DB-SEC-001", "Failed", "doc_digest", lambda i: number()),
        one("decimal", "DB-SEC-001", "Failed", "applicant_no", lambda i: int(number()), kind="DECIMAL(12,0)"),
        one("base64", "DB-SEC-001", "Failed", "id_proof", lambda i: base64.b64encode(number().encode()).decode()),
        one("orders", "DB-SEC-001", "Passed", "order_no", lambda i: str(rng.randint(2 * 10**11, 9 * 10**11))),
        one("company-pan", "DB-SEC-001", "Passed", "supplier_pan", lambda i: company()),
        one("test-card", "DB-SEC-001", "Passed", "note", lambda i: "4111 1111 1111 1111"),
        one("pan-hash", "DB-SEC-002", "Needs Review", "pan_hash", lambda i: sha(pan(rng))),
        one("message-copies", "DB-SEC-003", "Needs Review", "body", lambda i: f"to {phone(rng)}", "webhook_deliveries"),
        one("free-text", "DB-INV-003", "Not Tested", "remarks", lambda i: "called about the order"),
        one("health-text", "DB-INV-003", "Needs Review", "remarks", lambda i: "has diabetes, on insulin"),
        people("no-date", "DB-RET-001", "Needs Review", "candidate_id TEXT", ("C1",)),
        people("joined", "DB-RET-001", "Passed", "joined_on TEXT", ("2020-05-01",)),
        people(
            "never-active",
            "DB-RET-002",
            "Needs Review",
            "last_login_at TEXT, created_at TEXT",
            (None, "2012-01-01"),
            RETENTION,
        ),
        people("epoch", "DB-RET-002", "Needs Review", "created_at INTEGER", (1325376000,), RETENTION),
        pupils("parent-no", "Needs Review", "parental_consent", "no"),
        pupils("cookie-yes", "Needs Review", "cookie_consent", "yes"),
        pupils("parent-yes", "Passed", "parental_consent", "Y"),
        one("no-children", "DB-CHD-001", "Not Applicable", "title", lambda i: "Panchatantra", "children_books"),
        sent("withdrawn-case", "Needs Review", [(1, "Offers ", "2025-01-01", "2026-01-05")]),
        sent("agreed-again", "Passed", [(1, "offers", "2025-01-01", "2026-01-05"), (1, "offers", "2026-02-01", None)]),
    ]
    return [
        Scenario(f"db-trust-{key}", "database", "saas", rule, expected, build=_db(spec), policy=policy)
        for key, rule, expected, spec, policy in rows
    ]
