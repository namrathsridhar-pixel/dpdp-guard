"""Part C, the pages around "Not in the list? Add a data type": removing a type says what happens to its entry, an import asks
for every unknown type, an added type can be protected more strictly, and a type that no scan searches for never reads as
"not found"."""

import html as h
import json
import random
import re
import sqlite3
from pathlib import Path

import pytest
from helpers import as_user, member

from bench.corpus import aadhaar
from dpdp_guard import datatypes, diff, journey, policy
from dpdp_guard.report import run_scan

ENTRY = {"purpose": "Repayments", "basis": "Consent (s.6)", "retention": "5 years", "shared_with": "Bank partner"}
NEW = {"new_type": "1", "type_name": "Loan reference", "type_search": "no", **ENTRY}
FOUND = {"name": "Loan reference", "words": "loan_ref", "sensitive": "on", "search": "yes"}


@pytest.fixture
def cm(env):
    _, _, storage = env
    member(storage, "asha", [])
    return as_user(env, member(storage, "cara", ["compliance_manager"])["id"]), storage


def shown(text) -> str:
    body = re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.S)
    return " ".join(h.unescape(re.sub(r"<[^>]+>", " ", body)).split())


def dialog(page, kind) -> str:
    return page.text.split(f'id="p-del-{kind["id"]}"')[1].split("</dialog>")[0]


# ---------------------------------------------------------------- 8. removing a type
def test_the_dialog_says_before_what_happens_to_the_entry(cm):
    c, storage = cm
    c.post("/register", data=NEW)
    c.post("/register/types", data={"name": "Shoe size", "words": "shoe_size"})
    loan, shoe = storage.custom_types()
    said = shown(dialog(c.get("/records/register/entries"), loan))
    assert "Its entry in the register is removed too." in said and "Keep the entry as text" in said
    for text in ("Repayments", "Consent (s.6)", "5 years", "Bank partner"):
        assert text in said
    assert "entry" not in shown(
        dialog(c.get("/records/register/entries"), shoe)
    )  # nothing is recorded, so nothing is said about it


def test_remove_without_keeping_the_entry(cm):
    c, storage = cm
    c.post("/register", data=NEW)
    c.post(f"/register/types/{storage.custom_types()[0]['id']}/delete")
    assert not storage.custom_types() and not storage.register_rows()
    last = storage.register_history()[0]
    assert last["was"]["purpose"] == "Repayments" and last["became"] is None  # the history keeps it
    page = shown(c.get("/records/register/entries").text)
    assert "Loan reference removed by" in page and "CUSTOM_" not in page


def test_remove_and_keep_the_entry_as_text(cm):
    c, storage = cm
    c.post("/register", data={**NEW, "type_search": "yes", "type_words": "loan_ref"})
    before = storage.register_rows()[0]
    c.post(f"/register/types/{storage.custom_types()[0]['id']}/delete", data={"keep": "1"})
    (row,) = storage.register_rows()
    assert not storage.custom_types() and row["id"] == before["id"]
    assert {k: row[k] for k in ENTRY} == ENTRY
    page = c.get("/records/register/entries")
    assert "TEXT:" not in shown(page.text) and "CUSTOM_" not in shown(page.text)
    line = shown(page.text.split(f'id="r-{row["id"]}"')[1].split("</tr>")[0])
    assert "Loan reference" in line and "Not searched by scans" in line
    assert "Loan reference,Repayments" in c.get("/register/export.csv").text
    assert "Loan reference" in shown(c.get("/records/policies?step=retention").text) + shown(
        c.get("/records/policies?step=review").text
    )
    # it is a text: no scan gets it, and it declares nothing that a scan finds
    given = policy.database_policy({"settings": {}})
    assert given["declared"] == [] and given["custom_types"] == [] and "TEXT" not in json.dumps(given)
    # the entry can still be changed, and only this one
    sent = {**ENTRY, "rid": row["id"], "category": row["category"], "retention": "6 years"}
    assert c.post("/register", data=sent, follow_redirects=False).status_code == 303
    assert storage.register_rows()[0]["retention"] == "6 years"
    assert c.post("/register", data={**ENTRY, "category": "TEXT:Made by hand"}).status_code == 400
    assert c.post("/register", data={**sent, "category": "TEXT:Made by hand"}).status_code == 400


def test_an_entry_kept_as_text_becomes_a_type_again(cm):
    c, storage = cm
    c.post("/register", data=NEW)
    c.post(f"/register/types/{storage.custom_types()[0]['id']}/delete", data={"keep": "1"})
    row = storage.register_rows()[0]
    r = c.post("/register", data={**NEW, "purpose": "Another purpose"})
    assert "Not saved yet" in r.text and "in your register already, as text" in r.text and not storage.custom_types()
    c.post(
        "/register",
        data={"new_type": "1", "type_name": "loan reference", "type_search": "yes", "type_words": "loan_ref"},
    )
    (kind,), (now,) = storage.custom_types(), storage.register_rows()
    assert now["id"] == row["id"] and now["category"] == kind["key"] and now["purpose"] == "Repayments"


def test_somebody_changed_the_entry_before_it_was_removed(cm):
    c, storage = cm
    c.post("/register", data=NEW)
    kind, row = storage.custom_types()[0], storage.register_rows()[0]
    seen = re.search(r'name="seen" value="([^"]+)"', dialog(c.get("/records/register/entries"), kind))[1]
    storage.register_save({**row, "purpose": "Collections"}, "ravi", rid=row["id"])
    r = c.post(f"/register/types/{kind['id']}/delete", data={"seen": seen})
    assert r.status_code == 409 and "Somebody changed this meanwhile" in r.text
    assert storage.custom_types() and storage.register_rows()[0]["purpose"] == "Collections"


def test_an_error_while_removing_leaves_everything(cm, monkeypatch):
    c, storage = cm
    c.post("/register", data=NEW)
    before = (storage.custom_types(), storage.register_rows())

    def broken(*a, **k):
        raise sqlite3.OperationalError("disk full")

    for name, data in (("register_drop", {}), ("register_put", {"keep": "1"})):
        monkeypatch.setattr(storage, name, broken)
        with pytest.raises(sqlite3.OperationalError):
            c.post(f"/register/types/{before[0][0]['id']}/delete", data=data)
        monkeypatch.undo()
        assert (storage.custom_types(), storage.register_rows()) == before


# ---------------------------------------------------------------- 9. an import asks for every unknown type
HEAD = "Category,Purpose,Legal basis,Retention\n"


def read(c, body):
    return c.post("/register/import", files={"file": ("r.csv", (HEAD + body).encode(), "text/csv")})


def save(c, page, **answers):
    form = page.text.split('action="/register/import/save"')[1].split("</form>")[0]
    hidden = {k: h.unescape(v) for k, v in re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', form)}
    return c.post("/register/import/save", data={**hidden, **answers}, follow_redirects=False)


def test_import_asks_for_each_unknown_type_and_adds_none_by_itself(cm):
    c, storage = cm
    file = "Email,Orders,Consent (s.6),2 years\nLoan reference,Repayments,Consent (s.6),5 years\nShoe size,Fitting,,1 year\n"
    page = read(c, file)
    said = shown(page.text)
    assert "“Loan reference” is not in the list. Add it as a data type?" in said
    assert "“Shoe size” is not in the list. Add it as a data type?" in said and "2 not in the list" in said
    assert re.search(r'name="add_0" value="" checked', page.text) and not storage.custom_types()
    save(c, page)
    assert not storage.custom_types() and [r["category"] for r in storage.register_rows()] == ["EMAIL"]
    page = read(c, file)
    r = save(c, page, add_0="yes")
    assert r.status_code == 303 and r.headers["location"].endswith("imported=1")
    (kind,) = storage.custom_types()
    assert kind["name"] == "Loan reference" and not kind["search"] and not kind["sensitive"]
    row = next(r for r in storage.register_rows() if r["category"] == kind["key"])
    assert (row["purpose"], row["retention"]) == ("Repayments", "5 years")
    assert "not in the list" in shown(read(c, file).text) and "1 not in the list" in shown(read(c, file).text)


def test_import_offers_the_type_that_the_name_probably_means(cm):
    c, storage = cm
    page = read(c, "Employee number,Salary slips,Employment (s.7(i)),8 years\n")
    assert "Identifier you issue" in shown(page.text) and 'name="add_0" value="near"' in page.text
    save(c, page, add_0="near")
    assert [r["category"] for r in storage.register_rows()] == ["ISSUED_ID"] and not storage.custom_types()
    page = read(
        c, "Roll number,Exams,Consent (s.6),3 years\n"
    )  # that type has an entry already: it is not written over
    assert 'value="near"' not in page.text and "has an entry already" in shown(page.text)
    save(c, page, add_0="near")
    assert storage.register_rows()[0]["purpose"] == "Salary slips" and len(storage.register_rows()) == 1


def test_an_import_saves_all_or_nothing(cm, monkeypatch):
    c, storage = cm
    page = read(c, "Email,Orders,Consent (s.6),2 years\nLoan reference,Repayments,Consent (s.6),5 years\n")
    real = storage.register_put

    def broken(conn, rec, *a, **k):
        if rec["category"].startswith("CUSTOM_"):
            raise sqlite3.OperationalError("disk full")
        return real(conn, rec, *a, **k)

    monkeypatch.setattr(storage, "register_put", broken)
    with pytest.raises(sqlite3.OperationalError):
        save(c, page, add_0="yes")
    monkeypatch.undo()
    assert not storage.custom_types() and not storage.register_rows()


def test_an_import_cannot_add_more_types_than_the_limit(cm):
    c, storage = cm
    for i in range(datatypes.MAX_TYPES - 1):
        storage.custom_type_save(
            {"key": f"CUSTOM_X{i}", "name": f"Kind {i}", "sensitive": False, "pattern": "", "words": ["abc_x"]}, "me"
        )
    page = read(c, "Loan reference,Repayments,Consent (s.6),5 years\nShoe size,Fitting,Consent (s.6),1 year\n")
    r = save(c, page, add_0="yes", add_1="yes")
    assert r.status_code == 400 and f"up to {datatypes.MAX_TYPES} types" in r.text and not storage.register_rows()
    assert len(storage.custom_types()) == datatypes.MAX_TYPES - 1


def test_an_entry_kept_as_text_is_known_to_the_import(cm):
    c, storage = cm
    c.post("/register", data=NEW)
    c.post(f"/register/types/{storage.custom_types()[0]['id']}/delete", data={"keep": "1"})
    page = read(c, "Loan reference,Collections,Consent (s.6),2 years\n")
    assert "is not in the list" not in page.text
    save(c, page)
    assert [r["purpose"] for r in storage.register_rows()] == ["Collections"] and not storage.custom_types()


def test_what_an_import_must_refuse(cm, tmp_path, caplog):
    c, storage = cm
    number = aadhaar(random.Random(7)).replace(" ", "")
    with caplog.at_level(0):
        page = read(c, f"Loan {number},Repayments,Consent (s.6),5 years\n")
        assert "Aadhaar number" in page.text and "add_0" not in page.text and number not in page.text
        new = json.dumps([{"name": f"Loan {number}", "given": {"purpose": "x"}}])
        r = c.post("/register/import/save", data={"rows": "[]", "new": new, "add_0": "yes"})
        assert r.status_code == 400 and number not in r.text
    storage.db().commit()
    kept = b"".join(p.read_bytes() for p in Path(tmp_path).rglob("*") if p.is_file())
    assert number.encode() not in kept and number not in caplog.text and not storage.custom_types()
    page = read(c, "<b>Loan</b> x,Repayments,Consent (s.6),5 years\n=1+cmd ref,Two,Consent (s.6),5 years\n")
    assert "<b>Loan</b>" not in page.text
    save(c, page, add_0="yes", add_1="yes")
    assert "<b>Loan</b>" not in c.get("/records/register/entries").text and len(storage.custom_types()) == 2
    assert "\n=1" not in c.get("/register/export.csv").text


# ---------------------------------------------------------------- 7. protection by data type
def test_an_added_type_can_be_made_stricter_and_never_looser(cm):
    c, storage = cm
    c.post("/register/types", data=FOUND)
    c.post("/register/types", data={"name": "Shoe size", "search": "no"})
    loan, shoe = (t["key"] for t in storage.custom_types())
    page = c.get("/records/policies?step=protection").text
    assert f'name="tier_{loan}" value="B" checked' in page and f'name="tier_{loan}" value="C"' not in page
    assert f'name="tier_{shoe}" value="C" checked' in page
    assert "Not searched by scans" in shown(page.split(f'id="q-tier_{shoe}"')[1].split("</fieldset>")[0])
    c.post("/policy/protection", data={"stricter": "Yes", f"tier_{loan}": "C", f"tier_{shoe}": "B"})
    assert storage.policy_get()["protection"] == {"stricter": "Yes", f"tier_{shoe}": "B"}  # looser is not possible
    assert policy.database_policy({"settings": {}})["protection"] == {loan: "B"}
    c.post("/policy/protection", data={"stricter": "Yes", f"tier_{loan}": "A"})
    assert policy.database_policy({"settings": {}})["protection"] == {loan: "A"}
    review = shown(c.get("/records/policies?step=review").text.split('id="rv-protection"')[1].split('id="rv-')[0])
    assert "Loan reference" in review
    c.post("/policy/protection", data={"stricter": "No", f"tier_{loan}": "A"})
    assert policy.database_policy({"settings": {}})["protection"] == {loan: "B"}
    c.post("/policy/protection", data={"stricter": "Yes", "tier_CUSTOM_NOBODY": "A"})
    assert "tier_CUSTOM_NOBODY" not in storage.policy_get()["protection"]


def loans(path) -> str:
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE customers (id INTEGER PRIMARY KEY, full_name TEXT, loan_ref TEXT)")
        for i in range(30):
            db.execute("INSERT INTO customers VALUES (?,?,?)", (i, f"Person {i}", f"LN-{481516 + i}"))
    return f"sqlite:///{path}"


def test_the_strictest_level_still_never_fails_a_check(cm, tmp_path):
    c, storage = cm
    url = loans(tmp_path / "loans.sqlite")
    c.post("/register/types", data={**FOUND, "pattern": r"LN-\d{6}", "examples": "LN-481516\nLN-234200"})
    key = storage.custom_types()[0]["key"]
    results = []
    for level in ("", "A"):
        c.post("/policy/protection", data={"stricter": "Yes", f"tier_{key}": level})
        r = run_scan(db_url=url, db_policy=policy.database_policy({"settings": {}}))
        about = [f for f in r["findings"] if key in json.dumps(f)]
        assert about and all(f["confidence"] != "Confirmed" for f in about)
        results.append({k: v["outcome"] for k, v in r["checks"].items() if v["outcome"] == "Failed"})
    assert results[0] == results[1]


# ---------------------------------------------------------------- 4. never "not found"
def test_the_journey_says_not_searched_and_never_not_found(tmp_path):
    url = loans(tmp_path / "loans.sqlite")
    own = [
        {
            "id": "1",
            "key": "CUSTOM_LOAN",
            "name": "Loan reference",
            "sensitive": False,
            "pattern": "",
            "words": ["loan_ref"],
        }
    ]
    entry = lambda r: {"source": {"id": "s", "name": "Loans"}, "scan": {"id": "x"}, "report": r}
    searched = run_scan(db_url=url, db_policy={"custom_types": own})
    without = run_scan(db_url=url, db_policy={})
    of = lambda J: next(t for t in J["types"] if t["key"] == "CUSTOM_LOAN")
    assert "off" not in {
        s["state"] for s in of(journey.journeys([entry(searched)], [{**own[0], "search": True}]))["steps"]
    }
    off = of(journey.journeys([entry(without)], [{**own[0], "search": False}]))
    assert {s["state"] for s in off["steps"]} == {"off"} and off["n"] == 0
    seen_before = of(journey.journeys([entry(searched)], [{**own[0], "search": False}]))  # an older scan still saw it
    assert {s["key"]: s["state"] for s in seen_before["steps"]}["database"] != "off"
    assert not {"none", "part", "unseen"} & {s["state"] for s in seen_before["steps"]}


def test_a_type_that_only_one_scan_searched_for_is_no_good_news(tmp_path):
    url = loans(tmp_path / "loans.sqlite")
    own = [{"key": "CUSTOM_LOAN", "name": "Loan reference", "sensitive": True, "pattern": "", "words": ["loan_ref"]}]
    before = run_scan(db_url=url, db_policy={"custom_types": own, "protection": {"CUSTOM_LOAN": "B"}})
    after = run_scan(db_url=url, db_policy={})
    assert "CUSTOM_LOAN" in json.dumps(before["inventory"])
    for a, b in ((before, after), (after, before)):
        news = journey.news(a, b, own)
        assert not [x for x in news["new"] + news["gone"] if "oan" in x["what"]] and news["left_out"] == [
            "Loan reference"
        ]
        said = diff.changes(b, a)
        assert "loan" not in " ".join(said["better"] + said["worse"]).lower()
        assert any("Loan reference" in x and "only one of the two scans" in x for x in said["lines"])
    better = " ".join(diff.changes(after, before)["better"])
    assert "Needs review →" not in better  # the result changed only because nobody searched any more
    assert journey.news(before, before, own)["left_out"] == []


def test_the_data_map_names_the_types_that_no_scan_searches_for(cm, tmp_path):
    from dpdp_guard import app

    c, storage = cm
    c.post("/register", data=NEW)
    c.post("/register/types", data={**FOUND, "name": "Case file"})
    report = run_scan(db_url=loans(tmp_path / "loans.sqlite"), db_policy=policy.database_policy({"settings": {}}))
    sid = storage.save_source(None, "database", "Loans", "db.example/x", {"db_kind": "postgresql"}, "me")
    row = {"org_id": "default", "scan_type": "org", "source_id": sid}
    assert app.own_source(row)
    app.org_checks(row, report)
    assert report["meta"]["not_searched"] == ["Loan reference"]
    from dpdp_guard.report import render_html

    page = shown(render_html(report, scan_id="x"))
    assert "Not searched by scans: Loan reference" in page
    row["scan_type"] = "public"
    app.org_checks(row, report)
    assert "not_searched" not in report["meta"]  # somebody else's site: nothing about this organisation


# ---------------------------------------------------------------- 10. the words
def test_no_old_words_are_left():
    here = Path(__file__).parents[2]
    texts = [
        *(here / "src/dpdp_guard/templates").glob("*.html"),
        *(here / "docs/user").glob("*.md"),
        here / "README.md",
    ]
    for path in texts:
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"[Tt]each the scanner|[Yy]our own (data )?types", text), path.name
