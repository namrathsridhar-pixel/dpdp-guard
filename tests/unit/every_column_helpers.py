"""Made-up SQLite databases for the "account for every column" tests (specs/16-every-column.md, stage C1)."""

import hashlib
import random
import sqlite3
import tempfile
from pathlib import Path

FIRST = (
    "Asha Ravi Meher Farhan Gurpreet Nandini Savitri Ibrahim Pooja Suresh Anjali Kavya Tenzin Harjot Lalthan".split()
)
LAST = "Verma Sharma Hawla Boro Khan Gill Rao Yadav Devi Ansari Das Naik Patel Reddy Lepcha".split()


def person_name(r: random.Random) -> str:
    return f"{r.choice(FIRST)} {r.choice(LAST)}"


def phone(r: random.Random) -> str:
    return r.choice("6789") + "".join(r.choice("0123456789") for _ in range(9))


def email(r: random.Random, i: int) -> str:
    return f"{r.choice(FIRST).lower()}{i}{r.randint(10, 99)}@gmail.com"


def md5(r: random.Random) -> str:
    return hashlib.md5(str(r.random()).encode()).hexdigest()


def build(tables: dict, rows: int = 60, seed: int = 1, fks: dict | None = None) -> str:
    """tables: {name: {column: (SQL type, maker(r, i))}}; fks: {(table, column): (parent, parent column)}.
    Returns a sqlite URL. Every value is made up."""
    r = random.Random(seed)
    path = Path(tempfile.mkdtemp()) / "t.db"
    con = sqlite3.connect(path)
    for t, cols in tables.items():
        defs = [f'"{c}" {ty}' for c, (ty, _) in cols.items()]
        defs += [f'FOREIGN KEY("{c}") REFERENCES "{p}"("{pc}")' for (tt, c), (p, pc) in (fks or {}).items() if tt == t]
        con.execute(f'CREATE TABLE "{t}" ({", ".join(defs)})')
        data = [[mk(r, i) for _, mk in cols.values()] for i in range(rows)]
        con.executemany(f'INSERT INTO "{t}" VALUES ({",".join("?" * len(cols))})', data)
    con.commit()
    con.close()
    return f"sqlite:///{path}"


def scan(url: str, **kw):
    from dpdp_guard.scanners.database import scan_database

    return scan_database(url, max_values=kw.pop("max_values", 100), time_budget_s=120, **kw)


def states(result) -> dict:
    """{"table.column": state} from a scan's inventory."""
    return {f"{c['table']}.{c['column']}": c["state"] for c in result["inventory"]["columns"]}


def column(result, name: str) -> dict:
    t, c = name.split(".", 1)
    return next(x for x in result["inventory"]["columns"] if x["table"] == t and x["column"] == c)
