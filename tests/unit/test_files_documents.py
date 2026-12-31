"""PDF and Word files as a source: what is found and where, what is never called a problem, and what says "Not checked"."""

from __future__ import annotations

import io
import os
import sys
import time

import pytest
from document_helpers import locked_pdf, paragraph, part, pdf, table, word
from files_helpers import Made

from dpdp_guard import engine, places_files, result
from dpdp_guard.report import run_scan
from dpdp_guard.scanners import documents, files

NOTICE = """Privacy notice of Vidya Online Academy
We collect your name, e-mail address and phone number to enrol you in a course.
You may withdraw your consent at any time by writing to privacy@vidya.example.
You have the right to access, correct and erase your personal data; write to privacy@vidya.example.
You may complain to the Data Protection Board of India at https://dpb.example/complaint.
Our grievance officer answers within 30 days: grievance@vidya.example.
You may nominate another person to exercise your rights by writing to privacy@vidya.example."""


@pytest.fixture
def made():
    return Made(11)


def scan(*uploads, **more) -> dict:
    return files.scan_files(list(uploads), **more)


def report(*uploads) -> dict:
    r = run_scan(None, None, None, files=(list(uploads), "Uploaded files"))
    assert not r["errors"], r["errors"]
    return r


def outcome(out: dict, rule: str) -> str:
    return engine.evaluate({"database": out})["checks"][rule]["outcome"]


def entry(out: dict) -> dict:
    (one,) = out["inventory"]["files"]["read"]
    return one


# ---------------------------------------------------------------- what is found, and where
def test_a_list_in_a_pdf_gives_every_number_and_its_pages(made):
    rows = [f"{made.name()} {made.aadhaar()} joined in 2020" for _ in range(12)]
    out = scan(("staff.pdf", pdf("Staff list\n" + "\n".join(rows[:6]), "Notes", "\n".join(rows[6:]))))
    (column,) = out["inventory"]["tables"][0]["columns"]
    assert column["values"]["AADHAAR"]["exact"] == 12
    assert entry(out)["places"] == ["page 1", "page 3"] and entry(out)["kind"] == "PDF"
    assert outcome(out, "DB-SEC-001") == "Failed"
    assert not [v for v in made.values if v in str(out)]


def test_word_paragraphs_and_tables_say_where_they_are(made):
    out = scan(
        (
            "list.docx",
            word("Staff", "", f"PAN {made.pan()}", table(["Name", "Aadhaar"], [made.name(), made.aadhaar()]), "End"),
        )
    )
    assert entry(out)["places"] == ["paragraph 2", "table 1, row 2"] and entry(out)["kind"] == "Word"
    assert not [v for v in made.values if v in str(out)]


def test_headers_notes_comments_and_deleted_text_are_read(made):
    gone = f"<w:p><w:del><w:r><w:delText>{made.aadhaar()}</w:delText></w:r></w:del></w:p>"
    parts = {
        "word/header1.xml": part(paragraph(made.aadhaar()), "hdr"),
        "word/comments.xml": part(paragraph(made.pan()), "comments"),
        "word/footnotes.xml": part(paragraph(made.pan()), "footnotes"),
    }
    out = scan(("a.docx", word("Hello", gone, parts=parts)))
    assert set(entry(out)["places"]) == {"paragraph 2", "the header", "a comment", "a note"}


def test_a_text_box_is_read_once(made):
    box = paragraph(made.aadhaar())
    both = (
        '<w:p><w:r><mc:AlternateContent xmlns:mc="x"><mc:Choice><w:txbxContent>'
        f"{box}</w:txbxContent></mc:Choice><mc:Fallback><w:txbxContent>{box}</w:txbxContent></mc:Fallback>"
        "</mc:AlternateContent></w:r><w:r><w:t>Around it</w:t></w:r></w:p>"
    )
    out = scan(("a.docx", word(both)))
    assert out["inventory"]["tables"][0]["columns"][0]["values"]["AADHAAR"]["exact"] == 1


def test_the_answers_in_a_form_are_read_and_a_password_is_not(made):
    out = scan(("form.pdf", pdf("Admission form", fields={"PAN": made.pan(), "password": made.pan()})))
    assert entry(out)["rows"] == 2 and entry(out)["places"] == ["page 1"]


def test_one_single_number_is_a_question(made):
    for name, data in (
        ("letter.pdf", pdf("Dear Sir", f"My Aadhaar number is {made.aadhaar()}")),
        ("letter.docx", word("Dear Sir", f"My Aadhaar number is {made.aadhaar()}")),
    ):
        assert outcome(scan((name, data)), "DB-SEC-001") == "Needs Review"


def test_a_document_is_no_log_and_has_no_date_to_delete(made):
    rows = [f"{made.name()} {made.aadhaar()}" for _ in range(5)]
    for name in ("error log.pdf", "staff.pdf"):
        out = scan((name, pdf("\n".join(rows))))
        for rule in ("DB-SEC-003", "DB-RET-001"):
            assert outcome(out, rule) == "Not Applicable"
    mixed = scan(("staff.pdf", pdf("\n".join(rows))), ("cities.csv", b"city,state\nPune,MH\nSurat,GJ\n"))
    assert outcome(mixed, "DB-SEC-003") in ("Not Tested", "Not Applicable", "Passed")
    about = {s["evidence"]["table"] for s in mixed["signals"] if s["rule_id"] in files.NOT_FOR_DOCUMENTS}
    assert about <= {"cities"}


def test_the_result_names_the_place_as_a_person_says_it(made):
    rows = [f"{made.name()} {made.aadhaar()}" for _ in range(12)]
    r = report(("staff.docx", word("Staff list", *rows)))
    (one,) = [x for x in result.rows(r) if x["rule"] == "DB-SEC-001"]
    assert one["where"] == "staff.docx: paragraphs 2, 3, 4 and 9 more"
    assert one["title"] == "12 lines contain Aadhaar numbers" and one["result"] == "fix"
    assert not [v for v in made.values if v in str(r)]


@pytest.mark.parametrize(
    "places, said",
    [
        ([], ""),
        (["page 3"], "page 3"),
        (["page 1", "page 2"], "pages 1 and 2"),
        (["page 1", "page 2", "page 4", "page 5"], "pages 1, 2, 4 and 5"),
        ([f"paragraph {n}" for n in range(1, 9)], "paragraphs 1, 2, 3 and 5 more"),
        (["table 1, row 2", "page 4"], "table 1, row 2 and 1 more place"),
    ],
)
def test_the_words_for_places(places, said):
    assert places_files.inside(places) == said


# ---------------------------------------------------------------- a privacy notice
RULES = ("WEB-NOT-002", "WEB-NOT-003", "WEB-NOT-004", "WEB-NOT-005", "WEB-DPO-001", "WEB-GRV-001", "WEB-DPR-004")


def on_a_website(text: str) -> dict:
    from dpdp_guard.scanners import website_rules

    url = "https://vidya.example/privacy"
    page = {"url": url, "path": "/privacy", "ok": True, "text": text, "kind": "notice", "forms": [], "links": []}
    doc = {"url": url, "kind": "linked", "inspected": True, "text": text, "lang": "en"}
    seen = {"start": {"ok": True, "url": url}, "pages": [page], "notice_docs": [doc]}
    rules = website_rules.evaluate(seen | {"scope": {}, "banner": {}, "journeys": {}})["rules"]
    return {rid: rules[rid]["summary"]["outcome"] for rid in RULES}


@pytest.mark.parametrize("leave_out", [None, *range(1, 7)])
def test_a_notice_gives_the_same_results_as_on_a_website(leave_out):
    text = "\n".join(x for n, x in enumerate(NOTICE.splitlines()) if n != leave_out)
    for name, data in (("a.pdf", pdf(text)), ("a.docx", word(*text.splitlines()))):
        rules = scan((name, data))["notice"]["website"]["rules"]
        said, site = {rid: rules[rid]["summary"]["outcome"] for rid in RULES}, on_a_website(text)
        # a contact must be published (section 8(9)), and a file does not show that
        assert site.pop("WEB-DPO-001") in ("Passed", said["WEB-DPO-001"]) and said.pop("WEB-DPO-001") != "Passed"
        assert said == site


def test_only_the_checks_of_a_notice_are_asked():
    r = report(("notice.pdf", pdf(NOTICE)))
    asked = {rid for rid in r["checks"] if rid.startswith("WEB-")}
    assert asked and asked <= set(documents.NOTICE_RULES)
    assert not [x for x in result.rows(r) if x["rule"].startswith("DB-")]
    assert "this site" not in str(result.checks(r))


def test_each_notice_is_judged_alone():
    short = (
        "\n".join(NOTICE.splitlines()[:3])
        + "\nWe keep it for three years after the course and then we erase all of it."
    )
    r = report(("good.pdf", pdf(NOTICE)), ("short.pdf", pdf(short)))
    where = {x["where"] for x in result.rows(r) if x["rule"] == "WEB-GRV-001"}
    assert where == {"short.pdf"}


@pytest.mark.parametrize(
    "stem, first, is_one",
    [
        ("a", "Privacy Policy", True),
        ("a", "Vidya Online Academy: Privacy Notice, version 3", True),
        ("privacy-policy_2026", "Vidya Online Academy", True),
        ("a", "गोपनीयता नीति", True),
        ("a", "I have read the privacy policy", False),
        ("a", "Terms of use. See our privacy policy", False),
        ("privacy screen order", "Purchase order for ten screens", False),
        ("a", "Minutes of the meeting", False),
    ],
)
def test_what_is_a_notice(stem, first, is_one):
    assert documents.is_notice(stem, [first, "x" * 250]) is is_one
    assert not documents.is_notice(stem, [first])  # a page with a heading only


def test_a_notice_that_also_holds_a_list_gets_both(made):
    rows = [f"{made.name()} {made.aadhaar()}" for _ in range(12)]
    r = report(("notice.pdf", pdf(NOTICE, "\n".join(rows))))
    assert r["checks"]["DB-SEC-001"]["outcome"] == "Failed" and r["checks"]["WEB-NOT-003"]["outcome"] == "Passed"


# ---------------------------------------------------------------- not checked, with the reason
def test_what_cannot_be_read_says_why_and_never_passes():
    cases = {
        "scan.pdf": (pdf("", "", picture_on=(1, 2)), documents.NO_TEXT),
        "locked.pdf": (locked_pdf("hello"), "it is protected with a password"),
        "broken.pdf": (b"%PDF-1.7 made up", "the file is broken"),
        "broken.docx": (b"PK\x03\x04 made up", "the file is broken"),
        "empty.docx": (word(""), documents.NO_TEXT),
        "other.docx": (word(body="<!DOCTYPE x [<!ENTITY a 'b'>]><x>&a;</x>"), "it is not a usual Word file"),
    }
    for name, (data, why) in cases.items():
        out = scan((name, data))
        assert out["inventory"]["files"]["not_opened"] == [{"file": name, "why": f"could not open: {why}"}], name
        checks = engine.evaluate({"database": out})["checks"]
        assert not [r for r, c in checks.items() if c["outcome"] in ("Passed", "Failed")], name


def test_what_was_left_out_is_said_and_nothing_passes():
    for name, data, said in (
        ("a.pdf", pdf("Hello all", "", picture_on=(2,)), "Page 2 has no text"),
        ("a.pdf", pdf("Hello all", picture_on=(1,)), "It holds pictures"),
        ("a.pdf", pdf("Hello all", attached=True), "It holds attached files"),
        ("a.docx", word("Hello all", parts={"word/media/image1.png": b"x"}), "It holds pictures"),
        ("a.docx", word("Hello all", parts={"word/embeddings/a.xlsx": b"x"}), "It holds other files"),
    ):
        out = scan((name, data))
        assert any(n.startswith(said) for n in entry(out)["notes"]), said
        assert outcome(out, "DB-SEC-001") == "Not Tested", said
    assert outcome(scan(("a.pdf", pdf("Hello all"))), "DB-SEC-001") == "Passed"


def test_the_limits_are_said(monkeypatch):
    monkeypatch.setattr(documents, "PAGES", 2)
    told = documents.pdf(pdf("one", "two", "three"))
    assert len(told["lines"]) == 2 and told["missed"] == ["Only the first 2 of 3 pages were read"]
    monkeypatch.setattr(documents, "CHARS", 5)
    told = documents.word(word("one", "two", "three"))
    assert len(told["lines"]) == 2 and told["missed"] == ["Only the first 5 characters were read"]
    monkeypatch.setattr(documents, "FILE_BYTES", 10)
    (shut,) = scan(("a.pdf", pdf("one")))["inventory"]["files"]["not_opened"]
    assert "larger than" in shut["why"]


def test_a_word_file_that_unpacks_to_too_much_is_not_read(monkeypatch):
    monkeypatch.setattr(documents._Word, "most", 10_000)
    assert documents.word(word("a " * 50_000)) == {"why": "it is too large when unpacked"}


SLEEPS = ["-c", "import time; time.sleep(60)"]
HUNGRY = [
    "-c",
    "from dpdp_guard.scanners import documents as d\n"
    "d._limit_memory(400_000_000)\n"
    "d.pdf = lambda data: {'lines': [['page 1', str(len(bytearray(900_000_000)))]], 'missed': [], 'notes': []}\n"
    "d._limit_memory = lambda: None\n"
    "d.main()",
]


def test_a_reader_that_hangs_or_dies_never_stops_the_scan(monkeypatch):
    good = ("cities.csv", b"city,state\nPune,MH\nSurat,GJ\n")
    monkeypatch.setattr(documents, "SECONDS", 0.5)
    for worker, why in ((SLEEPS, documents.SLOW), (["-c", "import os; os._exit(3)"], documents.FAILED)):
        monkeypatch.setattr(documents, "WORKER", worker)
        began = time.monotonic()
        out = scan(("a.pdf", pdf("Hello")), good)
        assert time.monotonic() - began < 20 and entry(out)["file"] == "cities.csv"
        assert out["inventory"]["files"]["not_opened"][0]["why"].endswith(why)


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS has no limit of memory for one process")
def test_a_reader_that_needs_too_much_memory_is_refused(monkeypatch):
    monkeypatch.setattr(documents, "WORKER", HUNGRY)
    (shut,) = scan(("a.pdf", pdf("Hello")))["inventory"]["files"]["not_opened"]
    assert shut["why"].endswith(documents.HEAVY)


def test_the_reader_gets_no_secret_and_leaves_no_file(monkeypatch, tmp_path):
    monkeypatch.setenv("DPDP_SECRET_KEY", "made-up")
    monkeypatch.setenv("SMTP_PASSWORD", "made-up")
    assert "made-up" not in documents._environment().values()
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setenv("TEMP", str(tmp_path))
    scan(("a.pdf", pdf("Hello all")), ("b.docx", word("Hello all")))
    assert os.listdir(tmp_path) == []


def test_a_scan_that_is_stopped_ends_the_reader(monkeypatch):
    import threading

    stop = threading.Event()
    monkeypatch.setattr(documents, "WORKER", SLEEPS)
    threading.Timer(0.5, stop.set).start()
    began = time.monotonic()
    out = scan(("a.pdf", pdf("Hello")), stop=stop)
    assert time.monotonic() - began < 15 and "stopped" in out["errors"][0]


def test_old_word_files_and_presentations_are_only_counted():
    out = scan(
        ("a.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(600)), ("b.ppt", b"made up"), ("c.eml", b"made up")
    )
    assert {x["kind"] for x in out["inventory"]["files"]["not_read"]} == {
        "Old Word files (.doc) and other texts",
        "Presentations",
        "E-mails",
    }


# ---------------------------------------------------------------- look-alikes
def lookalikes() -> list[tuple[str, str]]:
    """Papers of an office without personal data in the sense of the checks: their numbers only look like some."""
    out = []
    for n in range(8):
        out.append(
            (
                f"invoice {n}",
                f"Tax invoice INV-2026-{1100 + n}\nVidya Online Academy Private Limited\nGSTIN 27AABCV{4321 + n}K1Z{n}\n"
                f"HSN 99{8313 + n}\nAmount 1,2{n},400.00\nTotal 1,4{n},232.00\nTransaction no. 40{n}829176540{n}11\nDue in 30 days",
            )
        )
    for n in range(8):
        rows = "\n".join(
            f"Order {70000 + 13 * i + n} batch {202600000000 + 7919 * i + n} quantity {i + 1}" for i in range(12)
        )
        out.append((f"orders {n}", f"Order list\n{rows}"))
    for n in range(8):
        rows = "\n".join(
            f"Parcel EE{123456780 + 97 * i + n}IN reference {998877665500 + 31 * i + n}" for i in range(12)
        )
        out.append((f"tracking {n}", f"Tracking numbers of the week\n{rows}"))
    for n in range(8):
        rows = "\n".join(
            f"District {i + 1} {412345 + 997 * i + n} {512345 + 797 * i} {0.5 + i / 100:.2f}" for i in range(15)
        )
        out.append((f"statistics {n}", f"Learners by district 2021 2026\n{rows}"))
    for n in range(8):
        rows = "\n".join(f"Branch {i + 1} IFSC HDFC0{100000 + i + n:06} MICR {400240000 + i + n}" for i in range(10))
        out.append((f"bank formats {n}", f"Codes of the branches\n{rows}\nFormat of an account number: 9 to 18 digits"))
    for n in range(8):
        rows = "\n".join(
            f"Office {c} 1800 {200 + i + n} {3000 + 7 * i}" for i, c in enumerate("Pune Kochi Surat Indore".split())
        )
        out.append((f"numbers of companies {n}", f"Free numbers of our partner companies\n{rows}"))
    for n in range(8):
        out.append(
            (
                f"form {n}",
                f"Admission form {n}\nName ______\nAadhaar number (last four digits only) XXXX XXXX ____\nPAN: AAAAA0000A (example)\n"
                "Date of birth DD/MM/YYYY\nPhone 00000 00000\nCard number 0000 0000 0000 0000\nSignature",
            )
        )
    return out


def test_there_are_enough_lookalikes():
    assert len(lookalikes()) >= 50


@pytest.mark.parametrize("kind", ["pdf", "word"])
def test_no_lookalike_is_ever_called_a_problem(kind):
    papers = lookalikes()
    uploads = [
        (f"{name}.{'pdf' if kind == 'pdf' else 'docx'}", pdf(text) if kind == "pdf" else word(*text.splitlines()))
        for name, text in papers
    ]
    out = scan(*uploads)
    assert out["stats"]["files"]["read"] == len(papers) and not out["errors"]
    wrong = [
        (s["rule_id"], s["evidence"].get("in_file"), s["evidence"].get("snippet"))
        for s in out["signals"]
        if s.get("confidence") == "Confirmed" and s["rule_id"] != "DB-INV-001"
    ]
    assert not wrong
    assert "notice" not in out


def test_the_page_of_an_issue_speaks_about_a_document(made):
    rows = [f"{made.name()} {made.aadhaar()}" for _ in range(12)]
    r = report(("staff.pdf", pdf("\n".join(rows))), ("letter.pdf", pdf("Hello", f"My number is {made.aadhaar()}")))
    seen = [result.issue(r, x["no"]) for x in result.rows(r) if x["rule"] == "DB-SEC-001"]
    assert len(seen) == 2
    for i in seen:
        said = f"{i['ways']} {i['sure']} {i['ask']}"
        assert "column" not in said and " rows " not in said and "lines we read" in said


def test_a_notice_in_a_file_is_no_link():
    from dpdp_guard.report import env

    r = report(("notice.pdf", pdf("\n".join(NOTICE.splitlines()[:4]))))
    i = result.issue(r, next(x["no"] for x in result.rows(r) if x["rule"] == "WEB-GRV-001"))
    page = env.get_template("_issue_parts.html").module.saw(i)
    assert "Seen on notice.pdf" in page and 'href="notice.pdf"' not in page


# ---------------------------------------------------------------- what a viewer does not show at once is in the file too
def loose(made, comment: str = "", field: str = "") -> bytes:
    """A PDF with a comment on its page, or with the field of a form that stands on no page."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, TextStringObject

    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf("Admission form\nThank you\nThe office"))))
    entry_ = lambda **k: DictionaryObject({NameObject("/" + a): b for a, b in k.items()})
    if comment:
        note = entry_(Type=NameObject("/Annot"), Subtype=NameObject("/Text"), Contents=TextStringObject(comment))
        w.pages[0][NameObject("/Annots")] = ArrayObject([w._add_object(note)])
    if field:
        one = entry_(FT=NameObject("/Tx"), T=TextStringObject("aadhaar_number"), V=TextStringObject(field))
        w._root_object[NameObject("/AcroForm")] = entry_(Fields=ArrayObject([w._add_object(one)]))
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


@pytest.mark.parametrize("where", ["comment", "field"])
def test_a_number_in_a_comment_or_in_a_loose_field_never_passes(made, where):
    out = scan(("form.pdf", loose(made, **{where: made.aadhaar()})))
    assert outcome(out, "DB-SEC-001") == "Needs Review"


def test_a_file_that_only_forbids_changes_is_read(made):
    from pypdf import PdfReader, PdfWriter

    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf("\n".join(f"Aadhaar {made.aadhaar()}" for _ in range(8))))))
    w.encrypt("", "owner", algorithm="RC4-128")
    data = io.BytesIO()
    w.write(data)
    assert outcome(scan(("list.pdf", data.getvalue())), "DB-SEC-001") == "Failed"


def test_packages_of_a_person_without_admin_rights_are_found(monkeypatch):
    monkeypatch.setenv("APPDATA", "made-up")
    monkeypatch.setenv("DPDP_SECRET_KEY", "made-up")
    env = documents._environment()
    assert env["APPDATA"] == "made-up" and "DPDP_SECRET_KEY" not in env
