"""Lost access must never look like a repair (specs/17): a gap in a database or in files closes only when every place
where it was open was read again. Made-up values only.

SQLite stands in for a database that hides tables: the switch is dialects.lists_every_table. The same steps run on real
servers in tests/integration/test_lost_access_live.py."""

import json
import random
import sqlite3

import pytest
from files_helpers import Made, put, text, xlsx

from dpdp_guard import diff, record, report, scenarios
from dpdp_guard.scanners import access, database, dialects, repaired, sampling

DAY = 86400
RULE = "DB-SEC-001"


class World:
    """A made-up shop in a SQLite file, and the scans of it, one each day."""

    def __init__(self, path, monkeypatch):
        self.path, self.mp, self.r, self.history = path, monkeypatch, random.Random(3), []
        self.do("CREATE TABLE orders(id INTEGER PRIMARY KEY, city TEXT, created_at TEXT)")
        self.do("INSERT INTO orders VALUES(?,?,?)", [(i, "Pune", "2026-11-02") for i in range(60)])
        self.bad("dealers")

    def do(self, sql, rows=None):
        with sqlite3.connect(self.path) as c:
            c.executemany(sql, rows) if rows is not None else c.execute(sql)
        c.close()

    def bad(self, table, column="aadhaar_number"):
        self.do(f"CREATE TABLE {table}(id INTEGER PRIMARY KEY, full_name TEXT, {column} TEXT, created_at TEXT)")
        rows = [(i, "Asha Rao", scenarios.aadhaar_like(self.r), "2026-11-02") for i in range(60)]
        self.do(f"INSERT INTO {table} VALUES(?,?,?,?)", rows)

    def mask(self, table):
        self.do(f"UPDATE {table} SET aadhaar_number = 'XXXXXXXX' || substr(aadhaar_number, 9)")

    def scan(self, hides=True, mode="standard", said=None):
        self.mp.setattr(dialects, "lists_every_table", lambda _: not hides)
        rep = report.run_scan(db_url=f"sqlite:///{self.path}", mode=mode)
        n = len(self.history) + 1
        e = json.loads(json.dumps(record.entry(rep))) | {"id": f"s{n}", "at": n * DAY, "rep": rep}
        self.history.append(e | ({"said": said} if said else {}))
        return self.history[-1]

    def answer(self, table, said, column=""):
        self.history[-1]["said"] = [{"table": table, "column": column, "said": said, "who": "Asha", "at": 9.0 * DAY}]

    def gap(self, rule=RULE):
        return next(g for g in record.gaps(self.history) if g["rule_id"] == rule)

    def status(self, rule=RULE):
        return self.gap(rule)["status"]


@pytest.fixture
def shop(tmp_path, monkeypatch):
    return World(tmp_path / "shop.db", monkeypatch)


# ---------------------------------------------------------------- which databases hide a table
def test_only_a_tested_engine_counts_as_one_that_lists_every_table():
    assert all(dialects.lists_every_table(x) for x in ("postgresql", "sqlite", "files"))
    for hides in ("mysql", "mariadb", "mssql", "oracle", "mongodb", "another one"):
        assert not dialects.lists_every_table(hides)


# ---------------------------------------------------------------- the table
def test_a_table_that_is_not_listed_any_more_is_not_a_repair(shop):
    assert shop.scan()["results"][RULE]["s"] == "fix"
    shop.do("DROP TABLE dealers")
    assert shop.scan()["results"][RULE]["s"] == "pass"  # it speaks about what was read
    g = shop.gap()
    assert g["status"] == "unchecked" and [m["table"] for m in g["missing"]] == ["dealers"]
    assert record.STATUS["unchecked"] == "Not checked again"
    assert not record.changes(shop.history)["s2"]["fixed"] and record.totals([g])["open"] == 1


def test_a_dropped_table_no_longer_applies_where_every_table_is_listed(shop):
    shop.scan(hides=False)
    shop.do("DROP TABLE dealers")
    shop.scan(hides=False)
    assert shop.status() == "gone" and record.totals(record.gaps(shop.history))["fixed"] == 0


@pytest.mark.parametrize("hides", [True, False])
def test_a_real_repair_is_still_fixed(shop, hides):
    """Look-alikes: the same table with masked values, an erased cell, and an unrelated table that is gone."""
    shop.scan(hides)
    shop.mask("dealers")
    shop.do("DROP TABLE orders")
    shop.scan(hides)
    g = shop.gap()
    assert g["status"] == "fixed" and g["end"]["id"] == "s2" and not g.get("missing")
    assert record.changes(shop.history)["s2"]["fixed"].count(RULE) == 1


def test_erased_cells_in_a_table_that_was_read_are_a_repair(shop):
    shop.scan()
    shop.do("UPDATE dealers SET aadhaar_number = NULL")
    shop.scan()
    assert shop.status() == "fixed"


def test_a_table_without_rows_now_was_not_checked_again(shop):
    shop.scan(hides=False)
    shop.do("DELETE FROM dealers")
    shop.scan(hides=False)
    assert shop.status() == "unchecked"


@pytest.mark.parametrize("hides, status", [(True, "unchecked"), (False, "gone")])
def test_a_column_that_is_not_there_any_more(shop, hides, status):
    shop.scan(hides)
    shop.do("ALTER TABLE dealers DROP COLUMN aadhaar_number")
    shop.scan(hides)
    g = shop.gap()
    assert g["status"] == status
    if hides:
        assert [(m["table"], m["column"]) for m in g["missing"]] == [("dealers", "aadhaar_number")]


def test_one_repaired_and_one_lost_is_not_fixed(shop):
    shop.bad("agents")
    shop.scan()
    shop.mask("agents")
    shop.do("DROP TABLE dealers")
    shop.scan()
    assert shop.status() == "unchecked" and [m["table"] for m in shop.gap()["missing"]] == ["dealers"]


def test_lost_while_another_place_stays_open_is_not_forgotten(shop):
    """dealers is lost first; agents is repaired later: the pass of the third scan says nothing about dealers."""
    shop.bad("agents")
    shop.scan()
    shop.do("DROP TABLE dealers")
    assert shop.scan()["results"][RULE]["s"] == "fix" and shop.status() == "open"
    shop.mask("agents")
    shop.scan()
    assert shop.status() == "unchecked"


def test_repaired_one_after_the_other_is_fixed(shop):
    shop.bad("agents")
    shop.scan()
    shop.mask("dealers")
    shop.scan()
    shop.mask("agents")
    shop.scan()
    assert shop.status() == "fixed"


def test_lost_then_readable_and_still_bad_is_the_same_gap(shop):
    shop.scan()
    shop.do("DROP TABLE dealers")
    assert shop.scan()["results"][RULE]["s"] == "pass" and shop.status() == "unchecked"
    shop.bad("dealers")
    shop.scan()
    (g,) = [g for g in record.gaps(shop.history) if g["rule_id"] == RULE]
    assert (g["status"], g["first"]["id"], g["times"], g["scans"]) == ("open", "s1", 0, 2)
    assert RULE not in record.changes(shop.history)["s3"]["new"] + record.changes(shop.history)["s3"]["back"]


def test_a_scan_that_ran_out_of_time_closes_nothing(shop, monkeypatch):
    shop.scan()
    shop.mask("dealers")
    from dpdp_guard import modes

    monkeypatch.setitem(modes.MODES["standard"], "db_seconds", 1)
    monkeypatch.setattr(database, "TIME_BUDGET_S", 0)
    e = shop.scan()
    assert e["state"] == "partial" and "dealers" in e["looked"]["unread"] and shop.status() == "unchecked"


def test_a_table_left_out_by_a_person_was_not_checked_again(shop):
    """The choice comes with the connectors. Its entry is the same: the table is there, and was not read."""
    shop.scan()
    shop.mask("dealers")
    e = shop.scan()
    del e["looked"]["tables"]["dealers"]
    e["looked"]["unread"].append("dealers")
    g = shop.gap()
    assert g["status"] == "unchecked" and not g.get("missing")  # it is there: nobody needs to say why


# ---------------------------------------------------------------- what an entry keeps
def test_an_entry_holds_every_place_and_only_names(shop):
    for n in range(5):
        shop.bad(f"agents_{n}")
    e = shop.scan()
    row = e["results"][RULE]
    assert len(row["w"]) == 3 and row["n"] == 6 and len(row["p"]) == 6
    assert ["dealers", "aadhaar_number"] in row["p"] and set(e["looked"]["tables"]) >= {"orders", "dealers"}
    with sqlite3.connect(shop.path) as c:
        values = [v for r in c.execute("SELECT full_name, aadhaar_number FROM dealers") for v in r]
    said = json.dumps({k: v for k, v in e.items() if k != "rep"})
    assert not any(v in said for v in values)


@pytest.mark.parametrize("drop, status", [("", "fixed"), ("city", "unchecked"), ("orders", "unchecked")])
def test_with_more_places_than_an_entry_keeps_everything_must_be_read_again(shop, monkeypatch, drop, status):
    monkeypatch.setattr(record, "PLACES", 2)
    for n in range(3):
        shop.bad(f"agents_{n}")
    row = shop.scan()["results"][RULE]
    assert len(row["p"]) == 2 and row["n"] == 4 and row["more"]
    for t in ("dealers", "agents_0", "agents_1", "agents_2"):
        shop.mask(t)
    if drop:
        shop.do("DROP TABLE orders" if drop == "orders" else "ALTER TABLE orders DROP COLUMN city")
    shop.scan()
    assert shop.status() == status


# ---------------------------------------------------------------- entries from before this change
def old(e, tables=None):
    """The same entry as an older version wrote it."""
    out = {k: v for k, v in e.items() if k != "looked"} | {"v": 1}
    out["results"] = {r: {k: v for k, v in x.items() if k != "p"} for r, x in e["results"].items()}
    out["read"] = {"tables": tables or e["read"]["tables"]}
    return out


def test_an_old_entry_can_still_be_read(shop):
    shop.scan()
    shop.mask("dealers")
    shop.scan()
    shop.history[0] = old(shop.history[0])
    assert shop.status() == "fixed"  # same number of tables, and its place was read again
    shop.history[1] = old(shop.history[1])
    assert shop.status() == "fixed"


def test_an_old_entry_with_fewer_tables_or_a_missing_place_stays_open(shop):
    shop.scan()
    shop.do("DROP TABLE dealers")
    shop.scan()
    a, b = shop.history
    shop.history = [old(a), old(b)]
    assert shop.status() == "unchecked"
    shop.bad("agents")
    shop.mask("agents")
    c = shop.scan()
    shop.history = [old(a), c]  # as many tables as before, but not the same
    assert a["read"]["tables"] == c["read"]["tables"] and shop.status() == "unchecked"


# ---------------------------------------------------------------- what a person can say
def test_deleted_on_purpose_is_never_fixed_and_counts_only_for_this_absence(shop):
    shop.scan()
    shop.do("DROP TABLE dealers")
    shop.scan()
    shop.answer("dealers", "deleted")
    g = shop.gap()
    assert g["status"] == "gone" and g["by"]["who"] == "Asha"
    T = record.totals(record.gaps(shop.history))
    assert T["fixed"] == 0 and T["back"] == 0 and not record.changes(shop.history)["s2"]["fixed"]
    shop.scan()  # still away: the answer still counts
    assert shop.status() == "gone" and shop.gap()["end"]["id"] == "s2"
    shop.bad("dealers")
    shop.scan()  # it is back and as bad as before: the answer no longer applies
    (g,) = [g for g in record.gaps(shop.history) if g["rule_id"] == RULE]
    assert (g["status"], g["first"]["id"], g["times"]) == ("open", "s1", 0) and "by" not in g and "end" not in g
    shop.do("DROP TABLE dealers")
    shop.scan()  # away again: a new absence needs a new answer
    assert shop.status() == "unchecked" and [m["table"] for m in shop.gap()["missing"]] == ["dealers"]


def test_a_table_that_comes_back_clean_was_repaired(shop):
    shop.scan()
    shop.do("DROP TABLE dealers")
    shop.scan()
    shop.answer("dealers", "deleted")
    shop.bad("dealers")
    shop.mask("dealers")
    shop.scan()
    assert shop.status() == "fixed"


def test_we_lost_the_right_stays_open(shop):
    shop.scan()
    shop.do("DROP TABLE dealers")
    shop.scan()
    shop.answer("dealers", "lost")
    g = shop.gap()
    assert g["status"] == "unchecked" and g["missing"][0]["said"] == "lost"


def test_an_answer_for_one_of_two_tables_is_not_enough(shop):
    shop.bad("agents")
    shop.scan()
    shop.do("DROP TABLE dealers")
    shop.do("DROP TABLE agents")
    shop.scan()
    shop.answer("dealers", "deleted")
    assert shop.status() == "unchecked"


def test_the_last_table_that_was_deleted_can_be_answered_too(shop):
    """No table with a value is left, so the check could not run at all."""
    shop.do("DROP TABLE orders")
    shop.do("CREATE TABLE counters(id INTEGER)")
    shop.scan()
    shop.do("DROP TABLE dealers")
    assert shop.scan()["results"][RULE]["s"] != "pass"
    assert shop.status() == "unchecked"
    shop.answer("dealers", "deleted")
    assert shop.status() == "gone"


def test_the_spreadsheet_never_gives_a_day_of_repair_to_something_that_is_gone(shop):
    import csv
    import io

    shop.scan()
    shop.do("DROP TABLE dealers")
    shop.scan()
    shop.answer("dealers", "deleted")
    (row,) = csv.DictReader(io.StringIO(record.gaps_csv([shop.gap() | {"source": "Shop"}])))
    assert row["Status"] == "No longer applies" and not row["Fixed on"] and not row["Days to fix"]
    assert not row["Scan that confirmed the fix"] and "deleted on purpose" in row["Said by a person"]
    assert "Asha" in row["Said by a person"]


# ---------------------------------------------------------------- the line at the top of a result
def test_the_result_names_the_tables_that_were_not_there(shop):
    shop.bad("agents")
    a = shop.scan()
    assert not record.lost([], a)
    shop.do("DROP TABLE dealers")
    b = shop.scan()
    assert record.lost([a], b) == {"tables": ["dealers"], "earlier": False}
    c = shop.scan()
    assert record.lost([a, b], c) == {"tables": ["dealers"], "earlier": True}  # still true at the next scan
    shop.history = [a, b]
    shop.answer("dealers", "deleted")
    assert not record.lost(shop.history, c)
    d = shop.scan(hides=False)
    assert not record.lost([a, c], d)  # known to be deleted: said once, at the first scan without it


# ---------------------------------------------------------------- row rules: only a part of a table was read
def ruled(monkeypatch, *tables):
    monkeypatch.setattr(access, "row_rules", lambda conn, backend: {(None, t) for t in tables})


def test_a_table_with_row_rules_is_named_and_never_passed(shop, monkeypatch):
    """The rows that the account may not see are bad; the ones it sees are clean."""
    shop.scan()
    shop.mask("dealers")  # what this account sees
    ruled(monkeypatch, "dealers")
    e = shop.scan()
    assert e["state"] == "partial" and e["looked"]["part"] == ["dealers"] and shop.status() == "unchecked"
    checks = e["rep"]["checks"]
    assert not [r for r, c in checks.items() if r.startswith("DB-") and c["outcome"] == "Passed"]
    assert "dealers" in " ".join(checks[RULE]["evidence"]) and "row rule" in " ".join(checks[RULE]["evidence"])
    assert any("dealers" in x and "row rule" in x for x in e["rep"]["errors"])
    assert "row rule" in e["rep"]["meta"]["target_status"]["database"]["reason"]


def test_what_is_failed_stays_failed_under_row_rules(shop, monkeypatch):
    ruled(monkeypatch, "dealers")
    e = shop.scan()
    assert e["rep"]["checks"][RULE]["outcome"] == "Failed" and shop.status() == "open"


def test_checks_that_do_not_apply_are_not_said_about_hidden_rows(shop, monkeypatch):
    shop.do("DROP TABLE dealers")
    assert shop.scan()["rep"]["checks"]["DB-CHD-001"]["outcome"] == "Not Applicable"
    ruled(monkeypatch, "orders")
    assert shop.scan()["rep"]["checks"]["DB-CHD-001"]["outcome"] == "Not Tested"


def test_row_rules_that_cannot_be_asked_for_are_said(shop, monkeypatch):
    def broken(conn, backend):
        raise access.CannotTell

    monkeypatch.setattr(access, "row_rules", broken)
    e = shop.scan()
    assert e["state"] == "partial" and any("row rule" in x for x in e["rep"]["errors"])


# ---------------------------------------------------------------- each table is decided by itself
def refused(monkeypatch, *tables):
    """This account lost the right to read these tables, but the database still lists them (as PostgreSQL does)."""
    real = sampling.fetch

    def fetch(conn, backend, name, *a, **k):
        if any(t in name for t in tables):
            raise PermissionError
        return real(conn, backend, name, *a, **k)

    monkeypatch.setattr(sampling, "fetch", fetch)


NO_DATE = "DB-RET-001"


def undated(shop, table):
    """Another gap: a table about people without a date."""
    shop.do(f"CREATE TABLE {table}(id INTEGER PRIMARY KEY, full_name TEXT, mobile TEXT)")
    shop.do(f"INSERT INTO {table} VALUES(?,?,?)", [(i, "Asha Rao", f"98{i:08d}") for i in range(60)])


@pytest.mark.parametrize("limit", [ruled, refused])
def test_the_gap_of_another_table_can_be_fixed_and_the_one_here_is_not_checked_again(shop, monkeypatch, limit):
    undated(shop, "agents")
    first = shop.scan()["results"]
    assert first[RULE]["s"] == "fix" and first[NO_DATE]["s"] in ("fix", "check")
    shop.mask("dealers")  # as far as this account can see
    shop.do("ALTER TABLE agents ADD COLUMN created_at TEXT")
    shop.do("UPDATE agents SET created_at = '2026-11-02'")
    limit(monkeypatch, "dealers")
    e = shop.scan()
    assert e["state"] == "partial"
    assert shop.status(NO_DATE) == "fixed" and shop.status(RULE) == "unchecked"
    checks = e["rep"]["checks"]
    for rule in (RULE, NO_DATE):  # it covers the other table too: not passed for the whole database
        assert checks[rule]["outcome"] == "Not Tested" and "dealers" in " ".join(checks[rule]["evidence"])
    assert "dealers" in e["rep"]["meta"]["target_status"]["database"]["reason"]


@pytest.mark.parametrize("limit", [ruled, refused])
def test_the_same_check_in_the_other_table_is_fixed_and_still_not_passed(shop, monkeypatch, limit):
    """dealers was clean; the gap was only in agents."""
    shop.mask("dealers")
    shop.bad("agents")
    assert shop.scan()["results"][RULE]["p"] == [["agents", "aadhaar_number"]]
    shop.mask("agents")
    limit(monkeypatch, "dealers")
    e = shop.scan()
    assert shop.status() == "fixed" and e["results"][RULE]["s"] == "untested"
    assert record.changes(shop.history)["s2"]["fixed"] == [RULE]
    said = diff.changes(e["rep"], shop.history[0]["rep"])
    assert any("fixed where it was open" in x for x in said["better"]) and not any(RULE in x for x in said["lines"])


@pytest.mark.parametrize("limit", [ruled, refused])
def test_a_gap_in_both_tables_stays_until_both_were_read(shop, monkeypatch, limit):
    shop.bad("agents")
    shop.scan()
    shop.mask("agents")
    shop.mask("dealers")
    with monkeypatch.context() as m:
        limit(m, "dealers")
        shop.scan()
        assert shop.status() == "unchecked"
    shop.scan()
    assert shop.status() == "fixed"


@pytest.mark.parametrize("limit", [ruled, refused])
def test_a_gap_that_is_not_repaired_stays_open(shop, monkeypatch, limit):
    """Look-alike: the other table was read completely, and it is as bad as before."""
    shop.bad("agents")
    shop.mask("dealers")
    shop.scan()
    limit(monkeypatch, "dealers")
    assert shop.scan()["results"][RULE]["s"] == "fix" and shop.status() == "open"


def test_a_place_that_was_only_partly_read_is_not_forgotten_while_another_stays_open(shop, monkeypatch):
    """The second scan still fails in agents. What it could not see in dealers must be read again too."""
    shop.bad("agents")
    shop.scan()
    shop.mask("dealers")
    with monkeypatch.context() as m:
        ruled(m, "dealers")
        assert shop.scan()["results"][RULE]["s"] == "fix"
        shop.mask("agents")
        shop.scan()
        assert shop.status() == "unchecked"
    shop.scan()
    assert shop.status() == "fixed"


def test_a_table_of_which_only_some_rows_were_read_is_not_fixed_by_this(shop, monkeypatch):
    """The other table is so large that only a sample is read: not every place was read completely."""
    shop.mask("dealers")
    shop.bad("agents")
    shop.scan()
    shop.mask("agents")
    monkeypatch.setenv("DPDP_DB_SAMPLE_ROWS", "20")
    ruled(monkeypatch, "dealers")
    searched = repaired.SECONDS
    monkeypatch.setattr(repaired, "SECONDS", 0)  # and nobody searched every row either (test_every_row_proof.py)
    shop.scan()
    assert shop.status() == "unchecked"
    monkeypatch.setattr(repaired, "SECONDS", searched)
    shop.scan()  # now every row was searched: that is the proof
    assert shop.status() == "fixed"


def test_no_time_left_closes_nothing_also_not_in_another_table(shop, monkeypatch):
    shop.mask("dealers")
    shop.bad("agents")
    shop.scan()
    shop.mask("agents")
    ruled(monkeypatch, "dealers")
    monkeypatch.setattr(database, "TIME_BUDGET_S", 0)
    shop.scan()
    assert shop.status() == "unchecked"


def test_a_check_that_was_left_out_closes_nothing(shop, monkeypatch):
    shop.mask("dealers")
    shop.bad("agents")
    shop.scan()
    shop.mask("agents")
    ruled(monkeypatch, "dealers")
    e = shop.scan()
    rep = {**e["rep"], "meta": {**e["rep"]["meta"], "left_out": [RULE]}}
    shop.history[-1] |= json.loads(json.dumps(record.entry(rep)))
    assert shop.status() == "unchecked"


@pytest.mark.parametrize("limit", [ruled, refused])
def test_the_register_is_not_passed_for_a_table_that_was_not_read_whole(shop, monkeypatch, limit):
    from dpdp_guard import register

    row = {"purpose": "Orders", "basis": "Consent", "retention": "2 years"}
    of = lambda e, rows: next(i for i in register.compare(e["rep"], rows) if i["rule_id"] == "REG-001")
    e = shop.scan()
    rows = [row | {"category": k} for d in of(e, [])["declare"] for k in d["key"].split("|")]
    assert of(e, rows)["outcome"] == "Passed"
    limit(monkeypatch, "dealers")
    item = of(shop.scan(), rows)
    assert item["outcome"] == "Not Tested" and "dealers" in " ".join(item["evidence"])


def test_the_top_of_the_result_names_every_table_also_when_there_are_many(shop, monkeypatch):
    many = [f"branch_{n:02}" for n in range(12)]
    for t in many:
        shop.do(f"CREATE TABLE {t}(id INTEGER PRIMARY KEY, city TEXT, created_at TEXT)")
    ruled(monkeypatch, *many)
    page = report.render_html(shop.scan()["rep"])
    top = page[page.index('id="partly"') : page.index("About this scan")]
    assert all(t in top for t in many) and "row rules" in top


# ---------------------------------------------------------------- files
@pytest.fixture
def folder(tmp_path):
    made, root = Made(), tmp_path / "exports"
    root.mkdir()
    put(root, "a/customers.csv", text(made.people(40)))
    put(root, "b/customers.csv", text(made.people(40)))
    put(root, "staff.xlsx", xlsx({"Old": made.people(40), "New": [["City"], *([["Pune"]] * 30)]}))
    return root


def looked(root, n):
    rep = report.run_scan(files=(str(root), "files:///exports"))
    return record.entry(rep) | {"id": f"s{n}", "at": n * DAY}


def test_a_file_or_a_sheet_that_is_gone_is_not_a_repair(folder):
    """Two files have the same name: when one is removed, the other gets its name in the scan."""
    made = Made(9)
    first = looked(folder, 1)
    assert "a/customers.csv" in first["looked"]["tables"] and "staff.xlsx, sheet Old" in first["looked"]["tables"]
    clean = [["Name", "Aadhaar No.", "City"], *([made.name(), "XXXXXXXX1234", "Pune"] for _ in range(40))]
    (folder / "a" / "customers.csv").unlink()
    put(folder, "b/customers.csv", text(clean))
    put(folder, "staff.xlsx", xlsx({"New": [["City"], *([["Pune"]] * 30)]}))
    second = looked(folder, 2)
    assert second["results"][RULE]["s"] == "pass"
    (g,) = [g for g in record.gaps([first, second]) if g["rule_id"] == RULE]
    assert g["status"] == "gone"  # a folder lists every file, so these are really gone; never fixed


def test_files_that_were_cleaned_are_fixed(folder):
    made = Made(9)
    first = looked(folder, 1)
    clean = [["Name", "Mobile No.", "Aadhaar No.", "City", "Joined On"]]
    clean += [[made.name(), "XXXXXX12", "XXXXXXXX1234", "Pune", "2026-01-02"] for _ in range(40)]
    for name in ("a/customers.csv", "b/customers.csv"):
        put(folder, name, text(clean))
    put(folder, "staff.xlsx", xlsx({"Old": clean, "New": [["City"], *([["Pune"]] * 30)]}))
    (g,) = [g for g in record.gaps([first, looked(folder, 2)]) if g["rule_id"] == RULE]
    assert g["status"] == "fixed"


# ---------------------------------------------------------------- SQL Server and Oracle: stand-ins, no real server
class StandIn:
    """Answers one question about row rules the way the official pages describe it."""

    def __init__(self, rows=(), version=(16, 0), right=1, refuse=False):
        self.rows, self.right, self.refuse, self.asked, self.dialect = rows, right, refuse, [], self
        self.server_version_info = version

    normalize_name = staticmethod(str.lower)

    def begin_nested(self):
        from contextlib import nullcontext

        return nullcontext()

    def execute(self, sql):
        self.asked.append(str(sql))
        if self.refuse:
            raise RuntimeError("refused")
        return self if "HAS_PERMS_BY_NAME" in str(sql) else list(self.rows)

    def scalar(self):
        return self.right


def test_sql_server_and_oracle_are_asked_for_their_row_rules():
    c = StandIn([("dbo", "dealers")])
    assert access.row_rules(c, "mssql") == {("dbo", "dealers")} and "sys.security_policies" in c.asked[0]
    c = StandIn([("SHOP", "DEALERS")], version=(19, 0))
    assert access.row_rules(c, "oracle") == {("shop", "dealers")} and "EXEMPT ACCESS POLICY" in c.asked[0]


def test_an_older_sql_server_has_no_row_rules_and_mysql_is_never_asked():
    for c, backend in ((StandIn(version=(12, 0), refuse=True), "mssql"), (StandIn(refuse=True), "mysql")):
        assert access.row_rules(c, backend) == set() and not access.rules_unseen(c, backend) and not c.asked


def test_a_refusal_is_never_read_as_no_rules():
    for backend in ("postgresql", "mssql", "oracle"):
        with pytest.raises(access.CannotTell):
            access.row_rules(StandIn(refuse=True), backend)


@pytest.mark.parametrize("right, unseen", [(1, False), (0, True)])
def test_an_account_that_may_not_see_the_rules_of_sql_server_is_told(right, unseen):
    assert access.rules_unseen(StandIn(right=right), "mssql") is unseen


def test_the_result_says_when_the_rules_cannot_be_seen(shop, monkeypatch):
    monkeypatch.setattr(access, "rules_unseen", lambda conn, backend: True)
    rep = shop.scan()["rep"]
    assert "VIEW DEFINITION" in rep["inventory"]["database"]["row_rules_unseen"]
    assert "VIEW DEFINITION" in report.render_html(rep, printable=True)


@pytest.mark.parametrize("change", ["broken file", "closed folder", "unknown kind"])
def test_a_file_that_cannot_be_opened_any_more_is_not_gone(tmp_path, monkeypatch, change):
    """The file is still there. What it held was not read again."""
    import os

    made, root = Made(), tmp_path / "exports"
    root.mkdir()
    put(root, "list.csv", text([["City"], *([["Pune"]] * 30)]))
    put(root, "old/staff.xlsx", xlsx({"Old": made.people(40)}))
    first = looked(root, 1)
    assert first["results"][RULE]["s"] == "fix"
    if change == "broken file":
        put(root, "old/staff.xlsx", b"PK\x03\x04 not a workbook")
    elif change == "unknown kind":
        (root / "old" / "staff.xlsx").rename(root / "old" / "staff.bak")
    else:
        real = os.scandir

        def scandir(path):
            if str(path).endswith("old"):
                raise PermissionError
            return real(path)

        monkeypatch.setattr(os, "scandir", scandir)
    second = looked(root, 2)
    (g,) = [g for g in record.gaps([first, second]) if g["rule_id"] == RULE]
    assert g["status"] == ("gone" if change == "unknown kind" else "unchecked"), (second["state"], second["looked"])
