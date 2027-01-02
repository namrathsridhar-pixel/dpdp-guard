"""Own words on the pages (part B): what is saved, refused and shown on the questionnaire, the register, the readiness page and
in every export, for each role, and that a database of the version before keeps everything."""

import csv
import html as h
import io
import json
import random
import re
import sqlite3
import zipfile
from pathlib import Path

import pytest
from helpers import as_user, member, older, save_import

from bench.corpus import aadhaar
from dpdp_guard import ownwords, policy, register, topics

SAYS = "only the support team does this, sales does not"
BASIS = "contract with the customer"
HTML = '<script>alert("x")</script> only in "sales"'
FORMULA = '=HYPERLINK("http://x.example","open me")'
GONE = "Somebody changed this meanwhile"
NOTE = "The Act does not name this basis. Ask a lawyer which one fits."


@pytest.fixture
def people(env):
    """A browser for each role, and the storage. The first person who signs in is the Admin."""
    _, _, storage = env
    roles = ("admin", "compliance_manager", "engineering_manager", "viewer")
    who = {r: member(storage, r[:4], [] if r == "admin" else [r]) for r in roles}
    return {r: as_user(env, u["id"]) for r, u in who.items()}, storage


@pytest.fixture
def cm(people):
    return people[0]["compliance_manager"], people[1]


def text(page) -> str:
    return h.unescape(page.text)


def field(page, name, at=0) -> str:
    """The value of a text field as the page sends it back."""
    out = [
        h.unescape(a or b)
        for a, b in re.findall(
            rf'<textarea[^>]* name="{name}"[^>]*>(.*?)</textarea>|<input[^>]* name="{name}"[^>]*? value="([^"]*)"',
            page.text,
            re.S,
        )
    ]
    return out[at]


def scanned(storage, tmp_path, sid="s1"):
    """One finished scan of a source of the organisation."""
    from dpdp_guard.report import run_scan

    path = tmp_path / f"{sid}.db"
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE people(id INTEGER PRIMARY KEY, email TEXT)")
        c.executemany("INSERT INTO people VALUES(?,?)", [(i, f"p{i}@example.in") for i in range(20)])
    src = storage.save_source(None, "database", "Customers", "x", {"db_kind": "sqlite"}, "me")
    storage.create_scan(sid, "", "", "Customers", source_id=src, scan_type="org")
    storage.update_scan(sid, status="done", report=run_scan(db_url=f"sqlite:///{path}"))
    return sid


def everywhere(storage, tmp_path) -> bytes:
    """Every byte of the application's database and of the files beside it."""
    storage.db().commit()
    return b"".join(p.read_bytes() for p in Path(tmp_path).rglob("*") if p.is_file())


# ---------------------------------------------------------------- the questionnaire
# ---------------------------------------------------------------- the register
def entry(**more):
    return {
        "category": "EMAIL",
        "purpose": "Order updates",
        "basis": "other",
        "basis_note": BASIS,
        "retention": "3 years",
    } | more


def test_the_register_offers_other_and_shows_it_as_needs_review(cm):
    c, storage = cm
    page = c.get("/records/register/entries").text
    assert '<option value="other"' in page and "Other, please explain" in page and 'name="basis_note"' in page
    r = c.post("/register", data=entry(basis_note="n/a"))
    assert r.status_code == 200 and ownwords.EXPLAIN in r.text and not storage.register_rows()
    assert field(r, "purpose") == "Order updates" and "Not saved yet" in r.text
    assert c.post("/register", data=entry(), follow_redirects=False).status_code == 303
    (row,) = storage.register_rows()
    assert row["basis"] == "" and row["basis_note"] == BASIS
    page = text(c.get("/records/register/entries"))
    assert "Basis missing" not in page and "missing legal basis" not in page and "Needs review" in page
    assert f"“{BASIS}”" in page and NOTE in page and "0 of 1" in page  # not complete, and not missing


def test_did_you_mean_a_basis_of_the_act(cm):
    c, storage = cm
    r = c.post("/register", data=entry(basis_note="consent"))
    assert "Did you mean <b>Consent (s.6)</b>" in r.text and not storage.register_rows()
    c.post("/register", data=entry(basis_note="consent", take="Consent (s.6)"))
    (row,) = storage.register_rows()
    assert row["basis"] == "Consent (s.6)" and row["basis_note"] == ""


def test_a_basis_sent_by_hand_never_counts(cm):
    c, storage = cm
    r = c.post("/register", data=entry(basis="Fully compliant (s.99)"))
    assert "Choose a legal basis from the list" in r.text and not storage.register_rows()
    c.post("/register", data=entry())
    rid = storage.register_rows()[0]["id"]
    c.post("/register", data=entry(rid=rid, basis="Consent (s.6)"))
    assert storage.register_rows()[0]["basis_note"] == ""  # a fixed basis takes the text away
    assert BASIS in text(c.get("/records/register/entries"))  # and the history keeps it


def test_two_people_save_the_same_entry(people):
    who, storage = people
    a, b = who["compliance_manager"], who["engineering_manager"]
    a.post("/register", data=entry())
    rid, seen = storage.register_rows()[0]["id"], field(a.get("/records/register/entries"), "seen")
    b.post("/register", data=entry(rid=rid, purpose="Newsletters", seen=seen))
    r = a.post("/register", data=entry(rid=rid, purpose="Invoices", seen=seen))
    assert r.status_code == 409 and GONE in r.text and "Newsletters" in r.text and "Invoices" in r.text
    assert storage.register_rows()[0]["purpose"] == "Newsletters" and f"“{BASIS}”" in text(r)
    now = field(r, "seen")
    assert now != seen
    a.post("/register", data=entry(rid=rid, purpose="Invoices", seen=now))
    assert storage.register_rows()[0]["purpose"] == "Invoices"


def test_a_text_that_is_too_long_is_refused_and_never_cut(cm):
    c, storage = cm
    page = c.get("/records/register/entries").text
    assert "maxlength" not in page[page.index('id="p-new"') : page.index("</dialog>", page.index('id="p-new"'))]
    long = "many different words " * 20
    for name in ("purpose", "retention", "shared_with", "collected_at", "basis_note"):
        r = c.post("/register", data=entry(**{name: long}))
        assert "Please shorten your text" in r.text and field(r, name).strip() == long.strip(), name
    assert not storage.register_rows()


def test_export_and_import_keep_the_note(cm):
    c, storage = cm
    c.post("/register", data=entry())
    out = c.get("/register/export.csv").content
    head = next(csv.reader(io.StringIO(out.decode("utf-8-sig"))))
    assert head[2:4] == ["Legal basis", "Legal basis: note"]
    storage.register_delete(storage.register_rows()[0]["id"], "me")
    seen = c.post("/register/import", files={"file": ("r.csv", out)})
    assert BASIS in text(seen) and "Legal basis: note" in seen.text
    assert save_import(c, seen).status_code == 303
    (row,) = storage.register_rows()
    assert row["basis"] == "" and row["basis_note"] == BASIS


def test_an_old_file_without_the_note_still_imports(cm):
    c, storage = cm
    c.post("/register", data=entry())
    old = "Category,Purpose,Legal basis,Retention,Shared with,Where collected\nEmail,News,,2 years,,\nPhone,Codes,Consent (s.6),1 year,,\n"
    assert save_import(c, c.post("/register/import", files={"file": ("r.csv", old.encode())})).status_code == 303
    rows = {r["category"]: r for r in storage.register_rows()}
    assert rows["EMAIL"]["purpose"] == "News" and rows["EMAIL"]["basis_note"] == BASIS  # an empty cell changes nothing
    assert rows["PHONE"]["basis"] == "Consent (s.6)" and rows["PHONE"]["basis_note"] == ""


def test_an_import_does_not_overwrite_what_somebody_changed_meanwhile(people):
    who, storage = people
    a, b = who["compliance_manager"], who["engineering_manager"]
    a.post("/register", data=entry())
    file = b"Category,Purpose\nEmail,From the file\nPhone,Sign-in codes\n"
    seen = a.post("/register/import", files={"file": ("r.csv", file)})
    b.post("/register", data=entry(rid=storage.register_rows()[0]["id"], purpose="Newsletters"))
    r = save_import(a, seen)
    assert r.status_code == 409 and GONE in r.text
    assert [x["purpose"] for x in storage.register_rows()] == ["Newsletters"]  # all or nothing


def test_the_demo_gives_the_note_back_and_sees_a_changed_one(cm):
    c, storage = cm
    c.post("/register", data=entry())
    before = [{k: r[k] for k in storage.REGISTER_FIELDS} for r in storage.register_rows()]
    from helpers import older_demo

    from dpdp_guard import demo_data

    older_demo("register", "me", replace=True)
    assert next(r for r in storage.register_rows() if r["category"] == "EMAIL")["basis_note"] == ""
    demo_data.remove("me", what="register")
    assert [{k: r[k] for k in storage.REGISTER_FIELDS} for r in storage.register_rows()] == before

    older_demo("register", "me", replace=True)
    row = next(r for r in storage.register_rows() if r["category"] == "PHONE")
    storage.register_save({**row, "basis": "", "basis_note": BASIS}, "somebody", rid=row["id"])
    demo_data.remove("me", what="register")
    assert "PHONE" in {r["category"] for r in storage.register_rows()}  # changed by a person: it stays


# ---------------------------------------------------------------- readiness and the exports
def test_an_explained_answer_is_named_at_its_duty_and_never_counts_as_done(cm, people, tmp_path):
    c, storage = cm
    scanned(storage, tmp_path)
    admin = people[0]["admin"]
    number = lambda: re.findall(r'<div class="big">(\d+)</div>', admin.get("/prove").text)  # noqa: E731
    duty = next(q["ob"][0] for s in policy.STEPS for q in s["questions"] if q["id"] == "access")
    older("rights", **{"access": "No"})
    before = number()
    assert "Explained by you" not in admin.get(f"/prove/{duty}").text
    older("rights", **{"access": "other", "access_other": SAYS})
    page = text(admin.get(f"/prove/{duty}"))
    assert "Explained by you: needs review" in page and SAYS in page and number() == before


def test_every_export_marks_the_text(cm, people, tmp_path, env):
    c, storage = cm
    sid = scanned(storage, tmp_path)
    older("rights", **{"access": "other", "access_other": SAYS})
    c.post("/register", data=entry())
    admin = people[0]["admin"]
    table = list(csv.reader(io.StringIO(admin.get(f"/scan/{sid}/findings.csv").content.decode("utf-8-sig"))))
    lines = [r for r in table if SAYS in " ".join(r)]
    assert lines and all("Needs review" in r and re.search("Explained by you[^·]*" + SAYS, " ".join(r)) for r in lines)
    pack = zipfile.ZipFile(io.BytesIO(admin.get(f"/scan/{sid}/pack.zip").content))
    page = h.unescape(pack.read("report.html").decode())
    for said in (SAYS, BASIS):
        assert re.search(r"Explained by you[^<]*" + re.escape(said), page), said


@pytest.mark.slow
def test_the_pdf_of_a_scan_holds_no_answer_of_the_questionnaire(cm, people, tmp_path):
    import unicodedata

    from pypdf import PdfReader

    c, storage = cm
    sid = scanned(storage, tmp_path)
    older("rights", **{"access": "other", "access_other": SAYS})
    pdf = PdfReader(io.BytesIO(people[0]["admin"].get(f"/scan/{sid}/report.pdf").content))
    said = " ".join(unicodedata.normalize("NFKC", " ".join(p.extract_text() for p in pdf.pages)).split())
    assert "to fix" in said and "Explained by you" not in said and SAYS not in said


# ---------------------------------------------------------------- what must never be kept, and who may write
def new_fields():
    """(address, form, the field) for every place of part B that takes a text."""
    for t in topics.TOPICS:
        for f in t["fields"]:
            if f["kind"] in ("text", "doc", "url", "email", "phone"):
                yield f"/records/policies/{t['key']}", {}, f["id"]
            elif f["kind"] in ("way", "system"):
                yield f"/records/policies/{t['key']}", {f["id"]: "hand"} if f["kind"] == "way" else {}, f"{f['id']}-who"
    for f in ("purpose", "retention", "shared_with", "collected_at", "basis_note"):
        yield "/register", entry(), f


def test_a_planted_number_is_refused_in_every_field_and_is_nowhere(cm, tmp_path, caplog, people):
    c, storage = cm
    number = aadhaar(random.Random(11))
    plain, pages, fields = number.replace(" ", ""), [], list(new_fields())
    assert len(fields) > 35
    everything = {"sectors": ["health", "banking", "shop"], "people": ["customers", "children", "guardian"]}
    everything |= {"users": "over_2_crore", "abroad": "yes", "sdf": "yes", "benefits": "yes"}
    storage.policy_save("profile", everything, "Comp")  # every topic and every question applies
    with caplog.at_level(0):
        for where, form, name in fields:
            for value in (number, plain):
                said = (
                    f"https://docs.example.in/{value}"
                    if name.endswith(("_link", "_page", "published_at"))
                    else f"we keep {value} for this person"
                )
                r = c.post(where, data={**form, name: said}, follow_redirects=False)
                assert r.status_code == (400 if "/policies/" in where else 200) and "Aadhaar number" in r.text, (
                    where,
                    name,
                )
                pages.append(r.text)
        rows = f"Category,Purpose,Legal basis,Legal basis: note\nEmail,keep {number},,we keep {plain} for it\n{number},x,,\n"
        seen = c.post("/register/import", files={"file": ("r.csv", rows.encode())})
        pages += [
            seen.text,
            c.get("/records/register/entries").text,
            c.get("/register/export.csv").text,
            c.get("/records/policies").text,
        ]
        pages += [people[0]["admin"].get("/audit").text]
    kept = everywhere(storage, tmp_path)
    for value in (number, plain):
        assert value.encode() not in kept and value not in caplog.text
        assert not [p for p in pages if value in p]
    assert not storage.register_rows() and not topics.every()
    assert not [k for k in storage.policy_raw() if k not in ("_meta", "profile")]


def test_html_is_shown_as_text(cm, people, tmp_path):
    c, storage = cm
    sid = scanned(storage, tmp_path)
    older("rights", **{"access": "other", "access_other": HTML, "nominate": "Yes", "nominate_note": HTML})
    older("processors", name=["Mailer"], contract=["other"], contract_other=[HTML], contract_note=[HTML])
    c.post("/register", data=entry(basis_note=HTML))
    admin = people[0]["admin"]
    for page in (
        "/records/policies?topic=requests",
        re.search(r"/records/vendors/q\w+", c.get("/records/vendors").text)[0],
        "/records/register/entries",
    ):
        r = c.get(page)
        assert "<script>alert(" not in r.text and "&lt;script&gt;alert(" in r.text, page
    assert "<script>alert(" not in admin.get(f"/scan/{sid}").text
    r = c.post("/records/policies/security", data={"security_document": "javascript:alert(1)"}, follow_redirects=False)
    assert 'href="javascript' not in c.get("/records/policies?topic=security").text
    older("rights", **{"access": "Yes", "access_link": "https://docs.example.in/a"})
    link = re.search(r'<a[^>]*href="https://docs.example.in/a"[^>]*>', c.get("/records/policies?topic=requests").text)[
        0
    ]
    assert 'rel="noopener noreferrer"' in link


def test_no_formula_in_a_csv(cm, people, tmp_path):
    c, storage = cm
    sid = scanned(storage, tmp_path)
    c.post("/register", data=entry(basis_note=FORMULA, purpose=FORMULA))
    older("rights", **{"access": "other", "access_other": FORMULA})
    for page in ("/register/export.csv", f"/scan/{sid}/findings.csv"):
        for row in csv.reader(io.StringIO(people[0]["admin"].get(page).content.decode("utf-8-sig"))):
            assert not [x for x in row if x.lstrip()[:1] in ("=", "+", "@")], page


def test_only_the_two_managers_write(people):
    who, storage = people
    for role, c in who.items():
        may = role in ("compliance_manager", "engineering_manager")
        for where, form in (("/records/policies/breach", {"leads": SAYS}), ("/register", entry())):
            before = json.dumps([storage.policy_get(), storage.register_rows()], default=str)
            code = c.post(where, data=form, follow_redirects=False).status_code
            assert code in ((303, 200, 409) if may else (403,)), (role, where)  # 409: the other manager was faster
            if not may:
                assert before == json.dumps([storage.policy_get(), storage.register_rows()], default=str)
    page = who["viewer"].get("/records/policies?topic=breach")
    if page.status_code == 200:  # who may only read sees the text and no field to write in
        assert SAYS in text(page) and not re.search(r'<input(?![^>]*disabled)[^>]*name="leads"', page.text)


# ---------------------------------------------------------------- a database of the version before
def test_a_database_of_the_version_before_loses_nothing(tmp_path, monkeypatch, cm):
    """data_register as f013667 made it: no column for the note. The rows and answers stay as they were."""
    c, storage = cm
    c.post("/register", data=entry(basis="Consent (s.6)", basis_note=""))
    older("rights", **{"access": "Yes", "nominate": "No"})
    db = storage.db()
    db.execute("ALTER TABLE data_register DROP COLUMN basis_note")
    db.execute("PRAGMA user_version=0")  # as every database was before the numbered steps
    db.commit()
    dump = lambda: {
        t: [dict(r) for r in storage.db().execute(f"SELECT * FROM {t}")]
        for t in ("data_register", "policy_profile", "policy_history")
    }
    before = dump()
    assert "basis_note" not in before["data_register"][0]
    storage.db().close()
    import importlib

    importlib.reload(storage)
    after = dump()
    assert after["data_register"][0].pop("basis_note") == "" and after == before
    assert not register.basis_explained(storage.register_rows()[0])
