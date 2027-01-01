"""The data register as activities (activities.py): a period in words becomes a number, a unit and a start only when the text
says so, older entries become proposals that count for nothing, and confirming one without a change changes no result."""

import json
import random
import sqlite3

import pytest

from dpdp_guard import activities, declared, demo, issues, migrations, policy, register, scenarios, storage

HINDI = "ग्राहक को ऑर्डर भेजने के लिए"


@pytest.fixture
def db(tmp_path, monkeypatch):
    import importlib

    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    importlib.reload(storage)
    yield storage
    storage.db().close()


def entry(category, purpose="", basis="", retention="", shared="", note="", at=""):
    return {"category": category, "purpose": purpose, "basis": basis, "basis_note": note, "retention": retention, "shared_with": shared, "collected_at": at}  # fmt: skip


def fill(db, rows):
    with db.together() as conn:
        return [db.register_put(conn, r, "Asha") for r in rows]


CONSENT, WORK = register.BASES[0], register.BASES[3]
ROWS = [
    entry("NAME", "Delivery", CONSENT, "3 years after the last order", "Parcel Co, CloudHost India", at="Checkout"),
    entry("PHONE", "delivery ", CONSENT, "3 years after the last order", "Parcel Co"),
    entry("ADDRESS", "Delivery", CONSENT, "", "Parcel Co"),
    entry("PHONE", "Advertising", CONSENT, "8 years", "Meta"),
    entry("BANK", "Salaries", WORK, "7 years after the person leaves"),
    entry("EMAIL", "", "", ""),
    entry("DOB", "", "", ""),
]


# ---------------------------------------------------------------- a period in words
@pytest.mark.parametrize(
    "words, n, unit, start",
    [
        ("3 years after the last order", 3, "year", "the last order"),
        ("90 days", 90, "day", ""),
        ("Kept for 1 year after the course.", 1, "year", "the course"),
        ("18 months from the last sign-in", 18, "month", "the last sign-in"),
        ("7-year", 7, "year", ""),
        ("2 weeks since the visit", 2, "week", "the visit"),
    ],
)
def test_a_clear_period_is_a_number_a_unit_and_a_start(words, n, unit, start):
    p = activities.period(words)
    assert (p["n"], p["unit"], p["start"], p["words"]) == (n, unit, start, "")
    assert declared.period_days(activities.said(p)) == declared.period_days(words)


@pytest.mark.parametrize(
    "words",
    [
        "1 year or 8 years",
        "30 days after 3 years",
        "as long as needed",
        "3 साल तक",
        "3 years as the RBI asks",
        "5 years after 31 March 2027",
        "two years",
        "as long as the contract runs, " * 70 + "then we look again",
    ],
)
def test_what_is_not_clear_stays_in_the_words_of_the_person(words):
    p = activities.period(words)
    assert p["n"] is None and p["words"] == words and activities.said(p) == words


@pytest.mark.parametrize("nothing", ["", None, "n/a", "tbd", "-", "  "])
def test_an_empty_period_stays_empty(nothing):
    assert activities.said(activities.period(nothing)) == ""


# ---------------------------------------------------------------- proposals
def test_entries_with_one_purpose_and_one_basis_are_one_proposal(db):
    fill(db, ROWS)
    found = {
        p["name"]: [d["category"] for d in p["data"]] for p in activities.proposals(activities.waiting()) if p["name"]
    }
    assert found == {"Delivery": ["ADDRESS", "NAME", "PHONE"], "Advertising": ["PHONE"], "Salaries": ["BANK"]}
    assert sum(not p["name"] for p in activities.proposals(activities.waiting())) == 2  # without a purpose: each alone
    assert activities.every() == [] and not activities.moved()  # nothing was saved


def test_every_old_entry_is_in_exactly_one_proposal():
    for seed in range(20):
        r = random.Random(seed)
        rows = [
            entry(
                r.choice(["NAME", "PHONE", "EMAIL"]),
                r.choice(["", "A", "a", HINDI, "tbd"]),
                r.choice(["", CONSENT, WORK]),
                r.choice(["", "1 year", "1 year or 2"]),
            )  # fmt: skip
            | {"id": f"r{n}"}
            for n in range(12)
        ]
        ids = [i for p in activities.proposals(rows) for i in p["ids"]]
        assert sorted(ids) == sorted(x["id"] for x in rows)
        for p in activities.proposals(rows):
            kinds = [x["category"] for x in p["old"]]
            assert len(kinds) == len(set(kinds)) and len({x["basis"] for x in p["old"]}) == 1


def test_nothing_is_made_up(db):
    fill(db, ROWS)
    for p in activities.proposals(activities.waiting()):
        assert not p["people"] and not p["clause"] and not p["vendors"] and not p["systems"] and not p["nobody"]
    (delivery,) = [p for p in activities.proposals(activities.waiting()) if p["name"] == "Delivery"]
    assert delivery["keep"] == {"n": 3, "unit": "year", "start": "the last order", "words": ""}
    shared = {d["category"]: d["shared_words"] for d in delivery["data"]}
    assert shared == {"NAME": "Parcel Co, CloudHost India", "PHONE": "Parcel Co", "ADDRESS": "Parcel Co"}
    (ads,) = [p for p in activities.proposals(activities.waiting()) if p["name"] == "Advertising"]
    assert ads["keep"]["start"] == ""  # "8 years" does not say after what
    assert activities.missing(delivery) == [
        activities.ASKED["people"],
        activities.ASKED["keep"],
        activities.ASKED["others"],
    ]


def test_a_long_text_keeps_every_word(db):
    long = "We send the order and " + "keep the customer informed, " * 80
    fill(db, [entry("NAME", HINDI, CONSENT, "1 year or 8 years", "कूरियर कंपनी")])
    storage._exec("UPDATE data_register SET purpose=? WHERE 1", (long.strip(),))
    (p,) = activities.proposals(activities.waiting())
    assert p["purpose"] == long.strip() and len(p["name"]) <= 120 and p["name"].endswith("…")
    assert p["keep"]["words"] == "1 year or 8 years" and p["data"][0]["shared_words"] == "कूरियर कंपनी"


# ---------------------------------------------------------------- what the checks read
def results(org="default"):
    """Everything that reads the register, as text: the checks of the register, the limits of a scan, the issues."""
    rows = storage.register_rows(org)
    kinds = {"NAME": {"where": "a"}, "PHONE": {}, "PASSPORT": {}}
    seen = [("App", {"types": kinds, "services": {"Meta Pixel": "x", "Hotjar": "y"}})]
    own = issues.of_records(rows, {}, (), seen)
    db = policy.database_policy({}, org)
    return json.dumps(  # "delivery" and "Delivery" are one purpose: capital letters may become the same
        {
            "issues": sorted((i["title"], i["result"], i["where"]) for i in own),
            "limits": db["retention_days"],
            "uses": db.get("retention_uses"),
            "declared": db["declared"],
            "compare": [(i["rule_id"], i["outcome"], i["evidence"]) for i in register.compare({}, rows)],
        },
        sort_keys=True,
    ).lower()


@pytest.mark.parametrize(
    "rows",
    [
        [],
        ROWS,
        demo.demo_register_rows(),
        *[scenarios.register_rows(s) for s in scenarios.SCENARIOS],
        [
            entry("NAME", HINDI, CONSENT, "1 year or 8 years", "कूरियर कंपनी"),
            entry("PHONE", HINDI, "", "30 days after 3 years", note="Our contract with the customer"),
            entry("EMAIL", HINDI, "", "3 साल", note="Our contract with the customer"),
            entry("EMAIL", "x" * 300, CONSENT, "12 months"),
        ],
    ],
    ids=["empty", "shop", "academy", *scenarios.SCENARIOS, "odd texts"],
)
def test_confirming_everything_without_a_change_changes_no_result(db, rows):
    fill(db, rows)
    before = results()
    assert activities.rows(storage.register_rows(old=True)) == storage.register_rows(old=True)
    for p in activities.proposals(activities.waiting()):
        activities.confirm(p["ids"], activities._only_old(p), "Asha")
        assert results() == before  # also while only some of them are confirmed
    assert activities.waiting() == [] and len(storage.register_rows(old=True)) == len(rows)
    for a in activities.every():
        activities.take_back(a["id"], "Asha")
    assert results() == before and len(activities.waiting()) == len(rows) and activities.every() == []


def test_an_open_issue_stays_the_same_issue(db):
    fill(db, [r | {"purpose": r["purpose"].strip().capitalize()} for r in ROWS])
    numbers = lambda: {i["id"] for i in issues.of_records(storage.register_rows(), {}, ())}  # noqa: E731
    before = numbers()
    for p in activities.proposals(activities.waiting()):
        activities.confirm(p["ids"], activities._only_old(p), "Asha")
    assert before and numbers() == before


def test_a_suggestion_counts_for_nothing(db):
    fill(db, ROWS[:1])
    before = results()
    body = activities.proposal(activities.waiting()) | {"name": "Send a newsletter", "purpose": "News"}
    activities.save(activities._only_old(body), "Asha", state="suggested")
    assert results() == before


def test_splitting_and_joining(db):
    fill(db, ROWS)
    old = {(r["category"], r["purpose"]): r for r in activities.waiting()}
    part = [old["NAME", "Delivery"]]  # one of the three entries of "Delivery"
    activities.confirm([part[0]["id"]], activities._only_old(activities.proposal(part)), "Asha")
    (rest,) = [p for p in activities.proposals(activities.waiting()) if p["name"].strip().lower() == "delivery"]
    assert [d["category"] for d in rest["data"]] == ["ADDRESS", "PHONE"]
    both = activities.proposal([old["PHONE", "Advertising"], old["BANK", "Salaries"]])
    assert both["differ"] and both["basis"] == ""  # two legal bases: the person chooses, we do not
    assert {d["category"]: (d["keep"] or both["keep"])["n"] for d in both["data"]} == {"PHONE": 8, "BANK": 7}


def test_nobody_confirms_an_entry_twice_or_one_that_is_gone(db):
    fill(db, ROWS[:2])
    (p,) = activities.proposals(activities.waiting())
    storage.register_delete(p["ids"][0], "Ravi")
    with pytest.raises(storage.Changed):
        activities.confirm(p["ids"], activities._only_old(p), "Asha")
    assert activities.every() == [] and not activities.moved()
    (p,) = activities.proposals(activities.waiting())
    activities.confirm(p["ids"], activities._only_old(p), "Asha")
    with pytest.raises(storage.Changed):
        activities.confirm(p["ids"], activities._only_old(p), "Asha")


def test_an_activity_has_a_history_and_nobody_saves_over_a_change(db):
    fill(db, ROWS[:2])
    (p,) = activities.proposals(activities.waiting())
    aid = activities.confirm(p["ids"], activities._only_old(p), "Asha")
    first = activities.one(aid)
    activities.save(first | {"name": "Deliver orders"}, "Ravi", aid=aid, seen=first["mark"])
    with pytest.raises(storage.Changed):
        activities.save(first | {"name": "Something else"}, "Meera", aid=aid, seen=first["mark"])
    from dpdp_guard import records

    past = records.history("activity", aid)
    assert [(h["by"], (h["was"] or {}).get("name"), h["became"]["name"]) for h in past] == [
        ("Ravi", "Delivery", "Deliver orders"),
        ("Asha", None, "Delivery"),
    ]
    activities.save(activities.one(aid), "Meera", aid=aid)  # nothing is different: no line in the history
    assert len(records.history("activity", aid)) == 2
    activities.delete(aid, "Ravi")
    assert records.history("activity", aid)[0]["became"] is None and activities.every() == []
    assert activities.waiting() == [] and len(storage.register_rows(old=True)) == 2  # still there to read


def test_an_own_type_that_is_removed_or_comes_back_takes_the_activities_along(db):
    kind = {"key": "CUSTOM_LOAN", "name": "Loan number", "sensitive": False, "pattern": "", "words": ["loan_no"]}
    tid = storage.custom_type_save(kind, "Asha")
    ids = fill(db, [entry("CUSTOM_LOAN", "Loans", CONSENT, "3 years"), entry("NAME", "Loans", CONSENT, "3 years")])
    (p,) = activities.proposals(activities.waiting())
    activities.confirm(ids, activities._only_old(p), "Asha")
    storage.custom_type_delete(tid, "Asha", keep=True)
    assert {r["category"] for r in storage.register_rows()} == {"NAME", "TEXT:Loan number"}
    tid = storage.custom_type_save(kind, "Asha")
    assert {r["category"] for r in storage.register_rows()} == {"NAME", "CUSTOM_LOAN"}
    storage.custom_type_delete(tid, "Asha")
    assert {r["category"] for r in storage.register_rows()} == {"NAME"}


# ---------------------------------------------------------------- the step of the database
def test_the_step_makes_the_tables_and_changes_no_entry(tmp_path):
    from contextlib import closing

    with closing(sqlite3.connect(tmp_path / "old.db")) as c:
        c.row_factory = sqlite3.Row
        storage.tables(c)
        for n, r in enumerate(ROWS):
            c.execute("INSERT INTO data_register(id, org_id, category, purpose, basis, retention, shared_with) VALUES(?,?,?,?,?,?,?)", (str(n), "default", r["category"], r["purpose"], r["basis"], r["retention"], r["shared_with"]))  # fmt: skip
        before = [tuple(r) for r in c.execute("SELECT * FROM data_register")]
        step = dict(migrations.STEPS)["Activities, vendors and notices"]
        for _ in range(2):  # safe to run when the tables are there
            step(c)
        names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"activities", "activity_data", "vendors", "activity_vendors", "notices", "activity_systems", "register_moved", "records_history"} <= names  # fmt: skip
        assert [tuple(r) for r in c.execute("SELECT * FROM data_register")] == before
        assert not c.execute("SELECT COUNT(*) FROM activities").fetchone()[0]


# ---------------------------------------------------------------- the demo goes completely
def test_remove_demo_data_takes_the_activities_of_the_demo_along(db):
    from dpdp_guard import demo_data

    mine = fill(db, [entry("PASSPORT", "Travel", WORK, "1 year")])
    demo.load_demo_data("register", "Asha")
    made = []
    for p in activities.proposals(activities.waiting()):
        made.append((p["name"], activities.confirm(p["ids"], activities._only_old(p), "Asha")))
    changed = activities.one(made[1][1])
    activities.save(changed | {"people": ["employees"]}, "Asha", aid=changed["id"])
    plan = demo_data.plan(what="register")
    assert len(plan["records"]["activity"]) == len(made) - 2  # not my own one, and not the one I changed
    assert [x["name"] for x in plan["changed"]] == [changed["name"]]
    demo_data.remove("Asha", what="register", changed=[plan["changed"][0]["key"]])
    left = activities.every()
    assert [a["name"] for a in left] == ["Travel"] and [r["id"] for r in storage.register_rows(old=True)] == mine
    assert [r["category"] for r in storage.register_rows()] == ["PASSPORT"]
    assert not demo_data.plan(what="register")["any"]
