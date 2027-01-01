"""A folder as a source: only what lies inside it, nothing written to disk, no network, and never silent about what was not
read. Made-up data only; scan() fails when a value comes out of a scan."""

import io
import os
import socket
import sys

import pytest
from files_helpers import Made, held, kinds, outcome, put, read, report, scan, tables, text, why, xlsx

from dpdp_guard.scanners import files
from dpdp_guard.scanners.database import scan_database

ITEMS = "Item,Price,Added On\r\n" + "pen,4,2026-01-02\r\n" * 30


# ---------------------------------------------------------------- inside the folder
@pytest.fixture
def two(tmp_path):
    """The chosen folder, and another one beside it that must stay unread."""
    made = Made()
    inside, outside = tmp_path / "chosen", tmp_path / "secret"
    put(inside, "items.csv", ITEMS)
    put(outside, "customers.csv", text(made.people(40)))
    return inside, outside, made


def test_links_that_lead_out_are_not_followed(two):
    inside, outside, made = two
    (inside / "people.csv").symlink_to(outside / "customers.csv")
    (inside / "more").symlink_to(outside, target_is_directory=True)
    (inside / "up").symlink_to("..", target_is_directory=True)
    (inside / "gone.csv").symlink_to(outside / "missing.csv")
    out = scan(inside, made)
    assert tables(out) == {"items": ["Item", "Price", "Added_On"]}
    assert "4 links were not followed" in " ".join(out["inventory"]["files"]["left_out"])
    assert outcome(out, "DB-SEC-001") == "Not Tested" and "links" in why(out, "DB-SEC-001")


def test_a_link_inside_the_folder_reads_nothing_twice(two):
    inside, _, made = two
    (inside / "again.csv").symlink_to(inside / "items.csv")
    (inside / "loop").symlink_to(inside, target_is_directory=True)
    out = scan(inside, made)
    assert list(tables(out)) == ["items"] and not out["inventory"]["files"]["left_out"]


def test_the_folder_itself_may_be_a_link(two):
    inside, _, _ = two
    door = inside.parent / "door"
    door.symlink_to(inside, target_is_directory=True)
    assert list(tables(scan(door))) == ["items"]


def test_a_file_that_becomes_a_link_while_it_is_scanned(two, monkeypatch):
    """Between the listing and the reading somebody swaps the file."""
    inside, outside, made = two
    listing = files.listed

    def swapped(*a, **kw):
        found = listing(*a, **kw)
        (inside / "items.csv").unlink()
        (inside / "items.csv").symlink_to(outside / "customers.csv")
        return found

    monkeypatch.setattr(files, "listed", swapped)
    out = scan(inside, made)
    assert not tables(out) and "items.csv" in str(out["inventory"]["files"]["not_opened"])


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs named pipes")
def test_only_real_files_are_opened(two):
    inside, _, _ = two
    os.mkfifo(inside / "pipe.csv")  # opening it would wait for ever
    out = scan(inside)
    assert list(tables(out)) == ["items"] and "not an ordinary file" in str(out["inventory"]["files"])


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root may read everything")
def test_a_file_without_the_right_to_read(two):
    inside, _, _ = two
    put(inside, "locked.csv", ITEMS).chmod(0)
    out = scan(inside)
    assert [x["file"] for x in out["inventory"]["files"]["not_opened"]] == ["locked.csv"] and out["errors"]


def test_a_place_that_is_not_there(tmp_path):
    with pytest.raises(ValueError, match="could not be opened"):
        files.scan_files(tmp_path / "missing")


# ---------------------------------------------------------------- nothing on disk, nothing sent
def test_nothing_is_written_and_nothing_is_sent(tmp_path, monkeypatch):
    made = Made()
    put(tmp_path, "customers.csv", text(made.people(400)))
    put(tmp_path, "crm.xlsx", xlsx({"Staff": made.people(300)}))
    put(tmp_path, "app.log", "\n".join(f"2026-05-01 10:00:0{i % 10} call {made.phone()}" for i in range(500)))
    scan(tmp_path, made)  # what is loaded on the first use (rules, word lists) is not the matter here
    monkeypatch.setattr(socket, "socket", None)
    written, on = [], [True]

    def watch(event, args):
        if on[0] and event == "open" and isinstance(args[0], str | bytes):
            mode, flags = args[1] or "", args[2] or 0
            if set("wax+") & set(mode) or flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
                written.append(args[0])
        if on[0] and event in ("tempfile.mkstemp", "tempfile.mkdtemp", "os.mkdir", "os.rename", "subprocess.Popen"):
            written.append(event)

    sys.addaudithook(watch)
    try:
        out = scan(tmp_path, made, max_values=50)
    finally:
        on[0] = False
    assert len(tables(out)) == 3 and not written


# ---------------------------------------------------------------- what is not read is said
def test_kinds_that_are_not_read_are_listed_with_their_number(tmp_path):
    made = Made()
    put(tmp_path, "items.csv", ITEMS)
    for i in range(3):
        put(tmp_path, f"scans/{made.name()} {i}.JPG", b"\xff\xd8\xff\xe0")
    put(tmp_path, "offer.ppt", b"made up")
    put(tmp_path, "offer 2.ppt", b"made up")
    put(tmp_path, "letter.doc", b"made up")
    put(tmp_path, "backup.zip", b"PK\x03\x04")
    put(tmp_path, "thing.xyz", b"\x00\x01\x02\x03" * 50)
    out = scan(tmp_path, made)
    told = {x["kind"]: x["number"] for x in out["inventory"]["files"]["not_read"]}
    assert told == {
        "Photos and pictures": 3,
        "Presentations": 2,
        "Old Word files (.doc) and other texts": 1,
        "Zip and other archives": 1,
        "Files of a kind we do not know": 1,
    }
    assert "8 files were not read" in out["inventory"]["files"]["summary"] and not out["errors"]
    for rule in ("DB-SEC-001", "DB-SEC-002", "DB-INV-003"):
        assert outcome(out, rule) == "Not Tested", rule
    assert "8 files were not read" in why(out, "DB-SEC-001") and outcome(out, "DB-CHD-001") == "Not Tested"


def test_a_real_fault_stays_a_fault_when_something_was_not_read(tmp_path):
    made = Made()
    put(tmp_path, "customers.csv", text(made.people(40)))
    put(tmp_path, "offer.ppt", b"made up")
    assert outcome(scan(tmp_path, made), "DB-SEC-001") == "Failed"


def test_files_of_the_system_block_nothing(tmp_path):
    put(tmp_path, "items.csv", ITEMS)
    for name in (
        ".DS_Store",
        "Thumbs.db",
        "desktop.ini",
        "~$items.xlsx",
        "__MACOSX/._items.csv",
        ".git/config",
        "a.csv",
    ):
        put(tmp_path, name, b"" if name == "a.csv" else b"\x00\x01")
    out = scan(tmp_path)
    assert not out["inventory"]["files"]["not_read"] and not out["errors"]
    assert outcome(out, "DB-SEC-001") == "Passed"


def test_an_empty_folder_is_no_pass(tmp_path):
    out = scan(tmp_path)
    assert not tables(out) and "No file" in out["inventory"]["files"]["summary"]
    assert all(
        outcome(out, r) not in ("Passed", "Not Applicable")
        for r in ("DB-SEC-001", "DB-SEC-002", "DB-INV-003", "DB-CHD-001")
    )


def test_a_folder_with_photos_only_is_no_pass(tmp_path):
    put(tmp_path, "a.jpg", b"\xff\xd8\xff\xe0")
    out = scan(tmp_path)
    assert all(
        outcome(out, r) not in ("Passed", "Not Applicable")
        for r in ("DB-SEC-001", "DB-SEC-002", "DB-INV-003", "DB-CHD-001")
    )


@pytest.mark.parametrize("limit, value", [("FILES", 5), ("TABLES", 5)])
def test_more_files_than_the_limit(tmp_path, monkeypatch, limit, value):
    monkeypatch.setattr(files, limit, value)
    for i in range(12):
        put(tmp_path, f"t{i}.csv", ITEMS)
    out = scan(tmp_path)
    assert len(tables(out)) == 5 and any("7 " in e for e in out["errors"]) and outcome(out, "DB-SEC-001") != "Passed"


def test_the_memory_limit_holds_for_all_files_together(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "ALL_BYTES", 6000)
    for i in range(12):
        put(tmp_path, f"t{i}.csv", ITEMS)
    out = scan(tmp_path)
    assert out["errors"] and outcome(out, "DB-SEC-001") != "Passed"


# ---------------------------------------------------------------- names
def test_the_same_name_in_two_folders(tmp_path):
    made = Made()
    for shop in ("north", "south"):
        put(tmp_path, f"{shop}/customers.csv", text(made.people(30)))
    put(tmp_path, "orders.csv", ITEMS)
    put(tmp_path, "orders.xlsx", xlsx({"Orders": [["Item", "Price"], ["pen", 4]]}))
    out = scan(tmp_path, made)
    names = set(tables(out))
    assert {"north_customers", "south_customers", "orders"} < names and len(names) == 4
    assert read(out, "north_customers")["file"] == "north/customers.csv"
    assert names == set(tables(scan(tmp_path, made))), "the same names every time"


def test_a_name_never_holds_a_dot_or_a_value(tmp_path):
    made = Made()
    person, phone, aadhaar = made.name(), made.phone(), made.aadhaar()
    put(tmp_path, f"v1.2/report.final {phone}.csv", ITEMS)
    put(tmp_path, f"{person} payslip.csv", ITEMS)
    put(tmp_path, f"{person}/{aadhaar}.csv", ITEMS)
    out = scan(tmp_path, made)
    assert len(tables(out)) == 3 and not any("." in t for t in tables(out))
    assert any(t.startswith("report_final") for t in tables(out))


@pytest.mark.parametrize(
    "name, path, table",
    [
        ("Nandini Hawla payslip.csv", "N… H… payslip.csv", "person_payslip"),  # one of the two words is in our list
        ("payslip_asha_verma_2026-05.csv", "payslip_a… v…_2026-05.csv", "payslip_person_2026_05"),
        ("AshaVerma_KYC.csv", "A… V…_KYC.csv", "person_KYC"),
        ("Dr Zothan Ralte.csv", "D… Z… R….csv", "person"),
        ("stock 2026-05-01.csv", "stock 2026-05-01.csv", "stock_2026_05_01"),
        ("dev_backup.csv", "dev_backup.csv", "dev_backup"),  # names of people that are ordinary words as well
        ("more items.csv", "more items.csv", "more_items"),
        ("sales_20260501.csv", "sales_20260501.csv", "sales_20260501"),
        ("Q1 leads final v2.csv", "Q1 leads final v2.csv", "Q1_leads_final_v2"),
    ],
)
def test_how_the_name_of_a_file_is_shown(tmp_path, name, path, table):
    put(tmp_path, name, ITEMS)
    out = scan(tmp_path)
    assert list(tables(out)) == [table] and read(out, table)["file"] == path


def test_only_one_table_is_read_again(tmp_path):
    made = Made()
    put(tmp_path, "a/customers.csv", text(made.people(30)))
    put(tmp_path, "b/customers.csv", text(made.people(30)))
    put(tmp_path, "crm.xlsx", xlsx({"Staff": made.people(30), "Old": made.people(30)}))
    whole = scan(tmp_path, made)
    for name in tables(whole):
        out = scan(tmp_path, made, only=name)
        assert tables(out) == {name: tables(whole)[name]}


# ---------------------------------------------------------------- one file, or files that were uploaded
def test_a_single_file(tmp_path):
    made = Made()
    path = put(tmp_path, "customers.csv", text(made.people(30)))
    put(tmp_path, "other.csv", ITEMS)
    assert list(tables(scan(path, made))) == ["customers"]


def test_uploaded_files(tmp_path):
    made = Made()
    uploads = [
        ("customers.csv", text(made.people(30)).encode()),
        ("..\\..\\crm.xlsx", io.BytesIO(xlsx({"Staff": made.people(30)}))),
        ("../../offer.ppt", b"made up"),
    ]
    out = scan(uploads, made, name="Upload of today")
    assert set(tables(out)) == {"customers", "Staff"} and out["inventory"]["label"] == "files:///Upload of today"
    assert read(out, "Staff")["file"] == "crm.xlsx" and out["inventory"]["files"]["not_read"][0]["number"] == 1


# ---------------------------------------------------------------- the same as a database
def test_the_same_rows_give_the_same_findings_as_in_a_database(tmp_path):
    import sqlite3

    made = Made()
    head, *rows = made.people(60)
    put(tmp_path / "f", "customers.csv", text([head, *rows]))
    con = sqlite3.connect(tmp_path / "d.db")
    con.execute(
        "CREATE TABLE customers (id INTEGER PRIMARY KEY, Name TEXT, Mobile_No TEXT, Aadhaar_No TEXT, City TEXT, Joined_On TEXT)"
    )
    con.executemany("INSERT INTO customers (Name, Mobile_No, Aadhaar_No, City, Joined_On) VALUES (?,?,?,?,?)", rows)
    con.commit()
    con.close()
    found = lambda out: sorted(
        (s["rule_id"], s.get("confidence", ""), s["evidence"].get("column", "")) for s in out["signals"]
    )
    ours, theirs = scan(tmp_path / "f", made), scan_database(f"sqlite:///{tmp_path / 'd.db'}", max_values=1000)
    assert found(ours) == found(theirs) and ours.keys() == theirs.keys()
    assert set(theirs["inventory"]) <= set(ours["inventory"])
    assert set(theirs["stats"]) <= set(ours["stats"])


def test_two_files_are_linked_like_two_tables(tmp_path):
    made = Made()
    ids = [str(1000 + i) for i in range(40)]
    put(
        tmp_path,
        "customers.csv",
        text([["Customer ID", "Name", "Joined On"], *([i, made.name(), made.day()] for i in ids)]),
    )
    put(tmp_path, "orders.csv", text([["Order No", "Customer ID", "Amount"], *([f"O{i}", i, "45"] for i in ids)]))
    out = scan(tmp_path, made)
    states = {(c["table"], c["column"]): c["state"] for c in out["inventory"]["columns"]}
    assert states[("orders", "Amount")] != "Not personal", "an order that leads to a customer is about a person"


def test_the_rows_to_fix_are_the_rows_of_the_file(tmp_path):
    made = Made()
    head, *rows = made.people(40)
    rows = [[n, p, a if i in (4, 9) else "not given", c, d] for i, (n, p, a, c, d) in enumerate(rows)]
    put(tmp_path, "customers.csv", text([head, *rows]))
    got = []
    scan(tmp_path, made, locate=got.append)
    found = next(x for x in got[0] if x["column"] == "Aadhaar_No")
    assert sorted(int(k[0]) for k in found["keys"]) == [6, 11], "as Excel numbers them: the names stand in row 1"


def test_every_screen_opens(tmp_path):
    from dpdp_guard import places
    from dpdp_guard.report import render_html, render_place

    made = Made()
    put(tmp_path, "customers.csv", text(made.people(60)))
    put(tmp_path, "offer.ppt", b"made up")
    r = report(scan(tmp_path, made))
    pages = [render_html(r, scan_id="s1"), render_html(r, printable=True)]
    for p in places.build(r)["places"]:
        pages.append(render_place(r, "s1", p["key"], "x", user=None, can=lambda _p: True))
    assert all(pages) and not any(v in page for page in pages for v in made.values)


def test_children_in_a_file(tmp_path):
    made = Made()
    rows = [[made.name(), "7", made.day(2014, 2016)] for _ in range(30)]
    put(tmp_path, "students.csv", text([["Name", "Class", "Date of Birth"], *rows]))
    out = scan(tmp_path, made)
    assert held(out, "students", "Date_of_Birth")["minors"] == 30 and outcome(out, "DB-CHD-001") == "Needs Review"


def test_many_rows_are_searched_to_the_last(tmp_path):
    """One Aadhaar number under a neutral name, in the last of 30,000 rows: a sample would miss it."""
    made = Made()
    rows = [[f"Item {i}", str(i % 90), "2026-01-02"] for i in range(30_000)]
    rows[-1][0], rows[-2][0] = f"aadhaar {made.aadhaar()}", f"aadhaar {made.aadhaar()}"
    put(tmp_path, "items.csv", text([["Remarks", "Price", "Added On"], *rows]))
    out = scan(tmp_path, made)
    assert kinds(out, "items", "Remarks") == {"AADHAAR"} and outcome(out, "DB-SEC-001") == "Failed"
