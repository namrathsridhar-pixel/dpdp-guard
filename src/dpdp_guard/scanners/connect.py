"""The connection test: five points, one line each, and the list of tables to choose from. No value is read.

Every text says what happened and what to do. The words of a driver are never passed on: they can hold a name or a
password."""

from __future__ import annotations

import logging
import socket
import ssl
from contextlib import suppress
from urllib.parse import urlsplit

from . import chosen, dialects, line, mongo

ANSWERS, LINE, LOGIN, RIGHTS, TABLES = POINTS = ("server", "line", "login", "rights", "tables")
NAME = "We cannot find a server with this name. Check the spelling."
SILENT = (
    "The server did not answer. A firewall may block us, or DPDP Guard runs on another computer than you think: "
    "'localhost' means the computer where DPDP Guard runs."
)
REFUSED = "The server refused this user or password."
NO_DATABASE = "This server has no database with this name, or the account may not see it."
NO_TABLE = "We are connected, but this account cannot read any table. Give it the right to read."
MAY_WRITE = "This account can change data. We only read, but please use a read-only account."
OPEN_LINE = "This server offers no encrypted line. You asked for one, so we stopped."
WRONG_CERTIFICATE = "We could not confirm that this is the right server. We stopped and sent no password."
SENT_ON = "The server named another server. We stopped, because your password was entered for this one only."
NO_READ_ONLY = "We could not make a session that can only read, so we stopped."
OTHER = "The server answered, but the connection did not work. Check the type of database and the port."


class Stopped(Exception):
    """The test ends at this point: (point, text)."""

    def __init__(self, point: str, text: str):
        self.point, self.text = point, text
        super().__init__(text)


def _reach(host: str, port: int | None, seconds: float = 8):
    try:
        socket.create_connection((host, port), timeout=seconds).close()
    except socket.gaierror:
        raise Stopped(ANSWERS, NAME) from None
    except (OSError, UnicodeError):
        raise Stopped(ANSWERS, SILENT) from None


def why(e: BaseException, engine: str) -> Stopped:
    """The point where a driver stopped, and our words for it. Known by numbers and types, not by the text alone."""
    found: list[BaseException] = []
    todo: list = [e]
    while todo:
        x = todo.pop()
        if isinstance(x, BaseException) and x not in found:
            found.append(x)
            todo += [x.__cause__, x.__context__, getattr(x, "orig", None), *(a for a in x.args if a is not x)]
    text = " ".join(str(x) for x in found)
    codes = {c for x in found for c in _codes(x)}
    if any(isinstance(x, line.NotEncrypted) for x in found) or "refuses SSL" in text or "SSL is required but" in text:
        return Stopped(LINE, OPEN_LINE)
    if (
        any(isinstance(x, ssl.SSLCertVerificationError) for x in found)
        or "certificate verify failed" in text.lower()
        or "Certificate does not match" in text
    ):
        return Stopped(LINE, WRONG_CERTIFICATE)
    if "named another server" in text:
        return Stopped(LOGIN, SENT_ON)
    if codes & {"3D000", 1049, 1044, 4060, 12514, 12505, 6001, 6003}:
        return Stopped(TABLES, NO_DATABASE)
    if codes & {"28P01", "28000", "42501", 1045, 1698, 18456, 1017, 28000, 18, 13, 8000}:
        return Stopped(LOGIN, REFUSED)
    if any(isinstance(x, (ssl.SSLError, line.SSLFault)) for x in found):
        return Stopped(LINE, OTHER)
    if any(isinstance(x, (TimeoutError, ConnectionError)) for x in found) or "timed out" in text:
        return Stopped(ANSWERS, SILENT)
    if "ORA-01017" in text:
        return Stopped(LOGIN, REFUSED)
    if engine == "mongodb" and any(type(x).__name__ in ("ConfigurationError", "NoNameservers") for x in found):
        return Stopped(ANSWERS, NAME)
    if engine == "mongodb" and any(type(x).__name__ == "ServerSelectionTimeoutError" for x in found):
        return Stopped(ANSWERS, SILENT)
    logging.getLogger("dpdp_guard").warning("connection test: %s", type(e).__name__)  # the type only, never its text
    return Stopped(LOGIN, OTHER)


def _codes(x) -> list:
    """The number that a server gives to an error, whatever the driver calls it."""
    out = [c for n in ("code", "msg_no", "number") if isinstance(c := getattr(x, n, None), (int, str))]
    for a in x.args if isinstance(x, BaseException) else ():
        if isinstance(a, dict):  # pg8000: {"C": the code, "M": the text}
            out.append(a.get("C"))
        elif isinstance(a, int):  # PyMySQL: (number, text)
            out.append(a)
        else:
            out += [c for n in ("code", "full_code") if isinstance(c := getattr(a, n, None), int)]
    return [c for c in out if c]


def test(url: str, how: dict | None = None, seconds: float = 30) -> dict:
    """{"ok", "points": [{"point", "state": "good", "look" or "bad", "text"}], "tables": [[schema, name, about people,
    can be read]], "more"}. The points after a bad one are left out: nobody knows them."""
    u = urlsplit(url)
    engine, points = dialects.family(u.scheme.split("+")[0]), []
    good = lambda point, text, look=False: points.append(  # noqa: E731
        {"point": point, "state": "look" if look else "good", "text": text}
    )
    how = {**(how or {"mode": "auto", "ca": ""}), "seconds": seconds}
    out: dict = {"ok": False, "points": points, "tables": [], "more": 0}
    try:
        if u.scheme != "mongodb+srv":  # that kind of name stands for several servers; only the driver can ask for them
            _reach(u.hostname or "", u.port or dialects.PORTS.get(engine))
        try:
            facts = _mongo(url, how) if mongo.is_address(url) else _sql(url, how)
        except Stopped:
            raise
        except Exception as e:
            raise why(e, engine) from None
    except Stopped as s:
        if s.point != ANSWERS:
            good(ANSWERS, "Server answers")
        if s.point in (LOGIN, RIGHTS, TABLES) and how["mode"] != "auto":
            good(LINE, _of_line(True, how["mode"]))
        if s.point in (RIGHTS, TABLES):
            good(LOGIN, "User and password accepted")
        points.append({"point": s.point, "state": "bad", "text": s.text})
        return out
    good(ANSWERS, "Server answers")
    good(LINE, _of_line(facts["encrypted"], facts["mode"]), not facts["encrypted"])
    good(LOGIN, "User and password accepted")
    if facts["may_write"] is None:
        good(RIGHTS, "We could not see whether this account can change data. We only read.", True)
    else:
        good(RIGHTS, MAY_WRITE if facts["may_write"] else "Account can only read", facts["may_write"])
    tables = sorted(facts["tables"], key=lambda t: (not t[2], t[0], t[1]))
    can, cannot = [t for t in tables if t[3]], [t for t in tables if not t[3]]
    if not can:
        points.append({"point": TABLES, "state": "bad", "text": NO_TABLE})
        return out
    schemas = len({t[0] for t in can if t[0]})
    one = lambda n, w: f"{n:,} {w}{'' if n == 1 else 's'}"  # noqa: E731
    where = f" in {one(schemas, 'schema')}" if schemas else ""
    good(
        TABLES,
        f"{one(len(can), facts['word'])}{where} can be read"
        + (f". {len(cannot):,} more cannot be read by this account" if cannot else ""),
        bool(cannot),
    )
    return out | {"ok": True, "tables": tables[: chosen.MOST], "more": max(0, len(tables) - chosen.MOST)}


def _of_line(encrypted: bool, mode: str) -> str:
    if not encrypted:
        return "Line is not encrypted. Others on the way could read along. Choose Required if your server can do it"
    return f"Line is encrypted (certificate checked: {'yes' if mode == 'checked' else 'no'})"


def _sql(url: str, how: dict) -> dict:
    from sqlalchemy import inspect, text

    from . import database

    eng, backend = database._engine(url, how)
    try:
        with eng.connect() as conn:
            if backend == "oracle":  # refuses the transaction itself, before the first statement
                conn.execute(text("SELECT 1 FROM dual"))
            elif backend != "mssql" and not only_reads(conn, backend):
                raise Stopped(RIGHTS, NO_READ_ONLY)
            insp = inspect(conn)
            tables = database.tables_in(insp, dialects.user_schemas(conn, backend, insp))
            locked = dialects.cannot_read(conn, backend)
            personal = _personal_tables(conn, backend)
            azure = backend == "mssql" and (urlsplit(url).hostname or "").endswith(".database.windows.net")
            return {
                "encrypted": backend == "mssql" or line.is_encrypted(conn.connection.driver_connection),
                "mode": "checked" if azure else how["mode"],
                "may_write": _rights(conn, backend),
                "tables": [
                    [s or "", t, (s, t) in personal or database._about_people(t), (s, t) not in locked]
                    for s, t in tables
                ],
                "word": "table",
            }
    finally:
        eng.dispose()


def _column_names(conn, backend: str) -> list[tuple]:
    """(schema, table, column) of the whole database with one question to it. Names only."""
    from sqlalchemy import text

    if backend == "oracle":
        ask = "SELECT owner, table_name, column_name FROM all_tab_columns"
        name = conn.dialect.normalize_name
        return [tuple(map(name, r)) for r in conn.execute(text(ask))]
    ask = "SELECT table_schema, table_name, column_name FROM information_schema.columns"
    return [tuple(r) for r in conn.execute(text(ask))]


def _personal_tables(conn, backend: str) -> set[tuple]:
    """The tables with a column that is named like personal data. A hint for the page: when it cannot be found out, the name
    of the table alone decides."""
    from ..datatypes import ColumnClassifier

    try:
        known, seen = ColumnClassifier(), {}
        out = set()
        for schema, table, column in _column_names(conn, backend):
            if (key := (column, table)) not in seen:
                seen[key] = known.classify(column, table) not in (None, "ADDRESS")  # a list of cities is not personal
            if seen[key]:
                out.add((schema, table))
        return out
    except Exception:
        with suppress(Exception):
            conn.rollback()
        return set()


def only_reads(conn, backend: str) -> bool:
    from sqlalchemy import text

    ask = "SHOW transaction_read_only" if backend == "postgresql" else "SELECT @@session.tx_read_only"
    try:
        said = conn.execute(text(ask)).scalar()
    except Exception:  # newer servers have another name for it
        said = conn.execute(text("SELECT @@session.transaction_read_only")).scalar()
    return str(said).lower() in ("on", "1", "true")


def _rights(conn, backend: str) -> bool | None:
    with suppress(Exception):
        return dialects.can_change(conn, backend)
    with suppress(Exception):
        conn.rollback()
    return None


def _mongo(url: str, how: dict) -> dict:
    from .database import _about_people

    c = mongo.client(url, how=how)
    try:
        encrypted = c.options.pool_options._ssl_context is not None
        names = [x["name"] for x in c[mongo.database_of(url)].list_collections() if x.get("type") != "view"]
    finally:
        c.close()
    return {
        "encrypted": encrypted,
        "mode": "checked" if url.startswith("mongodb+srv") else how["mode"],
        "may_write": mongo.may_write(url, how),
        "tables": [["", n, _about_people(n), True] for n in names if not n.startswith("system.")],
        "word": "collection",
    }
