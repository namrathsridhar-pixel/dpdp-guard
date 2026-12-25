"""An optional open model may only add a hint beside what the rules say. It never changes, hides or decides a result."""

import copy
import json
import os

import pytest

from dpdp_guard import model_hints as H
from dpdp_guard.scanners import database, linkage, website_rules

ABOUT, OPEN = linkage.STATE_ABOUT, linkage.STATE_UNCHECKED
INSTALLED_AT = os.environ.get("DPDP_MODELS")  # read here: conftest.py clears every setting before a test


def says(words, sure=0.99):
    """A stand-in for the model: a word in a text -> what the model would say about it."""

    def marks(job, things):
        out = []
        for x in things:
            text = " | ".join(x) if isinstance(x, (list, tuple)) else x
            found = {k: sure for w, (j, k) in words.items() if j == job and w in text}
            if job == "facts" and found:
                found["any"] = sure
            out.append(found)
        return out

    return marks


@pytest.fixture
def model(monkeypatch):
    def use(words, sure=0.99):
        monkeypatch.setattr(H.model_reader, "name", lambda: "small")
        monkeypatch.setattr(H, "_marks", says(words, sure))

    return use


def column(c, state=ABOUT, reason="in a table about a person", type_=None, table="people"):
    return {"table": table, "column": c, "state": state, "reason": reason, "type": type_, "question": None}


def test_without_a_model_nothing_is_kept_and_nothing_changes(monkeypatch):
    monkeypatch.setattr(H.model_reader, "name", lambda: None)
    waiting = H.basket()
    H.keep(waiting, "people", "f_1", ["Asha Verma"] * 5)
    accounted = {"columns": [column("f_1")], "questions": []}
    before = copy.deepcopy(accounted)
    assert waiting is None and H.columns(accounted, waiting) == {} and accounted == before


def test_a_kind_is_suggested_in_plain_words(model):
    model({"Zzname": ("columns", "NAME")})
    waiting = H.basket()
    H.keep(waiting, "people", "f_1", ["Zzname One", "Zzname Two", "Zzname Three"])
    accounted = {"columns": [column("f_1")], "questions": []}
    said = H.columns(accounted, waiting)
    hint = accounted["columns"][0]["suggestion"]
    assert hint["kinds"] == ["NAME"] and hint["from"] == "values"
    assert "a person's name" in hint["text"] and "A model on this computer suggests" in hint["text"]
    assert hint["text"].endswith("A person should look.")
    assert (said["columns"], said["suggested"], said["left"]) == (1, 1, 0)


def test_the_state_and_the_reason_of_the_rules_stay(model):
    model({"Zzname": ("columns", "NAME"), "f_": ("names", "HEALTH")})
    accounted = {"columns": [column(f"f_{i}") for i in range(4)], "questions": []}
    before = copy.deepcopy(accounted["columns"])
    waiting = H.basket()
    H.keep(waiting, "people", "f_1", ["Zzname"] * 3 + ["Zzname B"])
    H.columns(accounted, waiting)
    for was, now in zip(before, accounted["columns"], strict=True):
        assert {k: v for k, v in now.items() if k != "suggestion"} == was and now["suggestion"]


@pytest.mark.parametrize(
    "known",
    [
        column("f_1", linkage.STATE_PROVEN, "20 of 20 have the format of a phone number", "PHONE"),
        column("f_1", linkage.STATE_LIKELY, "the column's name says a person's name", "NAME"),
        column("f_1", linkage.STATE_NOT, "a person said this table is not about people (A, 2026-01-01)"),
        column("f_1", ABOUT, "points at people.id (the person's record)"),
        column("f_1", ABOUT, "the row number of a record about a person"),
        column("f_1", ABOUT, "a record date of this person's row (confirm once for the whole database)"),
    ],
)
def test_the_model_is_not_asked_about_what_the_rules_know(model, known):
    model({"Zzname": ("columns", "NAME"), "f_1": ("names", "NAME")})
    waiting = H.basket()
    H.keep(waiting, "people", "f_1", ["Zzname One", "Zzname Two"])
    accounted = {"columns": [known], "questions": []}
    H.columns(accounted, waiting)
    assert "suggestion" not in accounted["columns"][0]


def test_delicate_facts_need_two_texts_that_say_it(model):
    model({"zzsugar": ("facts", "health")})
    plain = [f"Please ring the bell before you come, floor {i}" for i in range(20)]
    for sick, hint in ((0, False), (1, False), (2, True), (5, True)):
        waiting = H.basket()
        H.keep(waiting, "orders", "note", plain + [f"He has zzsugar, call before lunch {i}" for i in range(sick)])
        accounted = {"columns": [column("note", OPEN, "we could not tell", table="orders")], "questions": []}
        H.columns(accounted, waiting)
        x = accounted["columns"][0].get("suggestion")
        assert bool(x) == hint, sick
        if x:
            assert (x["from"], x["kinds"], x["count"], x["of"]) == ("texts", ["health"], sick, 20 + sick)
            assert f"{sick} of {20 + sick} texts" in x["text"] and "health" in x["text"]


def test_a_model_that_is_not_sure_says_nothing(model):
    model({"Zzname": ("columns", "NAME"), "zzsugar": ("facts", "health"), "f_1": ("names", "NAME")}, sure=0.7)
    waiting = H.basket()
    H.keep(waiting, "people", "f_1", ["Zzname One", "Zzname Two"])
    H.keep(waiting, "people", "f_2", ["He has zzsugar, call before lunch", "She has zzsugar, call after lunch"])
    accounted = {"columns": [column("f_1"), column("f_2")], "questions": []}
    H.columns(accounted, waiting)
    assert not any("suggestion" in c for c in accounted["columns"])


def test_numbers_alone_say_nothing(model):
    model({"3": ("columns", "AGE")})
    waiting = H.basket()
    for i, v in enumerate((["34", "43", "31"], [34, 43, 31], ["2024-03-01", "2023-11-30"], ["", "-", "N/A", None])):
        H.keep(waiting, "people", f"f_{i}", v)
    assert waiting == {}
    H.keep(waiting, "people", "f_9", ["34 years", "43 years"])
    assert len(waiting) == 1


def test_a_question_about_a_table_carries_the_hints_of_its_columns(model):
    model({"Zzname": ("columns", "NAME")})
    waiting = H.basket()
    H.keep(waiting, "t_9", "f_1", ["Zzname One", "Zzname Two"])
    H.keep(waiting, "t_8", "f_1", ["Steel pipe", "Copper wire"])
    accounted = {
        "columns": [column("f_1", OPEN, "we could not tell", table=t) for t in ("t_9", "t_8")],
        "questions": [
            {"kind": "table", "table": "t_9"},
            {"kind": "table", "table": "t_8"},
            {"kind": "bulk", "tables": ["t_9", "t_8"]},
        ],
    }
    H.columns(accounted, waiting)
    a, b, c = accounted["questions"]
    assert a["suggested"] == [{"table": "t_9", "column": "f_1", "says": "a person's name"}]
    assert "suggested" not in b and c["suggested"] == a["suggested"]


def test_columns_that_the_model_had_no_time_for_are_counted(model, monkeypatch):
    model({"Zzname": ("columns", "NAME")})
    waiting = H.basket()
    for i in range(30):
        H.keep(waiting, "people", f"f_{i}", [f"Zzname {i}", f"Zzname {i}{i}"])
    accounted = {"columns": [column(f"f_{i}") for i in range(30)], "questions": []}
    said = H.columns(accounted, waiting, seconds=0)
    assert said["left"] == 30 and "30 columns" in said["text"] and "not" in said["text"]
    accounted = {"columns": [column(f"f_{i}") for i in range(30)], "questions": []}
    assert H.columns(accounted, waiting, stopped=lambda: True)["left"] == 30


def test_a_model_that_breaks_never_breaks_a_scan(model, monkeypatch):
    model({})
    waiting = H.basket()
    H.keep(waiting, "people", "f_1", ["Asha Verma", "Ravi Das"])

    def broken(job, things):
        raise RuntimeError("Asha Verma could not be read")

    monkeypatch.setattr(H, "_marks", broken)
    accounted = {"columns": [column("f_1")], "questions": []}
    said = H.columns(accounted, waiting)
    assert (
        "could not be used" in said["text"]
        and "Asha" not in json.dumps(said)
        and "suggestion" not in json.dumps(accounted)
    )


# ---------------------------------------------------------------- a whole scan of a database


SECRETS = ["Zzname Meera Quill", "Zzname Tomas Birch", "Zzname Ilse Moor", "Zzname Pavan Teak"]


@pytest.fixture
def shop(tmp_path):
    import sqlite3

    at = tmp_path / "shop.db"
    db = sqlite3.connect(at)
    db.execute("create table customers (id integer primary key, email text, f_1 text, f_2 text, note text)")
    db.execute("create table t_9 (id integer primary key, f_3 text, f_4 text)")
    for i in range(40):
        sick = "zzsugar patient, call before lunch" if i % 4 == 0 else "please ring the bell twice"
        db.execute(
            "insert into customers values (?,?,?,?,?)",
            (i, f"user{i}@example.org", f"{SECRETS[i % 4]} {i}", "steel" if i % 2 else "copper", f"{sick} {i}"),
        )
        db.execute("insert into t_9 values (?,?,?)", (i, f"{SECRETS[i % 4]} {i + 900}", "blue" if i % 2 else "red"))
    db.commit()
    db.close()
    return f"sqlite:///{at}"


def without_hints(x):
    if isinstance(x, dict):
        return {k: without_hints(v) for k, v in x.items() if k not in ("suggestion", "suggested", "model")}
    return [without_hints(v) for v in x] if isinstance(x, list) else x


def comparable(result):
    """Times differ from run to run; everything else must not."""
    r = json.loads(json.dumps(result, default=sorted))
    for k in ("elapsed", "seconds", "elapsed_s", "duration_s"):
        r["stats"].pop(k, None)
    return r


def test_a_scan_says_the_same_with_and_without_a_model(shop, monkeypatch, model):
    monkeypatch.setattr(H.model_reader, "name", lambda: None)
    plain = comparable(database.scan_database(shop, max_values=100, time_budget_s=60))
    assert "suggestion" not in json.dumps(plain) and "model" not in plain["stats"]
    model({"Zzname": ("columns", "NAME"), "zzsugar": ("facts", "health")})
    helped = comparable(database.scan_database(shop, max_values=100, time_budget_s=60))
    assert without_hints(helped) == plain
    said = {(c["table"], c["column"]): c.get("suggestion", {}).get("kinds") for c in helped["inventory"]["columns"]}
    assert said[("customers", "f_1")] == ["NAME"] and said[("t_9", "f_3")] == ["NAME"]
    assert said[("customers", "note")] == ["health"] and said[("customers", "f_2")] is None
    assert said[("customers", "email")] is None and helped["stats"]["model"]["suggested"] == 3


def test_no_value_reaches_the_result(shop, model):
    model({"Zzname": ("columns", "NAME"), "zzsugar": ("facts", "health")})
    text = json.dumps(database.scan_database(shop, max_values=100, time_budget_s=60), default=sorted)
    assert "Zzname" not in text and "zzsugar" not in text and "Meera" not in text


# ---------------------------------------------------------------- a notice


NOTICE = """Privacy notice of a made-up shop

We use your name and phone number to deliver what you order.

7. Your choices
Zzwithdraw your yes at any time in the app.

We keep nothing longer than needed."""


def observed(text=NOTICE, lang="en"):
    url = "https://shop.example/privacy"
    page = {"url": "https://shop.example/", "ok": True, "path": "/", "forms": [], "links": [], "headers": {}}
    return {
        "start": {"url": "https://shop.example/", "ok": True},
        "pages": [page],
        "notice_docs": [{"url": url, "kind": "linked", "inspected": True, "text": text, "lang": lang}],
        "journeys": {},
        "scope": {},
    }


def test_a_notice_gets_a_pointer_and_keeps_its_outcome(model, monkeypatch):
    monkeypatch.setattr(H.model_reader, "name", lambda: None)
    plain = website_rules.evaluate(observed())
    H.notice(plain, observed())
    assert "suggestion" not in json.dumps(plain)
    model({"Zzwithdraw": ("notices", "1")})
    helped = website_rules.evaluate(observed())
    H.notice(helped, observed())
    assert without_hints(json.loads(json.dumps(helped))) == json.loads(json.dumps(plain))
    hint = [i.get("suggestion") for i in helped["rules"]["WEB-NOT-003"]["instances"]]
    assert "A model on this computer suggests" in hint[0] and hint[0].endswith("A person should look.")
    assert "section 7" in hint[0] and "%" in hint[0] and "Zzwithdraw" not in json.dumps(helped)
    others = [i for r, x in helped["rules"].items() if r != "WEB-NOT-003" for i in x["instances"]]
    assert not any("suggestion" in i for i in others)


def test_no_pointer_where_the_rules_found_it_or_the_notice_refuses(model):
    model({"withdraw": ("notices", "1"), "Withdraw": ("notices", "1")})
    for text in (
        "You can withdraw your consent at any time: write to privacy@shop.example or open Settings > Privacy.",
        "You cannot withdraw your consent once it is given.",
    ):
        o = observed(f"Privacy notice\n\nWe use your phone number to deliver your order.\n\n{text}")
        r = website_rules.evaluate(o)
        reasons = {i["reason"] for i in r["rules"]["WEB-NOT-003"]["instances"]}
        assert reasons & {"statement_and_route", "denied_or_unavailable"}, reasons
        H.notice(r, o)
        assert "suggestion" not in json.dumps(r)


def test_a_broken_model_never_breaks_a_website_scan(model, monkeypatch):
    model({})
    monkeypatch.setattr(H, "_marks", lambda job, things: 1 / 0)
    r = website_rules.evaluate(observed())
    said = H.notice(r, observed())
    assert "suggestion" not in json.dumps(r)
    assert "could not be used (ZeroDivisionError)" in said["text"] and "dpdp-guard models check" in said["text"]
    assert said["text"].endswith("No result depends on it.")


def test_the_model_says_what_it_did_with_a_notice(model, monkeypatch):
    model({"Zzwithdraw": ("notices", "1")})
    r = website_rules.evaluate(observed())
    said = H.notice(r, observed())
    assert said["name"] == "small" and said["suggested"] == 1 and "for 1" in said["text"] and not said["left"]
    assert "Its suggestions change no result." in said["text"] and said["asked"] >= 5
    assert [x["says"] for x in said["points"]] == ["how to take consent back"]
    assert "section 7" in said["points"][0]["at"]
    r = website_rules.evaluate(observed())
    said = H.notice(r, observed(), seconds=0)
    assert "suggestion" not in json.dumps(r) and said["left"] and "no time" in said["text"]
    monkeypatch.setattr(H.model_reader, "name", lambda: None)
    assert H.notice(website_rules.evaluate(observed()), observed()) == {}


# ---------------------------------------------------------------- on the screens


def test_the_screens_say_who_suggests_it_and_who_decides(shop, model):
    from dpdp_guard import report

    model({"Zzname": ("columns", "NAME"), "zzsugar": ("facts", "health")})
    r = report.run_scan(db_url=shop)
    for page in (report.render_html(r, "s1"), report.render_html(r, printable=True)):
        assert "A model on this computer suggests, from the values: a person&#39;s name. A person should look." in page
        assert "Its suggestions change no result." in page and "speak about health" in page
        assert "A model on this computer suggests: f_3 (a person&#39;s name). A person should look." in page
        assert "Zzname" not in page and "zzsugar" not in page


@pytest.mark.parametrize(
    ("before", "section"),
    [
        ("1. Who we are\nA shop.\n2. What we keep\nYour order.\n3. Who gets it\n", "3"),
        ("1 Who we are\nA shop.\n2 What we keep\n", "2"),
        ("1. Who we are\n1.1 The shop\n1.2 The office\n2. What we keep\n2.1 Orders\n", "2.1"),
        ("१. हम कौन हैं\n२. हम क्या रखते हैं\n", "2"),
        # look-alikes: a number at the start of a line that is no section
        ("1. Who we are\n2. How long\nWe keep an order for\n30 days after it is paid.\n", "2"),
        ("1. हम कौन हैं\n2. कब तक\n30 दिन के बाद हम इसे हटा देते हैं।\n", "2"),
        ("24 hours a day we are here.\n", ""),
        ("1 week after you order we send it.\n", ""),
        ("2024 was a good year.\n", ""),
        # a table of contents: the same headings come again
        ("1. Who we are\n2. What we keep\n3. Your rights\n1. Who we are\nA shop.\n2. What we keep\n", "2"),
        # a list inside a section: nobody can say what the next number belongs to, so no section is named
        ("1. Who we are\n2. What we keep\n1. your name\n2. your address\n3. your order\n", ""),
        ("Our privacy notice\nYour rights\n", ""),
    ],
)
def test_a_section_is_named_only_when_the_numbers_are_clear(before, section):
    text = before + "We hand your address to the courier.\n" + "Thank you for reading.\n" * 3
    said = H._place(text, len(before))
    assert said.endswith(f"(section {section})") if section else "section" not in said, said


SAID = [{"table": "list_9", "column": "Col_1", "says": "a person's name"}]


def test_a_file_gets_its_hints_under_the_names_that_people_know(tmp_path, model):
    from files_helpers import Made, put, scan, text
    from files_helpers import report as as_report

    from dpdp_guard import report

    model({"Zzname": ("columns", "NAME")})
    made = Made()
    names = [made.keep(f"Zzname {made.letters(6)}") for _ in range(40)]
    rows = [[f"{i}", n, "blue" if i % 2 else "red"] for i, n in enumerate(names)]
    put(tmp_path, "list 9.csv", text([["No", "Col 1", "Col 2"], *rows]))
    out = scan(tmp_path, made)  # fails when a value comes out
    assert out["stats"]["model"]["suggested"] == 1
    page = report.render_html(as_report(out), "s1")
    row = page[page.index('<tr data-c="Col_1"') :].split("</tr>")[0]
    assert ">Col 1<" in row and "A model on this computer suggests, from the values: a person&#39;s name." in row
    out["inventory"]["questions"] = [{"kind": "table", "table": "list_9", "columns": 3, "suggested": SAID}]
    page = report.render_html(as_report(out), "s1")
    assert "A model on this computer suggests: Col 1 (a person&#39;s name). A person should look." in page


def test_without_a_model_no_screen_mentions_one(shop, monkeypatch):
    from dpdp_guard import report

    monkeypatch.setattr(H.model_reader, "name", lambda: None)
    page = report.render_html(report.run_scan(db_url=shop), "s1")
    assert "model on this computer" not in page and "data-model" not in page


def test_the_report_says_no_ai_only_when_none_was_used():
    from dpdp_guard import report

    def line(**more):
        stats = {"columns_total": 3, "mode_values_per_column": 100, "free_text_columns": 2, **more}
        box = report.coverage_box({"stats": {"database": stats}})
        return next(x["text"] for x in box if x["title"] == "Names and addresses in text")

    assert line().endswith("A name outside the list is not found. No AI is used")
    said = line(model={"name": "small"})
    assert "No AI" not in said and said.endswith("The model on this computer only adds suggestions")


def test_the_website_report_shows_the_pointer(model, monkeypatch):
    from dpdp_guard import report
    from dpdp_guard.scanners.website import build_result

    model({"Zzwithdraw": ("notices", "1")})
    monkeypatch.setattr(report, "scan_website", lambda *a: build_result(copy.deepcopy(observed()), "fixture"))
    r = report.run_scan(site_url="https://shop.example/")
    for page in (report.render_html(r, "s1"), report.render_html(r, printable=True)):
        assert "A model on this computer suggests that this is said" in page and "Zzwithdraw" not in page
        assert "A model on this computer read the notice" in page and "Its suggestions change no result." in page
        assert "How to take consent back: about" in page, (
            "every pointer is listed, also of a check for information only"
        )
    monkeypatch.setattr(H.model_reader, "name", lambda: None)
    page = report.render_html(report.run_scan(site_url="https://shop.example/"), "s1")
    assert "model on this computer" not in page and "data-model" not in page


# ---------------------------------------------------------------- the lessons and the model itself


def test_the_lessons_belong_to_the_offered_model():
    from dpdp_guard import local_models

    lessons = H.lessons()
    assert local_models.catalogue()[lessons["model"]]["revision"] == lessons["revision"]
    assert {"notices", "facts", "values", "names"} == set(local_models.catalogue()[lessons["model"]]["for"])
    sizes = {"notices": 384, "facts": 384, "columns": 768, "names": 768}
    labels = {"notices": set(H.STATEMENTS), "facts": {*H.FACTS, "any"}, "columns": set(H.COLUMN_KINDS)}
    for job, size in sizes.items():
        lesson = lessons["jobs"][job]
        assert lesson["table"].shape == (size + 1, len(lesson["labels"])) and 0.5 < lesson["cut"] < 1
        assert abs(lesson["table"]).max() < 1000 and labels.get(job, set(lesson["labels"])) == set(lesson["labels"])


def test_every_kind_has_plain_words():
    assert not set(H.lessons()["jobs"]["names"]["labels"]) - set(H.NAME_KINDS), "a kind without words for the screen"


@pytest.mark.parametrize(
    ("name", "said"),
    [
        ("emp_DOBYear", "emp dob year"),
        ("customerFirstName", "customer first name"),
        ("addr_line2", "addr line 2"),
        ("ohrm.user-role", "ohrm user role"),
        ("मोबाइल_नंबर", "मोबाइल नंबर"),
    ],
)
def test_the_words_of_a_name(name, said):
    assert H.words(name) == said


def test_the_parts_of_a_notice_point_back_to_the_text():
    text = (
        "Privacy\n\n"
        + "We use your name to send your order. " * 40
        + "\n\n9.2 Children\nWe ask a parent first, always."
    )
    pieces = H.parts(text)
    assert all(len(p) <= 460 for _, p in pieces) and len(pieces) >= 5
    for at, p in pieces:
        assert " ".join(text[at : at + 60].split())[:15] == p[:15]
    assert H._place(text, pieces[-1][0]).endswith("(section 9.2)")
    assert "%" in H._place(text, pieces[-1][0]) and H._place(text, 0) == "at the top of the notice"


@pytest.fixture
def real(monkeypatch):
    """The model itself. Only where the owner of this computer has installed it: a test never downloads."""
    if INSTALLED_AT:
        monkeypatch.setenv("DPDP_MODELS", INSTALLED_AT)
    if not H.model_reader.name():
        pytest.skip("the optional model is not installed on this computer")
    return H.model_reader.get()


def test_the_real_model_reads_a_text_alone_as_among_others(real):
    texts = ["Asha Verma", "House 4, Lake Road, Bhopal", "मधुमेह", "x" * 5000, "a"]
    together = real.vectors(texts)
    assert abs(together - [real.vectors([t])[0] for t in texts]).max() < 1e-5
    assert abs((together**2).sum(1) - 1).max() < 1e-4


def test_the_real_model_opens_no_connection(real, monkeypatch, shop):
    import socket

    def closed(*a, **k):
        raise AssertionError("a connection was opened")

    monkeypatch.setattr(socket, "socket", closed)
    H.model_reader._LOADED.clear()
    accounted = {"columns": [column("f_1")], "questions": []}
    waiting = H.basket()
    H.keep(waiting, "people", "f_1", ["Harini Sundar", "Jaspal Virk", "Rohini Kelkar", "Navin Toppo", "Gopal Dhakad"])
    H.columns(accounted, waiting)
    assert accounted["columns"][0]["suggestion"]["kinds"] == ["NAME"]
