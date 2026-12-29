"""What differs between databases, in one place: how to connect read-only, limit a result, pick random rows, search text
and read a date. The checks themselves are the same for every database.

PostgreSQL, MySQL, MariaDB and SQLite get exactly the statements they always got (tests/unit/test_dialects.py)."""

from __future__ import annotations

import re
import threading

NAMES = {
    "postgresql": "PostgreSQL",
    "mysql": "MySQL",
    "mariadb": "MariaDB",
    "sqlite": "SQLite",
    "mssql": "SQL Server",
    "oracle": "Oracle",
    "mongodb": "MongoDB",
}
SUPPORTED = "PostgreSQL, MySQL/MariaDB, SQL Server, Oracle, MongoDB, SQLite"
DRIVERS = {  # the driver we ship for each, so that a plain address works
    "postgresql": "postgresql+pg8000",
    "mysql": "mysql+pymysql",
    "mariadb": "mysql+pymysql",
    "mssql": "mssql+pytds",
    "oracle": "oracle+oracledb",
}
PORTS = {"postgresql": 5432, "mysql": 3306, "mariadb": 3306, "mssql": 1433, "oracle": 1521, "mongodb": 27017}
FORM = {  # as the choices in a form: MySQL and MariaDB are one, and a SQLite file is not reached over a network
    "postgresql": "PostgreSQL",
    "mysql": "MySQL / MariaDB",
    "mssql": "SQL Server",
    "oracle": "Oracle",
    "mongodb": "MongoDB",
}
HAS_REGEX = {"postgresql", "mysql", "sqlite", "oracle"}  # by family; SQL Server has LIKE only (before version 2025)
SYSTEM_SCHEMAS = {
    *("information_schema", "pg_catalog", "pg_toast", "mysql", "performance_schema", "sys", "guest"),
    *("db_owner", "db_accessadmin", "db_securityadmin", "db_ddladmin", "db_backupoperator", "db_datareader"),
    *("db_datawriter", "db_denydatareader", "db_denydatawriter"),
}


# These list every table, also one that the account may not read. PostgreSQL: tested on version 16 with our own list of
# tables (tests/integration/test_lost_access_live.py). MariaDB and MySQL leave out what the account may not read. For SQL
# Server, Oracle and MongoDB it was not tested, so the stricter answer counts: a table that is missing may only be hidden.
LISTS_EVERYTHING = {"postgresql", "sqlite", "files"}


def lists_every_table(kind: str) -> bool:
    """False when a table or a column that is not listed may still be there."""
    return kind in LISTS_EVERYTHING


def family(backend: str) -> str:
    """mysql for both MySQL and MariaDB."""
    return "mysql" if backend in ("mysql", "mariadb") else backend


def limit(backend: str, sql: str, rows: int) -> str:
    """The first rows of a SELECT."""
    if backend == "mssql":
        return re.sub(r"^SELECT (DISTINCT )?", lambda m: f"SELECT {m[1] or ''}TOP ({int(rows)}) ", sql, count=1)
    if backend == "oracle":
        return f"{sql} FETCH FIRST {int(rows)} ROWS ONLY"
    return f"{sql} LIMIT {int(rows)}"


def random_order(backend: str) -> str:
    return {"mysql": "RAND()", "mssql": "NEWID()", "oracle": "DBMS_RANDOM.VALUE"}.get(family(backend), "random()")


def as_text(backend: str, column: str) -> str:
    """A column of any type as text."""
    kind = family(backend)
    if kind == "mssql":
        return f"CAST({column} AS NVARCHAR(MAX))"
    if kind == "oracle":
        return f"TO_CHAR({column})"
    return f"CAST({column} AS CHAR)" if kind == "mysql" else f"CAST({column} AS TEXT)"


def is_date(backend: str, coltype: str) -> bool:
    """True when the database itself guarantees a date. SQLite stores any text in a DATE column, and a TIMESTAMP of SQL
    Server is a version number of the row."""
    ty = (coltype or "").upper()
    if backend == "sqlite" or (backend == "mssql" and ty.startswith("TIMESTAMP")):
        return False
    return ty.startswith(("DATE", "TIMESTAMP", "SMALLDATETIME"))


def user_schemas(conn, backend: str, insp) -> list:
    """The schemas that people made. Oracle lists every account of the server: the ones it maintains itself are left out."""
    if backend == "sqlite":
        return [None]
    if backend == "oracle":
        from sqlalchemy import text

        rows = conn.execute(text("SELECT username FROM all_users WHERE oracle_maintained = 'N'")).fetchall()
        return sorted(conn.dialect.normalize_name(r[0]) for r in rows)
    return [s for s in insp.get_schema_names() if s not in SYSTEM_SCHEMAS]


def short_text(backend: str) -> str:
    """The type to cast a short answer ("yes", "Y", 1) to, before it is compared."""
    return {"mysql": "CHAR", "mssql": "NVARCHAR(200)", "oracle": "VARCHAR2(200)"}.get(family(backend), "TEXT")


def surely(backend: str, condition: str) -> str:
    """A condition that is false, not unknown, for an empty cell. SQL Server and Oracle have no true and false to compare."""
    if backend in ("mssql", "oracle"):
        return f"(CASE WHEN {condition} THEN 1 ELSE 0 END = 1)"
    return f"COALESCE({condition}, 0=1)"


def type_name(coltype) -> str:
    """NVARCHAR(200) COLLATE "Latin1_General_CI_AS" -> NVARCHAR(200)"""
    return re.sub(r"\s+COLLATE\s+.*$", "", str(coltype))


def searchable(backend: str, column: str, coltype: str) -> str | None:
    """What a pattern is compared with; None when this database cannot search a column of this type."""
    ty = (coltype or "").upper()
    if backend == "mssql" and "CHAR" not in ty:
        return f"CAST({column} AS NVARCHAR(MAX))"
    if backend == "oracle" and "JSON" in ty:
        return Long(f"JSON_SERIALIZE({column} RETURNING CLOB)")
    if backend == "oracle" and ("XML" in ty or "LONG" in ty):
        return None
    if backend == "oracle" and "CLOB" in ty:
        return Long(column)
    return column


# ---------------------------------------------------------------- SQL Server: LIKE in place of regular expressions
_N = "[0-9\u0966-\u096f\u09e6-\u09ef\u0a66-\u0a6f\u0ae6-\u0aef\u0b66-\u0b6f\u0be6-\u0bef\u0c66-\u0c6f\u0ce6-\u0cef\u0d66-\u0d6f\u0660-\u0669\u06f0-\u06f9]"  # digits of every script
_CLASS = {
    "9": "[0-9]",
    "A": "[A-Z]",
    "N": _N,
    "L": "[A-Za-z]",
    "2": "[2-9]",
    "3": "[3-6]",
    "6": "[6-9]",
    "1": "[1-9]",
    "H": "[ABCFGHLJPT]",
}
_EDGE = "[^A-Za-z0-9-]"
_BIN = "COLLATE Latin1_General_100_BIN2"  # letter by letter: [A-Z] is capitals only
_GAPS = ("", " ", "-")
_SHAPES = {  # the formats of sampling.FORMATS, written out with every way to group the digits; [9] is a nine, 9 any digit
    "AADHAAR": [f"2999{a}9999{b}9999" for a in _GAPS for b in _GAPS],
    "PAN": ["AAAHA9999A"],
    "CARD": [
        *("3" + "9" * n for n in range(12, 19)),
        "3999 9999 9999 9999",
        "3999-9999-9999-9999",
        "3999 999999 99999",
        "3999-999999-99999",
    ],
    "PHONE": [f"{lead}69999{b}99999" for lead in ("", "0", *(f"[9][1]{a}" for a in _GAPS)) for b in _GAPS],
    "PASSPORT": ["A1999999"],
    "VOTER_ID": ["AAA9999999"],
    "BANK": ["9" * n for n in range(9, 19)],
    "HEALTH": [f"99{a}9999{b}9999{c}9999" for a in ("", "-") for b in ("", "-") for c in ("", "-")],
    "DRIVING_LICENSE": [
        f"AA{a}99{b}{year}99{c}9999999" for a in _GAPS for b in _GAPS for c in _GAPS for year in ("[1][9]", "[2]0")
    ],
}


def _pattern(shape: str) -> str:
    return "".join(_CLASS.get(c, c) for c in re.findall(r"\[.\]|.", shape))


def _bind(params: dict, value: str) -> str:
    """The name under which this value is sent; the same value is sent once."""
    name = next((k for k, v in params.items() if v == value), "")
    if not name:
        name = f"k{len(params)}"
        params[name] = value
    return f":{name}"


def like_edges(column: str, category: str, params: dict) -> str:
    """The rows whose text holds this type's format, not glued to other letters or digits."""
    if category in ("EMAIL", "UPI"):
        return f"{column} LIKE {_bind(params, '%_@_%')}"
    cell = f"(' ' + CAST({column} AS NVARCHAR(MAX)) + ' ') {_BIN}"
    binds = [_bind(params, f"%{_EDGE}{_pattern(s)}{_EDGE}%") for s in _SHAPES.get(category, ())]
    return "(" + " OR ".join(f"{cell} LIKE {b}" for b in binds) + ")" if binds else "(1=0)"


def like_sql(column: str, cats, words, params: dict) -> str:
    """The rows that may hold one of these types, or an official number beside one of these words.

    A funnel: a hundred patterns for every row would take minutes. So one cheap test comes first (seven digits in a row,
    an @), and the long lists are compared only for the few rows that pass it: a CASE is read from left to right."""
    from ..validators import UPI_HANDLES

    cell = f"{column} {_BIN}"
    tight = cell
    for sign in " -/.":  # 2345 6789 0123 and 2345-6789-0123 are the same number
        tight = f"REPLACE({tight}, '{sign}', '')"
    has = lambda text, pattern: f"{text} LIKE {_bind(params, f'%{pattern}%')}"  # noqa: E731
    long_ = []
    if {"AADHAAR", "CARD", "HEALTH"} & set(cats):
        # not inside a longer code: the groups of a GUID are digits and dashes too
        twelve = [f"9999{a}9999{b}9999" for a in ("", " ", "-") for b in ("", " ", "-")]
        longer = [
            "9" * 13,
            "9999 9999 9999 9",
            "9999-9999-9999-9",
            "9999 999999 9",
            "9999-999999-9",
            "99-9999-9999-9999",
        ]
        ends = [f"%{_EDGE}{_pattern(x)}{_EDGE}%" for x in twelve] + [f"%{_EDGE}{_pattern(x)}%" for x in longer]
        long_ += [f"(' ' + {cell} + ' ') LIKE {_bind(params, x)}" for x in ends]
    if "PHONE" in cats:
        long_.append(has(tight, "[6-9]" + "[0-9]" * 9))
    if words:  # a code without a space holds no word, and most texts hold no letter of another script
        lower, plain = f"LOWER({cell})", [w for w in words if w.isascii()]
        local = [w for w in words if not w.isascii()]
        named = f"WHEN {' OR '.join(has(lower, w) for w in plain)} THEN 1 "
        named += f"WHEN {has(cell, '[^ -~]')} THEN CASE WHEN {' OR '.join(has(cell, w) for w in local)} THEN 1 END"
        long_.append(f"{has(cell, '[ :#]')} AND CASE {named} END = 1")
    parts = [f"CASE WHEN {has(tight, _N * 7)} THEN CASE WHEN {' OR '.join(long_)} THEN 1 END END = 1"] if long_ else []
    if "PAN" in cats:
        parts.append(has(cell, _pattern("AAAAA9999A")))
    if "EMAIL" in cats:
        parts.append(has(cell, "_@_%._"))
    elif "UPI" in cats:
        bank = " OR ".join(has(f"LOWER({cell})", "_@" + h) for h in sorted(UPI_HANDLES))
        parts.append(f"CASE WHEN CHARINDEX('@', {cell}) > 0 THEN CASE WHEN {bank} THEN 1 END END = 1")
    return "(" + (" OR ".join(parts) or "1=0") + ")"


# ---------------------------------------------------------------- Oracle: a pattern has at most 512 bytes
def chunks(words, before: str, after: str, most: int = 480) -> list[str]:
    """before(a|b|c)after, in as many patterns as it takes."""
    out, now, room = [], [], most - len((before + after).encode()) - 2
    for w in words:
        if now and len("|".join([*now, w]).encode()) > room:
            out.append(now)
            now = []
        now.append(w)
    return [f"{before}({'|'.join(ws)}){after}" for ws in [*out, now] if ws]


class Long(str):
    """A column of Oracle that holds long text (CLOB): its fast text functions stop at 4,000 characters."""


def regexp_like(column: str, patterns: dict, words: tuple, params: dict) -> str:
    """The rows that may hold one of these types, or an official number beside a word. patterns: {type:
    [patterns]}, one is enough; words: patterns in Latin letters, and in other scripts.

    A funnel, as for SQL Server: a pattern takes five times longer than counting digits. Every digit becomes 0 and the
    signs between groups go, so twelve digits in a row are twelve zeros."""
    one = lambda p: f"REGEXP_LIKE({column}, {_bind(params, p)})"  # noqa: E731
    any_of = lambda ps: "(" + " OR ".join(map(one, ps)) + ")"  # noqa: E731
    numbers = [p for t, ps in patterns.items() if t in ("AADHAAR", "CARD", "HEALTH", "PHONE") for p in ps]
    at = [p for t, ps in patterns.items() if t in ("UPI", "EMAIL") for p in ps]
    capitals = "BCDEFGHIJKLMNOPQRSTUVWXYZ"
    if isinstance(column, Long):
        many = lambda n: one(f"[0-9]([ ./-]?[0-9]){{{n - 1}}}")  # noqa: E731
        spaced, other_script, pan = one("[ :#]"), one("[^ -~[:space:]]"), "1=1"
    else:
        tight = f"TRANSLATE({column}, '123456789 -/.', '000000000')"
        many = lambda n: f"INSTR({tight}, '{'0' * n}') > 0"  # noqa: E731
        spaced = f"INSTR(TRANSLATE({column}, ':#', '  '), ' ') > 0"
        other_script = f"LENGTHB({column}) <> LENGTH({column})"
        shape = f"TRANSLATE({column}, '{capitals}123456789', '{'A' * 25}{'0' * 9}')"
        pan = f"INSTR({shape}, 'AAAAA0000A') > 0"
    latin, local = words or ([], [])
    inner = []
    if numbers:
        inner.append(f"WHEN {many(10 if 'PHONE' in patterns else 12)} AND {any_of(numbers)} THEN 1")
    if words:  # a code without a space holds no word
        inner.append(f"WHEN {many(7)} AND {spaced} AND {any_of(latin)} THEN 1")
    if "PAN" in patterns:
        inner.append(f"WHEN {pan} AND {any_of(patterns['PAN'])} THEN 1")
    parts = [f"CASE WHEN {many(4)} THEN CASE {' '.join(inner)} END END = 1"] if inner else []
    if words:
        digits = one(f"{_N}([ ./-]?{_N}){{6}}")
        found = f"CASE WHEN {digits} THEN CASE WHEN {any_of([*local, *latin])} THEN 1 END END"
        parts.append(f"CASE WHEN {other_script} THEN {found} END = 1")
    if at:
        parts.append(f"CASE WHEN INSTR({column}, '@') > 0 THEN CASE WHEN {any_of(at)} THEN 1 END END = 1")
    return "(" + (" OR ".join(parts) or "1=0") + ")"


# ---------------------------------------------------------------- connections
_FIRST = threading.local()  # the server that a connection to SQL Server was opened for


def may_write(conn, backend: str) -> bool | None:
    """Can this account change data? For the two databases where a session cannot be asked, and None for the others."""
    from sqlalchemy import text

    if backend == "mssql":
        rights = " + ".join(
            f"ISNULL(HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', '{r}'), 0)"
            for r in ("INSERT", "UPDATE", "DELETE", "ALTER")
        )
        return bool(conn.execute(text(f"SELECT {rights}")).scalar())
    return None


_CHANGE = ("INSERT", "UPDATE", "DELETE", "TRUNCATE", "DROP", "ALTER", "CREATE", "SUPER", "ALL PRIVILEGES")
_ORACLE_CHANGE = "('INSERT', 'UPDATE', 'DELETE', 'ALTER')"


def can_change(conn, backend: str) -> bool | None:
    """Has this account been given a right to change data? The session of a scan only reads anyway; this is about the
    account. None when it cannot be told."""
    from sqlalchemy import text

    if (may := may_write(conn, backend)) is not None:
        return may
    if backend == "postgresql":
        return bool(
            conn.execute(
                text(
                    "SELECT COALESCE((SELECT rolsuper FROM pg_roles WHERE rolname = current_user), false) OR EXISTS ("
                    "SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.relkind IN ('r', 'p') "
                    "AND n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname NOT LIKE 'pg_toast%' AND ("
                    "has_table_privilege(c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE') "
                    "OR has_any_column_privilege(c.oid, 'INSERT, UPDATE')))"
                )
            ).scalar()
        )
    if family(backend) == "mysql":
        lines = [str(r[0]) for r in conn.execute(text("SHOW GRANTS"))]
        rights = [m[1].upper() for x in lines if (m := re.match(r"GRANT (.+?) ON ", x, re.I))]
        if any(re.search(rf"\b{w}\b", r) for r in rights for w in _CHANGE):
            return True
        roles = [x for x in lines if not re.match(r"(GRANT .+? ON |SET DEFAULT ROLE )", x, re.I)]
        return None if roles else False  # what a role may do is not in this list
    if backend == "oracle":
        return bool(
            conn.execute(
                text(
                    "SELECT (SELECT COUNT(*) FROM user_tables) + (SELECT COUNT(*) FROM session_privs WHERE privilege IN "
                    "('INSERT ANY TABLE', 'UPDATE ANY TABLE', 'DELETE ANY TABLE')) + (SELECT COUNT(*) FROM all_tab_privs "
                    f"WHERE privilege IN {_ORACLE_CHANGE} AND table_schema NOT IN "
                    "(SELECT username FROM all_users WHERE oracle_maintained = 'Y')) FROM dual"
                )
            ).scalar()
        )
    return None


def cannot_read(conn, backend: str) -> set[tuple]:
    """Tables that the database lists although this account may not read them: {(schema, table)}. MySQL, Oracle and
    MongoDB list only what the account may see."""
    from sqlalchemy import text

    ask = {
        "postgresql": "SELECT n.nspname, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE "
        "c.relkind IN ('r', 'p', 'm') AND NOT (has_schema_privilege(n.oid, 'USAGE') AND "
        "(has_table_privilege(c.oid, 'SELECT') OR has_any_column_privilege(c.oid, 'SELECT')))",
        "mssql": "SELECT s.name, t.name FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id WHERE "
        "ISNULL(HAS_PERMS_BY_NAME(QUOTENAME(s.name) + '.' + QUOTENAME(t.name), 'OBJECT', 'SELECT'), 0) = 0",
    }.get(backend)
    return {tuple(r) for r in conn.execute(text(ask))} if ask else set()


def wait(conn, backend: str, seconds: float) -> float | None:
    """Set how long one statement of this connection may take; returns the limit it had. None for a database that is
    told so in SQL."""
    raw = conn.connection.driver_connection if backend in ("mssql", "oracle") else None
    if backend == "mssql":
        line = raw._tds_socket.sock  # the driver has no public way to change it later
        before = line.gettimeout() if hasattr(line, "gettimeout") else raw._tds_socket.query_timeout
        line.settimeout(seconds)
        return before
    if backend == "oracle":
        before, raw.call_timeout = raw.call_timeout / 1000, max(1, int(seconds * 1000))
        return before
    return None


def address(url):
    """The address with the driver that we ship. For Oracle the last part is the name of the service, as in every tool of
    today, and not the older SID."""
    kind = url.get_backend_name()
    if "+" not in url.drivername and kind in DRIVERS:
        url = url.set(drivername=DRIVERS[kind])
    if kind == "oracle" and url.database and not url.query:
        url = url.set(database="", query={"service_name": url.database})
    return url


def _same_server(host: str, other: str) -> bool:
    """A cloud of Microsoft answers a sign-in with the name of another of its own servers. No other name is followed: the
    password was entered for one server."""
    own = ".database.windows.net"
    host, other = host.lower().rstrip("."), other.lower().rstrip(".")
    return host == other or (host.endswith(own) and other.endswith(own))


def sql_server(url, statement_ms: int, lock_ms: int, pool: int, how: dict | None = None):
    """A pool for SQL Server. It has no read-only session: the scan sends SELECT only, never commits. It does not
    ask for a read-only copy: the server would answer with another host, which nobody allowed. The line is always encrypted.
    In Azure, and when it is asked for (how: line.py), the certificate must be the right one; elsewhere it is usually one
    that the server made for itself, so it is not checked, as with PostgreSQL."""
    import certifi
    import pytds.tls
    from cryptography import x509
    from OpenSSL import SSL
    from OpenSSL.crypto import X509
    from sqlalchemy import create_engine, event

    from . import line

    def context(cafile):
        ctx = SSL.Context(SSL.TLS_CLIENT_METHOD)
        ctx.set_min_proto_version(SSL.TLS1_2_VERSION)
        ctx.set_max_proto_version(SSL.TLS1_2_VERSION)  # this protocol has no later one inside it
        if cafile.startswith("own:"):
            for one in x509.load_pem_x509_certificates(cafile[4:].encode()):
                ctx.get_cert_store().add_cert(X509.from_cryptography(one))
        else:
            ctx.load_verify_locations(cafile=certifi.where())
        ctx.set_verify(SSL.VERIFY_NONE if cafile == "any" else SSL.VERIFY_PEER)
        return ctx

    real = getattr(pytds._connect, "real", pytds._connect)

    def connect(*a, **k):
        first = getattr(_FIRST, "host", None)
        if first and not _same_server(first, k["host"]):  # the server sent us on, with the password in our hands
            raise pytds.Error("The server named another server, and we do not send a password there")
        _FIRST.host = first or k["host"]
        try:
            return real(*a, **k)
        finally:
            _FIRST.host = first

    connect.real = real
    pytds._connect = connect
    pytds.tls.create_context = context
    pytds.tls.validate_host = lambda cert, name: line.name_fits(cert, name.decode("ascii"))
    azure = (url.host or "").lower().endswith(".database.windows.net")
    sure = azure or (how or {}).get("mode") == "checked"
    own = (how or {}).get("ca") or ""

    eng = create_engine(
        url,
        pool_size=pool,
        max_overflow=0,
        pool_pre_ping=True,
        connect_args={
            "timeout": statement_ms / 1000,
            "login_timeout": 15,
            "appname": "dpdp-guard",
            "cafile": f"own:{own}" if own else "azure" if azure else "public" if sure else "any",
            "validate_host": sure,
        },
    )

    @event.listens_for(eng, "connect")
    def _limits(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute(f"SET LOCK_TIMEOUT {int(lock_ms)}")
        cur.close()

    @event.listens_for(eng, "before_cursor_execute", retval=True)
    def _no_locks(_conn, _cur, sql, params, _context, _many):
        # Rows are read without locks, so that nobody who works in the database has to wait. The system's own lists
        # refuse that: there it made keys and links disappear without a word.
        level = "COMMITTED" if re.search(r"\bsys\.|INFORMATION_SCHEMA|READPAST", sql, re.I) else "UNCOMMITTED"
        return f"SET TRANSACTION ISOLATION LEVEL READ {level}; {sql}", params

    @event.listens_for(eng, "handle_error")
    def _give_up(context):
        # The driver only stops waiting; the server would go on with the statement. Closing the line ends it there too.
        if isinstance(context.original_exception, TimeoutError) or "timed out" in str(context.original_exception):
            context.is_disconnect, context.invalidate_pool_on_disconnect = True, False

    return eng


def oracle(url, statement_ms: int, pool: int):
    """A pool for Oracle, without Oracle's own client. Every transaction is read-only: the server refuses a change."""
    import oracledb
    from sqlalchemy import create_engine, event

    oracledb.defaults.fetch_lobs = False  # long text as text, not as a handle
    eng = create_engine(
        url,
        pool_size=pool,
        max_overflow=0,
        pool_pre_ping=True,
        exclude_tablespaces=(),  # else tables that somebody keeps in SYSTEM are left out without a word
    )

    @event.listens_for(eng, "connect")
    def _limits(dbapi_conn, _):
        dbapi_conn.call_timeout = int(statement_ms)
        cur = dbapi_conn.cursor()
        cur.execute("ALTER SESSION SET NLS_SORT = BINARY NLS_COMP = BINARY")  # [A-Z] is capitals only
        cur.close()

    @event.listens_for(eng, "begin")
    def _read_only(conn):
        conn.exec_driver_sql("SET TRANSACTION READ ONLY")

    return eng
