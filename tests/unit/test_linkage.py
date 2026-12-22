"""Part D: links to a person across tables, column statistics and combinations of fields."""

import sqlite3

from dpdp_guard.report import personal_data_view, run_scan
from dpdp_guard.scanners import linkage


def T(name):
    return (None, name)


COLS = {
    T("customers"): [("id", "INT"), ("full_name", "TEXT")],
    T("orders"): [("id", "INT"), ("customer_id", "INT")],
    T("order_items"): [("id", "INT"), ("order_id", "INT")],
    T("item_notes"): [("id", "INT"), ("order_item_id", "INT")],
    T("note_files"): [("id", "INT"), ("item_note_id", "INT")],
    T("products"): [("id", "INT"), ("created_by", "INT")],
    T("reviews"): [("id", "INT"), ("product_id", "INT")],
}


def test_links_follow_up_to_three_steps_and_show_the_path():
    declared = {(T("orders"), "customer_id"): T("customers"), (T("products"), "created_by"): T("customers")}
    p = linkage.paths(linkage.edges(COLS, declared, {}), {T("customers")})
    assert [k[1] for k in p[(T("order_items"), "order_id")]["path"]] == ["orders", "customers"]
    assert p[(T("orders"), "customer_id")]["declared"] and not p[(T("order_items"), "order_id")]["declared"]
    assert len(p[(T("item_notes"), "order_item_id")]["path"]) == 3
    assert (T("note_files"), "item_note_id") not in p  # four steps away
    assert (T("products"), "created_by") in p and (T("reviews"), "product_id") not in p  # an editor is not the subject


def test_cycles_end_and_ambiguous_names_link_nothing():
    cols = {T("a"): [("b_id", "INT")], T("b"): [("c_id", "INT")], T("c"): [("a_id", "INT")]}
    assert linkage.paths(linkage.edges(cols, {}, {}), set()) == {}
    loop = {T("staff"): [("manager_id", "INT"), ("full_name", "TEXT")]}
    assert linkage.paths(linkage.edges(loop, {(T("staff"), "manager_id"): T("staff")}, {}), {T("staff")}) == {}
    twice = {T("user"): [("x", "INT")], T("users"): [("x", "INT")], T("logs"): [("user_id", "INT")]}
    assert linkage.edges(twice, {}, {})[T("logs")] == {}
    by_key = {T("people"): [("person_code", "TEXT")], T("visits"): [("person_code", "TEXT")]}
    assert linkage.edges(by_key, {}, {T("people"): ["person_code"]})[T("visits")] == {
        "person_code": (T("people"), False)
    }


def test_statistics_hold_no_value():
    s = linkage.profile(["AB-1234", "CD-5678", "EF-9012"], 4)
    assert s == {"unique": 100, "empty": 25, "length": [7, 7], "shape": "2 letters, -, 4 digits", "digits": 4}
    assert linkage.profile(["9999999999"] * 5, 5)["shape"] == "10 digits"  # a shape can never equal the value
    assert linkage.profile(["Ravi Sharma", "x"], 2)["shape"] == "mixed" and linkage.profile([], 0) == {}
    assert "न" not in linkage.shape_of("नाम7")


def test_possible_identifier_needs_a_person_and_leaves_business_numbers_alone():
    s = {"unique": 100, "empty": 0, "length": [7, 7], "shape": "2 letters, -, 4 digits", "digits": 4}
    assert linkage.possible_identifier("crn", "TEXT", s, 100)
    for column in ("order_no", "invoice_ref", "txn_code", "amount", "created_at", "page_url"):
        assert not linkage.possible_identifier(column, "TEXT", s, 100), column
    assert not linkage.possible_identifier("crn", "TEXT", {**s, "unique": 60}, 100)
    assert not linkage.possible_identifier("crn", "TEXT", s, 5)  # too few values to say
    assert not linkage.possible_identifier("score", "INTEGER", {**s, "shape": "5 digits"}, 100)  # a plain number


def test_combinations_name_their_columns():
    c = lambda name, cat, **k: {"name": name, "category": cat, **k}
    rows = [c("birth_date", "DOB"), c("pincode", "ADDRESS"), c("gender", "GENDER")]
    assert linkage.combination(rows) == ["birth_date", "pincode", "gender"]
    assert linkage.combination(rows[:2]) == [] and linkage.combination([c("naam", "NAME"), rows[0]]) == [
        "naam",
        "birth_date",
    ]
    assert linkage.combination([c("name_enc", "NAME", protected=True), rows[0]]) == []


def test_the_scan_reports_paths_statistics_and_combinations_without_values(tmp_path):
    db = tmp_path / "x.db"
    with sqlite3.connect(db) as c:
        c.executescript("""
        CREATE TABLE customers (id INTEGER PRIMARY KEY, full_name TEXT, dob TEXT, crn TEXT, created_at TEXT);
        CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(id), created_at TEXT);
        CREATE TABLE order_items (id INTEGER PRIMARY KEY, order_id INTEGER, qty INTEGER);
        """)
        for i in range(40):
            c.execute(
                "INSERT INTO customers VALUES (?,?,?,?,'2026-01-01')",
                (i, f"Learner {i}", "1980-02-03", f"KX-{7000 + i * 13}"),
            )
            c.execute("INSERT INTO orders VALUES (?,?,'2026-01-01')", (i, i))
            c.execute("INSERT INTO order_items VALUES (?,?,1)", (i, i))
    r = run_scan(db_url=f"sqlite:///{db}")
    assert r["checks"]["DB-INV-003"]["outcome"] == "Needs Review"
    cols = {f"{t['name']}.{c['name']}": c for t in personal_data_view(r)["tables"] for c in t["columns"]}
    assert cols["order_items.order_id"]["how"] == "Joins orders → customers"
    assert cols["customers.crn"]["verdict"] == "Needs review" and cols["customers.crn"]["how"] == "Column statistics"
    text = str(r)
    assert "full_name + dob" in text and "2 letters, -, 4 digits" in text
    assert "KX-70" not in text and "1980-02-03" not in text
