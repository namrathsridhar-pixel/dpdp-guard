"""The 16 categories: what a column about a person is about, also when its exact type is not known. Labels only."""

import json
import sqlite3

import pytest
import yaml

from dpdp_guard import categories as C
from dpdp_guard import datatypes, places, report, rulepack
from dpdp_guard.scanners import database, linkage

NAMES = datatypes.ColumnClassifier()


def about(column, note=""):
    return C.of_column(column, NAMES.classify(column), note)[0]


def test_sixteen_categories_and_every_type_has_one():
    every = C.every()
    assert len(every) == 16 and all(c["label"] and c["holds"] and c["group"] for c in every)
    assert {c["key"] for c in every if c["care"]} == {"HEALTH", "BODY", "BACKGROUND", "LEGAL", "SECRETS"}
    assert not [t for t in rulepack.load()["pii"]["categories"] if not C.of_type(t)]


def test_the_word_file_holds_words_only():
    """A bare no or on in YAML is a yes/no value: the short form for "number" was lost that way."""
    raw = yaml.safe_load((rulepack.ROOT / "dictionaries/categories.yaml").read_text(encoding="utf-8"))
    assert all(isinstance(k, str) and isinstance(v, str) for k, v in raw["short"].items())
    for c in raw["categories"]:
        for k in ("first", "last", "strong", "runs", "heads", "words", "weak", "tables"):
            assert all(isinstance(w, str) for w in c.get(k) or []), (c["key"], k)
            if k != "tables":
                assert not [w for w in c.get(k) or [] if "_" in w], (c["key"], k)


@pytest.mark.parametrize(
    "column,key",
    [
        # the words of a name
        ("mother_tongue", "PERSONAL_DETAILS"),
        ("rider_code", "ID_NUMBERS"),
        ("membershipNo", "ID_NUMBERS"),
        ("twitter_handle", "CONTACT"),
        ("last_pickup_point", "LOCATION"),
        ("emi_amount", "MONEY"),
        ("vaccination_date", "HEALTH"),
        ("embryo_grade", "HEALTH"),
        ("profile_photo", "BODY"),
        ("political_party", "BACKGROUND"),
        ("joining_date", "WORK_EDUCATION"),
        ("court_case_no", "LEGAL"),
        ("marketing_consent_at", "LEGAL"),
        ("wishlist_items", "BEHAVIOUR"),
        ("call_transcript", "MESSAGES"),
        ("browser_version", "ONLINE"),
        ("reset_token", "SECRETS"),
        ("churn_probability", "SCORES"),
        ("order_status", "RECORD_HISTORY"),
        ("updated_by", "RECORD_HISTORY"),
        # what beats what
        ("hiv_status", "HEALTH"),
        ("travel_history", "LOCATION"),
        ("patient_name", "PERSONAL_DETAILS"),
        ("diagnosis_notes", "MESSAGES"),
        ("credit_score", "SCORES"),
        # short forms and slips of the hand
        ("srch_term", "BEHAVIOUR"),
        ("sess_tkn", "SECRETS"),
        ("religon", "BACKGROUND"),
        ("ocupation", "WORK_EDUCATION"),
        ("annl_incm", "MONEY"),
        ("wa_no", "CONTACT"),
        # nothing to go by
        ("fld_07", None),
        ("attr3", None),
        ("val1", None),
        # words that look like others
        ("accent", None),
        ("document_scan", "MESSAGES"),
        ("device_fingerprint", "ONLINE"),
    ],
)
def test_what_a_name_says(column, key):
    assert about(column) == key


@pytest.mark.parametrize(
    "note,key",
    [
        ("weight in kg taken at triage desk", "BODY"),
        ("scholarship status of the learner", "LEGAL"),
        ("illness in the family", "HEALTH"),
        ("caste as written on the certificate", "BACKGROUND"),
        ("used by the nightly job", None),
        ("", None),
    ],
)
def test_the_note_in_the_database_explains_a_name_that_says_nothing(note, key):
    assert C.of_column("fld_07", None, note) == ((key, "note") if key else (None, ""))


def test_a_name_that_speaks_is_not_overruled_by_a_note():
    assert C.of_column("diagnosis", "HEALTH", "salary band")[0] == "HEALTH"
    assert C.of_column("shift_start", None, "health and safety")[0] == "WORK_EDUCATION"


@pytest.mark.parametrize(
    "table,key",
    [
        ("hiv_clinic_visits", "HEALTH"),
        ("public.vaccinations", "HEALTH"),
        ("consent_records", "LEGAL"),
        ("orders", "BEHAVIOUR"),
        ("table_7", None),
        ("customers", None),
    ],
)
def test_what_a_whole_table_is_about(table, key):
    assert C.of_table(table) == key


def test_the_text_of_a_note_is_never_kept():
    key = (None, "members")
    cols = {key: [("full_name", "TEXT"), ("fld_07", "TEXT")]}
    notes = {(key, "fld_07"): "blood group of Asha Verma, ask at 9876543210"}
    r = linkage.account(cols, {}, {key: {}}, {(key, "full_name"): "NAME"}, {}, {}, notes=notes)
    got = {c["column"]: (c.get("category"), c.get("category_by")) for c in r["columns"]}
    assert got == {"full_name": ("PERSONAL_DETAILS", "type"), "fld_07": ("HEALTH", "note")}
    assert "Asha" not in str(r) and "9876543210" not in str(r)


@pytest.fixture(scope="module")
def clinic(tmp_path_factory):
    p = tmp_path_factory.mktemp("c") / "clinic.db"
    c = sqlite3.connect(p)
    c.executescript("""
        create table patients(id integer primary key, full_name text, mobile text, mother_tongue text, seat_choice text);
        create table hiv_clinic_visits(id integer primary key, patient_id integer references patients(id), fld_07 text,
          visited_at text);
        create table products(id integer primary key, title text, weight_kg integer);
    """)
    for i in range(60):
        c.execute("insert into patients values(?,?,?,?,?)", (i, "Asha Verma", f"98{10000000 + i}", "x", "y"))
        c.execute("insert into hiv_clinic_visits values(?,?,?,?)", (i, i, "A", "2026-01-01"))
        c.execute("insert into products values(?,?,?)", (i, "chair", 4))
    c.commit()
    return f"sqlite:///{p}"


def test_a_scan_labels_people_and_leaves_things_alone(clinic):
    d = database.scan_database(clinic, max_values=100, time_budget_s=60)
    got = {(c["table"], c["column"]): c.get("category") for c in d["inventory"]["columns"]}
    assert got["patients", "mother_tongue"] == "PERSONAL_DETAILS" and got["patients", "seat_choice"] == "BEHAVIOUR"
    assert got["patients", "mobile"] == "CONTACT" and got["hiv_clinic_visits", "fld_07"] is None
    assert not [k for k, v in got.items() if k[0] == "products" and v], "a chair has no body weight"
    assert d["inventory"]["structure"]["hiv_clinic_visits"]["about"] == "HEALTH"
    assert "about" not in d["inventory"]["structure"]["products"]


def test_a_category_changes_no_result(clinic, monkeypatch):
    signals = lambda: [  # noqa: E731
        (s["rule_id"], s.get("confidence"), s["evidence"].get("snippet"))
        for s in database.scan_database(clinic, max_values=100, time_budget_s=60)["signals"]
    ]
    with_them = signals()
    monkeypatch.setattr(C, "of_column", lambda *a: (None, ""))
    assert signals() == with_them


def test_the_screens_show_it(clinic):
    r = report.run_scan(db_url=clinic)
    html = report.render_html(r, "s1")
    assert "The table is about: <b>Health</b>" in html and 'data-cat="BEHAVIOUR"' in html
    assert '<option value="PERSONAL_DETAILS">Personal and family details (2)</option>' in html
    assert 'data-cat-link="CONTACT">Contact</a>' in html and "Listed by name only" in html
    old = json.loads(json.dumps(r, default=list))
    for c in old["inventory"]["database"]["columns"]:
        c.pop("category", None)
    html = report.render_html(old, "s1")
    assert "Who they are" in html and "data-cat-link=" not in html, "a report from before the categories"


def test_the_overview_puts_the_worst_first():
    entries = [
        {"table": "t", "column": "a", "category": "CONTACT", "type": "EMAIL"},
        {"table": "t", "column": "b", "category": "MONEY", "type": "CARD"},
        {"table": "t", "column": "c", "category": "BEHAVIOUR"},
    ]
    bad = {"key": "t.b", "status": "fix", "title": "Card numbers in plain text"}
    got = places._by_category([bad], entries, {"EMAIL": {"label": "Email"}, "CARD": {"label": "Payment card"}})
    assert [(g["title"], g["status"], g["what"]) for g in got] == [
        ("Money and property", "fix", "1 column: Payment card"),
        ("Contact", "ok", "1 column: Email"),
        ("Behaviour and preferences", "", "1 column"),
    ]
