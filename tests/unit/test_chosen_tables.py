"""A person can leave tables out of a scan (specs/18). They are named, never read, never passed and never repaired.
Made-up values only."""

import json
import random
import sqlite3

import pytest

from dpdp_guard import record, register, report, scenarios
from dpdp_guard.scanners import chosen, database

DAY, RULE = 86400, "DB-SEC-001"


class World:
    def __init__(self, path):
        self.path, self.r, self.history = path, random.Random(5), []
        self.do("CREATE TABLE orders(id INTEGER PRIMARY KEY, city TEXT, created_at TEXT)")
        self.do("INSERT INTO orders VALUES(?,?,?)", [(i, "Pune", "2026-11-02") for i in range(60)])
        self.people("customers", masked=True)

    def do(self, sql, rows=None):
        with sqlite3.connect(self.path) as c:
            c.executemany(sql, rows) if rows is not None else c.execute(sql)
        c.close()

    def people(self, table, masked=False):
        self.do(f"CREATE TABLE {table}(id INTEGER PRIMARY KEY, full_name TEXT, aadhaar_number TEXT, created_at TEXT)")
        number = lambda: "XXXXXXXX1234" if masked else scenarios.aadhaar_like(self.r)
        self.do(f"INSERT INTO {table} VALUES(?,?,?,?)", [(i, "Asha Rao", number(), "2026-11-02") for i in range(60)])

    def scan(self, out=(), known=None, **policy):
        pol = {"tables": chosen.clean(out, known, new=known is None)} | policy
        rep = report.run_scan(db_url=f"sqlite:///{self.path}", mode="standard", db_policy=pol)
        n = len(self.history) + 1
        self.history.append(json.loads(json.dumps(record.entry(rep))) | {"id": f"s{n}", "at": n * DAY})
        return rep

    def gap(self, rule=RULE):
        return next(g for g in record.gaps(self.history) if g["rule_id"] == rule)


@pytest.fixture
def shop(tmp_path):
    return World(tmp_path / "shop.db")


def results(rep):
    return {k: v | {"status": v["outcome"]} for k, v in rep["checks"].items() if k.startswith("DB-")}


def test_a_table_that_was_left_out_is_never_read(shop, monkeypatch):
    shop.people("dealers")
    asked = []
    real = database.sampling.fetch
    monkeypatch.setattr(
        database.sampling, "fetch", lambda c, b, table, *a: asked.append(table) or real(c, b, table, *a)
    )
    rep = shop.scan(["dealers"])
    db = rep["inventory"]["database"]
    assert asked and not [t for t in asked if "dealers" in t]
    assert not [c for c in db["columns"] if c["table"] == "dealers"] and not rep["errors"]
    assert db["chosen"] == {"left": ["dealers"], "new": []}
    assert rep["meta"]["run_state"] == "complete"


def test_no_result_speaks_about_the_whole_database_then(shop):
    shop.people("dealers")
    before = results(shop.scan())
    assert before[RULE]["status"] == "Failed" and not any("Left out" in str(r) for r in before.values())
    after = results(shop.scan(["dealers"]))
    assert after[RULE]["status"] == "Passed"
    for rid, r in after.items():
        if r["status"] == "Passed":
            assert "Left out by you: dealers" in " ".join(r["evidence"]), rid
        assert r["status"] != "Not Applicable" or rid == "DB-SEC-004", rid


def test_leaving_nothing_out_changes_nothing(shop):
    """Look-alike: a choice in which every table is ticked, and a name that is no table."""
    plain = report.run_scan(db_url=f"sqlite:///{shop.path}", mode="standard", db_policy={})
    for rep in (shop.scan(), shop.scan(["gone_long_ago"]), shop.scan(known=["orders", "customers"])):
        assert rep["checks"] == plain["checks"] and "chosen" not in rep["inventory"]["database"]


def test_a_new_table_is_read_unless_new_ones_are_not_wanted(shop):
    known = ["orders", "customers"]
    shop.people("dealers")
    assert results(shop.scan())[RULE]["status"] == "Failed"
    rep = shop.scan(known=known)
    assert rep["inventory"]["database"]["chosen"] == {"left": ["dealers"], "new": ["dealers"]}
    assert results(rep)[RULE]["status"] == "Passed"


def test_a_gap_in_a_table_that_was_left_out_later_was_not_checked_again(shop):
    shop.people("dealers")
    shop.scan()
    shop.scan(["dealers"])
    assert shop.gap()["status"] == "unchecked" and record.STATUS["unchecked"] == "Not checked again"
    assert record.totals([shop.gap()])["fixed"] == 0
    shop.do("UPDATE dealers SET aadhaar_number = 'XXXXXXXX1234'")
    shop.scan()
    assert shop.gap()["status"] == "fixed"


def test_a_gap_elsewhere_still_closes(shop):
    """Look-alike: the table that was left out never had this gap."""
    shop.people("dealers")
    shop.scan(["orders"])
    shop.do("UPDATE dealers SET aadhaar_number = 'XXXXXXXX1234'")
    shop.scan(["orders"])
    assert shop.gap()["status"] == "fixed"


def children(shop, own=""):
    shop.do(f"CREATE TABLE students(id INTEGER PRIMARY KEY, full_name TEXT, date_of_birth TEXT, created_at TEXT{own})")
    rows = [(i, "Asha Rao", f"2016-0{i % 9 + 1}-11", "2026-11-02", *(["no"] if own else [])) for i in range(60)]
    shop.do(f"INSERT INTO students VALUES({','.join('?' * len(rows[0]))})", rows)
    shop.do("CREATE TABLE parental_consents(id INTEGER PRIMARY KEY, student_id INTEGER, status TEXT, created_at TEXT)")
    shop.do("INSERT INTO parental_consents VALUES(?,?,?,?)", [(i, i, "granted", "2026-11-02") for i in range(60)])


NO_YES = "there is no parent's or guardian's yes"


def said(rep):
    r = results(rep)["DB-CHD-001"]
    return r["status"], " ".join(r["evidence"])


def test_nobody_says_that_a_yes_is_missing_when_the_answers_were_left_out(shop):
    children(shop)
    assert said(shop.scan())[0] == "Passed"
    status, text = said(shop.scan(["parental_consents"]))
    assert status == "Needs Review" and NO_YES not in text and "that you left out: parental_consents" in text


def test_a_no_in_the_childs_own_row_still_counts(shop):
    children(shop, ", parental_consent TEXT")
    shop.do("DROP TABLE parental_consents")
    assert NO_YES in said(shop.scan(["orders"]))[1]


def test_a_missing_yes_is_still_said_when_nothing_was_left_out(shop):
    children(shop)
    shop.do("DROP TABLE parental_consents")
    assert NO_YES in said(shop.scan())[1]


def test_the_register_says_what_was_left_out():
    rep = {
        "findings": [],
        "inventory": {
            "database": {
                "tables": [
                    {"name": "customers", "columns": [{"name": "email", "category": "EMAIL", "values": {"EMAIL": 5}}]}
                ],
                "looked": {"part": [], "refused": []},
                "chosen": {"left": ["dealers"], "new": []},
            }
        },
    }
    row = {"id": "1", "category": "EMAIL", "purpose": "orders", "basis": "consent", "retention": "365 days"}
    it = next(i for i in register.compare(rep, [row]) if i["rule_id"] == "REG-001")
    assert it["outcome"] == "Passed" and "Left out by you: dealers" in " ".join(it["evidence"])


# ---------------------------------------------------------------- the choice itself
def test_a_choice_that_is_too_long_is_refused_and_not_cut():
    """A cut list would read a table that somebody left out."""
    with pytest.raises(ValueError, match="too many"):
        chosen.clean([f"t{i}" for i in range(chosen.MOST + 1)])
    assert chosen.clean(["b", "a", "a", ""]) == {"out": ["a", "b"], "known": None}
    assert (
        chosen.empty(None) and chosen.empty(chosen.clean([])) and not chosen.empty(chosen.clean([], ["a"], new=False))
    )


def test_the_sentence_names_the_tables():
    assert chosen.words([]) == ""
    assert chosen.words(["a"]).startswith("Left out by you: a.")
    assert "t0, t1" in chosen.words([f"t{i}" for i in range(12)]) and "and 2 more" in chosen.words(["x"] * 12)


def test_the_list_of_rows_to_fix_does_not_mix_up_the_two(shop):
    """In-depth: the time that is left and the tables that were left out had the same name once."""
    shop.people("dealers")
    shop.people("agents")
    rows: list = []
    pol = {"tables": chosen.clean(["agents"])}
    rep = report.run_scan(db_url=f"sqlite:///{shop.path}", mode="deep", db_policy=pol, locate=rows.extend)
    assert rep["inventory"]["database"]["chosen"]["left"] == ["agents"]
    assert rows and "agents" not in json.dumps(rows, default=str)


def test_the_overview_names_a_table_that_was_left_out_once(shop):
    """The top of the result names it. The list "What we did not see" does not repeat it in every line."""
    from dpdp_guard import findings, points

    shop.people("dealers")
    rep = shop.scan(["dealers"])
    unseen = findings.build(rep, points.compute(rep))["unseen"]
    assert unseen and not any("Left out by you" in x or "dealers" in x for x in unseen)
    assert any("Left out by you: dealers" in " ".join(c.get("evidence") or []) for c in rep["checks"].values())
