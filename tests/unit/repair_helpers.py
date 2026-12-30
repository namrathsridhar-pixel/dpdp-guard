"""One made-up shop with a large table, on SQLite or on a real server, and every place that says whether a gap is fixed."""

import json
import random

from sqlalchemy import create_engine, text

from dpdp_guard import diff, engine, places, record, report, routes_places, scenarios
from dpdp_guard.scanners import database

DAY = 86400
RULE = "DB-SEC-001"
PLACE = "aadhaar_number"


class Shop:
    """url: for the scans, with an account that may only read. admin: for the changes, "" for the same address."""

    def __init__(self, url, admin="", schema=""):
        self.url, self.schema, self.r, self.history = url, schema, random.Random(11), []
        ways = {"postgresql://": "postgresql+pg8000://", "mysql://": "mysql+pymysql://"}
        at = admin or url
        for a, b in ways.items():
            at = at.replace(a, b)
        self.eng = create_engine(at)

    def do(self, *sql):
        with self.eng.begin() as c:
            for s in sql:
                c.execute(text(s))

    def rows(self, table, columns, rows):
        wide = len(rows[0])
        with self.eng.begin() as c:
            for at in range(0, len(rows), 500):
                part = rows[at : at + 500]
                marks = ", ".join(f"({', '.join(f':c{r}_{i}' for i in range(wide))})" for r in range(len(part)))
                values = {f"c{r}_{i}": v for r, row in enumerate(part) for i, v in enumerate(row)}
                c.execute(text(f"INSERT INTO {table}({columns}) VALUES {marks}"), values)

    def fill(self, n, value=None, table="dealers"):
        self.do(
            f"CREATE TABLE {table}(id INTEGER PRIMARY KEY, full_name VARCHAR(80), aadhaar_number VARCHAR(200), "
            "note VARCHAR(200), created_at VARCHAR(20))"
        )
        value = value or (lambda i: scenarios.aadhaar_like(self.r))
        self.rows(
            table,
            "id, full_name, aadhaar_number, note, created_at",
            [(i, "Asha Rao", value(i), "ok", "2026-11-02") for i in range(n)],
        )
        if self.eng.dialect.name == "postgresql":
            self.do(f"ANALYZE {table}")
        self.n = n

    def mask(self, but=0, table="dealers"):
        """Every number is masked, except some: those lie anywhere in the table."""
        left = sorted(self.r.sample(range(self.n), but))
        keep = f" WHERE id NOT IN ({', '.join(map(str, left))})" if left else ""
        self.do(f"UPDATE {table} SET aadhaar_number = 'XXXXXXXX1234'{keep}")

    def one(self, value, table="dealers", column="aadhaar_number"):
        with self.eng.begin() as c:
            c.execute(text(f"UPDATE {table} SET {column} = :v WHERE id = :i"), {"v": value, "i": self.n * 2 // 3})

    def scan(self, mode="standard", policy=None):
        rep = report.run_scan(db_url=self.url, mode=mode, db_policy=policy)
        n = len(self.history) + 1
        self.history.append(json.loads(json.dumps(record.entry(rep))) | {"id": f"s{n}", "at": n * DAY, "rep": rep})
        return self.history[-1]

    def gaps(self, rule=RULE):
        return [g for g in record.gaps(self.history) if g["rule_id"] == rule]

    def gap(self, rule=RULE):
        (g,) = self.gaps(rule)
        return g

    def answers(self, place=PLACE, table="dealers", rule=RULE, policy=None):
        """What History, "What changed" and "check again" say: one word each."""
        a, b = self.history[0]["rep"], self.history[-1]["rep"]
        before = self.schema + table
        p = places.one(a, f"{before}.{place}")
        d = database.scan_database(self.url, max_values=100, only=before, policy=policy)
        again, self.says = routes_places.judge(
            p, d, engine, {x["key"] for b in places.builds(a) for x in b["places"]}, a
        )
        oldest = self.gaps(rule)[-1]
        better = any(
            "fixed where it was open" in x or (rule in x and "→ Passed" in x) for x in diff.changes(b, a)["better"]
        )
        return oldest["status"], better, again
