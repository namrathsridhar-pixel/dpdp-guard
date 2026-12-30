"""The same with real servers (specs/17). Each part runs only when the address of a server is given, with an account that
may create databases and users:

    LOST_ACCESS_PG_URL     postgresql://postgres:...@127.0.0.1:5432/postgres
    LOST_ACCESS_MYSQL_URL  mysql://root:...@127.0.0.1:3306/

Run on PostgreSQL 16 and MariaDB 10.11. Made-up data only."""

import json
import os
import random

import pytest
from sqlalchemy import create_engine, text

from dpdp_guard import record, report, scenarios

RULE = "DB-SEC-001"
NAME, USER, WORD = "lost_access_test", "lost_access_reader", "made-up-7"


class Server:
    def __init__(self, url):
        self.url, self.history = url, []

    def run(self, *sql, inside=True):
        url = self.url.rsplit("/", 1)[0] + "/" + (NAME if inside else self.url.rsplit("/", 1)[1])
        # not the engine of the scanner: that one may only read
        eng = create_engine(
            url.replace("postgresql://", "postgresql+pg8000://").replace("mysql://", "mysql+pymysql://")
        )
        with eng.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
            for s in sql:
                c.execute(text(s))
        eng.dispose()

    def fill(self, table, rows=60, bad=60):
        r = random.Random(5)
        cells = [
            f"({i}, 'Asha Rao', '{scenarios.aadhaar_like(r) if i < bad else 'XXXXXXXX1234'}', '2026-11-02', "
            f"'{'ours' if i >= bad else 'other'}')"
            for i in range(rows)
        ]
        self.run(
            f"CREATE TABLE {table}(id INT PRIMARY KEY, full_name VARCHAR(80), aadhaar_number VARCHAR(20), "
            "created_at DATE, branch VARCHAR(10))",
            f"INSERT INTO {table} VALUES {', '.join(cells)}",
        )

    def scan(self):
        head, tail = self.url.split("://")[0], self.url.split("@")[1].rsplit("/", 1)[0]
        rep = report.run_scan(db_url=f"{head}://{USER}:{WORD}@{tail}/{NAME}", mode="standard")
        assert WORD not in json.dumps(rep, default=str)
        n = len(self.history) + 1
        self.history.append(json.loads(json.dumps(record.entry(rep))) | {"id": f"s{n}", "at": n * 86400, "rep": rep})
        return self.history[-1]

    def gap(self):
        return next(g for g in record.gaps(self.history) if g["rule_id"] == RULE)


@pytest.fixture
def pg():
    url = os.environ.get("LOST_ACCESS_PG_URL")
    if not url:
        pytest.skip("no PostgreSQL server given")
    s = Server(url)
    drop = (f"DROP DATABASE IF EXISTS {NAME}", f"DROP ROLE IF EXISTS {USER}")
    s.run(*drop, f"CREATE ROLE {USER} LOGIN PASSWORD '{WORD}'", f"CREATE DATABASE {NAME}", inside=False)
    s.fill("orders", bad=0)
    s.fill("dealers")
    s.run(f"GRANT SELECT ON orders, dealers TO {USER}")
    yield s
    s.run(*drop, inside=False)


@pytest.fixture
def maria():
    url = os.environ.get("LOST_ACCESS_MYSQL_URL")
    if not url:
        pytest.skip("no MariaDB or MySQL server given")
    s = Server(url)
    drop = (f"DROP DATABASE IF EXISTS {NAME}", f"DROP USER IF EXISTS '{USER}'@'%'")
    s.run(*drop, f"CREATE DATABASE {NAME}", f"CREATE USER '{USER}'@'%' IDENTIFIED BY '{WORD}'", inside=False)
    s.fill("orders", bad=0)
    s.fill("dealers")
    s.run(f"GRANT SELECT ON {NAME}.orders TO '{USER}'@'%'", f"GRANT SELECT ON {NAME}.dealers TO '{USER}'@'%'")
    yield s
    s.run(*drop, inside=False)


# ---------------------------------------------------------------- PostgreSQL
def test_postgresql_also_lists_a_table_that_the_account_may_not_read(pg):
    """Our own list of tables, not the documentation: this is why a table that is missing there is really gone."""
    pg.run("CREATE SCHEMA hr", "CREATE TABLE hr.staff(id INT, phone TEXT)", f"REVOKE SELECT ON dealers FROM {USER}")
    e = pg.scan()
    looked = e["looked"]
    assert looked["all"] and set(looked["tables"]) == {"public.orders", "public.dealers", "hr.staff"}
    assert "aadhaar_number" in looked["tables"]["public.dealers"] and looked["tables"]["hr.staff"] == ["id", "phone"]
    assert looked["unread"] == ["hr.staff", "public.dealers"] and e["state"] == "partial"


def test_postgresql_a_lost_right_stays_open_and_a_dropped_table_no_longer_applies(pg):
    assert pg.scan()["results"][RULE]["s"] == "fix"
    pg.run(f"REVOKE SELECT ON dealers FROM {USER}")
    pg.scan()
    assert pg.gap()["status"] == "unchecked" and not pg.gap()["missing"]  # it is there, and we may not read it
    pg.run(f"GRANT SELECT ON dealers TO {USER}")
    pg.scan()
    assert pg.gap()["status"] == "open" and pg.gap()["first"]["id"] == "s1"
    pg.run("DROP TABLE dealers")
    pg.scan()
    assert pg.gap()["status"] == "gone"


def test_postgresql_a_real_repair_is_fixed(pg):
    pg.scan()
    pg.run("UPDATE dealers SET aadhaar_number = 'XXXXXXXX' || right(aadhaar_number, 4)")
    pg.scan()
    assert pg.gap()["status"] == "fixed"


def test_postgresql_row_rules_hide_bad_rows(pg):
    """60 bad rows that the account may not see, and 20 clean ones that it sees."""
    pg.run("DROP TABLE dealers")
    pg.fill("dealers", rows=80, bad=60)
    pg.run(f"GRANT SELECT ON dealers TO {USER}")
    assert pg.scan()["results"][RULE]["s"] == "fix"
    pg.run("ALTER TABLE dealers ENABLE ROW LEVEL SECURITY")
    pg.run(f"CREATE POLICY ours ON dealers FOR SELECT TO {USER} USING (branch = 'ours')")
    e = pg.scan()
    assert e["state"] == "partial" and e["looked"]["part"] == ["public.dealers"]
    assert e["results"][RULE]["s"] == "untested" and pg.gap()["status"] == "unchecked"
    assert not [r for r, c in e["rep"]["checks"].items() if r.startswith("DB-") and c["outcome"] == "Passed"]
    assert any("public.dealers" in x and "row rule" in x for x in e["rep"]["errors"])
    # what it can see is bad: Failed stays Failed
    pg.run(f"DROP POLICY ours ON dealers; CREATE POLICY ours ON dealers FOR SELECT TO {USER} USING (branch = 'other')")
    assert pg.scan()["results"][RULE]["s"] == "fix" and pg.gap()["status"] == "open"


@pytest.mark.parametrize("limit", ["row rules", "lost right"])
def test_postgresql_each_table_is_decided_by_itself(pg, limit):
    """Two tables, one with a limit. The gap of the other one is really repaired: fixed. The one here: not checked again."""
    pg.run("CREATE TABLE agents(id INT PRIMARY KEY, full_name TEXT, mobile TEXT)", f"GRANT SELECT ON agents TO {USER}")
    pg.run("INSERT INTO agents SELECT i, 'Asha Rao', '98' || lpad(i::text, 8, '0') FROM generate_series(1, 60) i")
    first = pg.scan()["results"]
    assert first[RULE]["s"] == "fix" and first["DB-RET-001"]["s"] in ("fix", "check")
    pg.run("ALTER TABLE agents ADD COLUMN created_at DATE DEFAULT '2026-11-02'")
    if limit == "row rules":
        pg.run("ALTER TABLE dealers ENABLE ROW LEVEL SECURITY")
        pg.run(f"CREATE POLICY ours ON dealers FOR SELECT TO {USER} USING (id < 0)")
    else:
        pg.run(f"REVOKE SELECT ON dealers FROM {USER}")
    e = pg.scan()
    status = {g["rule_id"]: g["status"] for g in record.gaps(pg.history)}
    assert e["state"] == "partial" and status["DB-RET-001"] == "fixed" and status[RULE] == "unchecked"
    for rule in (RULE, "DB-RET-001"):
        c = e["rep"]["checks"][rule]
        assert c["outcome"] == "Not Tested" and "public.dealers" in " ".join(c["evidence"])
    assert "public.dealers" in e["rep"]["meta"]["target_status"]["database"]["reason"]


@pytest.mark.parametrize("how", ["other table owner", "bypass", "switched off"])
def test_postgresql_rules_that_do_not_apply_to_this_account_are_no_limit(pg, how):
    """Look-alikes: the owner of the table and an account with BYPASSRLS see every row, and a policy without the switch
    does nothing."""
    pg.scan()
    pg.run("UPDATE dealers SET aadhaar_number = 'XXXXXXXX' || right(aadhaar_number, 4)")
    pg.run("CREATE POLICY ours ON dealers USING (branch = 'ours')")
    if how != "switched off":
        pg.run("ALTER TABLE dealers ENABLE ROW LEVEL SECURITY")
        pg.run(f"ALTER TABLE dealers OWNER TO {USER}" if how == "other table owner" else f"ALTER ROLE {USER} BYPASSRLS")
    e = pg.scan()
    assert e["state"] == "complete" and not e["looked"]["part"] and pg.gap()["status"] == "fixed"


# ---------------------------------------------------------------- MariaDB and MySQL
def test_mariadb_hides_a_table_so_nothing_is_fixed(maria):
    assert maria.scan()["results"][RULE]["s"] == "fix"
    maria.run(f"REVOKE SELECT ON {NAME}.dealers FROM '{USER}'@'%'")
    e = maria.scan()
    assert not e["looked"]["all"] and not any("dealers" in t for t in e["looked"]["tables"])
    assert e["state"] == "complete" and e["results"][RULE]["s"] == "pass"  # about what was read
    g = maria.gap()
    assert g["status"] == "unchecked" and [m["table"].split(".")[-1] for m in g["missing"]] == ["dealers"]
    maria.run(f"GRANT SELECT ON {NAME}.dealers TO '{USER}'@'%'")
    maria.scan()
    assert maria.gap()["status"] == "open" and maria.gap()["times"] == 0


def test_mariadb_a_hidden_column_makes_the_whole_table_unread(maria):
    """MariaDB does not show how the table is built then, so the scan says that it could not read it."""
    maria.scan()
    maria.run(
        f"REVOKE SELECT ON {NAME}.dealers FROM '{USER}'@'%'",
        f"GRANT SELECT (id, full_name, created_at) ON {NAME}.dealers TO '{USER}'@'%'",
    )
    e = maria.scan()
    assert e["state"] == "partial" and [t.split(".")[-1] for t in e["looked"]["unread"]] == ["dealers"]
    assert maria.gap()["status"] == "unchecked" and any("dealers" in x for x in e["rep"]["errors"])


def test_mariadb_a_real_repair_is_fixed(maria):
    maria.scan()
    maria.run("UPDATE dealers SET aadhaar_number = CONCAT('XXXXXXXX', RIGHT(aadhaar_number, 4))")
    maria.scan()
    assert maria.gap()["status"] == "fixed"
