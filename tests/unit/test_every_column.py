"""Stage C1 of specs/16-every-column.md: every column of every table gets a state and a reason.

Turn the question around: not "is this column on our list?" but "is this table about a person?". In a table about a
person every column is personal unless there is a proven technical reason; a table we cannot place is asked about,
never silenced by its name. Made-up databases only."""

import json

import pytest
from every_column_helpers import build, column, email, md5, person_name, phone, scan, states

STATES = {"Proven", "Likely", "About a person, type not known", "Not personal", "Not checked"}
ABOUT = "About a person, type not known"
seq = ("INTEGER", lambda r, i: i + 1)


def customers(extra=None):
    cols = {
        "id": seq,
        "full_name": ("TEXT", lambda r, i: person_name(r)),
        "mobile": ("TEXT", lambda r, i: phone(r)),
        "caste": ("TEXT", lambda r, i: r.choice(["OBC", "SC", "ST", "General"])),
        "religion": ("TEXT", lambda r, i: r.choice(["Hindu", "Muslim", "Sikh", "Christian"])),
        "monthly_salary": ("INTEGER", lambda r, i: r.randint(8000, 90000)),
        "row_hash": ("TEXT", lambda r, i: md5(r)),
        "is_synced": ("BOOLEAN", lambda r, i: r.randint(0, 1)),
        "created_at": ("TIMESTAMP", lambda r, i: f"2026-01-{1 + i % 28:02d} 10:00:00"),
    }
    return {**cols, **(extra or {})}


@pytest.fixture(scope="module")
def shop():
    url = build(
        {
            "customers": customers(),
            "orders": {
                "order_id": seq,
                "customer_id": ("INTEGER", lambda r, i: r.randint(1, 60)),
                "total": ("INTEGER", lambda r, i: r.randint(100, 9000)),
            },
            "order_items": {
                "item_id": seq,
                "order_id": ("INTEGER", lambda r, i: r.randint(1, 60)),
                "product_id": ("INTEGER", lambda r, i: r.randint(1, 30)),
                "qty": ("INTEGER", lambda r, i: r.randint(1, 5)),
            },
            "products": {
                "product_id": seq,
                "title": ("TEXT", lambda r, i: r.choice(["Rice", "Dal", "Soap"])),
                "price": ("INTEGER", lambda r, i: r.randint(10, 500)),
                "edited_by": ("INTEGER", lambda r, i: r.randint(1, 60)),
            },
            "error_logs": {
                "id": seq,
                "level": ("TEXT", lambda r, i: "ERROR"),
                "message": ("TEXT", lambda r, i: f"login failed for {email(r, i)}"),
            },
            "kyc_queue": {
                "id": seq,
                "face_match_score": ("REAL", lambda r, i: r.random()),
                "liveness": ("REAL", lambda r, i: r.random()),
                "document_kind": ("TEXT", lambda r, i: r.choice(["pan", "voter"])),
                "decision": ("TEXT", lambda r, i: r.choice(["ok", "reject"])),
            },
            "config": {"key": ("TEXT", lambda r, i: f"k{i}"), "value": ("TEXT", lambda r, i: str(r.randint(1, 9)))},
            "suppliers": {
                "supplier_id": seq,
                "company": ("TEXT", lambda r, i: r.choice(["Shakti Traders", "Om Logistics"])),
                "gstin": ("TEXT", lambda r, i: f"27AAAC{i:04d}A1Z5"),
                "contact_mobile": ("TEXT", lambda r, i: phone(r)),
            },
            "device": {
                "d_no": ("TEXT", lambda r, i: f"D{i:05d}"),
                "step_count": ("INTEGER", lambda r, i: i * 7),
                "resting_hr": ("INTEGER", lambda r, i: 60 + i % 30),
            },
            "fld_t001": {
                "fld_01": ("TEXT", lambda r, i: f"X{i:03d}"),
                "fld_02": ("INTEGER", lambda r, i: r.randint(1, 9)),
            },
            "product_attr": {
                "entity_id": ("INTEGER", lambda r, i: r.randint(1, 60)),
                "attr": ("TEXT", lambda r, i: r.choice(["colour", "size"])),
                "val": ("TEXT", lambda r, i: r.choice(["red", "L"])),
            },
        },
        fks={
            ("orders", "customer_id"): ("customers", "id"),
            ("order_items", "order_id"): ("orders", "order_id"),
            ("order_items", "product_id"): ("products", "product_id"),
        },
    )
    return scan(url)


def test_no_column_disappears_and_totals_add_up(shop):
    inv = shop["inventory"]
    listed = {f"{c['table']}.{c['column']}" for c in inv["columns"]}
    assert len(listed) == len(inv["columns"]) == shop["stats"]["columns_total"]
    assert {c["state"] for c in inv["columns"]} <= STATES
    t = inv["totals"]
    assert t["personal"] + t["not_personal"] + t["not_checked"] == t["columns"] == len(inv["columns"])
    assert all(c["reason"] for c in inv["columns"])


def test_every_column_of_a_table_about_people_is_personal_unless_proven_otherwise(shop):
    s = states(shop)
    assert s["customers.mobile"] == "Proven" and s["customers.full_name"] in ("Proven", "Likely")
    assert s["customers.caste"] == "Likely" and s["customers.religion"] == "Likely"
    # named since feat/more-checks stage A: Likely, income or salary (it was "type not known")
    assert s["customers.monthly_salary"] == "Likely" and column(shop, "customers.monthly_salary")["type"] == "INCOME"
    assert s["customers.row_hash"] == "Not personal" and "hash" in column(shop, "customers.row_hash")["reason"]
    assert s["customers.is_synced"] == "Not personal"
    assert s["customers.created_at"] == ABOUT and "record date" in column(shop, "customers.created_at")["reason"]


def test_links_carry_the_person_outward_but_never_backwards(shop):
    s = states(shop)
    assert s["orders.total"] == ABOUT and s["order_items.qty"] == ABOUT
    assert column(shop, "order_items.qty")["link"]  # orders → customers
    assert s["products.price"] != ABOUT and s["products.title"] != ABOUT


def test_edited_by_is_never_followed(shop):
    assert states(shop)["products.price"] in ("Not checked",)
    assert not column(shop, "products.price")["link"]


def test_a_tables_name_never_silences_it(shop):
    s = states(shop)
    assert s["error_logs.message"] == "Proven"
    for c in (
        "kyc_queue.face_match_score",
        "kyc_queue.liveness",
        "kyc_queue.document_kind",
        "kyc_queue.decision",
        "config.value",
        "error_logs.level",
    ):
        assert s[c] == "Not checked", c
        assert column(shop, c)["question"] == "bulk", c


def test_only_the_person_named_in_a_supplier_table_is_listed(shop):
    s = states(shop)
    assert s["suppliers.contact_mobile"] in ("Proven", "Likely")
    assert s["suppliers.company"] == "Not checked" and s["suppliers.gstin"] != ABOUT


def test_a_table_with_no_anchor_is_asked_about_never_silenced(shop):
    s = states(shop)
    # a thing's name puts it in the list for the whole database; a name that says nothing gets its own question
    assert s["device.step_count"] == "Not checked" and column(shop, "device.step_count")["question"] == "bulk"
    assert s["fld_t001.fld_02"] == "Not checked" and column(shop, "fld_t001.fld_02")["question"] == "table"
    assert s["product_attr.val"] == "Not checked"  # small numbers never link it to customers
    assert not column(shop, "product_attr.entity_id")["link"]


def test_one_question_per_table_never_per_column_and_one_bulk_list(shop):
    qs = shop["inventory"]["questions"]
    tables = [q["table"] for q in qs if q["kind"] == "table"]
    assert len(tables) == len(set(tables)) and "fld_t001" in tables
    bulk = [q for q in qs if q["kind"] == "bulk"]
    assert len(bulk) == 1 and {"kyc_queue", "config"} <= set(bulk[0]["tables"])


def test_unknown_lists_what_needs_a_person(shop):
    unknown = shop["inventory"]["unknown"]
    keys = {(u["table"], u["column"]) for u in unknown}
    assert ("customers", "created_at") in keys and ("fld_t001", "fld_02") in keys
    assert ("customers", "monthly_salary") not in keys  # named since stage A of feat/more-checks: income or salary
    assert all(set(u) == {"table", "column", "about_people"} for u in unknown)
    assert next(u for u in unknown if u["column"] == "created_at")["about_people"] is True


def test_open_questions_make_inv_003_need_review_and_never_fail(shop):
    sig = [s for s in shop["signals"] if s["rule_id"] == "DB-INV-003"]
    assert sig and all(s.get("confidence") == "Possible" for s in sig)
    assert "DB-INV-003" not in shop["executed"]


def test_no_value_is_stored(shop):
    text = json.dumps(shop["inventory"]["columns"]) + json.dumps(shop["inventory"]["questions"])
    for word in ("Verma", "Sharma", "@gmail.com", "Shakti", "Hindu", "OBC"):
        assert word not in text, word


@pytest.fixture(scope="module")
def school():
    return scan(
        build(
            {
                "students": {
                    "roll_no": seq,
                    "name": ("TEXT", lambda r, i: person_name(r)),
                    "batch": ("TEXT", lambda r, i: r.choice(["2023", "2024"])),
                    "partition": ("TEXT", lambda r, i: r.choice("AB")),
                    "version": ("INTEGER", lambda r, i: r.randint(1, 3)),
                    "is_deleted": ("INTEGER", lambda r, i: 0),
                    "row_version": ("INTEGER", lambda r, i: r.randint(1, 3)),
                },
                "ग्राहक": {
                    "क्रमांक": seq,
                    "नाम": ("TEXT", lambda r, i: person_name(r)),
                    "फ़ोन": ("TEXT", lambda r, i: phone(r)),
                    "शहर_कोड": ("INTEGER", lambda r, i: r.randint(1, 9)),
                },
            }
        )
    )


def test_bare_batch_partition_version_and_is_deleted_are_about_the_person(school):
    s = states(school)
    for c in ("batch", "partition", "version", "is_deleted"):
        assert s[f"students.{c}"] == ABOUT, c
    assert s["students.row_version"] == "Not personal"


def test_devanagari_names_are_accounted_for(school):
    s = states(school)
    assert s["ग्राहक.फ़ोन"] == "Proven" and s["ग्राहक.शहर_कोड"] == ABOUT


def test_quick_mode_still_lists_every_column_without_values(shop):
    url = shop["inventory"]["label"]  # same database again, metadata only
    assert url
    r = scan(build({"customers": customers()}), max_values=0)
    s = states(r)
    assert len(s) == 9 and "Proven" not in s.values()
    assert s["customers.full_name"] == "Likely" and s["customers.monthly_salary"] == "Likely"  # by its name


def test_a_table_that_was_not_read_is_not_checked_not_dropped():
    url = build(
        {
            "customers": customers(),
            "visits": {
                "visit_id": seq,
                "customer_id": ("INTEGER", lambda r, i: r.randint(1, 60)),
                "notes": ("TEXT", lambda r, i: "fever"),
            },
        }
    )
    r = scan(url, max_cells=1)
    unread = [c for c in r["inventory"]["columns"] if c["state"] == "Not checked" and "not read" in c["reason"]]
    assert unread
    t = r["inventory"]["totals"]
    assert t["personal"] + t["not_personal"] + t["not_checked"] == t["columns"]


def test_five_hundred_tables_stay_inside_the_time_limit_and_tables_over_the_limit_are_listed(monkeypatch):
    import sqlite3
    import tempfile
    import time
    from pathlib import Path

    from dpdp_guard.scanners import database

    monkeypatch.setattr(database, "MAX_TABLES", 500)
    path = Path(tempfile.mkdtemp()) / "big.db"
    con = sqlite3.connect(path)
    for i in range(520):  # 20 over the limit
        name = ["customers", "orders", "products", "fld_t", "audit_events"][i % 5] + f"_{i}"
        con.execute(f'CREATE TABLE "{name}" (id INTEGER PRIMARY KEY, label TEXT, amount INTEGER, note TEXT)')
        con.executemany(f'INSERT INTO "{name}" VALUES (?,?,?,?)', [(j, f"L{j}", j * 3, "ok") for j in range(25)])
    con.commit()
    con.close()
    t0 = time.monotonic()
    r = database.scan_database(f"sqlite:///{path}", max_values=100, time_budget_s=300)
    assert time.monotonic() - t0 < 120  # the standard scan's limit is far above this
    inv = r["inventory"]
    assert len(inv["columns"]) == 520 * 4 and inv["totals"]["columns"] == 520 * 4
    over = [c for c in inv["columns"] if "over the limit" in c["reason"]]
    assert len(over) == 20 * 4 and all(c["state"] == "Not checked" for c in over)
    assert states(r)["products_2.amount"] == "Not checked" and column(r, "products_2.amount")["question"] == "bulk"


def test_a_generic_key_name_never_links_a_table_to_people():
    url = build(
        {
            "member_entity": {
                "entity_id": ("INTEGER", lambda r, i: i + 1),
                "full_name": ("TEXT", lambda r, i: person_name(r)),
            },
            "widget_attrs": {
                "entity_id": ("INTEGER", lambda r, i: r.randint(1, 60)),
                "attr": ("TEXT", lambda r, i: "colour"),
                "val": ("TEXT", lambda r, i: "red"),
            },
        }
    )
    with __import__("sqlite3").connect(url[len("sqlite:///") :]) as c:  # make entity_id the member table's own key
        c.executescript(
            "CREATE TABLE m2 (entity_id INTEGER PRIMARY KEY, full_name TEXT); INSERT INTO m2 SELECT * FROM member_entity;"
            "DROP TABLE member_entity; ALTER TABLE m2 RENAME TO member_entity;"
        )
    r = scan(url)
    assert not column(r, "widget_attrs.entity_id")["link"] and states(r)["widget_attrs.val"] == "Not checked"
