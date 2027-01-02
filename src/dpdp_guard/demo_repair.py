"""The repair of one issue in the demo database, for a demo from the first look to the accepted repair.

DPDP Guard never changes a database of anybody. This module can reach two places only, both made by the app itself and
filled with made-up people: the database file in the demo folder, and the demo database of the app's own private server.
It writes to them with their own key, never with a saved connection. Loading the demo again brings the problems back."""

from __future__ import annotations

import sqlite3
from contextlib import closing

from . import demo_db, scenarios

BUILT_AGAIN = -1  # user_version of a repaired file: no version of the data, so the next load builds it again
# {(table, column): (how a masked value begins, the same length for everybody)}. The last four digits stay.
COLUMNS = {
    ("learners", "aadhaar_number"): "XXXX XXXX ",
    ("payments", "card_number"): "XXXX XXXX XXXX ",
    ("kyc_records", "bank_account_no"): "XXXXXXXX",
    ("learners", "mobile"): "XXXXXX",
}


def _where(src: dict | None) -> str:
    """file or server when this source is the demo database with problems, as the app itself made it; else ""."""
    if not src or src.get("kind") != "database":
        return ""
    st = src.get("settings") or {}
    file = scenarios.db_file("negative")
    if st.get("db_kind") == "sqlite":
        return "file" if st.get("database") == file.name and src["target"] == f"sqlite:///{file.name}" else ""
    ours = st.get("demo_db") == "negative" and st.get("database") == demo_db.DATABASES["negative"]
    return "server" if ours and st.get("host") == "127.0.0.1" and st.get("user") == demo_db.READER else ""


def _column(place: str) -> tuple[str, ...]:
    """(table, column). On the server the scan writes the schema in front of a table: public.payments."""
    return tuple(place.removeprefix("public.").split("."))


def can(src: dict | None, place: str) -> bool:
    """Can this issue be repaired with one press? place: table.column."""
    return _column(place) in COLUMNS and bool(_where(src))


def repair(src: dict, place: str) -> int:
    """Mask all but the last four digits in this column. Returns the number of rows that were changed."""
    if not can(src, place):
        raise ValueError("not the demo database")
    table, column = _column(place)
    begins = COLUMNS[table, column]
    many = f"{column} IS NOT NULL AND {column} <> '' AND {column} NOT LIKE 'X%'"
    if _where(src) == "file":
        with closing(sqlite3.connect(scenarios.db_file("negative"))) as c, c:
            n = c.execute(f"UPDATE {table} SET {column} = ? || substr({column}, -4) WHERE {many}", (begins,)).rowcount
            c.execute(f"PRAGMA user_version = {BUILT_AGAIN}")
        return n
    port = demo_db._running_port(demo_db.folder())
    if not port or str(port) != str(src["settings"].get("port")):
        raise ValueError("the demo server does not run")
    name = demo_db.DATABASES["negative"]
    with closing(demo_db._connect(port, name)) as con:
        cur = con.cursor()
        cur.execute(
            f"UPDATE {table} SET {column} = %s || right({column}, 4) WHERE {many}".replace("X%'", "X%%'"), (begins,)
        )
        n = cur.rowcount
        cur.execute(f"COMMENT ON DATABASE {name} IS 'repaired'")  # another version: the next load builds it again
    return n
