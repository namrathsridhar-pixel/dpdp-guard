"""Views: their columns are listed, and nothing is counted twice. Message templates that are kept in a database: a private
detail in one is a question for a person, never a failed check."""

import json
import sqlite3

import pytest

from dpdp_guard import engine
from dpdp_guard.scanners import database


def scan(tmp_path, *statements, rows=None, **kw):
    path = tmp_path / "v.db"
    path.unlink(missing_ok=True)
    c = sqlite3.connect(path)
    for s in statements:
        c.execute(s)
    for table, values in (rows or {}).items():
        c.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(values[0]))})", values)
    c.commit()
    c.close()
    d = database.scan_database(f"sqlite:///{path}", max_values=kw.pop("max_values", 100), **kw)
    return d, engine.evaluate({"database": d}, {"database": "demo"})["checks"]


PEOPLE = "CREATE TABLE customers (id INTEGER PRIMARY KEY, full_name TEXT, email TEXT, city TEXT)"
ROWS = {"customers": [(i, "Asha Verma", f"p{i}@example.in", "Pune") for i in range(30)]}


# ---------------------------------------------------------------- views
def test_the_columns_of_a_view_are_listed_and_not_counted_twice(tmp_path):
    plain, before = scan(tmp_path, PEOPLE, rows=ROWS)
    d, after = scan(
        tmp_path,
        PEOPLE,
        "CREATE VIEW mailing AS SELECT full_name, email AS addr_email, id AS n FROM customers",
        rows=ROWS,
    )
    (view,) = d["inventory"]["views"]
    assert view["name"] == "mailing" and [c["name"] for c in view["columns"]] == ["full_name", "addr_email", "n"]
    assert [bool(c["category"]) for c in view["columns"]][:2] == [True, True]
    assert {k: v["outcome"] for k, v in before.items()} == {k: v["outcome"] for k, v in after.items()}
    assert d["inventory"]["totals"] == plain["inventory"]["totals"] and "not_listed" not in d["inventory"]


def test_a_broken_view_is_named_and_the_scan_goes_on(tmp_path):
    d, _ = scan(
        tmp_path,
        PEOPLE,
        "CREATE TABLE gone (x TEXT)",
        "CREATE VIEW broken AS SELECT x FROM gone",
        "DROP TABLE gone",
        rows=ROWS,
    )
    assert d["inventory"]["not_listed"] == ["1 view was not read: broken"] and not d["errors"]


def test_checking_one_table_again_leaves_the_views_out(tmp_path):
    d, _ = scan(tmp_path, PEOPLE, "CREATE VIEW mailing AS SELECT email FROM customers", rows=ROWS, only="customers")
    assert not d["inventory"].get("views")


# ---------------------------------------------------------------- message templates
TEMPLATES = "CREATE TABLE notification_templates (id INTEGER PRIMARY KEY, code TEXT, channel TEXT, body TEXT)"


@pytest.mark.parametrize(
    "body, kinds",
    [
        ("Dear {{name}}, your PAN {{pan_number}} was updated.", {"PAN"}),
        ("Hi {name}, Aadhaar {aadhaar_no} is linked to your account.", {"AADHAAR"}),
        ("Your report for ${diagnosis} is ready.", {"HEALTH"}),
        ("Hello ##name##, account ##account_number## was debited.", {"BANK"}),
        ("Hello [[name]], date of birth [[dob]] confirmed.", {"DOB"}),
        ("Dear %name%, salary %salary% was credited.", {"INCOME"}),
        ("नमस्ते {{name}}, आपका आधार {{aadhaar}} जुड़ गया है।", {"AADHAAR"}),
        ("<p>Hello {{ user.name }}</p><p>Passport {{ user.passport_no }}</p>", {"PASSPORT"}),
    ],
)
def test_a_private_detail_in_a_template_is_asked_about(tmp_path, body, kinds):
    d, checks = scan(
        tmp_path,
        TEMPLATES,
        rows={"notification_templates": [(1, "a", "sms", body), (2, "b", "sms", "Welcome {{name}}")]},
    )
    (s,) = [s for s in d["signals"] if s["rule_id"] == "DB-SEC-005"]
    assert set(s["evidence"]["categories"]) == kinds and s["evidence"]["column"] == "body"
    assert checks["DB-SEC-005"]["outcome"] == "Needs Review"
    assert body not in json.dumps(d, default=str, ensure_ascii=False)


@pytest.mark.parametrize(
    "body",
    [
        "Your OTP is {{otp}}. Do not share it.",
        "Hi {{first_name}}, your order {{order_id}} has shipped.",
        "Account ending {{account_last4}} was debited.",
        "Your card {{masked_card}} was charged.",
        '{"pan": 1, "name": "x"}',
        "Use {braces} in code like this",
        "Dear customer, your PAN is needed at the branch.",
    ],
)
def test_other_templates_ask_nothing(tmp_path, body):
    d, checks = scan(
        tmp_path, TEMPLATES, rows={"notification_templates": [(1, "a", "sms", body), (2, "b", "sms", body)]}
    )
    assert not [s for s in d["signals"] if s["rule_id"] == "DB-SEC-005"]
    assert checks["DB-SEC-005"]["outcome"] == "Not Tested" and checks["DB-SEC-005"]["nothing_to_ask"]


def test_a_template_never_makes_a_check_fail_or_pass(tmp_path):
    rows = {"notification_templates": [(i, "a", "email", "PAN {{pan}} and card {{card_number}}") for i in range(200)]}
    _, checks = scan(tmp_path, TEMPLATES, rows=rows)
    assert checks["DB-SEC-005"]["outcome"] == "Needs Review" and "Failed" not in {c["outcome"] for c in checks.values()}


def test_schema_only_reads_no_template(tmp_path):
    rows = {"notification_templates": [(1, "a", "sms", "PAN {{pan}}")]}
    d, checks = scan(tmp_path, TEMPLATES, rows=rows, max_values=0)
    assert not [s for s in d["signals"] if s["rule_id"] == "DB-SEC-005"]
    assert checks["DB-SEC-005"]["outcome"] == "Not Tested"


def test_the_column_list_holds_the_views(tmp_path):
    from dpdp_guard import places

    d, _ = scan(
        tmp_path, PEOPLE, "CREATE VIEW mailing AS SELECT full_name, email AS addr_email FROM customers", rows=ROWS
    )
    r = engine.evaluate({"database": d}, {"database": "demo"})
    r["inventory"], r["meta"] = {"database": d["inventory"]}, {"scan_date": "2026-12-23"}
    rows = places.column_rows(places.build(engine.reviewed(r, {})) | {"maps": {"database": places.data_map(r, [], {})}})
    assert [x[:3] + [x[4]] for x in rows if x[4] == "View"] == [
        ["mailing", "", "full_name", "View"],
        ["mailing", "", "addr_email", "View"],
    ]
