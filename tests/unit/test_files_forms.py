"""Forms that one person filled in (names at the left, answers at the right), and what stands above a table.

A form is read as one row of a table, so the rules see the name beside its value. A list that only looks like a form must
give no Failed: 60 look-alikes with numbers that pass the check digit of an Aadhaar."""

import pytest
from files_helpers import Made, kinds, notes, outcome, put, read, scan, tables, text, xlsx

from dpdp_guard.scanners import filegrid


def _form(m, sheet):
    return [
        ["Admission Form"],
        ["Student Name", m.name()],
        ["Date of Birth", "12-08-2014"],
        ["Parent Mobile", m.phone()],
        ["Aadhaar No.", m.aadhaar()],
        ["Signature", None],
    ][0 if sheet else 1 :]


@pytest.mark.parametrize("ending", ["xlsx", "csv"])
def test_a_form_is_one_row_with_the_names_at_the_left(tmp_path, ending):
    m = Made(1)
    rows = _form(m, True)
    put(
        tmp_path,
        f"form.{ending}",
        xlsx({"Form": rows}) if ending == "xlsx" else text([[c or "" for c in r] for r in rows]),
    )
    out = scan(tmp_path, m)
    (name,) = tables(out)
    assert {"Student_Name", "Date_of_Birth", "Parent_Mobile", "Aadhaar_No"} <= set(tables(out)[name])
    assert kinds(out, name, "Parent_Mobile") == {"PHONE"} and kinds(out, name, "Aadhaar_No") == {"AADHAAR"}
    assert outcome(out, "DB-SEC-001") == "Failed" and read(out, name)["rows"] == 1 and "form" in notes(out, name)


def test_a_form_with_two_answers_in_a_line(tmp_path):
    m = Made(2)
    rows = [
        ["Name", m.name(), "Employee Code", "E1044"],
        ["PAN", m.pan(), "Mobile", m.phone()],
        ["Bank", "Sahyadri Bank", "Salary", 41000],
    ]
    put(tmp_path, "slip.xlsx", xlsx({"Slip": rows}))
    out = scan(tmp_path, m)
    assert tables(out) == {"Slip": ["Name", "Employee_Code", "PAN", "Mobile", "Bank", "Salary"]}
    assert kinds(out, "Slip", "PAN") == {"PAN"} and kinds(out, "Slip", "Mobile") == {"PHONE"}
    assert read(out, "Slip")["letters"]["PAN"] == "B2" and read(out, "Slip")["letters"]["Mobile"] == "D2"


def test_a_payslip(tmp_path):
    m = Made(3)
    rows = [["Component", "Amount"], ["Basic", 20000], ["PF", 1800], ["Employee PAN", m.pan()]]
    put(tmp_path, "slip.xlsx", xlsx({"Slip": rows}))
    assert outcome(scan(tmp_path, m), "DB-SEC-001") == "Failed"


def test_a_name_that_we_do_not_know_is_no_heading_of_a_form(tmp_path):
    m = Made(4)
    who = m.keep("Zubyn Darrowalla")
    rows = [
        [who, None],
        ["Mobile", m.phone()],
        ["Aadhaar", m.aadhaar()],
        [m.keep("Qerim Vosht"), m.phone()],
        ["City", "Pune"],
    ]
    put(tmp_path, "form.xlsx", xlsx({"Form": rows}))
    out = scan(tmp_path, m)  # scan() fails when a value comes out
    assert kinds(out, "Form", "Mobile") == {"PHONE"}


def test_a_number_that_excel_shortened_in_a_form(tmp_path):
    m = Made(5)
    put(tmp_path, "form.xlsx", xlsx({"Form": [["Name", m.name()], ["Card Number", int(m.card())], ["City", "Pune"]]}))
    out = scan(tmp_path, m)
    assert outcome(out, "DB-SEC-001") != "Passed" and "Card_Number lost digits" in notes(out, "Form")


@pytest.mark.parametrize(
    "written, shown, kind",
    [
        ("Father's Name", "Father_Name", "NAME"),
        ("Customer’s Mobile", "Customer_Mobile", "PHONE"),
        ("Buyer's Order No", "Buyer_Order_No", None),
        ("Today's Rate", "Today_Rate", None),
        ("Employees' Count", "Employees_Count", None),
    ],
)
def test_names_with_an_apostrophe(written, shown, kind):
    assert filegrid.column_name(written) == shown and filegrid._classifier().classify(shown) == kind


# ---------------------------------------------------------------- look-alikes
_NO_PERSON = """Tracking Number|Order No|Invoice No|Batch Number|Meter Reading|Asset Code|Serial Number|Docket No|Reference|
    Consignment No|Voucher|Policy Version|Purchase Order|Ticket|Barcode|Part Number|Quote No|Bill Number|Shipment|Job Code"""


def test_sixty_look_alikes_never_fail(tmp_path):
    """Twenty names of numbers that are nobody's, each in a list of two columns, in a form and in a form with two answers
    in a line. Every number passes the check digit of an Aadhaar."""
    m = Made(6)
    names = [n.strip() for n in _NO_PERSON.split("|")]
    for i, n in enumerate(names):
        put(
            tmp_path,
            f"a{i}.csv",
            text([[n, m.aadhaar()], ["Status", "Open"], ["Quantity", "20"], ["Date", "2026-04-01"]]),
        )
        put(tmp_path, f"b{i}.xlsx", xlsx({f"B{i}": [["Details"], [n, m.aadhaar()], ["Price", 200], ["Unit", "kg"]]}))
        put(tmp_path, f"c{i}.csv", text([[n, m.aadhaar(), "Price", "200"], ["Status", "Open", "Quantity", "4"]]))
    out = scan(tmp_path, m)
    assert len(tables(out)) == 60 and len(names) == 20
    assert outcome(out, "DB-SEC-001") != "Failed"


@pytest.mark.parametrize(
    "rows",
    [
        [
            ["mobile", "Mobile number of the customer"],
            ["aadhaar", "Number of 12 digits, by law masked"],
            ["dob", "Date of birth"],
        ],
        [["Name", "नाम"], ["Mobile", "मोबाइल"], ["Address", "पता"], ["City", "शहर"]],
        [["Paid", "500"], ["Paid", "600"], ["Open", "300"], ["Paid", "200"]],
        [["Pen", "5"], ["Cap", "6"], ["Bag", "250"], ["Cup", "40"]],
        [["Bihar", "104099452"], ["Kerala", "33406061"], ["Goa", "1458545"]],
    ],
)
def test_lists_of_two_columns_stay_lists(tmp_path, rows):
    put(tmp_path, "list.csv", text(rows))
    out = scan(tmp_path)
    assert tables(out) == {"list": ["column_1", "column_2"]} and read(out, "list")["rows"] == len(rows)
    assert outcome(out, "DB-SEC-001") != "Failed"


def test_a_list_of_people_without_names_stays_a_list(tmp_path):
    m = Made(8)
    put(tmp_path, "people.csv", text([[m.name(), m.phone()] for _ in range(30)]))
    out = scan(tmp_path, m)
    assert tables(out) == {"people": ["column_1", "column_2"]} and kinds(out, "people", "column_2") == {"PHONE"}


# ---------------------------------------------------------------- what stands above a table
def _table(m, above):
    head = ["Txn Date", "Description", "Debit", "Credit", "Balance"]
    return [*above, head, *([m.day(), f"shop {i}", str(20 + i), "", str(900 - i)] for i in range(20))]


@pytest.mark.parametrize("gap", [True, False])
def test_a_customer_above_a_table_is_no_part_of_the_names(tmp_path, gap):
    m = Made(9)
    above = [["Branch", "Aundh"], ["Customer", m.keep("Zubyn Darrowalla")], *([[]] if gap else [])]
    put(tmp_path, "statement.csv", text(_table(m, above)))
    out = scan(tmp_path, m)
    assert tables(out) == {"statement": ["Txn_Date", "Description", "Debit", "Credit", "Balance"]}


def test_a_status_above_a_table_is_no_part_of_the_names(tmp_path):
    m = Made(10)
    put(tmp_path, "statement.csv", text(_table(m, [["Branch", "Pune"], ["Status", "Active"]])))
    assert tables(scan(tmp_path, m))["statement"][:2] == ["Txn_Date", "Description"]


@pytest.mark.parametrize(
    "above, names",
    [
        (["Student", "", "Father", ""], ["Student > Name", "Student > Class", "Father > Name", "Father > Mobile"]),
        (["Q1", "", "Q2", ""], ["Q1 > Name", "Q1 > Class", "Q2 > Name", "Q2 > Mobile"]),
        (
            ["Kharif 2026", "", "Rabi 2026", ""],
            ["Kharif 2026 > Name", "Kharif 2026 > Class", "Rabi 2026 > Name", "Rabi 2026 > Mobile"],
        ),
    ],
)
def test_real_groups_stay_part_of_the_names(tmp_path, above, names):
    m = Made(11)
    rows = [[m.name(), str(i % 9 + 1), m.name(), m.phone()] for i in range(20)]
    put(tmp_path, "school.csv", text([above, ["Name", "Class", "Name", "Mobile"], *rows]))
    assert [c.replace("_", " ") for c in tables(scan(tmp_path, m))["school"]] == names


def test_a_person_over_two_rows_of_names_is_not_shown(tmp_path):
    m = Made(13)
    above = ["Sr", m.keep("Zubyn Darrowalla"), "", m.keep("Qerim Vosht"), ""]
    rows = [[str(i), str(i), str(i * 9), str(i + 1), str(i * 7)] for i in range(1, 21)]
    put(tmp_path, "sales.csv", text([above, ["", "Quantity", "Amount", "Quantity", "Amount"], *rows]))
    assert tables(scan(tmp_path, m)) == {"sales": ["Sr", "Quantity", "Amount", "Quantity_2", "Amount_2"]}


def test_a_group_with_the_name_of_a_person_is_not_shown(tmp_path):
    """One block of columns for each seller, under a name that our lists do not hold."""
    m = Made(12)
    above = [m.keep("Zubyn Darrowalla"), "", m.keep("Qerim Vosht"), ""]
    rows = [[str(i), str(i * 9), str(i + 1), str(i * 7)] for i in range(1, 21)]
    put(tmp_path, "sales.csv", text([above, ["Quantity", "Amount", "Quantity", "Amount"], *rows]))
    assert tables(scan(tmp_path, m)) == {"sales": ["Quantity", "Amount", "Quantity_2", "Amount_2"]}
