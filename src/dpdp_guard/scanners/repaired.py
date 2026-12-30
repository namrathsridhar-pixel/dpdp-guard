"""The proof of a repair in a large table (specs/17). A sample of 100 rows cannot say that nothing is left in 60,000. So the
database itself counts, over every row, the cells that could still hold a number of a type, in any way of writing that the
scan can read: with dots or spaces, in the digits of another script, in Base64, hexadecimal or %20. No cell: nothing is
left. A few cells: they are judged here, in memory, and never kept. Too many, no time, or an error: no proof.

This search is wider than the one that finds rare numbers (every_row.py), because it answers the opposite question. There, a
doubt means "do not accuse"; here, a doubt means "do not call it fixed".

What is kept of it: the type, the number of rows searched, and that 0 were found. Never a value."""

from __future__ import annotations

import re
import time
import unicodedata
from contextlib import contextmanager
from functools import lru_cache

from .. import protection
from ..validators import UPI_HANDLES, detect_all
from . import dialects, every_row, jsonwalk, proof, worded

SECONDS = 60  # for one table
FEW = 3000  # different values of one column that are judged here; with more, nothing is proven
CELL = 8_192  # a longer text is not judged: that could take many seconds. It counts as left, so it proves nothing
CONTACTS = ("PHONE", "EMAIL")

_EDGE, _STOP, _GAP = "(^|[^A-Za-z0-9])", "([^A-Za-z0-9]|$)", "[^A-Za-z0-9]"
# Codes that anyone can undo. Base64 of plain text shows in its letters: every group of four begins in a certain way, which
# cipher text does only by luck (once in fourteen groups), and the same goes for hexadecimal. "%32" and the digits of
# another script inside JSON as well
_BASE64 = "([I-Za-f][C-HS-Xi-nyz0-3][ABEFIJMNQRUVYZcdghklopstwx014589][A-Za-z0-9+/_-])"
_CODED = "|".join(
    (
        f"(^|[^A-Za-z0-9+/_-]){_BASE64}{{3,}}[A-Za-z0-9+/_-]{{0,3}}={{0,2}}([^A-Za-z0-9+/=_-]|$)",
        f"(^|[^A-Za-z0-9]|0x)([2-7][0-9A-Fa-f]){{9,}}{_STOP}",
        "%[2-7][0-9A-Fa-f]",
        r"\\u0([9A-Da-d](6[6-9a-fA-F]|[eE][6-9a-fA-F])|6(6[0-9]|[fF][0-9]))",
    )
)


@lru_cache(maxsize=1)
def _digit() -> str:
    """One digit in any script."""
    starts = [n for n in range(0x80, 0x10000) if chr(n).isdecimal() and unicodedata.decimal(chr(n)) == 0]
    return "[0-9" + "".join(f"{chr(n)}-{chr(n + 9)}" for n in starts) + "]"


def _numbers(least: int) -> str:
    """A number with at least so many digits, with up to four signs between them, and with a word stuck to it."""
    d = _digit()
    return f"{_EDGE}[A-Za-z]{{0,10}}{d}({_GAP}{{0,4}}{d}){{{least - 1},}}[A-Za-z]{{0,10}}{_STOP}"


def _without_the_last(least: int) -> str:
    """A whole cell with this many digits and no letter: a number of which somebody cut off the check digit."""
    return f"^{_GAP}{{0,4}}{_digit()}({_GAP}{{0,4}}{_digit()}){{{least - 1}}}{_GAP}{{0,4}}$"


def _lettered(letters: str, digits: int, after: str = "") -> str:
    return f"{_EDGE}{letters}({_GAP}{{0,2}}{_digit()}){{{digits}}}{after}{_STOP}"


@lru_cache(maxsize=1)
def shapes() -> dict[str, str]:
    """{type: everything that could be a number of it}. The same text works in PostgreSQL, MySQL, MariaDB and Python."""
    any_case = lambda word: "".join(f"[{c}{c.upper()}]" if c.isalpha() else c for c in word)  # noqa: E731
    return {
        "AADHAAR": f"{_numbers(12)}|{_without_the_last(11)}",
        "CARD": _numbers(12),
        "HEALTH": _numbers(14),
        "PHONE": _numbers(10),
        "BANK": f"{_numbers(9)}|{_EDGE}[A-Za-z]{{2}}{_GAP}?[0-9]{{2}}({_GAP}?[A-Za-z0-9]){{11,30}}{_STOP}",
        "PAN": _lettered("([Pp][Aa][Nn])?[A-Za-z]{5}", 4, f"{_GAP}{{0,2}}[A-Za-z]"),
        "PASSPORT": _lettered("[A-Za-z]", 7),
        "VOTER_ID": _lettered("[A-Za-z]{3}", 7),
        "DRIVING_LICENSE": _lettered("[A-Za-z]{2}", 13),
        "UPI": "@(" + "|".join(any_case(h) for h in sorted(UPI_HANDLES)) + ")([^A-Za-z0-9]|$)",
        "EMAIL": "[^ ]@[A-Za-z0-9-]",
    }


# Made-up numbers that the database must find before we believe that it finds none
_LONG = (
    "2341.2341.2346",
    "\u0968\u0969\u096a\u0967 \u0968\u0969\u096a\u0967 \u0968\u0969\u096a\u096c",
    "MjM0MTIzNDEyMzQ2",
    "323334313233343132333436",
)
EXAMPLES = {
    **dict.fromkeys(("CARD", "PHONE", "BANK"), _LONG),
    "AADHAAR": (*_LONG, "2341 2341 234"),
    "HEALTH": ("23-4123-4123-4123", _LONG[2]),
    "PAN": ("abcde 1234 f", "ABCDE1234F"),
    "PASSPORT": ("a 1234567",),
    "VOTER_ID": ("abc/1234567",),
    "DRIVING_LICENSE": ("mh 12 2011 1234567",),
    "UPI": ("someone@" + sorted(UPI_HANDLES)[0].upper(),),
    "EMAIL": ("someone@example.in",),
}


def _patterns(cats) -> list[str]:
    """The patterns for these types together. One after the other: a database is three times slower with all in one."""
    longer = ("AADHAAR", "CARD", "HEALTH", "PHONE") if "BANK" in cats else ()  # nine digits or more find these as well
    return [*dict.fromkeys(shapes()[c] for c in cats if c not in longer), _CODED]


@lru_cache(maxsize=64)
def _compiled(cats: tuple):
    return re.compile("|".join(_patterns(cats)))


_UUID = "^[0-9A-Fa-f]{8}-([0-9A-Fa-f]{4}-){3}[0-9A-Fa-f]{12}$"  # a random token; one in 300 ends in twelve digits


def matches(cat: str, value: str) -> bool:
    """Would the search in the database notice this cell? For SQLite, and for the tests."""
    return bool(_compiled((cat,)).search(value)) and not re.match(_UUID, value)


def can(backend: str) -> bool:
    """The databases with this search. Tried on SQLite, PostgreSQL 16 and MariaDB 10.11. MySQL has the same words but was not
    tried: there, as in every other version, _understands decides. The others have no proof, so nothing closes there."""
    return backend in ("sqlite", "postgresql", "mysql", "mariadb")


def searchable(coltype: str, backend: str) -> bool:
    """False for a column that is too small for these numbers, and for bytes: a number can hide there in any form."""
    return every_row.can_hold(coltype, backend) and not re.search("BLOB|BYTEA|BINARY", (coltype or "").upper())


def types_for(tiers: dict, everywhere: bool) -> list[str]:
    """The types with a form that can be searched. Phone numbers and addresses only where they may not be readable."""
    return [c for c in shapes() if protection.tier(c, tiers) != "C" or (everywhere and c in CONTACTS)]


def _cut(cat: str, text: str) -> bool:
    """Only the check digit is missing, and nothing else is in the cell. Anyone can work that digit out again."""
    if any(c.isalpha() for c in text) or re.search(r"[*•#]", text):
        return False
    digits = "".join(str(unicodedata.decimal(c)) for c in text if c.isdecimal())
    if cat == "AADHAAR":
        return len(digits) == 11 and digits[0] in "23456789"
    return cat == "CARD" and bool(re.fullmatch(r"[4568]\d{14}|3[47]\d{12}", digits))


def is_left(cat: str, value: str, column: str, context: list[str]) -> bool:
    """Does this cell still hold a number of this type? Every way in which the scan reads a cell is tried, and a number that
    fits only by luck counts too."""
    from .database import _identity, as_text

    if cat == "BANK" or len(value) > CELL:
        return True  # an account number has no check digit: its form is all there is
    plain = as_text(value)
    inside = as_text(protection.readable_encoding(plain.strip()))
    if protection.shape(inside or plain, column, "") in ("hashed", "encrypted", "token"):
        return False
    if _cut(cat, inside or plain):
        return True
    doc = jsonwalk.parse(inside or plain)
    if doc is not None and jsonwalk.is_cut(doc):
        return True
    parts = [as_text(leaf) for _path, leaf in jsonwalk.leaves(doc)] if doc is not None else []
    for text in filter(None, (plain, inside, *parts, *map(protection.readable_encoding, parts))):
        for kind, raw, s, e, _entity, _certain in detect_all(text, context):
            if kind == cat and not proof.not_personal(cat, raw, text, s, e):
                return True
        if (one := _identity(text)) and one[0] == cat:
            return True
        if any(kind == cat for kind, *_ in worded.find(text)):
            return True
    return False


@contextmanager
def _limited(conn, backend: str, end: float):
    """Gives ask(sql, values), which runs one statement that may last until the end. Afterwards the limits are as before."""
    from sqlalchemy import text

    kind, raw, usual = dialects.family(backend), None, None
    if kind == "sqlite":
        raw, finders = conn.connection.driver_connection, {}

        def left(cats, value):
            if value is None:
                return 0
            if cats not in finders:
                finders[cats] = _compiled(tuple(cats.split(",")))
            if isinstance(value, bytes):
                return 1  # a number in bytes does not look like one: never a proof
            value = str(value)
            return int(bool(finders[cats].search(value)) and not re.match(_UUID, value))

        raw.create_function("dpdp_left", 2, left, deterministic=True)
        raw.set_progress_handler(lambda: int(time.monotonic() > end), 10_000)
    elif kind == "mysql":
        for name in ("max_statement_time", "max_execution_time"):  # MariaDB (seconds) and MySQL (milliseconds)
            try:
                usual = (name, conn.execute(text(f"SELECT @@SESSION.{name}")).scalar())
                break
            except Exception:
                conn.rollback()

    def ask(sql: str, values: dict):
        seconds = end - time.monotonic()
        if seconds <= 0 or (kind == "mysql" and not usual):
            raise TimeoutError
        ms = max(1, int(seconds * 1000))
        if kind == "postgresql":
            conn.execute(text(f"SET LOCAL statement_timeout = {ms}"))
        elif usual:
            conn.execute(text(f"SET SESSION {usual[0]} = {ms / 1000 if usual[0] == 'max_statement_time' else ms}"))
        return conn.execute(text(sql), values).fetchall()

    try:
        yield ask
    finally:
        conn.rollback()
        if raw:
            raw.set_progress_handler(None, 0)
        if usual:
            conn.execute(text(f"SET SESSION {usual[0]} = {usual[1]}"))


def _condition(backend: str, column: str, cats, said: dict) -> str:
    """The condition for a cell that may still hold one of these types. column is quoted already."""
    kind = dialects.family(backend)
    name = f"p{len(said)}"
    if kind == "sqlite":
        said[name] = ",".join(cats)
        return f"dpdp_left(:{name}, {column}) = 1"
    cell, op = (f"CAST({column} AS text)", "~") if kind == "postgresql" else (f"CAST({column} AS CHAR)", "REGEXP")
    said.setdefault("u", _UUID)
    any_of = []
    for i, pattern in enumerate(_patterns(cats)):
        said[f"{name}_{i}"] = ("(?-i)" if kind == "mysql" else "") + pattern  # it may take a and A for the same letter
        any_of.append(f"{cell} {op} :{name}_{i}")
    return f"(({' OR '.join(any_of)}) AND NOT {cell} {op} :u)"


def search(conn, backend: str, table: str, columns: dict, seconds: float, context) -> dict | None:
    """{"rows": how many rows were searched, "none": {column: types of which nothing is left}, "left": {column: types that
    may still be there}}, or None when nothing was searched. Column by column, in the order given, so that a table that is
    too large for the time still has a proof for its first columns. table and the names in SQL are quoted already.

    columns: {column: (its name in SQL, the types to look for)}; context(column) -> words that help to read a value."""
    out: dict = {"rows": 0, "none": {}, "left": {}}
    try:
        end = time.monotonic() + seconds
        with _limited(conn, backend, end) as ask:
            if not _understands(ask, backend, sorted({c for _q, cats in columns.values() for c in cats})):
                return None
            for column, (q, cats) in columns.items():
                said: dict = {}
                some = f"SUM(CASE WHEN {_condition(backend, q, cats, said)} THEN 1 ELSE 0 END)"
                ((n, cells),) = ask(f"SELECT COUNT(*), {some} FROM {table}", said)
                if not n:
                    return None
                gone, left = [] if cells else list(cats), []
                for cat in cats if cells else ():
                    (left if _any_left(ask, end, backend, table, q, cat, column, context(column)) else gone).append(cat)
                out["rows"] = min(int(n), out["rows"] or int(n))  # other people may add rows meanwhile
                if gone:
                    out["none"][column] = gone
                if left:
                    out["left"][column] = left
    except Exception:  # no time left, or a column that cannot be compared: what was finished stands
        pass
    return out if out["rows"] else None


def _understands(ask, backend: str, cats: list[str]) -> bool:
    """Does this database find the examples with our patterns? Another version, or another set of letters, may not."""
    if backend == "sqlite" or not cats:
        return True  # there Python searches
    said: dict = {}
    found = []
    for i, (cat, example) in enumerate((c, x) for c in cats for x in EXAMPLES[c]):
        found.append(f"SUM(CASE WHEN {_condition(backend, f':x{i}', (cat,), said)} THEN 1 ELSE 0 END)")
        said[f"x{i}"] = example
    return all(ask(f"SELECT {', '.join(found)}", said)[0])


def _any_left(ask, end: float, backend: str, table: str, q: str, cat: str, column: str, context: list[str]) -> bool:
    """Judge the few cells that the database could not rule out. Too many of them count as left."""
    said: dict = {}
    cell = f"CAST({q} AS text)" if backend == "postgresql" else q
    where = _condition(backend, q, (cat,), said)
    short = f"CASE WHEN LENGTH({cell}) > {CELL} THEN NULL ELSE {cell} END"  # a long text never leaves the database
    cells = ask(f"SELECT DISTINCT {short} FROM {table} WHERE {where} LIMIT {FEW}", said)
    if len(cells) >= FEW or any(v is None or isinstance(v, bytes) for (v,) in cells):
        return True
    for (v,) in cells:
        if time.monotonic() > end:
            raise TimeoutError
        if is_left(cat, str(v), column, context):
            return True
    return False
