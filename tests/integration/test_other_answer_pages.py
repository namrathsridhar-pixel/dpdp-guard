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
from helpers import as_user, member, save_import

from bench.corpus import aadhaar
from dpdp_guard import ownwords, policy, register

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
def test_other_needs_a_text_and_keeps_what_was_typed(cm):
    c, storage = cm
    sent = {"access": "other", "access_other": "yes", "rights_days": "20", "nominate": "Yes"}
    r = c.post("/policy/rights", data=sent)
    assert r.status_code == 200 and "Not saved yet" in r.text and ownwords.EXPLAIN in r.text
    assert (
        field(r, "access_other") == "yes"
        and "Did you mean <b>Yes</b>" in r.text
        and "rights" not in storage.policy_get()
    )
    assert c.post("/policy/rights", data=sent | {"access_other": SAYS}, follow_redirects=False).status_code == 303
    saved = storage.policy_get()["rights"]
    assert saved["access"] == "" or saved["access"] is None
    assert saved["access_other"] == SAYS and SAYS in text(c.get("/policy?step=rights"))
    c.post("/policy/rights", data=sent | {"access_other": "yes", "take": "access:Yes"})
    saved = storage.policy_get()["rights"]
    assert saved["access"] == "Yes" and "access_other" not in saved
    assert any(
        v["value"].get("access_other") == SAYS for v in storage.policy_versions("rights")
    )  # the history keeps it


def test_the_review_page_lists_every_own_text_with_who_and_when(cm):
    c, storage = cm
    c.post("/policy/rights", data={"access": "other", "access_other": SAYS})
    c.post(
        "/policy/processors",
        data={"name": "Mailer", "contract": "other", "contract_other": "covered by our parent company", "role": ""},
    )
    page = c.get("/policy?step=review").text
    block = h.unescape(page[page.index('id="explained"') : page.index('id="rv-')])
    assert "Explained by you: needs review (2)" in block and SAYS in block and "Mailer, Contract" in block
    assert "Comp" in block and "/policy?step=rights#q-access" in block and re.search(r"\d+ \w{3} 20\d\d", block)
    assert "accept" not in block.lower()
    c.post("/policy/rights", data={"access": "Yes"})
    assert "Explained by you: needs review (1)" in text(c.get("/policy?step=review"))


def test_two_people_save_the_same_step(people):
    who, storage = people
    a, b = who["compliance_manager"], who["engineering_manager"]
    a.post("/policy/rights", data={"access": "Yes"})
    seen = field(a.get("/policy?step=rights"), "seen_rights")
    assert seen
    b.post("/policy/rights", data={"access": "No", "seen_rights": seen})
    r = a.post("/policy/rights", data={"access": "other", "access_other": SAYS, "seen_rights": seen})
    assert r.status_code == 409 and GONE in r.text and SAYS in text(r)
    assert storage.policy_get()["rights"]["access"] == "No"
    r = a.post("/policy/rights", data={"access": "other", "access_other": SAYS, "seen_rights": field(r, "seen_rights")})
    assert r.status_code == 409  # sending the old page again is still no agreement
    seen = field(a.get("/policy?step=rights"), "seen_rights")
    a.post("/policy/rights", data={"access": "other", "access_other": SAYS, "seen_rights": seen})
    assert storage.policy_get()["rights"]["access_other"] == SAYS


def test_vendors_and_their_terms_are_saved_together_or_not_at_all(cm):
    c, storage = cm
    c.post("/policy/processors", data={"uses_vendors": "Yes", "name": "Mailer", "contract": "Signed"})
    page = c.get("/policy?step=processors")
    old = {f"seen_{s}": field(page, f"seen_{s}") for s in ("processors", "vendor_terms")}
    c.post("/policy/processors", data={"uses_vendors": "No", "name": "Mailer", "contract": "Signed"})
    r = c.post("/policy/processors", data={"uses_vendors": "Yes", "name": "Other Co", "contract": "Signed", **old})
    now = storage.policy_get()
    assert r.status_code == 409 and [p["name"] for p in now["processors"]] == ["Mailer"]
    assert now["vendor_terms"]["uses_vendors"] == "No"


def test_the_last_questions_of_the_vendor_step_are_saved_on_their_own(cm):
    c, storage = cm
    c.post("/policy/processors", data={"foreign_state_orders": "No"})
    assert storage.policy_get()["vendor_terms"]["foreign_state_orders"] == "No"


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
    page = c.get("/register").text
    assert '<option value="other"' in page and "Other, please explain" in page and 'name="basis_note"' in page
    r = c.post("/register", data=entry(basis_note="n/a"))
    assert r.status_code == 200 and ownwords.EXPLAIN in r.text and not storage.register_rows()
    assert field(r, "purpose") == "Order updates" and "Not saved yet" in r.text
    assert c.post("/register", data=entry(), follow_redirects=False).status_code == 303
    (row,) = storage.register_rows()
    assert row["basis"] == "" and row["basis_note"] == BASIS
    page = text(c.get("/register"))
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
    assert BASIS in text(c.get("/register"))  # and the history keeps it


def test_two_people_save_the_same_entry(people):
    who, storage = people
    a, b = who["compliance_manager"], who["engineering_manager"]
    a.post("/register", data=entry())
    rid, seen = storage.register_rows()[0]["id"], field(a.get("/register"), "seen")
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
    page = c.get("/register").text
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
    from dpdp_guard import demo, demo_data

    demo.load_demo_data("register", "me", replace=True)
    assert next(r for r in storage.register_rows() if r["category"] == "EMAIL")["basis_note"] == ""
    demo_data.remove("me", what="register")
    assert [{k: r[k] for k in storage.REGISTER_FIELDS} for r in storage.register_rows()] == before

    demo.load_demo_data("register", "me", replace=True)
    row = next(r for r in storage.register_rows() if r["category"] == "PHONE")
    storage.register_save({**row, "basis": "", "basis_note": BASIS}, "somebody", rid=row["id"])
    demo_data.remove("me", what="register")
    assert "PHONE" in {r["category"] for r in storage.register_rows()}  # changed by a person: it stays


# ---------------------------------------------------------------- readiness and the exports
def test_readiness_names_the_explained_answers_and_counts_no_area_more(cm, people, tmp_path):
    c, storage = cm
    scanned(storage, tmp_path)
    admin = people[0]["admin"]
    met = lambda: re.search(r'<div class="ready-n"><b>(\d+) of 10', admin.get("/readiness").text)[1]
    c.post("/policy/rights", data={"access": "No"})
    before = met()
    assert "explained by you" not in admin.get("/readiness").text
    c.post("/policy/rights", data={"access": "other", "access_other": SAYS})
    page = text(admin.get("/readiness"))
    assert "1 answer explained by you: needs review" in page and met() == before
    c.post(
        "/policy/rights",
        data={"access": "other", "access_other": SAYS, "correction_erasure": "other", "correction_erasure_other": SAYS},
    )
    assert "2 answers explained by you: needs review" in text(admin.get("/readiness")) and met() == before
    c.post("/register", data=entry())
    scanned(storage, tmp_path, "s2")  # the same entry seen by two scans is one entry
    page = text(admin.get("/readiness"))
    assert page.count("1 answer explained by you: needs review") == 1 and met() <= before
    admin.get("/view/guided")
    assert "2 answers explained by you: needs review" in text(admin.get("/readiness"))


def test_every_export_marks_the_text(cm, people, tmp_path, env):
    c, storage = cm
    sid = scanned(storage, tmp_path)
    c.post("/policy/rights", data={"access": "other", "access_other": SAYS})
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
def test_the_pdf_marks_the_text(cm, people, tmp_path):
    import unicodedata

    from pypdf import PdfReader

    c, storage = cm
    sid = scanned(storage, tmp_path)
    c.post("/policy/rights", data={"access": "other", "access_other": SAYS})
    pdf = PdfReader(io.BytesIO(people[0]["admin"].get(f"/scan/{sid}/report.pdf").content))
    said = " ".join(unicodedata.normalize("NFKC", " ".join(p.extract_text() for p in pdf.pages)).split())
    assert "Explained by you" in said and SAYS in said


def test_the_guided_view_does_not_ask_an_explained_question_again(cm):
    c, storage = cm
    from dpdp_guard import lead

    asked = {q["id"] for q in lead.questions(policy.upgraded(storage.policy_get()))[0]}
    section, name = next((s, q["id"]) for s in ("notice", "rights") for q in policy.questions(s) if q["id"] in asked)
    c.post(f"/policy/{section}", data={name: "other", f"{name}_other": SAYS})
    left = lead.questions(policy.upgraded(storage.policy_get()))[0]
    assert name not in {q["id"] for q in left}


# ---------------------------------------------------------------- what must never be kept, and who may write
def new_fields():
    """(address, form, the field) for every place of part B that takes a text."""
    for step in policy.STEPS:
        for q in step["questions"]:
            where = f"/policy/{step['key']}"
            if step["key"] == "organisation" or q.get("profile"):
                continue  # asked on the page Organisation profile: test_profile_page.py
            if q["kind"] in ("yn", "select") and not q.get("row"):
                if q.get("own_in"):
                    yield where, {q["id"]: "other"}, q["own_in"]
                elif policy.own_kind(q) == policy.JUDGED:
                    yield where, {q["id"]: "other"}, q["id"] + "_other"
                if not q.get("own_in"):
                    yield where, {q["id"]: "Yes"}, q["id"] + "_note"
                    yield where, {q["id"]: "Yes"}, q["id"] + "_link"
            elif q["kind"] == "multi":
                yield where, {q["id"]: "other"}, q["id"] + "_other"
    for f in ("contract", "role", *policy.VENDOR_TERMS):
        yield "/policy/processors", {"name": "Mailer", f: "other"}, f + "_other"
    yield "/policy/processors", {"name": "Mailer"}, "contract_note"
    yield "/policy/processors", {"name": "Mailer"}, "contract_link"
    yield "/policy/purposes", {"purpose": "News"}, "optional_note"
    yield "/policy/purposes", {"purpose": "News"}, "optional_link"
    for f in ("purpose", "retention", "shared_with", "collected_at", "basis_note"):
        yield "/register", entry(), f


def test_a_planted_number_is_refused_in_every_field_and_is_nowhere(cm, tmp_path, caplog, people):
    c, storage = cm
    number = aadhaar(random.Random(11))
    plain, pages, fields = number.replace(" ", ""), [], list(new_fields())
    assert len(fields) > 150
    with caplog.at_level(0):
        for where, form, name in fields:
            for value in (number, plain):
                said = (
                    f"https://docs.example.in/{value}" if name.endswith("_link") else f"we keep {value} for this person"
                )
                r = c.post(where, data={**form, name: said}, follow_redirects=False)
                assert r.status_code == 200 and "Aadhaar number" in r.text, (where, name)
                pages.append(r.text)
        rows = f"Category,Purpose,Legal basis,Legal basis: note\nEmail,keep {number},,we keep {plain} for it\n{number},x,,\n"
        seen = c.post("/register/import", files={"file": ("r.csv", rows.encode())})
        pages += [
            seen.text,
            c.get("/register").text,
            c.get("/register/export.csv").text,
            c.get("/policy?step=review").text,
        ]
        pages += [people[0]["admin"].get("/audit").text]
    kept = everywhere(storage, tmp_path)
    for value in (number, plain):
        assert value.encode() not in kept and value not in caplog.text
        assert not [p for p in pages if value in p]
    assert not storage.register_rows() and not [k for k in storage.policy_get() if k != "_meta"]


def test_html_is_shown_as_text(cm, people, tmp_path):
    c, storage = cm
    sid = scanned(storage, tmp_path)
    c.post("/policy/rights", data={"access": "other", "access_other": HTML, "nominate": "Yes", "nominate_note": HTML})
    c.post(
        "/policy/processors",
        data={"name": "Mailer", "contract": "other", "contract_other": HTML, "contract_note": HTML},
    )
    c.post("/register", data=entry(basis_note=HTML))
    admin = people[0]["admin"]
    for page in (
        "/policy?step=rights",
        "/policy?step=processors",
        "/policy?step=review",
        "/register",
    ):
        r = c.get(page)
        assert "<script>alert(" not in r.text and "&lt;script&gt;alert(" in r.text, page
    assert "<script>alert(" not in admin.get(f"/scan/{sid}").text
    r = c.post("/policy/rights", data={"access": "Yes", "access_link": "javascript:alert(1)"})
    assert ownwords.LINK in r.text and 'href="javascript' not in r.text
    c.post("/policy/rights", data={"access": "Yes", "access_link": "https://docs.example.in/a"})
    link = re.search(r'<a[^>]*href="https://docs.example.in/a"[^>]*>', c.get("/policy?step=rights").text)[0]
    assert 'rel="noopener noreferrer"' in link


def test_no_formula_in_a_csv(cm, people, tmp_path):
    c, storage = cm
    sid = scanned(storage, tmp_path)
    c.post("/register", data=entry(basis_note=FORMULA, purpose=FORMULA))
    c.post("/policy/rights", data={"access": "other", "access_other": FORMULA})
    for page in ("/register/export.csv", f"/scan/{sid}/findings.csv"):
        for row in csv.reader(io.StringIO(people[0]["admin"].get(page).content.decode("utf-8-sig"))):
            assert not [x for x in row if x.lstrip()[:1] in ("=", "+", "@")], page


def test_only_the_two_managers_write(people):
    who, storage = people
    for role, c in who.items():
        may = role in ("compliance_manager", "engineering_manager")
        for where, form in (("/policy/rights", {"access": "other", "access_other": SAYS}), ("/register", entry())):
            before = json.dumps([storage.policy_get(), storage.register_rows()], default=str)
            code = c.post(where, data=form, follow_redirects=False).status_code
            assert code in ((303, 200) if may else (403,)), (role, where)
            if not may:
                assert before == json.dumps([storage.policy_get(), storage.register_rows()], default=str)
    page = who["viewer"].get("/policy?step=rights")
    if page.status_code == 200:  # who may only read sees the text and no field to write in
        assert SAYS in text(page) and not re.search(r'<textarea(?![^>]*disabled)[^>]*name="access_other"', page.text)


# ---------------------------------------------------------------- a database of the version before
def test_a_database_of_the_version_before_loses_nothing(tmp_path, monkeypatch, cm):
    """data_register as f013667 made it: no column for the note. The rows and answers stay as they were."""
    c, storage = cm
    c.post("/register", data=entry(basis="Consent (s.6)", basis_note=""))
    c.post("/policy/rights", data={"access": "Yes", "nominate": "No"})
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
