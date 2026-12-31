"""An older report of files: the checks have changed since. It keeps the numbers of its day, names what was not read, and
says for uploads that the files must be uploaded again, because they are not kept."""

import html
import re
import unicodedata

import pytest
from files_helpers import Made, put, text, xlsx
from test_files_screens import CLAIMS, seen
from test_files_source import key_of, local, scan_of, send  # noqa: F401  (the fixture of the source tests)

from dpdp_guard import dashboard, places_files, points
from dpdp_guard.report import UI_COPY

WORDS = UI_COPY["files"]
CITIES = text([["city", "shops"], ["Pune", "3"], ["Kochi", "5"], ["Surat", "2"], ["Indore", "8"]])
LOCKED = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 1600 + "EncryptedPackage".encode("utf-16-le")
PDF = b"%PDF-1.7 made up"
RUN_AGAIN = re.compile(r"rescan|scan (?:it |them |the whole folder )?again|run it again", re.I)


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "exports"
    put(root, "cities.csv", CITIES)
    return root


def scanned(local, folder, how, files):  # noqa: F811
    """These files, as a folder or as uploads: the row of the scan."""
    c, _, storage = local
    if how == "upload":
        return scan_of(storage, send(c, [(n, d.encode() if isinstance(d, str) else d) for n, d in files.items()]))
    for name, data in files.items():
        put(folder, name, data)
    return scan_of(storage, send(c, files_from="folder", folder=key_of(c), scan_type="org"))


def numbers(storage, row) -> dict:
    report = storage.get_scan(row["id"])["report"]
    h = dashboard.areas_and_issues(points.compute(report, report.get("assessment")))
    return {k: v for k, v in h.items() if k.startswith(("issues", "checks"))}


def made_older(storage, row) -> None:
    """The report as an earlier version of the checks wrote it."""
    report = storage.get_scan(row["id"])["report"]
    report["rulepack_version"] = "1.0.0"
    storage.update_scan(row["id"], report=report)


def verdict(page: str) -> str:
    """The words of the first card, where the number of issues stands."""
    return seen("<p " + re.search(r'class="card verdict.*?<style>', page, re.S)[0])


UNREAD = {"cities.csv": CITIES, "locked.xlsx": LOCKED, "a.pdf": PDF, "b.pdf": PDF}


@pytest.mark.parametrize("how", ["folder", "upload"])
def test_an_older_report_keeps_the_numbers_of_its_day(local, folder, how):  # noqa: F811
    _, _, storage = local
    row = scanned(local, folder, how, {**UNREAD, "customers.csv": text(Made(5).people(60))})
    before = numbers(storage, row)
    assert before["issues_total"] and before["checks_clear"] and before["checks_known"] > before["checks_clear"]
    made_older(storage, row)
    assert numbers(storage, row) == before


def test_no_issue_never_stands_alone_in_an_older_quick_check(local, folder):  # noqa: F811
    c, _, storage = local
    row = scanned(local, folder, "upload", UNREAD)
    made_older(storage, row)
    page = c.get(f"/quick/{row['id']}").text
    said = seen(page)
    assert "0 to fix 1 needs review" in said
    assert "made by an older version of the checks" in said and WORDS["older_upload"] in said
    assert "locked.xlsx" in said and "PDF documents (2 files)" in said and said.count(WORDS["not_proof"]) == 1
    assert "passed" not in said.partition("What was checked")[0]  # its checks were other ones
    for name in ("fl-read", "fl-closed", "fl-kinds"):
        assert page.count(f'id="{name}"') == 1, name


def test_no_issues_never_stands_alone_in_an_older_report(local, folder):  # noqa: F811
    c, _, storage = local
    row = scanned(local, folder, "folder", UNREAD)
    made_older(storage, row)
    page = c.get(f"/scan/{row['id']}").text
    card = verdict(page)
    assert "found when this was scanned" in card
    assert "locked.xlsx" in card and "PDF documents (2 files)" in card and WORDS["not_proof"] in card
    # the full list stands on the first tab, once
    first = page.partition('id="p-overview"')[2].partition('id="p-evidence"')[0]
    for name in ("fl-read", "fl-closed", "fl-kinds"):
        assert page.count(f'id="{name}"') == 1 and f'id="{name}"' in first, name
    # and where the number stands without the report around it
    start = c.get("/systems/new").text
    assert "3 files not read" in seen(start.partition('id="latest"')[2].partition("</table>")[0])
    explained = re.compile(r'Nothing here says "no personal data" while \d+ columns? (?:is|are) unanswered or unread\.')
    for name, said in everywhere_older(c, row["id"]).items():
        said = explained.sub("", said)
        assert not CLAIMS.search(re.sub(r"[^.]*(?:not certif|does not|is not proof)[^.]*\.", "", said)), name


def everywhere_older(c, sid) -> dict[str, str]:
    """The pages of an older report, as a person reads them. It has no places, so it has no list of columns either."""
    page = c.get(f"/scan/{sid}")
    out = {"page": seen(page.text)}
    for url in sorted(set(re.findall(rf'href="(/scan/{sid}/finding/[^"#]+)"', page.text))):
        r = c.get(html.unescape(url))  # a check without a page of its own leads back to the report
        assert r.status_code == 200, url
        out[url] = seen(r.text)
    out["status"] = c.get(f"/scan/{sid}/status").text
    out["start"] = seen(c.get("/systems/new").text.partition('id="latest"')[2].partition("</table>")[0])
    return out


@pytest.mark.slow
def test_the_pdf_of_an_older_report_names_them_too(local, folder):  # noqa: F811
    import io

    from pypdf import PdfReader

    c, _, storage = local
    row = scanned(local, folder, "upload", UNREAD)
    made_older(storage, row)
    pages = [p.extract_text() for p in PdfReader(io.BytesIO(c.get(f"/scan/{row['id']}/report.pdf").content)).pages]
    # some browsers write "fi" as one joined letter
    first, whole = (" ".join(unicodedata.normalize("NFKC", x).split()) for x in (pages[0], "\n".join(pages)))
    assert re.search(
        r"Not read: locked\.xlsx, PDF documents \W?2 files", first
    )  # the reader of the PDF drops a bracket
    assert whole.count(WORDS["heading"]) == 1
    assert "pload the files again" in whole and not RUN_AGAIN.search(whole)


@pytest.mark.parametrize("files", [UNREAD, {"cities.csv": CITIES, "customers.csv": text(Made(5).people(60))}])
def test_an_older_upload_says_upload_the_files_again(local, folder, files):  # noqa: F811
    c, _, storage = local
    row = scanned(local, folder, "upload", files)
    made_older(storage, row)
    said = seen(c.get(f"/quick/{row['id']}").text)
    assert "Upload the files again for a current result" in said and not RUN_AGAIN.search(said), RUN_AGAIN.search(said)


def test_a_folder_can_still_be_scanned_again(local, folder):  # noqa: F811
    c, _, storage = local
    row = scanned(local, folder, "folder", UNREAD)
    made_older(storage, row)
    page = seen(c.get(f"/scan/{row['id']}").text)
    assert "Scan again for a current result." in page and "pload the files again" not in page
    assert "Older scan: run it again" in seen(c.get("/systems/new").text)


def test_an_older_report_that_read_everything_says_so(local, folder):  # noqa: F811
    c, _, storage = local
    row = scanned(local, folder, "folder", {"cities.csv": CITIES})
    made_older(storage, row)
    page = c.get(f"/scan/{row['id']}").text
    assert WORDS["all_read"] in seen(page) and WORDS["not_proof"] not in seen(page)
    assert "not read" not in verdict(page).lower()


def test_an_older_report_where_nothing_was_read(local, folder):  # noqa: F811
    c, _, storage = local
    row = scanned(local, folder, "upload", {"a.pdf": PDF})
    made_older(storage, row)
    said = seen(c.get(f"/quick/{row['id']}").text)
    assert WORDS["read_none"] in said and "PDF documents 1 file" in said and "to fix" not in said


def test_a_long_list_of_unread_files_stays_short_in_the_first_card():
    closed = [{"file": f"f{n}.xlsx", "sheet": "", "why": "could not open: x"} for n in range(30)]
    report = {"inventory": {"database": {"files": {"read": [], "not_opened": closed, "not_read": []}}}}
    said = places_files.unread_names(report)
    assert "f0.xlsx" in said and "f29.xlsx" not in said and "22 more" in said


def test_an_older_report_of_a_file_speaks_of_files(local, folder):  # noqa: F811
    c, _, storage = local
    row = scanned(local, folder, "folder", {"customers.csv": text(Made(5).people(60))})
    made_older(storage, row)
    page = seen(c.get(f"/scan/{row['id']}").text)
    assert re.search(r"\d columns with personal data in 2 files\b", page)


def test_two_sheets_are_one_file_in_an_older_report(local, folder):  # noqa: F811
    c, _, storage = local
    made = Made(5)
    book = xlsx({"Staff": made.people(20), "Clients": made.people(30)})
    row = scanned(local, folder, "folder", {"hr.xlsx": book, "customers.csv": text(made.people(60))})
    made_older(storage, row)
    assert re.search(r"\d columns with personal data in \d files\b", seen(c.get(f"/scan/{row['id']}").text))


def test_other_scans_keep_their_words():
    """The words for uploads are for uploads only."""
    pts = {"reason": "Scan again for a current result.", "gate": {"reason": "Scan again for a current result."}}
    report = {"meta": {"db_label": "postgresql://h/db"}}
    places_files.upload_words(report, pts)
    assert pts["reason"] == pts["gate"]["reason"] == "Scan again for a current result."
