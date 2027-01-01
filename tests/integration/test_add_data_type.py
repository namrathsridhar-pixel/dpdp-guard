"""One way to add a data type (part C): "Record data we hold", then "Not in the list? Add a data type". The type and its entry
in the register are saved together or not at all, and a type that no scan searches for says so."""

import html as h
import random
import re
import sqlite3
from pathlib import Path

import pytest
from helpers import as_user, member

from bench.corpus import aadhaar
from dpdp_guard import datatypes, policy, register

NEW = {"new_type": "1", "type_name": "Loan reference", "type_search": "no"}
ENTRY = {"purpose": "Repayments", "basis": "Consent (s.6)", "retention": "5 years", "collected_at": "Loan form"}
SEARCHED = {
    "type_search": "yes",
    "type_words": "loan_ref",
    "type_pattern": r"LN-\d{6}",
    "type_examples": "LN-481516\nLN-234200",
}


@pytest.fixture
def cm(env):
    _, _, storage = env
    member(storage, "asha", [])
    return as_user(env, member(storage, "cara", ["compliance_manager"])["id"]), storage


def shown(page) -> str:
    """What a person reads on the page."""
    body = re.sub(r"<(script|style)\b.*?</\1>", " ", page.text, flags=re.S)
    return " ".join(h.unescape(re.sub(r"<[^>]+>", " ", body)).split())


def value(page, name) -> str:
    box = re.search(
        rf'<textarea[^>]* name="{name}"[^>]*>(.*?)</textarea>|<input[^>]* name="{name}"[^>]*? value="([^"]*)"',
        page.text,
        re.S,
    )
    return h.unescape(box[1] or box[2] or "")


# ---------------------------------------------------------------- one button, one dialog, one save
def test_there_is_one_button_and_no_word_of_developers(cm):
    c, _ = cm
    page = shown(c.get("/records/register/entries"))
    assert page.count("Record data we hold") >= 1 and "Not in the list? Add a data type" in page
    assert "Should scans search for it?" in page and "Data types you added" in page
    for text in (page, shown(c.get("/systems/new"))):
        assert not re.search(r"\b(teach|train the|custom|regex|regular expression)\b", text, re.I)


def test_type_and_entry_are_saved_together(cm):
    c, storage = cm
    r = c.post("/register", data={**NEW, **ENTRY, "type_sensitive": "on"}, follow_redirects=False)
    assert r.status_code == 303
    (kind,), (row,) = storage.custom_types(), storage.register_rows()
    assert kind["name"] == "Loan reference" and kind["sensitive"] and not kind["search"]
    assert row["category"] == kind["key"] and row["purpose"] == "Repayments" and row["retention"] == "5 years"


@pytest.mark.parametrize(
    "wrong, said",
    [
        ({**SEARCHED, "type_pattern": "[", "purpose": "Repayments"}, "The pattern is not valid"),
        ({**SEARCHED, "type_examples": "LN-481516\nwrong-1"}, "does not match example 2"),
        ({"type_search": "yes"}, "at least one column name"),
        ({"type_name": ""}, "name"),
        ({"basis": "other", "basis_note": "n/a"}, "Please explain in a few words."),
        ({"purpose": "many different words " * 20}, "Please shorten your text"),
        ({"type_name": "Loan reference of a very long kind " * 3}, "At most 60 characters"),
    ],
)  # fmt: skip
def test_neither_is_saved_when_something_is_wrong_and_all_texts_stay(cm, wrong, said):
    c, storage = cm
    sent = {**NEW, **ENTRY, **wrong}
    r = c.post("/register", data=sent)
    assert r.status_code == 200 and "Not saved yet" in r.text and said in h.unescape(r.text)
    assert not storage.custom_types() and not storage.register_rows()
    for name in ("type_name", "type_words", "type_pattern", "purpose", "retention", "collected_at"):
        if name in sent:
            assert value(r, name).strip() == sent[name].strip(), name
    assert re.search(r'name="new_type"[^>]* checked', r.text)
    assert "wrong-1" not in r.text and "LN-481516" not in value(r, "type_examples")  # examples are never sent back


def test_an_error_in_the_middle_leaves_nothing_behind(cm, monkeypatch):
    c, storage = cm

    def broken(*a, **k):
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(storage, "register_put", broken)
    with pytest.raises(sqlite3.OperationalError):
        c.post("/register", data={**NEW, **ENTRY})
    monkeypatch.undo()
    assert not storage.custom_types() and not storage.register_rows()


def test_a_type_that_is_only_recorded_says_so_and_no_scan_gets_it(cm):
    c, storage = cm
    c.post("/register", data={**NEW, **ENTRY})
    page = shown(c.get("/records/register/entries"))
    assert (
        page.count("Not searched by scans") >= 2 and "Not seen in recent scans" not in page
    )  # entry, and list of types
    given = policy.database_policy({"settings": {}})
    assert given["custom_types"] == [] and policy.own_types() == []


def test_only_the_type_when_the_purpose_stays_empty(cm):
    c, storage = cm
    r = c.post("/register", data={**NEW, **SEARCHED, "purpose": ""}, follow_redirects=False)
    assert r.status_code == 303 and storage.custom_types()[0]["search"] and not storage.register_rows()
    assert "Not recorded yet" in shown(c.get("/records/register/entries"))
    r = c.post(
        "/register", data={**NEW, "type_name": "Shoe size", "purpose": ""}
    )  # recorded nowhere: that helps nobody
    assert "Not saved yet" in r.text and len(storage.custom_types()) == 1
    r = c.post("/register", data={**NEW, **SEARCHED, "type_name": "Shoe size", "purpose": "", "retention": "2 years"})
    assert "Not saved yet" in r.text and value(r, "retention") == "2 years"  # nothing typed is lost silently
    assert len(storage.custom_types()) == 1


# ---------------------------------------------------------------- a type that already exists
@pytest.mark.parametrize("name", ["Employee number", "employee ID", "Enrolment ID", "Student ID", "Roll number"])
def test_a_name_close_to_a_type_of_the_list_is_asked_about(cm, name):
    c, storage = cm
    r = c.post("/register", data={**NEW, **ENTRY, "type_name": name})
    assert "Do you mean" in r.text and "Identifier you issue" in h.unescape(r.text) and not storage.custom_types()
    c.post("/register", data={**NEW, **ENTRY, "type_name": name, "take": "type:ISSUED_ID"})
    assert [x["category"] for x in storage.register_rows()] == ["ISSUED_ID"] and not storage.custom_types()


def test_choosing_the_type_of_the_list_asks_for_the_purpose_first(cm):
    c, storage = cm
    sent = {**NEW, **SEARCHED, "type_name": "Employee number", "purpose": "", "take": "type:ISSUED_ID"}
    r = c.post("/register", data=sent)
    assert "Not saved yet" in r.text and "Scans search for it already" in r.text and not storage.register_rows()
    assert re.search(r'<option value="ISSUED_ID" selected', r.text) and not re.search(
        r'name="new_type"[^>]* checked', r.text
    )


def test_the_person_can_still_add_it(cm):
    c, storage = cm
    r = c.post("/register", data={**NEW, **ENTRY, "type_name": "Employee number"})
    assert 'name="type_sure" value="Employee number"' in r.text
    c.post("/register", data={**NEW, **ENTRY, "type_name": "Employee number", "type_sure": "Employee number"})
    assert storage.custom_types()[0]["name"] == "Employee number"
    r = c.post("/register", data={**NEW, **ENTRY, "type_name": "Student ID", "type_sure": "Employee number"})
    assert "Do you mean" in r.text  # the "no" was about the other name


@pytest.mark.parametrize("name", ["Loan reference", "Shoe size", "Library shelf", "Order colour", "Locker"])
def test_an_ordinary_new_name_is_not_asked_about(name):
    assert register.near(name) is None


def test_the_name_of_a_type_that_is_there_is_not_added_twice(cm):
    c, storage = cm
    for name in ("Email", "email"):
        r = c.post("/register", data={**NEW, **ENTRY, "type_name": name, "type_sure": name})
        assert "Not saved yet" in r.text and not storage.custom_types()
    c.post("/register", data={**NEW, **ENTRY})
    r = c.post("/register", data={**NEW, **ENTRY, "type_name": "loan  Reference"})
    assert "Not saved yet" in r.text and len(storage.custom_types()) == 1


def test_the_search_knows_usual_other_names(cm):
    c, _ = cm
    known = register.other_names()
    for word, key in (
        ("mobile", "PHONE"),
        ("employee number", "ISSUED_ID"),
        ("salary", "INCOME"),
        ("ration card", "GOV_ID"),
    ):
        assert word in known[key], word
    assert "employee number" in c.get("/records/register/entries").text


# ---------------------------------------------------------------- editing, at the old address too
def test_the_old_address_still_adds_and_edits(cm):
    c, storage = cm
    c.post("/register/types", data={"name": "Loan reference", "words": "loan_ref"})
    kind = storage.custom_types()[0]
    assert kind["search"] and kind["words"] == ["loan_ref"]  # as before, a type from here is searched for
    c.post("/register/types", data={"tid": kind["id"], "name": "Loan number", "words": "loan_no"})
    assert storage.custom_types()[0]["name"] == "Loan number" and storage.custom_types()[0]["key"] == kind["key"]


def test_the_search_is_switched_on_and_off_later(cm):
    c, storage = cm
    c.post("/register", data={**NEW, **ENTRY})
    kind = storage.custom_types()[0]
    sent = {"tid": kind["id"], "name": kind["name"], "search": "yes"}
    r = c.post("/register/types", data=sent)
    assert "at least one column name" in r.text and not storage.custom_types()[0]["search"]
    c.post(
        "/register/types",
        data={**sent, "words": "loan_ref", "pattern": r"LN-\d{6}", "examples": "LN-481516\nLN-234200"},
    )
    assert policy.own_types()[0]["pattern"] == r"LN-\d{6}"
    c.post("/register/types", data={**sent, "search": "no"})
    kind = storage.custom_types()[0]
    assert policy.own_types() == [] and kind["words"] == ["loan_ref"] and kind["pattern"]  # kept for the next time
    assert [r["category"] for r in storage.register_rows()] == [kind["key"]]


def test_two_people_change_the_same_type(cm):
    c, storage = cm
    c.post("/register", data={**NEW, **ENTRY})
    kind = storage.custom_types()[0]
    seen = storage.type_version(kind)
    c.post("/register/types", data={"tid": kind["id"], "name": "Loan number", "search": "no", "seen": seen})
    r = c.post("/register/types", data={"tid": kind["id"], "name": "Loan code", "search": "no", "seen": seen})
    assert r.status_code == 409 and "Somebody changed this meanwhile" in r.text and "Loan code" in r.text
    assert storage.custom_types()[0]["name"] == "Loan number"


# ---------------------------------------------------------------- what must never be kept, and who may write
def test_a_planted_number_is_refused_and_is_nowhere(cm, tmp_path, caplog):
    c, storage = cm
    number = aadhaar(random.Random(5))
    pages = []
    with caplog.at_level(0):
        for value_ in (number, number.replace(" ", "")):
            for name in ("type_name", "type_words", "type_pattern", "type_examples"):
                sent = {
                    **NEW,
                    **ENTRY,
                    **SEARCHED,
                    name: f"loan {value_}" if name != "type_examples" else f"{value_}\n{value_}",
                }
                pages.append(c.post("/register", data=sent).text)
                old = {k.removeprefix("type_"): v for k, v in sent.items() if k.startswith("type_")}
                pages.append(c.post("/register/types", data=old).text)
                assert all("Aadhaar number" in p for p in pages[-2:]), name
    storage.db().commit()
    kept = b"".join(p.read_bytes() for p in Path(tmp_path).rglob("*") if p.is_file())
    for value_ in (number, number.replace(" ", "")):
        assert value_.encode() not in kept and value_ not in caplog.text and not [p for p in pages if value_ in p]
    assert not storage.custom_types() and not storage.register_rows()


def test_roles_and_html(env, cm):
    c, storage = cm
    reader = as_user(env, member(storage, "vik", ["viewer"])["id"])
    assert reader.post("/register", data={**NEW, **ENTRY}).status_code == 403 and not storage.custom_types()
    c.post("/register", data={**NEW, **ENTRY, "type_name": "<script>alert(1)</script> ref"})
    assert len(storage.custom_types()) == 1
    for page in (
        c.get("/records/register/entries"),
        reader.get("/records/register/entries"),
        c.get("/records/policies?step=protection"),
    ):
        assert "<script>alert(1)" not in page.text


def test_an_older_database_keeps_its_types_and_goes_on_searching_for_them(cm):
    import importlib

    c, storage = cm
    c.post("/register/types", data={"name": "Loan reference", "words": "loan_ref"})
    db = storage.db()
    db.execute("ALTER TABLE custom_types DROP COLUMN search")
    db.execute("PRAGMA user_version=0")  # as every database was before the numbered steps
    db.commit()
    before = dict(db.execute("SELECT * FROM custom_types").fetchone())
    db.close()
    importlib.reload(storage)
    (after,) = storage.custom_types()
    assert (
        after.pop("search") is True and {**after, "sensitive": int(after["sensitive"]), "words": "loan_ref"} == before
    )


def test_a_name_in_another_script_gets_a_clear_answer(cm):
    c, storage = cm
    r = c.post("/register", data={**NEW, **ENTRY, "type_name": "ऋण संख्या"})
    assert "Not saved yet" in r.text and "Write the name with Latin letters, for example Loan reference." in shown(r)
    assert not storage.custom_types() and not storage.register_rows()


def test_no_more_types_than_the_limit(cm):
    c, storage = cm
    for i in range(datatypes.MAX_TYPES):
        storage.custom_type_save(
            {"key": f"CUSTOM_X{i}", "name": f"Kind {i}", "sensitive": False, "pattern": "", "words": ["abc_x"]}, "me"
        )
    r = c.post("/register", data={**NEW, **ENTRY})
    assert f"up to {datatypes.MAX_TYPES} types" in r.text and not storage.register_rows()
