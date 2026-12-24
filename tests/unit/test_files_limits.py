"""Files made to do harm, and files larger than a limit: the scan goes on, and it says what is missing."""

import io
import json
import threading
import zipfile

import pytest
from files_helpers import MAIN, Made, kinds, notes, outcome, put, raw_xlsx, read, scan, tables, text, why, xlsx

from dpdp_guard.scanners import files, filetext, xlsx_reader


def _json_of(text_, **sizes):
    with pytest.MonkeyPatch.context() as mp:
        for name, n in sizes.items():
            mp.setattr(filetext, name, n)
        raw = text_.encode()
        return [d for _, d in filetext.documents(filetext.Text(io.BytesIO(raw), len(raw)), False)]


# ---------------------------------------------------------------- one bad file never stops the others
def test_lists_inside_lists_without_end(tmp_path):
    made = Made()
    deep = "[" * 5000 + "]" * 5000
    put(
        tmp_path, "events.jsonl", "\n".join(f'{{"id": {i}, "phone": "{made.phone()}", "x": {deep}}}' for i in range(30))
    )
    put(tmp_path, "customers.csv", text(made.people(30)))
    out = scan(tmp_path, made)
    assert "AADHAAR" in kinds(out, "customers", "Aadhaar_No") and "30 lines" in notes(out, "events")
    assert "PHONE" in {k for c in tables(out)["events"] for k in kinds(out, "events", c)}


def test_deep_lists_are_read_whatever_this_python_allows(tmp_path, monkeypatch):
    """Python 3.11 allows about 1,000 lists inside lists, newer ones far more: the file was not read at all with 3.11."""
    import json

    from dpdp_guard.scanners import filetext

    class Shallow(json.JSONDecoder):
        def raw_decode(self, s, idx=0):
            if "[" * 50 in s[idx:]:
                raise RecursionError
            return super().raw_decode(s, idx)

    monkeypatch.setattr(filetext.json, "JSONDecoder", Shallow)
    monkeypatch.setattr(filetext.json, "loads", lambda text: Shallow().decode(text))
    made = Made()
    deep = "[" * 60 + "]" * 60
    lines = [f'{{"id": {i}, "phone": "{made.phone()}", "x": {deep}}}' for i in range(30)]
    put(tmp_path, "events.jsonl", "\n".join(lines))
    out = scan(tmp_path, made)
    assert "30 lines could not be read as JSON: read as text" in notes(out, "events")
    assert "PHONE" in {k for c in tables(out)["events"] for k in kinds(out, "events", c)}


def test_a_fault_in_the_reader_is_said_and_the_others_are_read(tmp_path, monkeypatch):
    made = Made()
    put(tmp_path, "a.csv", text(made.people(30)))
    put(tmp_path, "b.csv", text(made.people(30)))
    grid = files.Source._grid

    def fail(self, t, *a):
        if t.name == "a":
            raise KeyError(made.phone())  # the text of an unknown fault may hold a value
        return grid(self, t, *a)

    monkeypatch.setattr(files.Source, "_grid", fail)
    out = scan(tmp_path, made)
    assert list(tables(out)) == ["b"] and out["inventory"]["files"]["not_opened"][0]["file"] == "a.csv"
    assert outcome(out, "DB-SEC-004") != "Passed" and any("a.csv" in e for e in out["errors"])


def test_more_columns_than_any_sheet_has(tmp_path):
    made = Made()
    rows = [["x"] * 20_000 + [made.phone()] for _ in range(3)]
    put(tmp_path, "wide.csv", text(rows))
    out = scan(tmp_path, made)
    assert "PHONE" in kinds(out, "wide", "more_cells") and "20,001 columns" in notes(out, "wide")


def test_names_that_we_use_ourselves(tmp_path):
    made = Made()
    top = [[f"Statement for {made.name()}, mobile {made.phone()}"], []]
    rows = [["Date", "above_the_table", "more_cells", "_more"], *([made.day(), "a", "b", "c"] for _ in range(20))]
    rows[5].append(made.phone())
    put(tmp_path, "statement.csv", text([*top, *rows]))
    out = scan(tmp_path, made)
    assert (
        tables(out)["statement"][:3] == ["Date", "above_the_table", "more_cells"] and len(tables(out)["statement"]) == 6
    )
    assert sum("PHONE" in kinds(out, "statement", c) for c in tables(out)["statement"]) == 2


# ---------------------------------------------------------------- memory
def test_one_text_in_millions_of_cells(tmp_path, monkeypatch):
    """A few bytes in a cell point at a text of 60,000 signs: the file is small, unpacked it is small as well."""
    monkeypatch.setattr(files, "ALL_BYTES", 20_000_000)
    row = "<row>" + '<c t="s"><v>0</v></c>' * 40 + "</row>"
    shared = f"<sst {MAIN}><si><t>{'long text ' * 6000}</t></si></sst>"
    put(
        tmp_path,
        "a.xlsx",
        raw_xlsx({"A": "<sheetData>" + row * 3000 + "</sheetData>"}, {"xl/sharedStrings.xml": shared}),
    )
    source = files.Source(tmp_path, lambda m: None, threading.Event(), 60)
    try:
        assert source._bytes() < 2 * files.ALL_BYTES + files.BATCH and "limit of memory" in source.errors[0]
    finally:
        source.close()


def test_a_row_larger_than_a_sheet_can_have(tmp_path, monkeypatch):
    monkeypatch.setattr(xlsx_reader, "ROW", 1_000_000)
    row = "<row>" + f'<c t="inlineStr"><is><t>{"a" * 60_000}</t></is></c>' * 40 + "</row>"
    put(tmp_path, "a.xlsx", raw_xlsx({"A": f"<sheetData>{row}</sheetData>"}))
    out = scan(tmp_path)
    assert "too large" in out["inventory"]["files"]["not_opened"][0]["why"]


def test_the_last_table_may_fill_the_memory(tmp_path, monkeypatch):
    """Everything was read, so nothing is missing."""
    monkeypatch.setattr(files, "ALL_BYTES", 10_000)
    put(tmp_path, "items.csv", text([["Item", "Price"], *([f"Item {i}", str(i % 9)] for i in range(900))]))
    assert not scan(tmp_path)["errors"]
    put(tmp_path, "stock.csv", "Item,Price\nPen,5\nCap,6\n")
    assert "1 more table was not read: the limit of memory" in scan(tmp_path)["errors"][0]


def test_the_same_row_again_and_again(tmp_path):
    put(tmp_path, "a.csv", "Paid,Order,Status\n" * 40)
    put(tmp_path, "b.csv", "Name,Order,Status\n" + "Pen,Paid,Open\n" * 40)
    out = scan(tmp_path)
    assert tables(out) == {"a": ["column_1", "column_2", "column_3"], "b": ["Name", "Order", "Status"]}


# ---------------------------------------------------------------- JSON that is not written line by line
SHAPES = [
    '[{"a": 1, "b": "x,]["}, {"a": 22.5e3, "b": null}, {"a": -7, "b": "\\u0905\\\\\\" ]"}]',
    '{"count": 2, "data": [{"id": 9812, "n": true}, {"id": 34, "n": false}]}',
    "[123456789012, 987654321098, 5]",
    '{"a": 1}{"a": 2}\n\n{"a": 3}\n',
    "[]",
    "  [ [1, 2], [3, 4] ] ",
    '[{"a": 1}] [{"a": 2}]',
]
READ = [
    [{"a": 1, "b": "x,]["}, {"a": 22500.0, "b": None}, {"a": -7, "b": 'अ\\" ]'}],
    [{"id": 9812, "n": True}, {"id": 34, "n": False}],
    ["123456789012", "987654321098", "5"],
    [{"a": 1}, {"a": 2}, {"a": 3}],
    [],
    [[1, 2], [3, 4]],
    [{"a": 1}, {"a": 2}],
]


@pytest.mark.parametrize("shape, expected", list(zip(SHAPES, READ, strict=True)))
def test_wherever_a_piece_ends(shape, expected):
    """The file is read in pieces: a piece may end inside a number, a text or a sign."""
    for size in range(1, 40):
        assert _json_of(shape, HEAD=size + 60, CHUNK=size) == expected
        assert _json_of(" " * 60 + shape, HEAD=60, CHUNK=size) == expected


def test_an_export_in_one_single_line(tmp_path, monkeypatch):
    monkeypatch.setattr(filetext, "LONGEST", 5_000)
    monkeypatch.setattr(filetext, "HEAD", 3_000)
    made = Made()
    put(tmp_path, "people.json", json.dumps([{"name": made.name(), "phone": made.phone()} for _ in range(400)]))
    out = scan(tmp_path, made)
    assert read(out, "people")["rows"] == 400 and kinds(out, "people", "phone") == {"PHONE"} and not out["errors"]


def test_what_is_no_json_or_too_large_is_said_as_it_is(tmp_path, monkeypatch):
    for name, n in (("JSON_WHOLE", 30_000), ("HEAD", 10_000), ("CHUNK", 10_000)):
        monkeypatch.setattr(filetext, name, n)
    made = Made()
    put(tmp_path, "a.json", "{'name': 'x', // a note\n}")
    put(tmp_path, "b.json", json.dumps({"rows": {str(i): "x" * 20 for i in range(5000)}}))
    put(tmp_path, "c.json", '[{"phone": "' + made.phone() + '"}, {"phone": "' + made.phone() + '"}, {phone: 3}]')
    out = scan(tmp_path, made)
    said = {x["file"]: x["why"] for x in out["inventory"]["files"]["not_opened"]}
    assert "not valid JSON" in said["a.json"] and "one piece" in said["b.json"]
    assert "Only the first 2 rows of c were read" in str(out["errors"]), "what was read before the fault counts"


# ---------------------------------------------------------------- the limits say what is left
def _miss_the_top(monkeypatch):
    """The sample of a long table takes its last rows, never the ones at the top: no test may depend on chance."""
    monkeypatch.setattr("dpdp_guard.scanners.dialects.random_order", lambda _: '"_id" DESC')


def test_when_the_time_runs_out_nothing_that_was_seen_is_lost(tmp_path, monkeypatch):
    _miss_the_top(monkeypatch)
    made = Made()
    top = [[f"Statement for {made.name()}, mobile {made.phone()}"], []]
    rows = [["Date", "Narration", "Amount"], *([made.day(), f"Opening {i}", str(i)] for i in range(9000))]
    put(tmp_path, "statement.csv", text([*top, *rows]))
    tick, calls = files.Source._tick, []

    def late(self):
        calls.append(1)
        if len(calls) > 8:
            raise files._Late
        tick(self)

    monkeypatch.setattr(files.Source, "_tick", late)
    out = scan(tmp_path, made)
    assert 0 < read(out, "statement")["rows"] < 9000 and "Only the first" in out["errors"][0]
    assert "PHONE" in _beside(out)


def _beside(out) -> str:
    """The types that were seen beside a table and that the sample of its rows missed."""
    return str(
        [s["evidence"]["categories"] for s in out["signals"] if "not in its rows" in s["evidence"].get("reason", "")]
    )


@pytest.mark.parametrize("n", [5, 3000])
def test_one_line_beside_a_short_or_a_long_table(tmp_path, n, monkeypatch):
    """The rows of a long table are read as a sample, which mostly misses the one line above it."""
    _miss_the_top(monkeypatch)
    made = Made()
    rows = [["Date", "Narration", "Amount"], *([made.day(), f"Opening {i}", str(i)] for i in range(n))]
    put(tmp_path, "statement.csv", text([[f"Statement for {made.name()}, mobile {made.phone()}"], [], *rows]))
    put(tmp_path, "duty.csv", text([["Date", made.phone(), "Total"], *([made.day(), "P", str(i)] for i in range(n))]))
    out = scan(tmp_path, made, max_values=100)
    seen = kinds(out, "statement", "above_the_table") | kinds(out, "duty", "column_2")
    assert "PHONE" in seen if n == 5 else _beside(out).count("PHONE") == 2
    assert outcome(out, "DB-SEC-001") != "Failed", "a phone number alone is no failure"


def test_only_the_rows_that_were_read_are_counted(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "ROWS", 50)
    rows = [
        ["Item", "Price", "Added On"],
        *([f"Item {i}", "5", "2026-01-02", "x"][: 3 + (i % 5 == 0)] for i in range(5000)),
    ]
    put(tmp_path, "items.csv", text(rows))
    out = scan(tmp_path)
    assert "first 50 of 5,000 rows" in notes(out, "items") and "10 lines have more" in notes(out, "items")


def test_a_folder_with_more_entries_than_a_scan_looks_at(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "ENTRIES", 10)
    for i in range(30):
        put(tmp_path, f"f{i:02}.csv", "Item,Price\nPen,5\nCap,6\n")
    out = scan(tmp_path)
    assert len(tables(out)) == 10 and any("up to 10 files" in e for e in out["errors"])
    assert outcome(out, "DB-SEC-001") == "Not Tested"


def test_a_folder_too_deep(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "DEEP", 2)
    put(tmp_path, "a/b/c/d.csv", "Item,Price\nPen,5\n")
    assert any("a/b/c" in e and "2 folders" in e for e in scan(tmp_path)["errors"])


# ---------------------------------------------------------------- beside the cells
def test_comments_in_a_workbook_whose_first_sheet_is_empty(tmp_path):
    from openpyxl.comments import Comment

    made = Made()

    def comment(wb):
        wb["People"]["B2"].comment = Comment(f"call {made.phone()}", "x")

    put(tmp_path, "a.xlsx", xlsx({"Cover": [], "People": [["Item", "Price"], ["Pen", 5], ["Cap", 6]]}, comment))
    put(
        tmp_path, "b.xlsx", xlsx({"Cover": []}, lambda wb: setattr(wb["Cover"]["B2"], "comment", Comment("hello", "x")))
    )
    out = scan(tmp_path, made)
    assert "1 comment" in notes(out, "People") and "a.xlsx" in why(out, "DB-SEC-001") + why(out, "DB-INV-003")
    assert "b.xlsx also holds 1 comment" in str(out["inventory"]["files"]["left_out"])


def test_letters_of_the_columns_of_a_very_wide_sheet(tmp_path):
    made = Made()

    def hide(wb):
        wb["Wide"].column_dimensions["SH"].hidden = True  # column 502

    rows = [["Name", *(f"Q{i}" for i in range(2, 621))], *([made.name(), *([4] * 619)] for _ in range(5))]
    put(tmp_path, "a.xlsx", xlsx({"Wide": rows}, hide))
    about = read(scan(tmp_path, made), "Wide")
    assert about["letters"]["Q500"] == "SF" and about["letters"]["columns_501_to_600"] == "SG to WB"
    assert "1 hidden column (Q502)" in " ".join(about["notes"])


def test_one_broken_sheet_of_two(tmp_path):
    """The other sheet is read, and the report does not say that the whole workbook is closed."""
    made = Made()
    good = "<sheetData>" + "".join(
        f'<row><c t="str"><v>{v}</v></c></row>' for v in ["Mobile", *(made.phone() for _ in range(20))]
    )
    book = raw_xlsx(
        {"Calls": good + "</sheetData>", "Bad": '<sheetData><row><c t="str"><v>x</w></c></row></sheetData>'}
    )
    put(tmp_path, "crm.xlsx", book)
    out = scan(tmp_path, made)
    assert kinds(out, "Calls", "Mobile") == {"PHONE"} and "crm.xlsx, sheet Bad, could not be opened" in out["errors"][0]


def test_macros_do_not_open_a_check(tmp_path):
    book = xlsx({"Stock": [["Item", "Price"], ["Pen", 5], ["Cap", 6]]})
    out = io.BytesIO(book)
    with zipfile.ZipFile(out, "a") as z:
        z.writestr("xl/vbaProject.bin", b"macro")
    put(tmp_path, "stock.xlsm", out.getvalue())
    whole, again = scan(tmp_path), scan(tmp_path, only="Stock")
    assert "Macros were not run" in notes(whole, "Stock") and "Macros" not in str(whole["unproven"]) + str(
        again["unproven"]
    )


def test_a_date_of_another_world(tmp_path):
    made = Made()
    dates = [
        '{"$date": {"$numberLong": "99999999999999999999"}}',
        '{"$date": 1767225600000}',
        '{"$date": "2026-01-01T00:00:00Z"}',
    ]
    put(
        tmp_path,
        "visits.jsonl",
        "\n".join(f'{{"phone": "{made.phone()}", "seenAt": {dates[i % 3]}}}' for i in range(30)),
    )
    out = scan(tmp_path, made)
    assert read(out, "visits")["rows"] == 30 and kinds(out, "visits", "phone") == {"PHONE"} and not out["errors"]


# ---------------------------------------------------------------- names only
def test_quick_mode_lists_every_column(tmp_path):
    made = Made()
    put(tmp_path, "list.csv", text([[made.name(), made.phone()] for _ in range(20)]))
    put(tmp_path, "customers.csv", text(made.people(20)))
    out = scan(tmp_path, made, max_values=0)
    assert tables(out)["list"] == ["column_1", "column_2"] and tables(out)["customers"][:2] == ["Name", "Mobile_No"]
    assert outcome(out, "DB-SEC-001") == "Not Tested"


def test_true_and_false_as_excel_writes_them_into_a_csv(tmp_path):
    made = Made()
    rows = [[made.name(), made.r.choice(["TRUE", "FALSE"]), str(i)] for i in range(30)]
    put(tmp_path, "members.csv", text([["Name", "Active", "Points"], *rows]))
    source = files.Source(tmp_path, lambda m: None, threading.Event(), 60)
    try:
        assert source.tables["members"].fields["Active"].sql_type == "BOOLEAN"
        assert {v for (v,) in source.keep.execute("SELECT DISTINCT Active FROM members")} == {"true", "false"}
        assert source.tables["members"].fields["Points"].sql_type == "INTEGER"
    finally:
        source.close()
