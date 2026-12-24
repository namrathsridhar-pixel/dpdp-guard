"""Which columns say how old a row is, and the SQL that reads that age inside the database.

A date counts by what it is, not by letters in its name: "candidate_id" holds the letters "date" and is not one. A birth
date or an expiry date says nothing about how long a row has been kept, so neither counts."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime

from . import dialects
from .repo import split_ident

_DATE_WORDS = {"at", "on", "date", "time", "timestamp", "datetime", "ts", "epoch", "dt", "day"}
_NOT_AGE = {
    *("birth", "dob", "birthday", "born", "janm", "janma"),
    *(
        "expiry",
        "expires",
        "expire",
        "expiration",
        "valid",
        "validity",
        "until",
        "due",
        "renewal",
        "next",
        "end",
        "eta",
    ),
    # a day in somebody's life or in a diary, not the day the row was made
    *("wedding", "anniversary", "marriage", "death", "holiday", "travel", "departure", "arrival", "exam", "event"),
}
_ACTIVITY = {"active", "activity", "login", "seen", "used", "visit", "visited", "order", "purchase", "interaction"}
_CREATED = {
    *("created", "creation", "registered", "registration", "signup", "signed", "joined", "joining", "collected"),
    *("submitted", "inserted", "added", "enrolled", "enrolment", "enrollment", "onboarded", "opened", "captured"),
    *("order", "ordered", "purchase", "purchased", "booking", "booked", "recorded", "received", "applied"),
}
_EDITED = {"updated", "modified", "changed", "edited", "synced", "refreshed"}
_OLDEST = date(1990, 1, 1)


def _words(name: str) -> set[str]:
    return set(split_ident(re.sub(r"[^A-Za-z0-9]+", "_", name or "")))


def is_typed(coltype: str, backend: str) -> bool:
    """True when the database itself guarantees a date. SQLite stores any text in a DATE column."""
    return dialects.is_date(backend, coltype)


def looks_dated(name: str, coltype: str) -> bool:
    """True for columns worth reading to see whether they hold dates."""
    return bool(_words(name) & _DATE_WORDS) or (coltype or "").upper().startswith(("DATE", "TIMESTAMP"))


def read(value, name: str = "") -> date | None:
    """The date a value holds, or None. A plain number is a date only in a column named like one."""
    s = str(value if value is not None else "").strip()
    try:
        if re.fullmatch(r"\d{10}|\d{13}", s):
            if not _words(name) & (_DATE_WORDS | {"created", "updated", "modified"}):
                return None
            found = datetime.fromtimestamp(int(s) / (1000 if len(s) == 13 else 1), UTC).date()
        elif re.fullmatch(r"\d{4}-\d\d-\d\d.*", s):
            found = datetime.fromisoformat(s).date()
        elif m := re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})(?:[ T].*)?", s):
            day, month, year = map(int, m.groups())
            found = date(year, month, day) if month <= 12 else date(year, day, month)
        else:
            return None
    except (OverflowError, ValueError, OSError):
        return None
    return found if _OLDEST <= found <= date.today().replace(year=date.today().year + 5) else None


def gives_age(name: str, coltype: str, backend: str, values=()) -> bool:
    """True when the column shows a date from which the age of the row can be told."""
    if _words(name) & _NOT_AGE:
        return False
    if is_typed(coltype, backend):
        return True
    filled = [v for v in values if v is not None and str(v).strip()]
    return bool(filled) and sum(read(v, name) is not None for v in filled) >= 0.8 * len(filled)


def role(name: str) -> str:
    """activity, created, edited or "": what a date column says about the row."""
    words = _words(name)
    if words & _NOT_AGE:
        return ""
    if "last" in words and words & _ACTIVITY:
        return "activity"
    if words & _CREATED and (words & _DATE_WORDS or len(words) == 1):
        return "created"
    return "edited" if words & _EDITED and words & _DATE_WORDS else ""


def iso_sql(column: str) -> str:
    """SQLite: a column (already quoted) as an ISO date, NULL when it is not one. Reads ISO text and epoch numbers."""
    raw = f"NULLIF(TRIM({column}),'')"
    return (
        f"CASE WHEN {raw} NOT GLOB '*[^0-9]*' AND length({raw}) IN (10,13) "
        f"THEN date(CAST({raw} AS INTEGER)/(CASE length({raw}) WHEN 13 THEN 1000 ELSE 1 END),'unixepoch') "
        f"WHEN {raw} GLOB '????-??-??*' AND date({raw},'+0 days')=substr({raw},1,10) THEN date({raw}) END"
    )


def as_date_sql(column: str, coltype: str, backend: str) -> str | None:
    """The SQL that gives a column (already quoted) as a date, or None when this database cannot tell."""
    if backend == "sqlite":
        return iso_sql(column)
    if backend == "oracle" and is_typed(coltype, backend):
        return f"CAST({column} AS DATE)"  # a TIMESTAMP WITH TIME ZONE does not compare with a plain date
    return column if is_typed(coltype, backend) else None


def as_time_sql(column: str, coltype: str, backend: str) -> tuple[str, str] | None:
    """(time, has an hour) as SQL for a column (already quoted), to compare what happened first. The time is NULL when it
    cannot be read, and for the values that programs write for "never": 0, 0000-00-00 and 1970. None when this database
    keeps the times as text and cannot tell."""
    if backend == "sqlite":
        raw = f"NULLIF(TRIM({column}),'')"
        number = f"{raw} NOT GLOB '*[^0-9]*' AND length({raw}) IN (10,13)"
        text = f"{raw} GLOB '????-??-??*' AND date({raw},'+0 days')=substr({raw},1,10)"
        late = "'1990-01-01'"
        when = (
            f"CASE WHEN {number} THEN datetime(CAST({raw} AS INTEGER)/(CASE length({raw}) WHEN 13 THEN 1000 ELSE 1 END),"
            f"'unixepoch') WHEN {text} THEN datetime({raw}) END"
        )
        when = f"CASE WHEN ({when}) >= {late} THEN ({when}) END"
        return when, f"CASE WHEN {number} OR length({raw}) > 10 THEN 1 ELSE 0 END"
    if not is_typed(coltype, backend):
        return None
    day_only = (coltype or "").upper().split("(")[0].strip() == "DATE" and backend != "oracle"
    first = {"oracle": "DATE '1990-01-01'", "mssql": "CAST('1990-01-01' AS date)"}.get(backend, "'1990-01-01'")
    when = f"CAST({column} AS DATE)" if backend == "oracle" else column
    return f"CASE WHEN {when} >= {first} THEN {when} END", "0" if day_only else "1"


def day_sql(when: str, backend: str) -> str:
    """The day of a time from as_time_sql."""
    if backend == "oracle":
        return f"TRUNC({when})"
    return f"date({when})" if backend == "sqlite" else f"CAST({when} AS date)"


def age_of_row(columns: list, backend: str, q) -> dict | None:
    """How to tell the age of each row: {"column", "sql", "filled", "edited"}. None when no column can.

    The last activity comes first and the creation date fills its gaps: someone who never signed in is as old as the
    account. An edit date is used only when there is nothing else, because a nightly job can renew it for every row; an
    old edit date still proves an old row, a new one proves nothing ("edited")."""
    by_role: dict = {"activity": [], "created": [], "edited": []}
    for name, coltype in columns:
        if kind := role(name):
            by_role[kind].append((name, coltype))
    chosen = by_role["activity"] + by_role["created"] or by_role["edited"]
    parts = [(n, sql, q(n)) for n, ty in chosen if (sql := as_date_sql(q(n), ty, backend))]
    if not parts or len(parts) < len(chosen):
        return None
    sqls = [p[1] for p in parts]
    blank = " AND ".join(
        f"NULLIF(TRIM({c}),'') IS NULL" if backend == "sqlite" else f"{c} IS NULL" for _, _, c in parts
    )
    return {
        "column": parts[0][0],
        "sql": sqls[0] if len(sqls) == 1 else f"COALESCE({', '.join(sqls)})",
        # a filled activity date that cannot be read must not fall back to another date without a word
        "unreadable": " OR ".join(
            f"({sql} IS NULL AND NULLIF(TRIM({c}),'') IS NOT NULL)" if backend == "sqlite" else "1=0"
            for _, sql, c in parts
        )
        + f" OR ({blank})",
        "edited": not (by_role["activity"] or by_role["created"]),
    }
