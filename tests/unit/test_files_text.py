"""CSV, TSV, JSON lines and log files as a source. Made-up data only (files_helpers.py); scan() fails when a value comes
out of a scan."""

import json
import threading

import pytest
from files_helpers import Made, held, kinds, notes, outcome, put, read, report, scan, tables, text, why

from dpdp_guard.scanners import files

NAMES = ["Name", "Mobile_No", "Aadhaar_No", "City", "Joined_On"]


# ---------------------------------------------------------------- one file is one table
def test_a_csv_is_one_table_and_every_row_is_read(tmp_path):
    made = Made()
    put(tmp_path, "customers.csv", text(made.people(60)))
    out = scan(tmp_path, made)
    assert tables(out) == {"customers": NAMES}
    assert kinds(out, "customers", "Aadhaar_No") == {"AADHAAR"} and kinds(out, "customers", "Mobile_No") == {"PHONE"}
    assert held(out, "customers", "Aadhaar_No")["values"]["AADHAAR"]["count"] == 60
    assert outcome(out, "DB-SEC-001") == "Failed" and not out["errors"]
    about = read(out, "customers")
    assert (about["file"], about["rows"], about["header_row"]) == ("customers.csv", 60, 1)
    assert about["columns"]["Mobile_No"] == "Mobile No."
    assert out["inventory"]["backend"] == "files"


@pytest.mark.parametrize("sep, said", [(",", "comma"), (";", "semicolon"), ("\t", "tab"), ("|", "bar")])
@pytest.mark.parametrize("name", ["customers.csv", "customers.tsv", "customers.txt"])
def test_any_separator(tmp_path, sep, said, name):
    made = Made()
    rows = [[*r, "1.250,50"] for r in made.people(40)]  # a decimal comma must not cut a line in two
    rows[0][-1] = "Amount"
    put(tmp_path, name, text(rows, sep))
    out = scan(tmp_path, made)
    assert tables(out) == {"customers": [*NAMES, "Amount"]}
    assert read(out, "customers")["separator"] == said and read(out, "customers")["rows"] == 40


def test_the_line_with_which_excel_names_the_separator_is_not_data(tmp_path):
    made = Made()
    put(tmp_path, "customers.csv", "sep=;\r\n" + text(made.people(30), ";"))
    out = scan(tmp_path, made)
    assert tables(out) == {"customers": NAMES} and read(out, "customers")["rows"] == 30


@pytest.mark.parametrize(
    "codec, said",
    [
        ("utf-8", "UTF-8"),
        ("utf-8-sig", "UTF-8"),
        ("utf-16", "UTF-16"),
        ("utf-16-le", "UTF-16"),
        ("utf-16-be", "UTF-16"),
        ("cp1252", "Windows-1252"),
    ],
)
def test_other_encodings(tmp_path, codec, said):
    made = Made()
    rows = made.people(40)
    rows[0][3], rows[5][3] = "Région", "Orléans"
    put(tmp_path, "customers.csv", text(rows).encode(codec))
    out = scan(tmp_path, made)
    assert tables(out) == {"customers": ["Name", "Mobile_No", "Aadhaar_No", "Région", "Joined_On"]}
    assert kinds(out, "customers", "Mobile_No") == {"PHONE"} and read(out, "customers")["encoding"] == said


def test_names_in_an_indian_script(tmp_path):
    made = Made()
    rows = made.people(30)
    rows[0] = ["ग्राहक", "मोबाइल", "आधार", "शहर", "तारीख"]
    rows[3][3] = "पुणे"
    put(tmp_path, "ग्राहक.csv", text(rows))
    out = scan(tmp_path, made)
    assert tables(out) == {"ग्राहक": ["ग्राहक", "मोबाइल", "आधार", "शहर", "तारीख"]}
    assert kinds(out, "ग्राहक", "मोबाइल") == {"PHONE"}


# ---------------------------------------------------------------- the row of names
def test_without_a_header_row_no_value_becomes_a_name(tmp_path):
    made = Made()
    put(tmp_path, "customers.csv", text(made.people(50)[1:]))
    out = scan(tmp_path, made)
    assert tables(out) == {"customers": [f"column_{i}" for i in range(1, 6)]}
    assert read(out, "customers")["rows"] == 50 and read(out, "customers")["header_row"] is None
    assert kinds(out, "customers", "column_2") == {"PHONE"} and kinds(out, "customers", "column_3") == {"AADHAAR"}
    assert "no row of column names" in notes(out, "customers")


def test_a_list_of_words_without_a_header_row_shows_none_of_them(tmp_path):
    made = Made()
    people = [["Lalthanpuii Hmar", "Teacher", "Aizawl"], ["Thangboi Kipgen", "Clerk", "Imphal"]]
    people += [[made.name(), "Teacher", "Pune"] for _ in range(20)]
    made.values |= {"Lalthanpuii", "Thangboi", "Aizawl"}
    put(tmp_path, "staff.csv", text(people))
    assert tables(scan(tmp_path, made)) == {"staff": ["column_1", "column_2", "column_3"]}


@pytest.mark.parametrize(
    "names",
    [
        ["Brand", "Model", "Price", "Stock"],
        ["cust_code", "firstName", "amt_due", "is_open"],
        ["Particulars", "Unit", "Rate", "Qty"],
    ],
)
def test_ordinary_names_are_recognised(tmp_path, names):
    r = Made().r
    rows = [[r.choice(["Bajaj", "Honda", "Hero"]), f"X{i}", str(r.randint(100, 900)), "4"] for i in range(30)]
    put(tmp_path, "items.csv", text([names, *rows]))
    out = scan(tmp_path)
    assert tables(out) == {"items": names} and read(out, "items")["rows"] == 30


def test_several_rows_of_names_and_a_title(tmp_path):
    made = Made()
    rows = [
        ["Admission list 2026", "", "", "", ""],
        ["", "", "", "", ""],
        ["Student", "", "Father", "", "Fees"],
        ["Name", "Mobile No.", "Name", "Mobile No.", ""],
        ["1", "2", "3", "4", "5"],
        *([made.name(), made.phone(), made.name(), made.phone(), str(made.r.randint(100, 900))] for _ in range(40)),
    ]
    put(tmp_path, "admissions.csv", text(rows))
    out = scan(tmp_path, made)
    assert tables(out) == {
        "admissions": ["Student > Name", "Student > Mobile_No", "Father > Name", "Father > Mobile_No", "Fees"]
    }
    assert read(out, "admissions")["rows"] == 40 and read(out, "admissions")["header_row"] == 4
    assert kinds(out, "admissions", "Father > Mobile_No") == {"PHONE"}


def test_names_that_come_back_on_every_page_are_not_data(tmp_path):
    made = Made()
    head, *rows = made.people(40)
    put(tmp_path, "customers.csv", text([head, *rows[:20], head, *rows[20:]]))
    out = scan(tmp_path, made)
    assert read(out, "customers")["rows"] == 40 and "1 line repeats the column names" in notes(out, "customers")


def test_personal_data_above_the_table_is_found(tmp_path):
    made = Made()
    top = [[f"Statement for {made.name()}, mobile {made.phone()}"], ["Period: April 2026"], []]
    rows = [["Date", "Narration", "Amount"], *([made.day(), "Opening", str(i)] for i in range(100, 130))]
    put(tmp_path, "statement.csv", text([*top, *rows]))
    out = scan(tmp_path, made)
    assert tables(out)["statement"] == ["Date", "Narration", "Amount", "above_the_table"]
    assert "PHONE" in kinds(out, "statement", "above_the_table")


def test_a_name_or_a_number_in_the_header_row_is_not_shown(tmp_path):
    """An attendance sheet: every column is a person."""
    made = Made()
    head = ["Date", made.name(), made.name(), "Lalthanpuii Hmar", made.phone()]
    made.values.add("Lalthanpuii")
    rows = [[made.day(), *(made.r.choice("PA") for _ in range(4))] for _ in range(30)]
    put(tmp_path, "attendance.csv", text([head, *rows]))
    out = scan(tmp_path, made)
    assert tables(out) == {"attendance": ["Date", "column_2", "column_3", "column_4", "column_5"]}
    assert "PHONE" in kinds(out, "attendance", "column_5"), "what stands in the header row is read as well"


def test_people_as_columns_whom_no_list_knows(tmp_path):
    """Our lists of names are short. The form of the sheet says it: words that we do not know, above cells that are alike."""
    made = Made()
    people = [made.keep(n) for n in ("Zothanmawia Ralte", "Lalrinpuii", "Mimi Tochhawng")]
    for name, cell in (("duty", lambda: made.r.choice("PA")), ("hours", lambda: str(made.r.randint(1, 9)))):
        put(
            tmp_path,
            f"{name}.csv",
            text([["Date", *people], *([made.day(), *(cell() for _ in people)] for _ in range(30))]),
        )
    out = scan(tmp_path, made)
    assert tables(out) == {n: ["Date", "column_2", "column_3", "column_4"] for n in ("duty", "hours")}
    assert "called by their place" in notes(out, "duty")


@pytest.mark.parametrize(
    "head",
    [
        ["Student", "Maths", "Physics", "Botany"],
        ["Item", "Jan", "Feb", "Mar"],
        ["Village", "Kharif", "Rabi", "Zaid"],
        ["Student", "Abacus", "Robotics", "Calligraphy"],  # the rows are the people
        ["Plot", "Godown", "Ph", "Length"],
    ],
)
def test_ordinary_words_above_numbers_are_shown(tmp_path, head):
    made = Made()
    put(
        tmp_path,
        "list.csv",
        text([head, *([f"No {i}", *(str(made.r.randint(1, 90)) for _ in head[1:])] for i in range(30))]),
    )
    assert tables(scan(tmp_path, made)) == {"list": head}


def test_the_same_name_twice_and_an_empty_one(tmp_path):
    made = Made()
    rows = [[made.name(), made.phone(), made.name(), made.phone(), "x"] for _ in range(30)]
    put(tmp_path, "pairs.csv", text([["Name", "Mobile", "name", "Mobile", ""], *rows]))
    assert tables(scan(tmp_path, made)) == {"pairs": ["Name", "Mobile", "name_2", "Mobile_2", "column_5"]}


@pytest.mark.parametrize(
    "written, shown", [("D.O.B.", "DOB"), ("A/c No.", "Account_No"), ("  Full\nName ", "Full_Name"), ("_id", "id")]
)
def test_how_a_name_is_written_for_the_rules(tmp_path, written, shown):
    rows = [[f"v{i}", str(i)] for i in range(100, 130)]
    put(tmp_path, "t.csv", text([[written, "Amount"], *rows]))
    out = scan(tmp_path)
    assert tables(out)["t"][0] == shown and read(out, "t")["columns"][shown] == " ".join(written.split())


# ---------------------------------------------------------------- broken files
def test_broken_lines_lose_nothing(tmp_path):
    made = Made()
    head, *rows = made.people(60)
    lines = text(rows, end="\n").splitlines()
    lines[10] = lines[10] + "," + made.phone()  # one cell too many
    lines[20] = made.name()  # one cell only
    lines[30] = lines[30].replace(",", ',"', 1)  # a quote that never ends must not swallow the rest
    lines[40] = lines[40].replace(",", "\0,", 1)
    put(tmp_path, "customers.csv", text([head]) + "\n".join(lines))
    out = scan(tmp_path, made)
    about = read(out, "customers")
    assert about["rows"] == 60 and "lines have more or fewer cells" in notes(out, "customers")
    assert held(out, "customers", "Aadhaar_No")["values"]["AADHAAR"]["count"] >= 58
    assert "PHONE" in kinds(out, "customers", "column_6")


def test_a_cell_with_line_breaks_stays_one_cell(tmp_path):
    made = Made()
    rows = [[made.name(), f"House {i}\nMG Road\n{made.phone()}", made.day()] for i in range(30)]
    put(tmp_path, "visits.csv", text([["Name", "Remarks", "Visit Date"], *rows]))
    out = scan(tmp_path, made)
    assert read(out, "visits")["rows"] == 30 and tables(out)["visits"] == ["Name", "Remarks", "Visit_Date"]
    assert held(out, "visits", "Remarks")["values"]["PHONE"]["count"] == 30


def test_signs_that_cannot_be_read_are_counted(tmp_path):
    made = Made()
    raw = text(made.people(30)).encode()
    put(tmp_path, "customers.csv", raw.replace(b"Pune", b"Pun\x81").replace(b"Kochi", b"Koch\x9d"))
    out = scan(tmp_path, made)
    assert read(out, "customers")["rows"] == 30 and "signs could not be read" in notes(out, "customers")


# ---------------------------------------------------------------- what Excel did to the values
def test_numbers_that_excel_shortened_are_never_a_pass(tmp_path):
    made = Made()
    rows = [[made.name(), f"{made.r.randint(200, 999) / 100:.5f}E+11", made.day()] for _ in range(40)]
    put(tmp_path, "workers.csv", text([["Name", "UAN Aadhaar", "Joined On"], *rows]))
    out = scan(tmp_path, made)
    assert "40 numbers were shortened by Excel" in notes(out, "workers")
    assert outcome(out, "DB-SEC-001") == "Not Tested" and "shortened" in why(out, "DB-SEC-001")
    assert outcome(out, "DB-INV-003") == "Needs Review"


@pytest.mark.parametrize("values", [["1.2E-05", "3.4E-06"], ["1.5E+03", "2.25E+04"], ["12.5E", "E+11"]])
def test_measurements_are_not_shortened_numbers(tmp_path, values):
    rows = [[f"S{i}", values[i % 2], "2026-01-02"] for i in range(30)]
    put(tmp_path, "readings.csv", text([["Sensor", "Reading", "Date"], *rows]))
    assert "shortened" not in notes(scan(tmp_path), "readings")


def test_a_number_that_lost_its_last_digits_is_no_proof(tmp_path):
    """987654321012 shortened and typed back is 987654000000: one in ten of them passes the check digit by luck."""
    made = Made()
    rows = [[made.name(), f"{made.r.randint(200000, 999999)}000000", made.day()] for _ in range(60)]
    put(tmp_path, "workers.csv", text([["Name", "Aadhaar No", "Joined On"], *rows]))
    out = scan(tmp_path, made)
    assert outcome(out, "DB-SEC-001") != "Failed" and "60 numbers were shortened" in notes(out, "workers")


def test_signs_that_keep_excel_from_changing_a_number_are_taken_off(tmp_path):
    made = Made()
    rows = [[made.name(), f'="{made.phone()}"', "'" + made.aadhaar(), made.day()] for _ in range(30)]
    put(tmp_path, "customers.csv", text([["Name", "Mobile", "Reference", "Joined On"], *rows]))
    out = scan(tmp_path, made)
    assert kinds(out, "customers", "Mobile") == {"PHONE"} and kinds(out, "customers", "Reference") == {"AADHAAR"}


@pytest.mark.parametrize("form", ["%d-%b-%y", "%d/%m/%Y", "%d.%m.%Y", "%b %d, %Y", "%Y-%m-%d %H:%M", "%d-%m-%y"])
def test_dates_as_excel_writes_them(tmp_path, form):
    from datetime import date

    made = Made()
    today = date.today()
    born = [date(today.year - 10 - i % 3, 1 + i % 12, 13 + i % 15) for i in range(30)]
    rows = [[made.name(), d.strftime(form), date(2026, 1 + i % 9, 14).strftime(form)] for i, d in enumerate(born)]
    put(tmp_path, "patients.csv", text([["Name", "Date of Birth", "Registered On"], *rows]))
    out = scan(tmp_path, made)
    assert outcome(out, "DB-RET-001") != "Needs Review", "the date of registration was not read"
    assert held(out, "patients", "Date_of_Birth")["minors"] == 30


def test_a_date_kept_as_the_number_of_a_day(tmp_path):
    made = Made()
    rows = [[made.name(), str(made.r.randint(36000, 38000)), str(46000 + i)] for i in range(30)]
    put(tmp_path, "members.csv", text([["Name", "Birth Date", "Joining Date"], *rows]))
    out = scan(tmp_path, made)
    assert held(out, "members", "Birth_Date")["values"]["DOB"]["count"] == 30
    assert outcome(out, "DB-RET-001") != "Needs Review"


def test_a_plain_number_is_not_a_date(tmp_path):
    rows = [[f"P{i}", str(45000 + i), "x"] for i in range(30)]
    put(tmp_path, "parts.csv", text([["Part", "Stock", "Note"], *rows]))
    out = scan(tmp_path)
    assert all("date" not in c["data_type"] for c in out["inventory"]["columns"])


# ---------------------------------------------------------------- wide files
def test_a_very_wide_file_is_read_to_the_last_column(tmp_path):
    made = Made()
    head = ["Name", *(f"Q{i}" for i in range(2, 779)), "Mobile No.", "Password"]  # 780 columns
    rows = [[made.name(), *("4" for _ in range(2, 779)), made.phone(), made.keep(f"Pw-{i}-xyz")] for i in range(25)]
    put(tmp_path, "survey.csv", text([head, *rows]))
    out = scan(tmp_path, made)
    shown = tables(out)["survey"]
    assert len(shown) == files.COLUMNS + 3 and shown[-1] == "columns_701_to_780"
    assert "PHONE" in kinds(out, "survey", "columns_701_to_780")
    assert "Mobile_No" in str(held(out, "survey", "columns_701_to_780")["json"])
    assert "780 columns" in notes(out, "survey")


# ---------------------------------------------------------------- secrets
def test_a_password_is_never_copied(tmp_path, monkeypatch):
    made = Made()
    rows = [[made.name(), made.keep(f"Pw-{i}-xyz"), made.keep(str(400000 + i)), made.day()] for i in range(30)]
    put(tmp_path, "users.csv", text([["Name", "Password", "OTP", "Created At"], *rows]))
    kept = []
    monkeypatch.setattr(files.Source, "close", _look_first(files.Source.close, kept))
    out = scan(tmp_path, made)
    assert tables(out) == {"users": ["Name", "Password", "OTP", "Created_At"]}
    assert held(out, "users", "Password")["category"] == held(out, "users", "OTP")["category"] == "CREDENTIAL"
    assert kept and not any("Pw-" in str(row) or "4000" in str(row) for row in kept)


def _look_first(close, kept):
    def closing(self):
        for name in self.tables:
            kept.extend(self.keep.execute(f'SELECT * FROM "{name}"').fetchall())
        close(self)

    return closing


# ---------------------------------------------------------------- JSON lines
def test_json_lines_are_a_table(tmp_path):
    made = Made()
    docs = [
        {
            "_id": {"$oid": f"{i:024x}"},
            "name": made.name(),
            "contact": {"phone": made.phone(), "mails": [made.email()]},
            "password": made.keep(f"Pw-{i}-xyz"),
            "createdAt": {"$date": "2026-03-01T10:00:00Z"},
        }
        for i in range(30)
    ]
    lines = [json.dumps(d) for d in docs]
    lines[7] = lines[7][:40]  # cut off in the middle
    put(tmp_path, "users.jsonl", "\n".join(lines))
    out = scan(tmp_path, made)
    got = tables(out)["users"]
    assert got[:6] == ["id", "name", "contact > phone", "contact > mails", "password", "createdAt"]
    assert kinds(out, "users", "contact > phone") == {"PHONE"} and "EMAIL" in kinds(out, "users", "contact > mails")
    assert read(out, "users")["rows"] == 30 and "1 line could not be read" in notes(out, "users")
    assert outcome(out, "DB-RET-001") != "Needs Review"


@pytest.mark.parametrize("wrap", [lambda d: d, lambda d: {"count": len(d), "data": d}])
def test_a_json_file_that_holds_a_list(tmp_path, wrap):
    made = Made()
    docs = [{"name": made.name(), "mobile": made.phone(), "joined_on": made.day()} for _ in range(30)]
    put(tmp_path, "members.json", json.dumps(wrap(docs), indent=1))
    out = scan(tmp_path, made)
    assert tables(out) == {"members": ["name", "mobile", "joined_on"]} and read(out, "members")["rows"] == 30


def test_keys_that_are_values_are_not_shown(tmp_path):
    made = Made()
    docs = [{"city": "Pune", "seen": {made.phone(): "2026-01-01"}, made.email(): 1} for _ in range(30)]
    put(tmp_path, "seen.jsonl", "\n".join(map(json.dumps, docs)))
    out = scan(tmp_path, made)
    assert tables(out)["seen"][:2] == ["city", "seen"]
    assert "names are not usual" in notes(out, "seen")


# ---------------------------------------------------------------- logs
def _log(made, n=80, personal=True):
    return "\n".join(
        f"2026-05-{1 + i % 28:02} 10:{i % 60:02}:07 INFO "
        + (f"sent otp to {made.phone()}" if personal and i % 4 == 0 else f"GET /health 200 {i} ms")
        for i in range(n)
    )


@pytest.mark.parametrize(
    "name, table",
    [
        ("app.log", "app_log"),
        ("server.log.1", "server_log_1"),
        ("error.log", "error_log"),
        ("output.txt", "output_log"),
        ("app-2026-05-01.log", "app_2026_05_01_log"),
        ("catalina.out", "catalina_out_log"),
    ],
)
def test_a_log_is_judged_like_a_log_table(tmp_path, name, table):
    made = Made()
    put(tmp_path, name, _log(made))
    out = scan(tmp_path, made)
    assert tables(out) == {table: ["line", "logged_at"]} and read(out, table)["rows"] == 80
    assert outcome(out, "DB-SEC-003") == "Failed" and outcome(out, "DB-RET-001") != "Needs Review"


def test_a_log_without_personal_data(tmp_path):
    put(tmp_path, "app.log", _log(Made(), personal=False))
    out = scan(tmp_path)
    assert outcome(out, "DB-SEC-003") != "Failed" and not out["signals"]


def test_a_plain_text_is_read_but_a_person_decides(tmp_path):
    """Nothing says that notes.txt is a log: a phone number in it is for a person to look at, never a sure fault."""
    made = Made()
    put(tmp_path, "notes.txt", "\n".join(f"Call the plumber on {made.phone()}" for _ in range(12)))
    out = scan(tmp_path, made)
    assert outcome(out, "DB-SEC-003") == "Needs Review" and not any(
        s["confidence"] == "Confirmed" for s in out["signals"] if s["rule_id"] == "DB-SEC-003"
    )


def test_a_very_long_line_is_read_in_pieces(tmp_path):
    made = Made()
    put(tmp_path, "app.log", "x " * 100_000 + made.phone() + " y" * 50_000 + "\n" + _log(made, 20, False))
    out = scan(tmp_path, made)
    assert "PHONE" in kinds(out, "app_log", "line") and "in pieces" in notes(out, "app_log")
    assert read(out, "app_log")["rows"] == 21, "a line in pieces is one line"


# ---------------------------------------------------------------- limits
def test_what_a_limit_leaves_out_is_said(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "ROWS", 50)
    made = Made()
    rows = [[f"Item {i}", str(i), made.day()] for i in range(200)]
    put(tmp_path, "items.csv", text([["Item", "Price", "Added On"], *rows]))
    out = scan(tmp_path)
    assert read(out, "items")["rows"] == 50
    assert any("first 50 of 200 rows of items" in e for e in out["errors"])
    assert outcome(out, "DB-SEC-001") == "Not Tested" and "first 50" in why(out, "DB-SEC-001")


def test_quick_reads_names_only(tmp_path):
    made = Made()
    put(tmp_path, "customers.csv", text(made.people(60)))
    out = scan(tmp_path, made, max_values=0)
    assert tables(out) == {"customers": NAMES} and out["stats"]["values_sampled"] == 0
    assert outcome(out, "DB-SEC-001") == "Not Tested"


def test_a_scan_can_be_stopped(tmp_path):
    stop = threading.Event()
    stop.set()
    put(tmp_path, "customers.csv", text(Made().people(60)))
    out = scan(tmp_path, stop=stop)
    assert out["errors"] and outcome(out, "DB-SEC-001") == "Not Tested"


@pytest.mark.parametrize("content", ["", "\r\n\r\n", "﻿"])
def test_an_empty_file_is_counted_and_blocks_nothing(tmp_path, content):
    put(tmp_path, "empty.csv", content)
    put(
        tmp_path, "items.csv", text([["Item", "Price", "Added On"], *([f"i{i}", "4", "2026-01-02"] for i in range(30))])
    )
    out = scan(tmp_path)
    assert list(tables(out)) == ["items"] and not out["errors"]
    assert out["inventory"]["files"]["empty"] == 1


def test_names_without_rows(tmp_path):
    put(tmp_path, "customers.csv", "Name,Mobile No.,Aadhaar No.\r\n")
    out = scan(tmp_path)
    assert tables(out) == {"customers": ["Name", "Mobile_No", "Aadhaar_No"]} and read(out, "customers")["rows"] == 0
    assert outcome(out, "DB-SEC-001") != "Passed"


def test_one_column_without_a_separator(tmp_path):
    made = Made()
    put(tmp_path, "numbers.csv", "Mobile\r\n" + "\r\n".join(made.phone() for _ in range(40)))
    out = scan(tmp_path, made)
    assert tables(out) == {"numbers": ["Mobile"]} and read(out, "numbers")["rows"] == 40


def test_the_report_can_show_it(tmp_path):
    from dpdp_guard.report import render_html

    made = Made()
    put(tmp_path, "customers.csv", text(made.people(60)))
    put(tmp_path, "app.log", _log(made))
    page = render_html(report(scan(tmp_path, made)), scan_id="s1")
    assert "customers" in page and "app_log" in page and not any(v in page for v in made.values)
