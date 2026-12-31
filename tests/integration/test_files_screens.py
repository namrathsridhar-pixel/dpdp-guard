"""The result of a files scan on the existing screens: what was read and what was not, in simple words, one place with
its file and sheet, a second look at one file, and never a real value or a claim that the scan cannot make."""

import csv
import html
import io
import json
import logging
import re
import zipfile

import pytest
from files_helpers import Made, put, text, xlsx, zipped
from test_files_source import key_of, local, scan_of, send  # noqa: F401  (the fixture of the source tests)

from dpdp_guard.report import UI_COPY
from dpdp_guard.scanners import xlsx_reader

WORDS = UI_COPY.get("files") or {}
EXPORTS = ("/findings.csv", "/report.json", "/report.sarif", "/report.pdf", "/pack.zip", "/plan.csv", "/columns.csv")
# what nobody may read while a file was not read
CLAIMS = re.compile(
    r"no personal data|no table about a person|no problem found in|nothing personal|compliant|certified", re.I
)


@pytest.fixture
def made():
    return Made(23)


@pytest.fixture
def folder(tmp_path, made):
    """Customers that are read; a workbook with a hidden sheet; a workbook with a password; kinds that are not read."""
    root = tmp_path / "exports"
    put(root, "customers.csv", text(made.people(60)))

    def hide(wb):
        wb["Old staff"].sheet_state = "hidden"

    staff = [["Name", "PAN"], *([made.name(), made.pan()] for _ in range(30))]
    old = [["Employee", "Aadhaar No."], *([made.name(), made.aadhaar()] for _ in range(30))]
    put(root, "hr/staff.xlsx", xlsx({"Staff": staff, "Old staff": old}, hide))
    put(
        root,
        "hr/locked.xlsx",
        b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 1600 + "EncryptedPackage".encode("utf-16-le"),
    )
    for n in range(3):
        put(root, f"scans/letter{n}.pdf", b"%PDF-1.7 made up")
    put(root, "scans/photo.png", b"\x89PNG\r\n made up")
    put(root, "empty.csv", b"")
    return root


@pytest.fixture
def result(local):  # noqa: F811
    """The folder as a saved source, scanned once: (client, storage, scan row)."""
    c, _, storage = local
    return c, storage, scan_of(storage, send(c, files_from="folder", folder=key_of(c), scan_type="org"))


def seen(page: str) -> str:
    """The words of a page as a person reads them."""
    page = re.sub(r"<(script|style|svg|head)\b.*?</\1>", " ", page, flags=re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).split())


def part(page: str, name: str) -> str:
    """The words of one part of the Overview, by its id."""
    m = re.search(rf'id="{name}".*?(?=id="(?:fl|sm|pl)-|<h3|$)', page, re.S)
    assert m, name
    return seen("<p " + m[0])


# the PDF needs a browser: without one, everything else is still looked at
WITH_AND_WITHOUT_PDF = pytest.mark.parametrize("pdf", [False, pytest.param(True, marks=pytest.mark.slow)])


def everywhere(c, sid, pdf=True) -> dict[str, str]:
    """Every page and every export of a scan, as text. pdf: also the PDF, and the package that holds it."""
    from pypdf import PdfReader

    out = {}

    def add(name, data):
        if name.endswith(".pdf"):
            out[name] = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages)
        elif name.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for n in z.namelist():
                    add(f"{name}/{n}", z.read(n))
        else:
            out[name] = html.unescape(data.decode("utf-8", "replace"))

    page = c.get(f"/scan/{sid}")
    add("page", page.content)
    for url in sorted(set(re.findall(rf'href="(/scan/{sid}/(?:place|finding)/[^"#]+)"', page.text))):
        r = c.get(html.unescape(url), follow_redirects=False)
        assert r.status_code == 200, url
        add(url, r.content)
    for url in ("/status", *(x for x in EXPORTS if pdf or x not in ("/report.pdf", "/pack.zip"))):
        r = c.get(f"/scan/{sid}{url}")
        assert r.status_code == 200, (url, r.text[:200])
        add(url, r.content)
    for url in ("/", "/history", "/history.csv", "/history?view=gaps", "/sources"):
        add(url, c.get(url).content)
    return out


# ---------------------------------------------------------------- the Overview
def test_the_overview_says_what_was_read_and_what_was_not(result):
    c, _, row = result
    page = c.get(f"/scan/{row['id']}").text
    assert WORDS["heading"] in seen(page)
    read = part(page, "fl-read")
    assert "customers.csv" in read and "hr/staff.xlsx" in read and "60 rows" in read
    assert "2 sheets" in read and WORDS["hidden"] in read
    closed = part(page, "fl-closed")
    assert "hr/locked.xlsx" in closed and "password" in closed and WORDS["reasons"][xlsx_reader.PASSWORD] in closed
    kinds = part(page, "fl-kinds")
    assert re.search(r"PDF documents\W+3 files", kinds) and re.search(r"Photos and pictures\W+1 file\b", kinds)
    assert "1 empty file" in seen(page) and WORDS["not_proof"].split("{")[0] in seen(page)
    assert page.count('class="pl-row" data-s=') >= 3  # the places are listed as for a database


def test_the_words_of_the_overview_come_from_one_file(result, monkeypatch):
    c, _, row = result
    for key in ("heading", "read", "closed", "kinds"):
        monkeypatch.setitem(WORDS, key, f"Changed {key}")
        assert f"Changed {key}" in c.get(f"/scan/{row['id']}").text


def test_a_folder_that_was_read_completely_says_so(local, made):  # noqa: F811
    c, _, storage = local
    row = scan_of(storage, send(c, [("customers.csv", text(made.people(40)).encode())]))
    page = c.get(f"/scan/{row['id']}").text
    assert WORDS["all_read"] in seen(page) and 'id="fl-closed"' not in page and 'id="fl-kinds"' not in page


def test_a_database_result_has_no_files_part(tmp_path):
    from dpdp_guard import report, scenarios

    r = report.run_scan(db_url=f"sqlite:///{scenarios.write_database(tmp_path / 'p.db', 'positive')}")
    page = report.render_html(r, "s1")
    assert "fl-read" not in page and WORDS["heading"] not in page and "What this database knows about a person" in page


def test_what_was_not_read_is_said_once(result):
    """The same files keep several questions open: they are named beside the files, not again beside every question."""
    c, _, row = result
    page = c.get(f"/scan/{row['id']}").text
    assert WORDS["unseen"] in seen(page) and "hr/locked.xlsx" in part(page, "fl-closed")
    open_ = part(page, "sm-unseen")
    assert "parental-consent record" in open_ and "were not read" not in open_ and "locked.xlsx" not in open_


def test_an_upload_is_never_told_to_rescan(local, made):  # noqa: F811
    """The files are gone after the scan. An area that they could not show stays open, with words that fit."""
    c, _, storage = local
    row = scan_of(storage, send(c, [("customers.csv", text(made.people(20)).encode()), ("a.pdf", b"%PDF-1.7 made up")]))
    page = seen(c.get(f"/scan/{row['id']}").text)
    assert WORDS["not_proof"] in page and "PDF documents 1 file" in page and WORDS["closed_note"] not in page
    assert "Rescan" not in page


def test_every_reason_of_the_scanner_has_words():
    """Whoever adds a reason to the scanner also says what a person can do about it."""
    from dpdp_guard.scanners import files

    values = {v for m in (files, xlsx_reader) for k, v in vars(m).items() if k.isupper() and isinstance(v, str)}
    said = {v for v in values if re.match(r"it (is|was|holds) |the file is |this account ", v)}
    said.add(files._reason(MemoryError()))
    assert len(said) >= 10 and said <= set(WORDS["reasons"]), said - set(WORDS["reasons"])
    from dpdp_guard import places_files

    fault = places_files._reason("could not open: " + files._reason(KeyError("made up")))
    assert fault["why"] == WORDS["reader_failed"] and "KeyError" not in str(fault)  # a fault of ours helps nobody


def test_schema_only_says_that_no_value_was_read(local, folder):  # noqa: F811
    c, _, storage = local
    row = scan_of(storage, send(c, files_from="folder", folder=key_of(c), scan_mode="quick", scan_type="org"))
    page = c.get(f"/scan/{row['id']}").text
    assert WORDS["names_only"] in seen(page) and WORDS["names_read"] in part(page, "fl-read")
    assert WORDS["all_read"] not in page


@WITH_AND_WITHOUT_PDF
def test_the_lists_and_the_pdf_name_the_files(result, pdf):
    """Nobody can open "files:///exports/Old_staff": every export says the file, the sheet and the column."""
    c, _, row = result
    said = everywhere(c, row["id"], pdf)
    said["page"] = seen(said["page"].partition("<main")[2].partition("</main>")[0])
    for name in ("/findings.csv", "/plan.csv", "/columns.csv", *(["/report.pdf"] if pdf else []), "page"):
        assert "customers.csv" in said[name] and "Aadhaar No." in said[name], name
        assert "files:///" not in said[name], (name, said[name].split("files:///")[1][:80])
        assert not re.search(r"\bdatabase\b", said[name], re.I), name
    assert "hr/staff.xlsx, sheet Old staff" in said["/findings.csv"]


def test_the_map_draws_the_files_by_their_names(local, folder, made):  # noqa: F811
    c, _, storage = local
    people = xlsx({"Sheet1": made.people(20), "The second list of people here": made.people(20)})
    put(folder, "hr/a file with a rather long name.xlsx", people)
    row = scan_of(storage, send(c, files_from="folder", folder=key_of(c), scan_type="org"))
    drawn = re.findall(r'<text x="[^"]+" y="[^"]+">([^<]+)</text>', c.get(f"/scan/{row['id']}").text)
    assert {"customers.csv", "staff.xlsx: Old staff", "staff.xlsx: Staff"} <= set(drawn), drawn
    assert "a file with a ra…: Sheet1" in drawn and "The second list of peopl…" in drawn, drawn
    assert max(map(len, drawn)) <= 25


def test_a_duty_uses_the_words_for_files(result):
    c, _, row = result
    page = c.get(f"/scan/{row['id']}/obligation/S1").text.partition("<main")[2].partition("</main>")[0]
    said, rule = seen(page), WORDS["rules"]["DB-SEC-001"]
    assert rule["title"] in said and rule["fix"] in said and rule["rationale"] in said
    assert "customers.csv: Aadhaar No." in said and not re.search(r"\b(?:database|TDE)\b", said, re.I)


def test_a_one_time_check_keeps_no_answers(local):  # noqa: F811
    c, _, storage = local
    things = text([["ref", "holder_code"], *([str(n), f"ZX-{n}-Q"] for n in range(30))])
    row = scan_of(storage, send(c, [("things.csv", things.encode())]))
    data = {"kind": "table", "table": "things", "answer": "not"}
    r = c.post(f"/scan/{row['id']}/columns/answer", data=data)
    assert r.status_code == 400 and r.json()["detail"] == WORDS["answers_once"]


@WITH_AND_WITHOUT_PDF
def test_a_name_never_runs_in_a_page_or_a_spreadsheet(local, folder, made, pdf):  # noqa: F811
    """Anyone can name a file that somebody else will scan: a name is only text, in every page and in every list."""
    c, _, storage = local
    rows = [["@Aadhaar No.", "-PAN"], *([made.aadhaar(), made.pan()] for _ in range(30))]
    sent = [("=HYPERLINK(1).csv", text(rows).encode()), ("<img src=x onerror=alert(1)>.csv", text(rows).encode())]
    row = scan_of(storage, send(c, sent))
    said, main = everywhere(c, row["id"], pdf), f"/scan/{row['id']}"
    for url in (main, "/", "/history", *(u for u in said if u.startswith(main))):
        assert "<img src=x" not in c.get(url).text, url
    assert "=HYPERLINK(1).csv" in said["page"]
    for name in ("/findings.csv", "/plan.csv", "/columns.csv"):
        cells = [x for line in csv.reader(io.StringIO(said[name].lstrip("\ufeff"))) for x in line]
        assert any("=HYPERLINK(1).csv" in x for x in cells), name
        assert not [x for x in cells if re.match(r"[=+@\t\r]|-\D", x)], name


def test_a_log_has_lines_and_no_columns(local, folder, made):  # noqa: F811
    c, _, storage = local
    put(folder, "app.log", "\n".join(f"2026-12-01 10:0{n % 6}:11 INFO otp sent to {made.phone()}" for n in range(80)))
    row = scan_of(storage, send(c, files_from="folder", folder=key_of(c), scan_type="org"))
    page = seen(c.get(f"/scan/{row['id']}").text)
    assert "logged_at" not in page and WORDS["line_time"] in page and "80 lines" in page
    place = seen(c.get(f"/scan/{row['id']}/place/app_log.line").text)
    assert "app.log" in place and "80 lines" in place and "more column" not in place and "logged_at" not in place


def test_many_files_make_a_short_list(local, made):  # noqa: F811
    c, _, storage = local
    files = [(f"part{n:03}.csv", text(made.people(3)).encode()) for n in range(120)]
    row = scan_of(storage, send(c, files))
    page = c.get(f"/scan/{row['id']}").text
    first = page[page.index('id="fl-read"') : page.index("<details", page.index('id="fl-read"'))]
    assert 5 <= first.count("part0") <= 10 and "part119.csv" in page


# ---------------------------------------------------------------- one place
def test_a_place_names_its_file_and_sheet(result):
    c, _, row = result
    places = {
        html.unescape(u)
        for u in re.findall(rf'href="(/scan/{row["id"]}/place/[^"]+)"', c.get(f"/scan/{row['id']}").text)
    }
    one = {u.rpartition("/")[2]: seen(c.get(u).text) for u in places}
    old = next(v for k, v in one.items() if k == "Old_staff.Aadhaar_No")
    assert "hr/staff.xlsx" in old and "Old staff" in old and WORDS["hidden_sheet"] in old
    assert any("customers.csv" in v for v in one.values())
    for says in one.values():
        assert "SELECT" not in says and "Primary key" not in says
        assert not re.search(r"\b(?:this|another) table\b", says), says


def test_no_screen_calls_the_files_a_database(result):
    c, _, row = result
    page = c.get(f"/scan/{row['id']}").text
    main = page[page.index("<main") : page.index("</main>")]
    pages = {"page": main} | {
        u: c.get(html.unescape(u)).text.partition("<main")[2].partition("</main>")[0]
        for u in set(re.findall(rf'href="(/scan/{row["id"]}/(?:place|finding)/[^"#]+)"', main))
    }
    for name, p in pages.items():
        said = [m[0] for m in re.finditer(r".{0,60}\bdatabase\b.{0,40}", seen(p), re.I)]
        assert not said, (name, said[:3])


# ---------------------------------------------------------------- what may not be said
@WITH_AND_WITHOUT_PDF
@pytest.mark.parametrize("left", ["pdf", "locked", "both"])
def test_nothing_is_called_clean_while_a_file_was_not_read(local, folder, left, pdf):  # noqa: F811
    """Only a list of cities is read: the rest of the folder is unknown, and every page and export must say so."""
    c, _, storage = local
    import shutil

    keep = {"pdf": ["scans"], "locked": ["hr/locked.xlsx"], "both": ["scans", "hr/locked.xlsx"]}[left]
    kept = {str(f.relative_to(folder)): f.read_bytes() for f in folder.rglob("*") if f.is_file()}
    shutil.rmtree(folder)
    for name, content in kept.items():
        if any(name.replace("\\", "/").startswith(k) for k in keep):
            put(folder, name, content)
    put(folder, "cities.csv", text([["city", "shops"], ["Pune", "3"], ["Kochi", "5"], ["Surat", "2"], ["Indore", "8"]]))
    row = scan_of(storage, send(c, files_from="folder", folder=key_of(c), scan_type="org"))
    checks = row["report"]["checks"]
    assert not any(x["outcome"] == "Passed" for r, x in checks.items() if r.startswith("DB-SEC")), checks
    for name, said in everywhere(c, row["id"], pdf).items():
        if name == "/":  # the start page says what each check asks for, not what this scan found
            continue
        for m in CLAIMS.finditer(said):
            near = said[max(0, m.start() - 80) : m.end() + 60]
            assert re.search(r"[Nn]othing here says|[Nn]ot|never", near), (name, near)
    assert WORDS["not_proof"].split("{")[0] in seen(c.get(f"/scan/{row['id']}").text)


def test_a_folder_where_nothing_could_be_read(local, folder):  # noqa: F811
    c, _, storage = local
    import shutil

    shutil.rmtree(folder)
    put(folder, "letter.pdf", b"%PDF-1.7 made up")
    row = scan_of(storage, send(c, files_from="folder", folder=key_of(c), scan_type="org"))
    assert row["status"] == "done" and row["report"]["meta"]["run_state"] == "failed" and row["score"] is None
    page = seen(c.get(f"/scan/{row['id']}").text)
    assert WORDS["read_none"] in page and "PDF documents" in page and not re.search(r"no personal data|No tables", page)


# ---------------------------------------------------------------- a second look
def look_again(c, sid, key):
    r = c.post(f"/scan/{sid}/place/check", data={"place": key}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return html.unescape(c.get(r.headers["location"]).text)


def test_one_file_can_be_checked_again(result, folder, made):
    c, storage, row = result
    key = "customers.Aadhaar_No"
    page = seen(c.get(f"/scan/{row['id']}/place/{key}").text)
    assert WORDS["check_button"] in page and "database" not in page.lower()
    assert "nothing changed" in look_again(c, row["id"], key)
    rows = text(made.people(60)).splitlines()
    masked = [re.sub(r"\b\d{8}(\d{4})\b", r"XXXXXXXX\1", line) for line in rows]
    put(folder, "customers.csv", "\r\n".join(masked))
    assert "was not found any more" in look_again(c, row["id"], key)
    assert WORDS["again_whole"] in seen(c.get(f"/scan/{row['id']}/place/{key}").text)
    assert storage.get_scan(row["id"])["report"] == row["report"]  # the scan itself is a record


def test_only_the_file_of_the_place_is_read_again(result, monkeypatch):
    from dpdp_guard.scanners import files

    c, _, row = result
    asked, real = [], files.scan_files

    def watched(*a, **k):
        asked.append((a, k))
        return real(*a, **k)

    monkeypatch.setattr(files, "scan_files", watched)
    look_again(c, row["id"], "customers.Aadhaar_No")
    ((_, k),) = asked
    assert k["only"] == "customers" and k["time_budget_s"] <= 60


@pytest.mark.parametrize("change", ["gone", "locked", "renamed"])
def test_a_file_that_cannot_be_judged_is_never_called_fixed(result, folder, change):
    c, _, row = result
    path = folder / "customers.csv"
    if change == "gone":
        path.unlink()
    elif change == "locked":
        path.write_bytes(b"\0\1\2\3" * 400)
    else:  # the same numbers under another name of the column
        path.write_text(path.read_text("utf-8").replace("Aadhaar No.", "UID Number"), "utf-8")
    page = seen(look_again(c, row["id"], "customers.Aadhaar_No"))
    assert "was not found any more" not in page
    says = WORDS["again"]
    expected = {"gone": says["gone"], "locked": says["closed"], "renamed": says["moved"]}[change].split("{")[0]
    assert expected in page and ("UID Number" in page) == (change == "renamed")


@pytest.mark.parametrize("change", ["fixed", "comment", "skipped cell", "sheet gone", "another file", "new sheet"])
def test_one_sheet_is_judged_by_itself(result, folder, made, change):
    """Fixed is said only when the same sheet was read to its end. A comment is not read, and a cell
    without a place is skipped: then the workbook is not known."""
    from openpyxl.comments import Comment

    c, _, row = result
    clean = [["Employee", "Aadhaar No."], *([made.name(), "XXXXXXXX1234"] for _ in range(30))]
    sheets = {"Staff": [["Name"], *([made.name()] for _ in range(30))]}
    if change == "another file":  # another file now has the name of the table
        put(folder, "Old_staff.csv", text(clean))
    elif change != "sheet gone":
        sheets["Old staff"] = clean
    if change == "new sheet":  # the same list under a new name: only the whole folder shows it
        sheets["Old staff 2"] = [["Employee", "Aadhaar No."], *([made.name(), made.aadhaar()] for _ in range(30))]

    def note(wb):
        if change == "comment":
            wb["Old staff"]["A1"].comment = Comment("made up", "made up")

    book = xlsx(sheets, note)
    if change == "skipped cell":
        with zipfile.ZipFile(io.BytesIO(book)) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        odd = f'<row r="99"><c r="1" t="str"><v>{made.aadhaar()}</v></c></row></sheetData>'.encode()
        parts["xl/worksheets/sheet2.xml"] = parts["xl/worksheets/sheet2.xml"].replace(b"</sheetData>", odd)
        book = zipped(parts)
    put(folder, "hr/staff.xlsx", book)
    page = seen(look_again(c, row["id"], "Old_staff.Aadhaar_No"))
    fixed = change in ("fixed", "new sheet")
    assert ("was not found any more" in page and WORDS["again_whole"] in page) == fixed
    if not fixed:
        assert WORDS["again"]["partly" if change in ("comment", "skipped cell") else "gone"] in page


def test_a_place_that_needs_the_whole_folder_says_so(result, folder):
    c, _, row = result
    for place in ("no such place", "customers"):
        r = c.post(f"/scan/{row['id']}/place/check", data={"place": place})
        assert r.status_code == 400 and r.json()["detail"] == WORDS["cannot_check_alone"]
        assert "database" not in r.json()["detail"]


def test_an_upload_has_no_second_look(local, made):  # noqa: F811
    c, _, storage = local
    row = scan_of(storage, send(c, [("customers.csv", text(made.people(40)).encode())]))
    key = "customers.Aadhaar_No"
    first = re.search(rf"/quick/{row['id']}/issue/\w+", c.get(f"/quick/{row['id']}").text)[0]
    page = seen(c.get(first).text)
    assert WORDS["check_button"] not in page and WORDS["upload_again"] in page
    assert c.post(f"/scan/{row['id']}/place/check", data={"place": key}).status_code == 400


def test_a_folder_that_left_the_list_has_no_second_look(result, monkeypatch):
    c, _, row = result
    monkeypatch.setenv("DPDP_FILE_FOLDERS", "")
    r = c.post(f"/scan/{row['id']}/place/check", data={"place": "customers.Aadhaar_No"})
    assert r.status_code == 409 and "not on the list" in r.json()["detail"]


# ---------------------------------------------------------------- no real value anywhere
@pytest.mark.slow
@pytest.mark.parametrize("how", ["folder", "upload"])
def test_no_value_in_any_page_export_log_or_the_app_database(local, folder, made, how, caplog):  # noqa: F811
    c, _, storage = local
    log = "\n".join(f"2026-12-01 10:0{n % 6}:11 INFO otp sent to {made.phone()} for {made.email()}" for n in range(80))
    put(folder, "app.log", log)
    put(folder, f"{made.name()} {made.phone()}.csv", text(made.people(20)))
    with caplog.at_level(logging.DEBUG):
        if how == "folder":
            form = {"files_from": "folder", "folder": key_of(c), "scan_type": "org"}
            row = scan_of(storage, send(c, **form, scan_mode="deep", confirm_deep="on"))
            look_again(c, row["id"], "customers.Aadhaar_No")
        else:
            files = [(str(f.relative_to(folder)), f.read_bytes()) for f in folder.rglob("*") if f.is_file()]
            row = scan_of(storage, send(c, files, scan_mode="deep", confirm_deep="on"))
        assert row["status"] == "done" and row["report"]["findings"], row["error"]
        texts = everywhere(c, row["id"])
    texts |= {
        "app database": "\n".join(storage.db().iterdump()),
        "log": caplog.text,
        "row": json.dumps(row, default=str),
    }
    raw = (folder.parent / "t.db").read_bytes()
    for v in sorted(made.values):
        assert v.encode() not in raw, "a value is in the file of the app database"
        for name, said in texts.items():
            assert v not in said, f"a value came out in {name}"
            if v.isdigit():
                assert v not in re.sub(r"(?<=\d)[ -](?=\d)", "", said), f"a value came out in {name}"
    for name, said in texts.items():
        assert str(folder.parent) not in said, f"a path came out in {name}"
