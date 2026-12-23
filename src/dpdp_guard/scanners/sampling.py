"""How the database scan reads rows: a random sample, exact counts made inside the database, and file types.

  sample        random rows where the size allows it, so a problem that starts at row 50,000 is still seen. The method
                used for each table is recorded and shown under "How this was checked".
  exact counts  for a flagged column the pattern is sent to the database, which returns one number and no value.
  file types    the first 16 bytes of a stored file say JPEG, PNG or PDF. Files are never opened or read as text.

Every statement is read-only and bounded; when one fails or runs out of time the scan falls back and says so."""

from __future__ import annotations

import random
import re
import time

SORT_LIMIT = {"sqlite": 300_000, "postgresql": 20_000, "mysql": 20_000}  # rows a random sort may cover
METHODS = {
    "all": "every row",
    "random": "random rows",
    "blocks": "random rows from random blocks",
    "ranges": "rows from random places in the table",
    "first": "the first rows",
}
FILE_HEAD = 16
SIGNATURES = (
    (b"\xff\xd8\xff", "JPEG image"),
    (b"\x89PNG\r\n\x1a\n", "PNG image"),
    (b"%PDF", "PDF document"),
    (b"GIF8", "GIF image"),
    (b"II*\x00", "TIFF image"),
    (b"MM\x00*", "TIFF image"),
)


def family(backend: str) -> str:
    """mysql for both MySQL and MariaDB."""
    return "mysql" if backend in ("mysql", "mariadb") else backend


def fetch(conn, backend: str, table: str, columns: list[str], estimate: int, rows: int, key: str | None):
    """A bounded sample of a table: (rows, method). table and columns are already quoted.

    key: the quoted single-column primary key, used to jump to random places in a large table."""
    from sqlalchemy import text

    kind, sel = family(backend), ", ".join(columns)
    first = f"SELECT {sel} FROM {table} LIMIT {rows}"

    def run(sql, method, **params):
        got = [tuple(r) for r in conn.execute(text(sql), params).fetchall()]
        return got, "all" if method == "first" and len(got) < rows else method

    if 0 < estimate <= rows and kind == "sqlite":  # the count is exact there; elsewhere it is only an estimate
        return run(first, "all")
    try:
        if 0 < estimate <= SORT_LIMIT.get(kind, 0):
            order = "RAND()" if kind == "mysql" else "random()"
            got, _ = run(f"SELECT {sel} FROM {table} ORDER BY {order} LIMIT {rows}", "random")
            return got, "all" if len(got) < rows else "random"
        if kind == "postgresql" and estimate:
            how = "BERNOULLI" if estimate <= 1_000_000 else "SYSTEM"  # SYSTEM reads whole pages: cheaper, less even
            pct = max(0.0001, min(100.0, rows * (5 if how == "BERNOULLI" else 40) * 100.0 / estimate))
            inner = f"SELECT {sel} FROM {table} TABLESAMPLE {how} ({pct:.4f})"
            got = run(
                f"SELECT * FROM ({inner}) s ORDER BY random() LIMIT {rows}",
                "random" if how == "BERNOULLI" else "blocks",
            )
            if len(got[0]) >= rows // 2:
                return got
        if key and estimate:
            low, high = conn.execute(text(f"SELECT MIN({key}), MAX({key}) FROM {table}")).fetchone()
            if isinstance(low, int) and isinstance(high, int) and high > low:
                got, parts = [], 20
                for start in sorted(random.randint(low, high) for _ in range(parts)):
                    got += run(
                        f"SELECT {sel} FROM {table} WHERE {key} >= :start ORDER BY {key} LIMIT {max(1, rows // parts)}",
                        "",
                        start=start,
                    )[0]
                if len(got) >= rows // 2:
                    return got[:rows], "ranges"
    except Exception:
        conn.rollback()  # e.g. no right to sort, or the statement ran out of time: read the first rows instead
    return run(first, "first")


# ---------------------------------------------------------------- exact counts, made by the database
_START, _END = r"(^|[^A-Za-z0-9-])", r"([^A-Za-z0-9-]|$)"
FORMATS = {  # portable patterns: the same text works in PostgreSQL (~), MySQL and MariaDB (REGEXP) and Python
    "AADHAAR": r"[2-9][0-9]{3}[ -]?[0-9]{4}[ -]?[0-9]{4}",
    "PAN": r"[A-Z]{3}[ABCFGHLJPT][A-Z][0-9]{4}[A-Z]",
    "CARD": r"[3-6][0-9]{3}[ -]?[0-9]{4,6}[ -]?[0-9]{4,5}([ -]?[0-9]{1,7})?",
    "PHONE": r"([+]?91[ -]?|0)?[6-9][0-9]{4}[ -]?[0-9]{5}",
    "PASSPORT": r"[A-Z][1-9][0-9]{6}",
    "VOTER_ID": r"[A-Z]{3}[0-9]{7}",
    "EMAIL": r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+([.][A-Za-z0-9-]+)+",
    "BANK": r"[0-9]{9,18}",
    "HEALTH": r"[0-9]{2}-?[0-9]{4}-?[0-9]{4}-?[0-9]{4}",
    "UPI": r"[A-Za-z0-9._-]{2,64}@[A-Za-z]{2,32}",
    "DRIVING_LICENSE": r"[A-Z]{2}[ -]?[0-9]{2}[ -]?(19|20)[0-9]{2}[ -]?[0-9]{7}",
}


def pattern(category: str) -> str | None:
    """The whole pattern for a type, with word edges; None when the type has no format that can be counted."""
    body = FORMATS.get(category)
    return f"{_START}{body}{_END}" if body else None


def register(dbapi_conn, seconds: float):
    """SQLite has no regular expressions: add one (it also applies the checksums), and stop a statement that runs long."""
    from ..validators import luhn_ok, verhoeff_ok

    checks = {"AADHAAR": verhoeff_ok, "CARD": luhn_ok}
    compiled = {k: re.compile(f"{_START}(?P<value>{body}){_END}") for k, body in FORMATS.items()}

    def match(category, value):
        if value is None:
            return 0
        m = compiled[category].search(str(value))
        check = checks.get(category)
        return int(bool(m) and (not check or check(re.sub(r"\D", "", m.group("value")))))

    dbapi_conn.create_function("dpdp_match", 2, match, deterministic=True)
    end = time.monotonic() + seconds
    dbapi_conn.set_progress_handler(lambda: int(time.monotonic() > end), 10_000)


def match_sql(backend: str, column: str) -> str:
    """The WHERE condition that finds matching rows; column is already quoted, :p is the pattern or the type."""
    kind = family(backend)
    if kind == "sqlite":
        return f"dpdp_match(:p, {column})"
    if kind == "postgresql":
        return f"CAST({column} AS text) ~ :p"
    return f"CAST({column} AS CHAR) REGEXP :p"


def exact_count(conn, backend: str, table: str, column: str, category: str, seconds: float) -> int | None:
    """Rows of a column that match a type's format, counted by the database; None when it cannot be counted in time."""
    from sqlalchemy import text

    rx = pattern(category)
    if not rx or seconds <= 0:
        return None
    raw = None
    try:
        if family(backend) == "sqlite":
            raw = conn.connection.driver_connection
            register(raw, seconds)
        sql = f"SELECT COUNT(*) FROM {table} WHERE {match_sql(backend, column)}"
        return int(conn.execute(text(sql), {"p": category if raw else rx}).scalar() or 0)
    except Exception:
        conn.rollback()
        return None
    finally:
        if raw:
            raw.set_progress_handler(None, 0)


def search(
    conn, backend: str, table: str, columns: list[str], rx: str, rows: int, seconds: float, every: tuple = ()
) -> list | None:
    """The rows in which one of these columns matches the pattern, or all the patterns of "every"; None when the database
    could not finish in time. table and columns are already quoted. This reads the whole table, so it has a time limit
    of its own."""
    from sqlalchemy import text

    kind, ms, raw = family(backend), max(1, int(seconds * 1000)), None
    limits = {
        "postgresql": [f"SET LOCAL statement_timeout = {ms}"],  # until the end of this transaction
        "mysql": [f"SET SESSION max_execution_time = {ms}", f"SET SESSION max_statement_time = {ms / 1000}"],
    }.get(kind, [])
    usual = []
    try:
        if kind == "sqlite":
            raw, compiled = conn.connection.driver_connection, re.compile(rx)
            parts = [re.compile(x) for x in every]
            fits = lambda v: bool(compiled.search(v)) or (bool(parts) and all(x.search(v) for x in parts))  # noqa: E731
            raw.create_function("dpdp_search", 1, lambda v: v is not None and fits(str(v)))
            late = time.monotonic() + seconds
            raw.set_progress_handler(lambda: int(time.monotonic() > late), 10_000)
        for sql in limits:
            try:
                name = sql.split()[2]
                usual += [(name, conn.execute(text(f"SELECT @@SESSION.{name}")).scalar())] if kind == "mysql" else []
                conn.execute(text(sql))
                break
            except Exception:  # MariaDB and MySQL have different names for it
                conn.rollback()
        said = {"p": rx} | {f"e{i}": x for i, x in enumerate(every)}

        def one(sql, c):
            all_ = " AND ".join(sql.format(c=c, p=f"e{i}") for i in range(len(every)))
            return f"({sql.format(c=c, p='p')}{f' OR ({all_})' if every else ''})"

        test = {
            "sqlite": lambda c: f"dpdp_search({c})",
            "postgresql": lambda c: one("CAST({c} AS text) ~ :{p}", c),
        }.get(kind, lambda c: one("CAST({c} AS CHAR) REGEXP :{p}", c))
        sql = f"SELECT {', '.join(columns)} FROM {table} WHERE {' OR '.join(map(test, columns))} LIMIT {rows}"
        return [tuple(r) for r in conn.execute(text(sql), {} if raw else said).fetchall()]
    except Exception:
        conn.rollback()
        return None
    finally:
        if raw:
            raw.set_progress_handler(None, 0)
        for name, value in usual:
            conn.execute(text(f"SET SESSION {name} = {value}"))


# ---------------------------------------------------------------- stored files
def file_type(head) -> str | None:
    """JPEG image, PNG image, PDF document...: from the first bytes only."""
    b = bytes(head) if isinstance(head, bytes | bytearray | memoryview) else b""
    if b[4:8] == b"ftyp" and b[8:12] in (b"heic", b"heix", b"mif1", b"avif"):
        return "HEIC image"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "WebP image"
    return next((name for sig, name in SIGNATURES if b.startswith(sig)), None)


def file_types(conn, backend: str, table: str, column: str, rows: int = 20) -> dict[str, int]:
    """The kinds of file a binary column holds. Only the first 16 bytes of a few rows leave the database."""
    from sqlalchemy import text

    fn = "substring" if family(backend) != "sqlite" else "substr"
    sql = f"SELECT {fn}({column}, 1, {FILE_HEAD}) FROM {table} WHERE {column} IS NOT NULL LIMIT {rows}"
    out: dict[str, int] = {}
    for (head,) in conn.execute(text(sql)).fetchall():
        kind = file_type(head)
        if kind:
            out[kind] = out.get(kind, 0) + 1
    return out
