"""Thirty files as people really have them, written after the file source was built, with forms, names and trades that were
not used while building. Every value is made up."""

import csv
import gzip
import io
import json
import zipfile

import pytest
from files_helpers import Made, held, kinds, notes, outcome, put, read, report, scan, tables, why, xlsx

from dpdp_guard.scanners import files


def _grid(rows, sep=",", quote=csv.QUOTE_MINIMAL):
    out = io.StringIO()
    csv.writer(out, delimiter=sep, quoting=quote, lineterminator="\n").writerows(rows)
    return out.getvalue()


# ---------------------------------------------------------------- tables as text
def test_01_a_bank_statement_with_a_block_above_and_totals_below(tmp_path):
    m = Made(101)
    top = [
        ["Account Holder", m.name()],
        ["Account Number", m.account()],
        ["IFSC", "HDFC0001234"],
        ["Branch", "Aundh"],
        [],
    ]
    head = ["Txn Date", "Description", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"]
    rows = [[f"{i % 28 + 1:02}/04/26", "UPI-GROCERY-SHOP", "250.00", "", f"{9000 - i}.50"] for i in range(40)]
    put(tmp_path, "Acct_Statement_XX4521.csv", _grid([*top, head, *rows, [], ["", "Total", "10,000.00", "", ""]]))
    out = scan(tmp_path, m)
    (name,) = tables(out)
    assert tables(out)[name][:3] == ["Txn_Date", "Description", "Withdrawal_Amt"] and read(out, name)["header_row"] == 6
    assert "BANK" in kinds(out, name, "above_the_table")


def test_02_a_semicolon_file_with_a_decimal_comma(tmp_path):
    m = Made(102)
    rows = [[m.name(), m.email(), f"{m.r.randint(100, 999)},{m.r.randint(10, 99)}", m.day()] for _ in range(35)]
    put(tmp_path, "gaeste.csv", _grid([["Guest", "E-Mail", "Deposit", "Arrival"], *rows], ";").encode("cp1252"))
    out = scan(tmp_path, m)
    assert tables(out) == {"gaeste": ["Guest", "E_Mail", "Deposit", "Arrival"]}
    assert read(out, "gaeste")["separator"] == "semicolon" and kinds(out, "gaeste", "E_Mail") == {"EMAIL"}


def test_03_a_tab_file_from_excel_as_unicode_text(tmp_path):
    m = Made(103)
    rows = [["पूजा शिंदे", m.phone(), m.pan(), "३ पत्नी"] for _ in range(30)]
    put(tmp_path, "sabhasad.txt", _grid([["नाव", "मोबाइल", "PAN No", "शेरा"], *rows], "\t").encode("utf-16"))
    out = scan(tmp_path, m)
    (name,) = tables(out)
    assert read(out, name)["encoding"] == "UTF-16" and kinds(out, name, "PAN_No") == {"PAN"}
    assert outcome(out, "DB-SEC-001") == "Failed"


def test_04_everything_in_quotes_with_line_breaks_in_the_address(tmp_path):
    m = Made(104)
    rows = [[str(i), m.name(), f'Flat {i}, "Sai" Heights\nBaner Road\nPune 411045', m.phone()] for i in range(1, 41)]
    put(
        tmp_path,
        "delivery_points.csv",
        _grid([["Stop", "Receiver", "Drop Address", "Contact"], *rows], quote=csv.QUOTE_ALL),
    )
    out = scan(tmp_path, m)
    assert read(out, "delivery_points")["rows"] == 40 and kinds(out, "delivery_points", "Contact") == {"PHONE"}
    assert (
        held(out, "delivery_points", "Drop_Address")["category"] == "ADDRESS"
    )  # an address has no format: by its name


def test_05_a_pipe_file_without_names(tmp_path):
    m = Made(105)
    rows = [
        ["D", str(1000 + i), m.name().upper(), m.aadhaar(), "M", f"{m.r.randint(1, 28):02}-08-1987"] for i in range(50)
    ]
    put(tmp_path, "bene_upload.dat", _grid(rows, "|"))
    out = scan(tmp_path, m)
    (name,) = tables(out)
    assert tables(out)[name][0] == "column_1" and kinds(out, name, "column_4") == {"AADHAAR"}
    assert outcome(out, "DB-SEC-001") == "Failed"


def test_06_a_list_of_mail_addresses_and_nothing_else(tmp_path):
    m = Made(106)
    put(tmp_path, "unsubscribed.csv", "\n".join(m.email() for _ in range(60)))
    out = scan(tmp_path, m)
    (cols,) = tables(out).values()
    assert cols == ["column_1"] and kinds(out, "unsubscribed", "column_1") == {"EMAIL"}


def test_07_a_price_list_holds_nobody(tmp_path):
    m = Made(107)
    rows = [[f"SKU-{i:05}", f"Bolt M{i % 20} x {i}", "7318", f"{i * 3}.75", m.digits(12, "1")] for i in range(80)]
    put(tmp_path, "price_list.csv", _grid([["Article", "Text", "HSN", "MRP", "EAN"], *rows]))
    out = scan(tmp_path, m)
    assert outcome(out, "DB-SEC-001") != "Failed" and not kinds(out, "price_list", "EAN")


def test_08_numbers_kept_from_excel_with_an_apostrophe_and_an_equal_sign(tmp_path):
    m = Made(108)
    rows = [[f"'{m.aadhaar()}", f'="{m.phone()}"', m.day()] for _ in range(30)]
    put(tmp_path, "pf_kyc.csv", _grid([["Member Aadhaar", "Registered Mobile", "Verified On"], *rows]))
    out = scan(tmp_path, m)
    assert kinds(out, "pf_kyc", "Member_Aadhaar") == {"AADHAAR"} and kinds(out, "pf_kyc", "Registered_Mobile") == {
        "PHONE"
    }


def test_09_a_register_that_excel_spoiled(tmp_path):
    m = Made(109)
    rows = [[m.name(), f"{m.r.randint(2, 9)}.{m.r.randint(10000, 99999)}E+11", "Loader"] for _ in range(45)]
    put(tmp_path, "contract_workers.csv", _grid([["Worker", "Aadhaar", "Trade"], *rows]))
    out = scan(tmp_path, m)
    assert outcome(out, "DB-SEC-001") == "Not Tested" and "shortened by Excel" in why(out, "DB-SEC-001")


# ---------------------------------------------------------------- Excel
def test_10_a_salary_sheet_with_a_title_and_two_rows_of_names(tmp_path):
    m = Made(110)
    head = [
        ["Salary Register - April 2026"],
        [],
        ["Employee", None, "Earnings", None],
        ["Code", "Name", "Basic", "HRA"],
    ]
    rows = [[f"E{i:03}", m.name(), 21000 + i, 8000] for i in range(30)]

    def merge(wb):
        ws = wb["April"]
        for where in ("A1:D1", "A3:B3", "C3:D3"):
            ws.merge_cells(where)

    put(tmp_path, "Salary Register.xlsx", xlsx({"April": [*head, *rows]}, merge))
    out = scan(tmp_path, m)
    assert tables(out) == {"April": ["Employee > Code", "Employee > Name", "Earnings > Basic", "Earnings > HRA"]}
    assert read(out, "April")["rows"] == 30


def test_11_three_months_of_the_same_form(tmp_path):
    m = Made(111)
    sheet = lambda: [["Patient", "Phone", "Diagnosis"], *([m.name(), int(m.phone()), "asthma"] for _ in range(25))]  # noqa: E731
    put(tmp_path, "OPD.xlsx", xlsx({"Jan": sheet(), "Feb": sheet(), "Mar": sheet()}))
    out = scan(tmp_path, m)
    assert set(tables(out)) == {"Jan", "Feb", "Mar"} and all(kinds(out, t, "Phone") == {"PHONE"} for t in tables(out))


def test_12_a_very_hidden_sheet_with_identity_numbers(tmp_path):
    m = Made(112)

    def hide(wb):
        wb["lookup"].sheet_state = "veryHidden"

    sheets = {
        "Quote": [["Part", "Qty", "Rate"], *([f"P{i}", i, 9.5] for i in range(20))],
        "lookup": [["Who", "PAN"], *([m.name(), m.pan()] for _ in range(20))],
    }
    put(tmp_path, "quotation.xlsx", xlsx(sheets, hide))
    out = scan(tmp_path, m)
    assert read(out, "lookup")["hidden"] and outcome(out, "DB-SEC-001") == "Failed"
    assert any(s["evidence"].get("hidden_sheet") for s in out["signals"] if s["rule_id"] == "DB-SEC-001")


def test_13_dates_of_birth_as_day_numbers(tmp_path):
    m = Made(113)
    rows = [[m.name(), 41000 + i * 11, "Std IV"] for i in range(30)]  # 2012 and 2013
    put(tmp_path, "admissions.xlsx", xlsx({"Sheet1": [["Student Name", "DOB", "Standard"], *rows]}))
    out = scan(tmp_path, m)
    assert held(out, "admissions", "DOB")["minors"] == 30 and outcome(out, "DB-CHD-001") == "Needs Review"


def test_14_a_form_filled_in_by_one_person(tmp_path):
    """Questions at the left, answers at the right: no table at all."""
    m = Made(114)
    rows = [
        ["Application Form"],
        ["Full Name", m.name()],
        ["Mobile", m.phone()],
        ["Aadhaar", m.aadhaar()],
        ["Sign", None],
    ]
    put(tmp_path, "form.xlsx", xlsx({"Form": rows}))
    out = scan(tmp_path, m)
    assert outcome(out, "DB-SEC-001") == "Failed"


def test_15_ids_as_text_and_as_numbers_in_one_column(tmp_path):
    m = Made(115)
    rows = [[m.name(), int(a) if i % 2 else f"{a[:4]} {a[4:8]} {a[8:]}"] for i in range(40) for a in [m.aadhaar()]]
    put(tmp_path, "tenants.xlsx", xlsx({"Tenants": [["Tenant", "UIDAI No"], *rows]}))
    out = scan(tmp_path, m)
    assert held(out, "Tenants", "UIDAI_No")["values"]["AADHAAR"]["count"] == 40


def test_16_a_card_number_of_sixteen_digits_loses_its_last_digit(tmp_path):
    m = Made(116)
    rows = [[m.name(), int(m.card())] for _ in range(20)]
    put(tmp_path, "refunds.xlsx", xlsx({"Refunds": [["Payee", "Card Number"], *rows]}))
    out = scan(tmp_path, m)
    assert outcome(out, "DB-SEC-001") != "Passed" and "15 digits" in notes(out, "Refunds")


def test_17_a_workbook_with_a_password(tmp_path):
    m = Made(117)
    raw = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600 + "EncryptionInfo".encode("utf-16-le") + b"\0" * 40
    raw += "EncryptedPackage".encode("utf-16-le") + b"\0" * 4000
    put(tmp_path, "directors.xlsx", raw)
    put(tmp_path, "cars.csv", _grid([["Car", "Price"], *([f"Car {i}", i] for i in range(9))]))
    out = scan(tmp_path, m)
    assert out["inventory"]["files"]["not_opened"] == [
        {"file": "directors.xlsx", "why": "could not open: it is protected with a password"}
    ]
    assert "Passed" not in {outcome(out, r) for r in ("DB-SEC-001", "DB-SEC-002", "DB-SEC-003", "DB-RET-001")}


def test_18_a_total_row_and_a_note_below_do_not_change_the_columns(tmp_path):
    m = Made(118)
    rows = [[m.name(), m.day(1970, 1999), 1200 + i] for i in range(30)]
    sheet = [["Donor", "Birth Date", "Amount"], *rows, ["Total", None, 36435], [], ["Prepared by accounts"]]
    put(tmp_path, "donors.xlsx", xlsx({"Donors": sheet}))
    out = scan(tmp_path, m)
    assert tables(out) == {"Donors": ["Donor", "Birth_Date", "Amount"]} and "DOB" in str(
        held(out, "Donors", "Birth_Date")
    )


# ---------------------------------------------------------------- logs
def test_19_a_web_server_log(tmp_path):
    m = Made(119)
    line = '10.0.0.{} - - [03/May/2026:10:{:02}:07 +0530] "GET /verify?mobile={} HTTP/1.1" 200 512\n'
    put(tmp_path, "access.log.3", "".join(line.format(i, i, m.phone()) for i in range(1, 50)))
    out = scan(tmp_path, m)
    assert tables(out) == {"access_log_3": ["line", "logged_at"]} and outcome(out, "DB-SEC-003") == "Failed"


def test_20_a_log_with_json_in_every_line(tmp_path):
    m = Made(120)
    lines = [
        json.dumps({"ts": f"2026-05-03T10:{i:02}:00Z", "level": "info", "msg": "otp sent", "to": m.phone()})
        for i in range(40)
    ]
    put(tmp_path, "notify.log", "\n".join(lines))
    out = scan(tmp_path, m)
    (name,) = tables(out)
    assert "PHONE" in {k for c in tables(out)[name] for k in kinds(out, name, c)}
    # "to": 98... could be an order number as well: the same lines in a database are for a person to look at too
    assert outcome(out, "DB-SEC-003") == "Needs Review"


def test_21_a_quiet_log(tmp_path):
    put(
        tmp_path,
        "cron.log",
        "".join(f"May  {i % 9 + 1} 02:00:0{i % 9} host CRON[{4000 + i}]: job {i} done in {i} ms\n" for i in range(60)),
    )
    out = scan(tmp_path)
    # names have no format, so a log in which nothing was found is not proven clean; the same in a database
    assert list(tables(out)) == ["cron_log"] and outcome(out, "DB-SEC-003") == "Not Tested"


def test_22_a_python_error_over_many_lines(tmp_path):
    m = Made(122)
    one = '2026-05-03 10:00:00 ERROR save failed\nTraceback (most recent call last):\n  File "a.py", line 3, in save\nValueError: bad row for {}\n'
    put(tmp_path, "worker.err", "".join(one.format(m.email()) for _ in range(30)))
    out = scan(tmp_path, m)
    (name,) = tables(out)
    assert "logged_at" in tables(out)[name] or read(out, name)["rows"] == 120
    assert "EMAIL" in kinds(out, name, "line") and outcome(out, "DB-SEC-003") == "Failed"


def test_23_minutes_of_a_meeting_are_no_log(tmp_path):
    m = Made(123)
    body = f"Minutes of the meeting\n\nPresent: {m.name()}, {m.name()}\nCall back {m.phone()} about the lift.\nNext date open.\n"
    put(tmp_path, "society meeting.txt", body)
    out = scan(tmp_path, m)
    assert outcome(out, "DB-SEC-003") != "Failed" and "PHONE" in str(out["inventory"]["tables"])


# ---------------------------------------------------------------- JSON
def test_24_an_export_of_a_mailing_tool(tmp_path):
    m = Made(124)
    people = [
        {"id": i, "attributes": {"EMAIL": m.email(), "FNAME": m.name()}, "tags": ["vip"], "optIn": True}
        for i in range(30)
    ]
    put(tmp_path, "contacts_export.json", json.dumps({"total": 30, "contacts": people}, indent=2))
    out = scan(tmp_path, m)
    assert read(out, "contacts_export")["rows"] == 30 and kinds(out, "contacts_export", "attributes > EMAIL") == {
        "EMAIL"
    }


def test_25_records_under_their_own_number(tmp_path):
    m = Made(125)
    put(tmp_path, "wallets.json", json.dumps({m.phone(): {"balance": i, "kyc": "min"} for i in range(150)}))
    out = scan(tmp_path, m)
    assert "PHONE" in {k for c in tables(out)["wallets"] for k in kinds(out, "wallets", c)}


# ---------------------------------------------------------------- folders
def test_26_one_payslip_for_each_person(tmp_path):
    m = Made(126)
    for _ in range(6):
        who = m.name()
        rows = [["Component", "Amount"], ["Basic", 20000], ["PF", 1800], ["Employee PAN", m.pan()]]
        put(tmp_path, f"payslips/{who} {m.digits(8)}.xlsx", xlsx({"Sheet1": rows}))
    out = scan(tmp_path, m)
    assert len(tables(out)) == 6 and outcome(out, "DB-SEC-001") == "Failed"


def test_27_a_folder_of_scans_and_letters(tmp_path):
    for i in range(12):
        put(tmp_path, f"aadhaar cards/scan{i:03}.jpg", b"\xff\xd8\xff\xe0" + bytes(200))
    put(tmp_path, "letters/offer.docx", b"PK\x03\x04" + bytes(300))
    put(tmp_path, "letters/note.gdoc", '{"url": "https://docs.example/x"}')
    out = scan(tmp_path)
    kinds_ = {x["kind"]: x["number"] for x in out["inventory"]["files"]["not_read"]}
    assert kinds_["Photos and pictures"] == 12 and kinds_["Word documents"] == 1
    assert outcome(out, "DB-SEC-001") == "Not Tested" and "Photos and pictures (12)" in why(out, "DB-SEC-001")
    assert "(Photos and pictures: 12, Word documents: 1" in out["inventory"]["files"]["summary"]


def test_28_a_csv_inside_a_packed_file_is_named_not_read(tmp_path):
    m = Made(128)
    raw = _grid(m.people(20)).encode()
    put(tmp_path, "customers.csv.gz", gzip.compress(raw))
    box = io.BytesIO()
    with zipfile.ZipFile(box, "w") as z:
        z.writestr("customers.csv", raw)
    put(tmp_path, "backup.zip", box.getvalue())
    out = scan(tmp_path, m)
    assert out["inventory"]["files"]["not_read"] == [{"kind": "Zip and other archives", "number": 2}] and not tables(
        out
    )


def test_29_the_same_file_in_two_places_and_a_web_page_called_xls(tmp_path):
    m = Made(129)
    put(tmp_path, "2025/leads.csv", _grid([["Lead", "WhatsApp"], *([m.name(), m.phone()] for _ in range(20))]))
    put(tmp_path, "2026/leads.csv", _grid([["Lead", "WhatsApp"], *([m.name(), m.phone()] for _ in range(20))]))
    put(tmp_path, "report.xls", "<html><table><tr><td>Name</td></tr></table></html>")
    out = scan(tmp_path, m)
    assert len(tables(out)) == 2 and all("leads" in t for t in tables(out))
    assert out["inventory"]["files"]["not_read"][0]["number"] == 1


@pytest.mark.parametrize("mode", [(0, 0), (100, 25_000), (1000, 250_000)])
def test_30_the_whole_report_in_every_mode(tmp_path, mode):
    from dpdp_guard.report import render_html

    m = Made(130)
    put(
        tmp_path,
        "crm/members.csv",
        _grid([["Member", "Mobile", "Joined"], *([m.name(), m.phone(), m.day()] for _ in range(300))]),
    )
    put(tmp_path, "crm/visits.xlsx", xlsx({"Visits": [["Member", "Seen"], *([m.name(), m.day()] for _ in range(200))]}))
    put(tmp_path, "crm/contract.pdf", b"%PDF-1.4")
    out = scan(tmp_path, m, max_values=mode[0], max_cells=mode[1])
    page = render_html(report(out), scan_id="s1")
    assert not any(v in page for v in m.values) and "Passed" not in {
        outcome(out, "DB-SEC-001"),
        outcome(out, "DB-INV-003"),
    }
    assert files.scan_files.__doc__
