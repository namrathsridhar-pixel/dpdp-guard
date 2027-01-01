"""Database scanner (Step 17): find personal data in a database safely.

Design (docs/strategy/database-scan-performance.md):
  pass 1  metadata   - tables and columns from the catalogue (no row reads)
  pass 2  statistics - row-count estimates from the catalogue (no COUNT(*) on big tables)
  pass 3  sample     - mode limits with optional lower DPDP_DB_SAMPLE_ROWS cap
  pass 4  aggregate  - counts per category; no sample values are kept

Safety: read-only session, statement and lock timeouts, a table budget and a time budget,
low concurrency, and a stop flag. Raw values never leave this module; only masked examples do.
"""

from __future__ import annotations

import functools
import json
import os
import re
import threading
import time
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from .. import categories, datatypes, gazetteer, protection, rulepack
from ..declared import CANNOT_KNOW, a_year_ago, longest_said, named_limit
from ..points import digest
from ..validators import CONTEXT, LANDLINE, context_words, detect_all, luhn_ok, proven_entities, verhoeff_ok
from . import (
    access,
    chosen,
    code_more,
    db_children,
    db_consent,
    db_dates,
    dialects,
    every_row,
    jsonwalk,
    line,
    linkage,
    mongo,
    proof,
    repaired,
    rowlocators,
    sampling,
    structure,
    value_links,
    worded,
)
from .db_consent import links as consent_links
from .db_secrets import is_secret as is_credential
from .repo import split_ident

SAMPLE_ROWS = int(os.environ.get("DPDP_DB_SAMPLE_ROWS", "100"))
MAX_VALUES = 100  # per column
FEWEST_ROWS = 20  # a large database is read thinly before any part of it is left unread
MAX_TABLES = int(os.environ.get("DPDP_DB_MAX_TABLES", "500"))
MAX_LISTED = 5000  # tables over the limit whose columns are still listed as not checked
TIME_BUDGET_S = int(os.environ.get("DPDP_DB_TIME_BUDGET", "1800"))  # the installation cap; a mode may set less
DEFAULT_BUDGET_S = 600  # when the caller names no mode
STATEMENT_TIMEOUT_MS = 5000
LOCK_TIMEOUT_MS = 1000
CONCURRENCY = 2
SEARCH_ROWS = 1_000_000  # Standard searches every row of a table up to this size; In-depth has no limit
SEARCH_SECONDS = 60  # for one table
MAX_COUNTED = 40  # flagged columns whose matching rows are counted by the database
FILE_COLUMN = re.compile(
    r"(photo|scan|image|picture|selfie|signature|kyc|document|proof|aadhaar|aadhar|passport|certificate)", re.I
)
ENCRYPTED_HINTS = ("enc", "encrypted", "hash", "hashed", "cipher", "token", "masked", "digest")
# Rule 14(5): an "identifier" is a sequence issued by the Data Fiduciary to identify the person (enrolment ID,
# application reference, customer identification file number, licence number ...). Text columns only: an integer
# foreign key named enrolment_id points at a row, it is not issued to a person.
ISSUED_ID = re.compile(
    r"^(?:(employee|emp|staff|enrol?|enrol?ment|enrollment|application|applicant|customer_file|cif|member|membership|"
    r"roll|registration|licen[cs]e|learner|student|candidate|beneficiary|admission|matriculation|hall_ticket|"
    r"karmchari|vidyarthi|chhatra|panjikaran|namankan)_?(code|no|num|number|ref|reference|id|sankhya|kramank)|anukramank)$",
    re.I,
)
TEXT_TYPES = ("CHAR", "TEXT", "CLOB", "STRING")
MAX_CELL = 65_536  # characters of one value that are searched; a longer value is reported as read in part
READ_TYPES = ("CHAR", "TEXT", "CLOB", "STRING", "JSON", "XML", "DECIMAL", "NUMERIC", "INT", "REAL", "FLOAT", "DOUBLE")
# Types that cannot hold a readable identifier: leaving them unread leaves nothing open.
SAFE_TYPES = ("DATE", "TIME", "BOOL", "UUID", "ENUM", "SET", "INTERVAL", "YEAR", "BIT", "SERIAL")


def safe_label(url: str) -> str:
    """Connection label with no user name or password, e.g. 'postgresql://db.internal:5432/shop'."""
    from sqlalchemy.engine import make_url

    u = make_url(url)
    host = f"{u.host}:{u.port}" if u.host and u.port else (u.host or "")
    drv = u.get_backend_name()
    if drv == "sqlite":
        return f"sqlite:///{os.path.basename(u.database or '')}"
    return f"{drv}://{host}/{u.database or ''}"


def _engine(url: str, how: dict | None = None):
    """how: the line that was asked for (line.py). Without it everything is as before."""
    try:
        return _open(url, how)
    except ModuleNotFoundError as e:
        raise ValueError(
            f"A part for this kind of database is not installed ({e.name}). Install DPDP Guard again."
        ) from None


def _open(url: str, how: dict | None = None):
    from sqlalchemy import create_engine, event
    from sqlalchemy.engine import make_url

    u = make_url(url)
    backend = u.get_backend_name()
    if backend == "sqlite":
        path = u.database or ""
        if not path or path == ":memory:" or not os.path.exists(path):
            raise ValueError("SQLite file not found")
        eng = create_engine(f"sqlite:///file:{path}?mode=ro&uri=true", pool_size=CONCURRENCY)
    elif backend == "postgresql":
        if u.drivername == "postgresql":
            u = u.set(drivername="postgresql+pg8000")
        # with a context of its own, the driver stops before the password when the server offers no encrypted line
        given = {"ssl_context": ctx} if (ctx := line.context(how)) else {}
        given |= {"timeout": wait} if (wait := (how or {}).get("seconds")) else {}
        eng = create_engine(u, pool_size=CONCURRENCY, max_overflow=0, pool_pre_ping=True, connect_args=given)

        @event.listens_for(eng, "connect")
        def _pg(dbapi_conn, _):
            cur = dbapi_conn.cursor()
            cur.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
            cur.execute(f"SET statement_timeout = {STATEMENT_TIMEOUT_MS}")
            cur.execute(f"SET lock_timeout = {LOCK_TIMEOUT_MS}")
            cur.execute("SET application_name = 'dpdp-guard'")
            cur.close()
            dbapi_conn.commit()
    elif backend in ("mysql", "mariadb"):
        if u.drivername in ("mysql", "mariadb"):
            u = u.set(drivername="mysql+pymysql")
        given = {"ssl": ctx} if (ctx := line.context(how)) else {}
        given |= {"read_timeout": wait} if (wait := (how or {}).get("seconds")) else {}
        eng = create_engine(u, pool_size=CONCURRENCY, max_overflow=0, pool_pre_ping=True, connect_args=given)

        @event.listens_for(eng, "connect")
        def _my(dbapi_conn, _):
            cur = dbapi_conn.cursor()
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            try:
                cur.execute(f"SET SESSION max_execution_time = {STATEMENT_TIMEOUT_MS}")
            except Exception:  # MariaDB has its own name for the statement time limit, in seconds
                cur.execute(f"SET SESSION max_statement_time = {STATEMENT_TIMEOUT_MS / 1000}")
            cur.execute(f"SET SESSION innodb_lock_wait_timeout = {max(1, LOCK_TIMEOUT_MS // 1000)}")
            cur.close()
    elif backend == "mssql":
        eng = dialects.sql_server(dialects.address(u), STATEMENT_TIMEOUT_MS, LOCK_TIMEOUT_MS, CONCURRENCY, how)
    elif backend == "oracle":
        eng = dialects.oracle(dialects.address(u), STATEMENT_TIMEOUT_MS, CONCURRENCY)
    else:
        raise ValueError(f"Unsupported database type: {backend}. Supported: {dialects.SUPPORTED}")
    return eng, backend


def _row_estimates(conn, backend, insp, tables):
    """Pass 2: row counts from catalogue statistics, never COUNT(*) on large tables."""
    from sqlalchemy import text

    est = {}
    try:
        if backend == "postgresql":
            for s, t, n in conn.execute(
                text(
                    "SELECT n.nspname, c.relname, c.reltuples::bigint FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.relkind IN ('r','p')"
                )
            ):
                est[(s, t)] = max(int(n), 0)
        elif backend in ("mysql", "mariadb"):
            for s, t, n in conn.execute(
                text(
                    "SELECT table_schema, table_name, table_rows FROM information_schema.tables "
                    "WHERE table_type='BASE TABLE'"
                )
            ):
                est[(s, t)] = int(n or 0)
        elif backend == "mssql":
            for s, t, n in conn.execute(
                text(
                    "SELECT s.name, t.name, SUM(p.rows) FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id "
                    "JOIN sys.partitions p ON p.object_id = t.object_id AND p.index_id IN (0, 1) GROUP BY s.name, t.name"
                )
            ):
                est[(s, t)] = int(n or 0)
        elif backend == "oracle":
            name = conn.dialect.normalize_name
            for s, t, n in conn.execute(text("SELECT owner, table_name, num_rows FROM all_tables")):
                est[(name(s), name(t))] = int(n or 0)
            for s, t in tables:  # never analysed, or empty when it was: a count that stops early is cheap and true
                if not est.get((s, t)):
                    quote = conn.dialect.identifier_preparer.quote
                    few = dialects.limit(backend, f"SELECT 1 AS x FROM {_fq(quote, (s, t))}", 100_001)
                    est[(s, t)] = int(conn.execute(text(f"SELECT COUNT(*) FROM ({few})")).scalar() or 0)
        else:
            for s, t in tables:  # SQLite files are local and small enough for a bounded count
                q = f"SELECT COUNT(*) FROM (SELECT 1 FROM {conn.dialect.identifier_preparer.quote(t)} LIMIT 1000001)"
                est[(s, t)] = int(conn.execute(text(q)).scalar() or 0)
    except Exception:
        pass
    return est


BUSINESS_ID = re.compile(
    r"(employee|emp_|staff|order|invoice|ref|sku|txn|transaction|ticket|tracking|serial|batch|"
    r"voucher|coupon|booking|shipment|receipt)",
    re.I,
)


def column_supports(column: str, category: str, value: str = "", match: str = "") -> bool:
    """Column context (owner brief §5): a bare number in a business-identifier column (employee_id, order_number, ...)
    is that business identifier, not a government ID, phone or card, unless the column name names the category.
    Values that carry their own context ("Card 4111 ...") are still inspected."""
    name = (column or "").lower()
    if not BUSINESS_ID.search(name) or proof.in_name(category, column):
        return True
    bare = re.sub(r"[\s-]", "", value or "") == re.sub(r"[\s-]", "", match or "")
    return not bare


# Numbers that pass a checksum by luck: the shape of the number, and how often a random one passes.
# A mobile number has no checksum, so most numbers of that length must be one; only cells that hold nothing else count.
LUCK = {
    "AADHAAR": (re.compile(r"(?<![\d-])\d{4}[ -]?\d{4}[ -]?\d{4}(?![\d-])"), 0.1),
    "CARD": (re.compile(r"(?<![\d-])\d(?:[ -]?\d){12,18}(?![\d-])"), 0.1),
    "BANK": (re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"), 0.01),
    "PHONE": (re.compile(r"\s*+\+?\d(?:[ -]?\d){9}(?:(?:[ -]?\d){2})?\s*\Z"), None),
}


def by_chance(column: str, values: list[str]) -> set[str]:
    """Number types that a column only seems to hold. One in ten random 12-digit references passes the Aadhaar checksum
    and one in ten 16-digit keys the card checksum; a counter such as 7000000001, 7000000002 looks like phone numbers.
    Unless the column name or the words just before a number name the type, a type is believed only when at least half
    of the numbers of that shape fit it, or clearly more than luck explains."""
    out = set()
    for cat, (shape, luck) in LUCK.items():
        if proof.in_name(cat, column):
            continue
        same = [
            m.group()
            for v in values
            for m in ([shape.match(v)] if luck is None else shape.finditer(v[:4096]))
            if m
            if not proof.before(cat, v, m.start())
        ]
        n = len(same)
        fits = sum(1 for d in same if any(h[0] == cat for h in detect_all(d)))
        if not fits:
            continue
        if luck is None:
            numbers = sorted({int(re.sub(r"\D", "", d)) for d in same})
            counter = len(numbers) > 2 and (numbers[-1] - numbers[0]) / len(numbers) < 1000
            believed = fits >= 0.7 * n and not counter
        else:
            believed = fits >= 0.5 * n or fits > 1 + luck * n + 4 * (luck * n) ** 0.5
        if not believed:
            out.add(cat)
    return out


_SEPARATORS = str.maketrans(
    dict.fromkeys("\u00a0\u2007\u2009\u202f\t\r\n._/", " ") | dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2212", "-")
)
_CARD_RANGE = re.compile(  # Visa, Mastercard (with 2221 to 2720), Amex, RuPay, Discover, JCB, Diners
    r"4(?:\d{12}|\d{15}|\d{18})|5[1-5]\d{14}|2(?:22[1-9]|2[3-9]\d|[3-6]\d\d|7[01]\d|720)\d{12}|3[47]\d{13}|"
    r"(?:60|65|64|81|82)\d{14}|508\d{13}|35(?:2[89]|[3-8]\d)\d{12}|3[68]\d{12}"
)


def one_number(value: str) -> tuple[str, str]:
    """(digits, PAN) of a short cell, however it is written: "1234.5678.9012", "UID-123456789012", "123456789012.0",
    "PAN_ABCPK1234F_1". "" where the cell holds none, or more than one."""
    v = value.strip()
    if not 9 < len(v) <= 64 or v.lower().startswith("arn:"):  # an AWS account number is 12 digits long too
        return "", ""
    text = re.sub(r"\.0+$", "", v).translate(_SEPARATORS)
    runs = re.findall(r"\d(?:[\d -]*\d)?", text)
    long = [d for r in runs if len(d := re.sub(r"\D", "", r)) >= 12]
    pans = re.findall(r"(?<![A-Za-z0-9])(?:PAN|pan)?([A-Za-z]{5})[ -]?(\d{4})[ -]?([A-Za-z])(?![A-Za-z0-9])", text)
    return long[0] if len(long) == 1 else "", "".join(pans[0]).upper() if len(pans) == 1 else ""


def _identity(value: str) -> tuple[str, str] | None:
    """(type, number) when the only number of a cell is an Aadhaar number, a card or a person's PAN by its check digit or form."""
    digits, pan = one_number(value)
    if re.fullmatch(r"[A-Z]{3}P[A-Z]\d{4}[A-Z]", pan):
        return "PAN", pan
    if re.fullmatch(r"[2-9]\d{11}", digits) and verhoeff_ok(digits):
        return "AADHAAR", digits
    if _CARD_RANGE.fullmatch(digits) and luhn_ok(digits):
        return "CARD", digits
    return None


def whole_column_is(values: list[str]) -> set[str]:
    """Identity numbers that a column holds whatever it is called and however they are written: nearly every value is one.
    Of random 12-digit references one in ten passes the Aadhaar check digit, so five or more different ones that all pass
    are not references."""
    filled = {v.strip() for v in values if v.strip()}
    found: dict = {}
    for v in filled if len(filled) >= 5 else ():
        if one := _identity(v):
            found.setdefault(one[0], set()).add(one[1])
    if len({v[:5] for v in found.get("PAN", ())}) < 0.5 * len(found.get("PAN", ())):
        found.pop("PAN")  # HELPD1001A, HELPD1002B: one word and a counter
    return {cat for cat, numbers in found.items() if len(numbers) >= max(5, 0.9 * len(filled))}


BINARY_TYPES = ("BLOB", "BYTEA", "BINARY", "IMAGE")


def matched_rows(column: dict, cats=()) -> int:
    """How many sampled values hold at least one of these types. One value can hold several, so types are not added up;
    the largest count is used when only some types are asked for."""
    counts = {k: (v or {}).get("count", 0) for k, v in (column.get("values") or column.get("hits") or {}).items()}
    if not cats or set(counts) <= set(cats):
        counts["any"] = min((column.get("states") or {}).get("readable", 0), sum(counts.values()))
    return max((n for k, n in counts.items() if k == "any" or not cats or k in cats), default=0)


def _file_types(conn, backend, table, column) -> dict:
    try:
        return sampling.file_types(conn, backend, table, column)
    except Exception:
        conn.rollback()
        return {}


def as_text(v) -> str:
    """A value as the recognisers read it: whole numbers without a decimal part, and the digits of every script as 0-9."""
    if isinstance(v, dict | list):
        v = json.dumps(v, default=str, ensure_ascii=False)
    elif isinstance(v, Decimal | float):
        v = str(int(v)) if v == v and abs(v) < 1e30 and v == int(v) else str(v)
    s = str(v)
    return s if s.isascii() else "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in s)


_VIRTUAL_ID = re.compile(r"(?:aadhaa?r_?(?:vid|virtual_?id)|uidai_?vid|vid)", re.I)
_SENTENCE = re.compile(
    r"(?<![^\s\d])(?:(?![^\W\d_])[^\s\d])*+[^\W\d_][^\s\d]++\s++[^\W\d_]"
)  # two words, in any script
_WORDS_IN_TEXT = (("NAME", gazetteer.has_name), ("ADDRESS", gazetteer.has_address), ("HEALTH", gazetteer.has_health))


WORD_DECIDES = {"IN_PASSPORT", "IN_VOTER", "IN_DRIVING_LICENCE"}  # forms that many a code has as well


def read_column(
    column, named, values, ctx, clf, own_patterns, free_text=False, expired=lambda: False, table="", test_copy=False
) -> dict | None:
    """Read the sampled values of one column and keep counts only: which types were recognised, the protection the values
    show, where personal data sits inside JSON, and statistics. None when the time budget ran out."""
    proven = proven_entities()
    full = [as_text(v) for v in values if v is not None]
    vals = [v[:MAX_CELL] for v in full]
    vals = [protection.readable_encoding(v.strip()) or v for v in vals]  # Base64 is not protection
    docs = {v: doc for v in vals if (doc := jsonwalk.parse(v)) is not None}
    json_keys = jsonwalk.key_counts(list(docs.values())) if docs else {}
    out: dict = {
        "sampled": len(vals),
        "profile": linkage.profile(vals, len(values)),
        "minors": 0,
        "births": None,  # dates of birth under a name that does not say so: (rows, of them under 18)
        "json": {},
        "cut": any(len(v) > MAX_CELL for v in full) or any(jsonwalk.is_cut(d) for d in docs.values()),
        "secrets_inside": 0,  # rows whose JSON holds a field named like a sign-in secret, which is never read
        "branches": 0,  # values that are only an IFSC
        "sentences": False,  # free text in which names and facts have no format to look for
    }
    hits: dict = {}
    inventory, states, possible, set_aside = {}, {}, {}, {}
    chance, proves = by_chance(column, vals), whole_column_is(vals)
    first: dict = {}  # compared in memory only; never returned
    called: set = set()  # the numbers that the text itself calls a phone number: counted, never returned
    ages: dict = {}  # {(name, the name says birth): ages}, in memory only
    landlines: list = []  # compared in memory only: a question at most, see below
    different: dict = {}  # {type: {match: rows}}, to judge the matches of a type together: never returned

    def add(counts, key):
        counts[key] = counts.get(key, 0) + 1

    def hit(cat, value, is_named, inside=False, said=False, received=False):
        h = hits.setdefault(cat, {"count": 0, "inside": 0, "several": False, "named": False})
        if said:
            called.add(value)
        h["count"] += 1
        h["inside"] += inside  # part of a longer text, as in a log message
        h["received"] = h.get("received", 0) + received
        h["several"] |= first.setdefault(cat, value) != value
        h["named"] |= is_named
        add(different.setdefault(cat, {}), value)

    def look(text, name, words, whole, seen):
        """Count each type once per row; returns the types seen in this text."""
        here = set()
        named_ = worded.find(text)
        by_word = {(k, s) for k, _, s, _ in named_}
        for cat, raw, start, end, entity, certain in detect_all(text, words):
            if proof.not_personal(cat, raw, text, start, end):
                continue
            if entity == LANDLINE:
                landlines.append(re.sub(r"\D", "", raw)[-10:])
                continue
            if entity in WORD_DECIDES and raw.strip() != text.strip() and (cat, start) not in by_word:
                if cat != (named if name == column else clf.classify(name)):
                    continue  # in a sentence the nearest word decides: "passport office sent parcel M1234567"
            if not (cat in proves and name == column) and not column_supports(name, cat, text, raw):
                add(set_aside, cat)
                continue
            if cat in chance and name == column and (cat != "PHONE" or LUCK["PHONE"][0].match(text)):
                continue
            if (cat == "EMAIL" and proof.of_a_machine(raw, text, start, end, name)) or (
                entity == "IP_ADDRESS" and proof.of_a_network(raw)
            ):
                certain = False  # a team, a program or a machine: listed, never proof
            if entity == "IN_IFSC":
                out["branches"] += name == column and raw.strip() == whole.strip()
            if not certain and entity in CONTEXT:
                continue  # the format alone: an invoice number shaped like a licence is not a licence
            here.add(cat)
            if cat in seen:
                continue
            seen.add(cat)
            if entity not in proven or not certain:  # inventory: listed, never a failed check on its own
                add(inventory, cat)
            else:
                bare = re.sub(r"[\s-]", "", raw).casefold()
                inside = raw.strip() != whole.strip()
                said = cat == "PHONE" and (
                    worded.says_phone(text, start) if inside else proof.called_phone(raw, name, table)
                )
                to = cat == "PHONE" and inside and worded.is_receiver(text, start)
                own = name != column and bool(set(proof.words_of(name)) & proof.parties())  # merchant_vpa, shop_phone
                hit(cat, bare, not own and cat == (named if name == column else clf.classify(name)), inside, said, to)
        for cat, raw, _start, _end in named_:  # words that Presidio does not know, in ten scripts
            if cat == worded.PERSON_ID:
                if "ISSUED_ID" not in seen:
                    seen.add("ISSUED_ID")
                    here.add("ISSUED_ID")
                    add(inventory, "ISSUED_ID")
            elif cat not in seen:
                seen.add(cat)
                here.add(cat)
                hit(cat, re.sub(r"[\s/.-]", "", raw).casefold(), False, True)
        return here

    for v in vals:
        if expired():
            return None
        seen, looks = set(), protection.shape(v, column, named or "")
        if looks in ("hashed", "encrypted", "token"):  # the whole value is cipher text: nothing to read
            add(states, looks)
            continue
        if v in docs:
            for path, leaf in jsonwalk.leaves(docs[v]):
                key = next((k for k in reversed(path) if k != "[]"), column)
                kind, leaf = clf.classify(key), as_text(leaf)
                if is_credential(key, kind):
                    out["secrets_inside"] += bool(leaf.strip())
                    continue  # a password or token inside JSON is not read either
                if (age := db_children.hidden_age(key, kind, leaf)) is not None:
                    ages.setdefault((key, kind == "DOB"), []).append(age)
                types = look(leaf, key, context_words(key), v, seen)
                if kind and leaf.strip() and not types and not protection.shape(leaf[:4096], key, kind):
                    types = {kind}  # known by its field name: listed
                    if kind not in seen:
                        seen.add(kind)
                        add(inventory, kind)
                if types:
                    place = out["json"].setdefault(jsonwalk.shown(path, json_keys, clf.classify), [])
                    place += [t for t in sorted(types) if t not in place]
        else:
            if not named and (age := db_children.hidden_age(column, named, v)) is not None:
                ages.setdefault((column, False), []).append(age)
            look(v, column, ctx, v, seen)
        age = datatypes.age_shown(column, v) if named == "DOB" else None
        if age is not None and "DATE_OF_BIRTH" in proven:
            seen.add("DOB")
            out["minors"] += age < 18
            hit("DOB", v, False)  # the name alone made it a birth date: one repeated date may be a default
        for own, rx in own_patterns.items():
            if datatypes.own_match(rx, v):
                seen.add(own)
                add(inventory, own)
        if free_text and not v.isdigit() and v not in docs:  # no format to check: small offline lists
            out["sentences"] |= bool(_SENTENCE.search(v))
            for cat, test in _WORDS_IN_TEXT:
                if test(v):
                    add(possible, cat)
        state = "readable" if seen else looks or ("unclear" if v.strip() else "")
        if state:
            add(states, state)
    for cat in proves:  # written in a way that the recognisers do not read, such as 1234.5678.9012
        rows = [one[1] for v in vals if (one := _identity(v)) and one[0] == cat]
        if len(rows) > hits.get(cat, {"count": 0})["count"]:
            missed = len(rows) - hits.get(cat, {"count": 0})["count"]
            hits[cat] = {"count": len(rows), "inside": 0, "several": True, "named": cat == named}
            different[cat] = dict(Counter(rows))
            states = {k: n for k, n in states.items() if k != "readable"}
            left = {k: max(0, n - missed) for k, n in states.items()}
            states = {k: n for k, n in left.items() if n} | {
                "readable": max(len(rows), sum(h["count"] for h in hits.values()))
            }
            for low in ("PHONE", "LANDLINE"):
                if low in hits and hits[low]["count"] < len(rows):
                    hits.pop(low)  # a piece of the same number
    for cat, n in set_aside.items():
        # a column named like a reference whose values are all identity numbers: too few to be sure, too many to ignore
        if protection.default_tier(cat) != "C" and (cat == "PAN" or n == len(vals)) and cat not in hits:
            possible[cat] = n
    # A landline may belong to an office, so a person is asked. One and the same on many rows is the number of a helpline
    if "PHONE" not in hits and named != "PHONE" and (len(landlines) == 1 or len(set(landlines)) > 1):
        possible["PHONE"] = len(landlines)
    out["births"] = db_children.births(ages)
    if _VIRTUAL_ID.fullmatch(column):
        out["virtual_ids"] = sum(bool(re.fullmatch(r"\d{4}(?:[ -]?\d{4}){3}", v.strip())) for v in vals)
    for cat, h in hits.items():
        # Two different numbers that pass are no proof when numbers of that shape pass by luck: 2 in 100 columns of random
        # references were called sure. The sample is judged like the search of every row, which decides when it is not sure.
        # A column in which every cell is such a number stays sure, however small (test_two_personal_identifiers).
        whole = h["count"] == len(values) and not h["inside"]
        if cat in every_row.NUMBERS and h["several"] and cat not in proves and not whole:
            judged = every_row.judge(vals, cat, ctx, column)
            # In a column named after the type most numbers are real, with typing errors. When most of them fail, the
            # name is about something else: a token beside the Aadhaar number, a loyalty card
            few = judged and judged["fits"] < (
                0.7 if cat == "PAN" else 0.5
            )  # 4 of 10 random codes have the form of a PAN
            if judged and not judged["sure"] and (few or not h["named"]):
                h |= {"luck": True, "different": judged["different"], "same": judged["same"]}
        if cat == "PHONE" and not h["named"] and len(called) < (2 if h["several"] else 1):
            h["unsaid"] = True  # as many digits as an order number, and no word that tells them apart
        sure = h["named"] or h.pop("received", 0) * 2 > h["count"]
        why = proof.doubt(cat, column, sure, different[cat], h["inside"] * 2 > h["count"], test_copy)
        if why:
            h["doubt"] = why
    out |= {"free_text": free_text, "is_json": bool(docs)}
    out["messages"] = code_more.in_a_database([v for v in vals if v not in docs], clf.classify)
    return {**out, "hits": hits, "inventory": inventory, "states": states, "possible": possible}


def issued_identifier(column: str, coltype: str) -> bool:
    """True for text columns named like issued identifiers (Aadhaar, PAN, passport...)."""
    return bool(ISSUED_ID.match(column or "")) and any(w in (coltype or "").upper() for w in TEXT_TYPES)


def _all_different(f: dict) -> bool:
    stats = f.get("profile") or {}
    return stats.get("unique") == 100 and not stats.get("empty") and (stats.get("length") or [0, 99])[1] <= 64


def _is_list(coltype) -> bool:
    """An ENUM. SQLAlchemy writes it as VARCHAR(longest value): right for reading, not for the Data map."""
    return bool(getattr(coltype, "enums", None))


def _first_row(eng):
    """Run one statement on a connection of its own, so that a failed one never spoils the next, and return its first row."""
    from sqlalchemy import text

    def run(sql: str):
        with eng.connect() as c:
            raw = c.connection.driver_connection if eng.dialect.name == "sqlite" else None
            if raw:  # the servers have a time limit for each statement; SQLite gets one here
                late = time.monotonic() + STATEMENT_TIMEOUT_MS / 1000
                raw.set_progress_handler(lambda: int(time.monotonic() > late), 10_000)
            try:
                return tuple(c.execute(text(sql)).first() or ())
            finally:
                if raw:
                    raw.set_progress_handler(None, 0)

    return run


NO_INDEX_ROWS = 200_000  # a column without an index is compared only in a table up to this size


def _unique_columns(eng, cols: dict, keys: dict, found: dict, rows: dict):
    """table -> the single columns that have one row for each value: the primary key, unique keys and indexes, and in a
    table that is not large a column whose sample has no value twice (the comparison checks that again). Only columns that
    may be read, so a password or a token is never compared."""

    from sqlalchemy import inspect

    @functools.cache
    def of(key) -> tuple:
        s, t = key
        single = [tuple(keys.get(key) or [])]
        try:
            insp = inspect(eng)
            single += [tuple(u.get("column_names") or ()) for u in insp.get_unique_constraints(t, schema=s)]
            auto = {"include_auto_indexes": True} if eng.dialect.name == "sqlite" else {}
            single += [
                tuple(i.get("column_names") or ()) for i in insp.get_indexes(t, schema=s, **auto) if i.get("unique")
            ]
        except Exception:  # this database does not say: the primary key is enough
            pass
        read = found.get(key) or {}
        if 0 < rows.get(key, 0) <= NO_INDEX_ROWS:
            single += [(c,) for c, f in read.items() if f.get("sampled", 0) >= 20 and _all_different(f)]
        ids = {c for c, ty in cols.get(key) or [] if value_links.kind_of(ty) == "uuid" and not is_credential(c, None)}
        return tuple(dict.fromkeys(c[0] for c in single if len(c) == 1 and (c[0] in read or c[0] in ids)))

    return of


def _fq(q, key):
    s, t = key
    return f"{q(s)}.{q(t)}" if s else q(t)


def _aggregates(eng, backend, cols, clf, policy, q, deadline, stop, source=None, seen=None):
    """Pass 4b: aggregate COUNT checks across tables. Each statement returns numbers only; no value leaves the database.

    seen: {table: the types whose values were found in it}, for data that no column name announces.
    errors: something could not be counted. open: {check: what stayed open}, so that check cannot pass."""
    from datetime import date, timedelta

    from sqlalchemy import text

    from .. import live

    out = {"withdrawal": [], "retention": [], "errors": [], "links": 0, "open": {}, "unsettled": set()}

    def row(sql, params):
        with eng.connect() as c:  # a fresh connection: one failed statement never poisons the next
            return c.execute(text(sql), params).first()

    def count(sql, params):
        return int((row(sql, params) or (0,))[0] or 0)

    def late():
        return stop.is_set() or time.monotonic() > deadline

    wanted = policy.get("consent_links")
    links = consent_links(cols, wanted)
    out["links"] = len(links)
    if len(links) > db_consent.MAX_LINKS:
        out["open"]["DB-CON-001"] = f"{len(links) - db_consent.MAX_LINKS} more pairs of tables were not compared"
        links = links[: db_consent.MAX_LINKS]
    if wanted and len(links) < len(wanted):
        out["open"]["DB-CON-001"] = (
            "A saved consent link names a table or column that is not in the database, or has no purpose"
        )
    types = {k: dict(cl) for k, cl in cols.items()}
    for link in links:
        names = f"{link['consent'][1]} with {link['processing'][1]}"
        if late():
            out["errors"].append("Time budget reached before every consent link was checked")
            out["open"]["DB-CON-001"] = "The time ran out before every consent record was compared"
            break
        if source and (large := [k[1] for k in (link["consent"], link["processing"]) if source.is_part(k[1])]):
            out["open"]["DB-CON-001"] = (
                f"{' and '.join(large)}: too large to compare document by document, so this could not be confirmed"
            )
            continue
        try:
            gaps = db_consent.unmatched(link, types, backend, q, _fq)
            whole = gaps is not None and not any(row(*g) for g in gaps)
            if not whole:
                out["open"]["DB-CON-001"] = (
                    f"Some rows could not be compared ({names}): the person, the purpose, a readable date or a known "
                    "status is missing"
                )
            ask = functools.partial(db_consent.used_after_withdrawal, link, q, _fq, types=types, backend=backend)
            n = count(*ask(proven=True))
            other = n and count(*ask(proven=True, other_law=True))
            # a link found by name is Likely, and another law may require this purpose (s.6(6)): a person decides
            sure = link["configured"] and bool(n) and not other
            proven = bool(n)
            n = n or count(*ask())
            out["withdrawal"].append(
                {**link, "count": n, "confirmed": sure, "proven": proven, "types": types, "backend": backend}
            )
            for said, sql, params, wanted_row in () if n else db_consent.comparable(link, types, backend, q, _fq):
                if bool(row(sql, params)) != wanted_row:
                    out["open"].setdefault("DB-CON-001", said)
                    break
            if n:
                live.emit(
                    "DB-CON-001",
                    f"{link['processing'][1]}: {n:,} rows after withdrawal",
                    "database",
                    confirmed=sure,
                )
        except Exception as e:
            out["errors"].append(f"Could not compare {names}: {type(e).__name__}")
            out["open"]["DB-CON-001"] = f"The database could not compare {names}"
    days = {
        str(k).upper(): int(v)
        for k, v in (policy.get("retention_days") or {}).items()
        if str(v).isdigit() and int(v) > 0
    }
    uses = policy.get("retention_uses") or {}  # types that are recorded more than once, each use with its own limit
    other, holds = set(policy.get("retention_elsewhere") or ()), policy.get("holds") or {}
    as_said = lambda d: d.isoformat() if backend == "sqlite" else d
    ago = lambda n: date.today() - timedelta(days=n)
    for key, cl in cols.items() if days else ():
        if late():
            out["errors"].append("Time budget reached before every retention period was checked")
            out["open"]["DB-RET-002"] = "The time ran out before every table was checked"
            break
        cats = ({clf.classify(c) for c, _ in cl} | (seen or {}).get(key, set())) & set(days)
        if not cats:
            continue
        age = db_dates.age_of_row(cl, backend, q)
        if not age:
            out["open"]["DB-RET-002"] = f"{key[1]} has no date that tells how old each row is"
            continue
        keep = max(days[c] for c in cats)  # the longest declared period: never stricter than the register
        several = {c: uses[c] for c in cats if c in uses}
        # what would count if each type had only its shortest use: adding a use never makes a result better
        shortest = lambda c, several=several: min([u["days"] for u in several.get(c, ()) if u["days"]] or [days[c]])
        lowest = max(shortest(c) for c in cats)
        dated = lambda name, at=age["sql"]: f"COUNT(CASE WHEN {at} < :{name} THEN 1 END)"

        def older(than, key=key, column=age["column"], dated=dated):
            if source and source.is_part(key[1]):
                return (source.older(key[1], column, than) or (0, 0))[0]
            return count(f"SELECT {dated('cut')} FROM {_fq(q, key)}", {"cut": as_said(than)})

        try:
            if source and source.is_part(key[1]):
                n, unreadable = source.older(key[1], age["column"], ago(keep)) or (0, source.tables[key[1]].count)
            else:
                sql = f"SELECT {dated('cut')}, COUNT(CASE WHEN {age['unreadable']} THEN 1 END) FROM {_fq(q, key)}"
                n, unreadable = row(sql, {"cut": as_said(ago(keep))})
            # older than the limit of one use, but not of another: a scan cannot know which use a row belongs to
            short = older(ago(lowest)) if not n and lowest < keep else 0
            limit = lowest if short else keep
            # older than every period of your own: only a law still keeps these rows, and for its own purpose only
            own = lambda c, several=several: max(
                [u["days"] for u in several.get(c, ()) if u["days"] and not u.get("law")]
                or [0 if c in several else days[c]]
            )
            for_law = bool(short) and limit >= max(own(c) for c in cats)
            # Rule 8(3) may ask to keep rows that are not one year old yet
            young = bool(n or short) and ago(limit) > a_year_ago() and older(a_year_ago()) == 0
        except Exception as e:
            out["errors"].append(f"Could not check retention of {key[1]}: {type(e).__name__}")
            out["open"]["DB-RET-002"] = f"The database could not count the old rows of {key[1]}"
            continue
        if unreadable:
            out["open"]["DB-RET-002"] = f"{unreadable:,} rows of {key[1]} have no readable date"
        elif age["edited"]:
            out["open"]["DB-RET-002"] = f"{key[1]} only has an edit date, which an automatic update can renew"
        elif any(not u["days"] for c in several for u in several[c]):
            out["open"]["DB-RET-002"] = f"The data in {key[1]} has a use without a limit that a scan can check"
        elif len({days[c] for c in cats}) > 1:
            out["open"]["DB-RET-002"] = f"The data in {key[1]} has different periods; only the longest was checked"
        elif cats & other:
            out["open"]["DB-RET-002"] = (
                f"The data in {key[1]} is recorded for other systems only, so no period is for it"
            )
        if unreadable or age["edited"] or len({days[c] for c in cats}) > 1:
            out["unsettled"].add(key)
        elif cats & other or any(not u["days"] for c in several for u in several[c]):
            out["unsettled"].add(key)
        checked = {
            "table": key,
            "column": age["column"],
            "categories": sorted(cats),
            "days": limit,
            "count": n or short,
        }
        checked |= {"uses": _uses_said(several, keep, limit)} if several else {}
        why = "under_a_year" if young else "for_law" if for_law else "several_uses" if short else ""
        checked |= {why: True} if why else {}
        checked |= (
            {"hold": said} if (said := "; ".join(dict.fromkeys(holds[c] for c in sorted(cats) if c in holds))) else {}
        )
        out["retention"].append(checked)
    # rows that are too old for every use, and older than one year, lead
    out["retention"].sort(key=lambda r: any(r.get(k) for k in ("hold", "under_a_year", "for_law", "several_uses")))
    return out


def _uses_said(several: dict, keep: int, limit: int) -> str:
    """Which limit was compared, for a type of data that is recorded more than once."""
    said = next((longest_said(v) for v in several.values() if v[0]["days"] == keep), "")
    short = next((u for v in several.values() for u in v if u["days"] == limit), None) if limit < keep else None
    return " ".join(x for x in (said, short and f"The shorter limit is {named_limit(short)}.", CANNOT_KNOW) if x)


PEOPLE_WORDS = {
    *("user", "customer", "client", "person", "people", "member", "employee", "staff", "student", "learner", "patient"),
    *("contact", "profile", "account", "applicant", "candidate", "beneficiary", "guardian", "parent", "child", "kyc"),
    *("payment", "bank", "card", "order", "invoice", "lead", "subscriber", "voter", "citizen", "consent", "identity"),
}
FREE_TEXT = {"note", "remark", "comment", "message", "payload", "description", "info", "detail", "data", "body", "json"}


def _named(words: set[str], name: str) -> bool:
    """True when a name holds one of the words, alone or as a plural."""
    return any(w in words or w.removesuffix("s") in words for w in protection._words(name))


def _about_people(table: str) -> bool:
    return _named(PEOPLE_WORDS, table) or protection.place(table) != "app"


def reading_order(tables: list, cols: dict, clf) -> list:
    """The order in which values are read, so a limit never leaves the riskiest table unread: IDs, money, health and
    children first, then other personal data, then tables about people and logs, then free text, then the rest."""

    def rank(key) -> int:
        names = [c for c, _ in cols.get(key) or []]
        kinds = {k for c in names if (k := clf.classify(c, key[1])) and not is_credential(c, k)}
        if any(protection.default_tier(k) != "C" for k in kinds):
            return 0
        if kinds:
            return 1
        if _about_people(key[1]):
            return 2
        return 3 if any(_named(FREE_TEXT, c) for c in names) else 4

    return sorted(tables, key=rank)  # a stable sort: the catalogue's own order within a group


CLUES = {"NAME": "a person's name", "ADDRESS": "a postal address", "HEALTH": "facts about someone's health"}
# Ordinary columns of a table about people that describe the row, not the person.
ROW_WORDS = {
    *(
        "status",
        "state",
        "type",
        "kind",
        "level",
        "source",
        "channel",
        "version",
        "currency",
        "locale",
        "language",
        "lang",
    ),
    *(
        "timezone",
        "url",
        "link",
        "slug",
        "created",
        "updated",
        "purpose",
        "decision",
        "topic",
        "subject",
        "title",
        "mode",
    ),
    *(
        "active",
        "enabled",
        "deleted",
        "flag",
        "count",
        "total",
        "amount",
        "price",
        "quantity",
        "id",
        "uuid",
        "key",
        "code",
    ),
    *(
        "ref",
        "reference",
        "number",
        "no",
        "by",
        "at",
        "on",
        "date",
        "time",
        "hash",
        "token",
        "checksum",
        "etag",
        "digest",
    ),
}


def _is_read(column: str, coltype: str, category: str | None, backend: str) -> bool:
    """True for a column whose values are sampled. Sign-in secrets never are (spec DB-02)."""
    kind = coltype.upper()
    if is_credential(column, category):
        return False
    if any(w in kind for w in READ_TYPES) or (backend == "sqlite" and kind in ("", "NULL")):  # SQLite: no declared type
        return True
    if category == "DOB":  # to see whether children are included
        return "DATE" in kind
    return backend == "sqlite" and db_dates.looks_dated(column, coltype)


def _dated_by_name(column: str, coltype: str, backend: str) -> bool:
    """When no value was read: a date by its type, or by a name that says what happened then."""
    return db_dates.gives_age(column, coltype, backend) or bool(db_dates.role(column))


def _is_sure(category: str, hit: dict, table: str) -> bool:
    """True when the matches are a person's data beyond doubt: two different values, or a value of the type the column is
    named after. A single number in a settings table may be the organisation's own. In a clear log one value repeated
    on many rows still shows that such values are written there."""
    if hit.get("doubt"):
        return False  # something speaks against it (proof.py)
    if hit.get("searched"):
        return hit["sure"]  # judged against luck already (every_row.py)
    if hit.get("unsaid"):
        return False  # ten digits in a sentence that does not call them a phone number
    if hit.get("luck"):
        return False  # as many as random numbers of this shape could give (read_column)
    if hit["several"] or hit["named"]:
        return True
    in_log = protection.place(table) != "app" and not protection.place_is_ambiguous(table)
    return category != "DOB" and hit["count"] > 1 and in_log


UNSAID = (
    "These numbers have the form of a mobile number, but no word beside them says so. They may also be order or reference "
    "numbers. Someone who knows this log should look."
)


def _why_not_sure(v: dict, col: dict) -> str:
    if v.get("doubt"):
        return f"{v['doubt']}. Someone who knows this data should look."
    if v.get("unsaid"):
        return UNSAID
    if v.get("word"):
        return "One such number was found, and the word beside it says what it is. It may be the organisation's own number."
    if v.get("searched") or v.get("luck"):
        return (
            f"{v['different']} of {v['same']} different numbers of this shape pass the check. Random numbers sometimes pass "
            "too, so this is no proof. Someone who knows this column should look."
        )
    return (
        f"Only one such value was found in {col['sampled']} values, in a column whose name does not say what it holds. "
        "It may be the organisation's own number."
    )


def _left_open(
    cols, clf, sampled, methods, rows_read, est, inv_tables, children, aggregates, policy, test_copy, fired
) -> tuple[dict, dict]:
    """{check: one plain sentence} for every check that found nothing but did not see everything it needed. Such a check is
    "could not confirm", never "passed". A check that already found a problem is left out.
    And {check: the tables it did not see completely}: what it can say about each of the other tables stands."""
    values, text, types = [], [], []  # (table, sentence): what each group of checks could not see
    held = {tb["name"]: tb for tb in inv_tables}
    compared = {r["table"][1] for r in (aggregates or {}).get("retention", ())}
    no_period = []  # personal data of a type that has no declared period
    for key, cl in cols.items():
        schema, t = key
        name = f"{schema}.{t}" if schema else t
        found, err = sampled.get(key, ({}, None))
        found = found or {}
        read, total = rows_read.get(key, 0), est.get(key)
        if err:
            values.append((key, f"{name} could not be read"))
        elif key in methods and methods[key] != "all":
            values.append(
                (key, f"{read:,} of {f'about {total:,}' if total else 'an unknown number of'} rows of {name} were read")
            )
        personal = _named(PEOPLE_WORDS, t) or any(
            c["category"] or c["values"] or c["observed"] for c in held.get(name, {}).get("columns", [])
        )
        kinds = {k for c in held.get(name, {}).get("columns", []) for k in (c["category"], *c["values"]) if k}
        if kinds - {"ISSUED_ID", "CREDENTIAL"} and t not in compared:
            no_period.append(f"{name} holds personal data of a type without a declared period")
        for c, ty in cl:
            d, kind = found.get(c), clf.classify(c, t)
            if is_credential(c, kind):
                values.append((key, f"{name}.{c} is named like a sign-in secret, and those are never read"))
                continue
            if d is None:
                if not err and not any(w in ty.upper() for w in SAFE_TYPES):
                    values.append((key, f"{name}.{c} is stored in a form the scan does not read"))
                continue
            if d["cut"]:
                values.append((key, f"Some texts in {name}.{c} are longer than the scan reads"))
            if d.get("secrets_inside"):
                values.append((key, f"{name}.{c} holds a field named like a sign-in secret, and those are never read"))
            if any(protection.default_tier(k) != "C" for k in d["possible"]):
                values.append((key, f"{name}.{c} may hold data that needs protection"))
            if d["sentences"]:
                text.append((key, f"Names and facts in the free text of {name}.{c} have no format to look for"))
            unnamed = not (kind or d["hits"] or d["inventory"] or d["possible"])
            if unnamed and personal and not set(split_ident(c)) & ROW_WORDS:
                if set(d["states"]) & {"hashed", "encrypted"}:
                    types.append((key, f"{name}.{c} holds hashed or encrypted values, and nothing says of what"))
                elif d["states"] and not d["dated"]:
                    types.append((key, f"{name}.{c} belongs to people, but the scan does not know what it holds"))

    def first(groups, only=lambda t: True):
        found = [said for group in groups for t, said in group if only(t)]
        more = len(found) - 1
        return (found[0] + (f" (and {more} more)" if more > 0 else "")) if found else ""

    log = lambda key: protection.place(key[1]) != "app"
    hashes = [(t, said) for t, said in types if "hashed" in said]
    out = {
        "DB-SEC-001": first([values]),
        "DB-SEC-002": first([values, hashes])
        or ("Readable identifiers were found, so the protection is not confirmed" if "DB-SEC-001" in fired else ""),
        "DB-SEC-003": first([values, text], log),
        "DB-SEC-004": first([values, text]) if test_copy else "",
        "DB-INV-003": first([values, text, types]),
        "DB-CHD-001": next((r["text"] for r in children.values() if r["state"] == "unknown"), ""),
    }
    opened = (aggregates or {}).get("open", {})
    if not aggregates or not aggregates["links"]:
        opened = {
            "DB-CON-001": "No consent table with a withdrawal date and a purpose could be matched with later use"
        } | opened
    if policy.get("retention_days"):
        if not aggregates or not aggregates["retention"]:
            opened = {"DB-RET-002": "No table with a declared type of data has a date to compare"} | opened
        elif no_period:
            opened = {"DB-RET-002": no_period[0]} | opened
    else:
        opened = {k: v for k, v in opened.items() if k != "DB-RET-002"}
    where = lambda *groups: {key for group in groups for key, _ in group}
    by_table = {"DB-SEC-001": where(values), "DB-SEC-003": where(values, text), "DB-UID-001": where(values)}
    by_table |= {"DB-INV-003": where(values, text, types), "DB-RET-001": set()}
    if "DB-SEC-001" not in fired:
        by_table["DB-SEC-002"] = where(values, hashes)
    if test_copy:
        by_table["DB-SEC-004"] = where(values, text)
    if policy.get("retention_days") and aggregates:
        settled = {r["table"] for r in aggregates["retention"]} - aggregates["unsettled"]
        by_table["DB-RET-002"] = set(cols) - settled
    return {rid: said for rid, said in (out | opened).items() if said and rid not in fired}, by_table


def _views_in(insp, kind: str, schema) -> list[tuple]:
    try:
        return [(schema, v) for v in getattr(insp, kind)(schema=schema)]
    except Exception:  # this database has none of this kind
        return []


def tables_in(insp, schemas) -> list[tuple]:
    """Every table that a scan reads. A materialised view keeps a copy of the data, so it is read like a table."""
    out = []
    for s in schemas:
        found = [(s, t) for t in insp.get_table_names(schema=s)]
        out += found + [k for k in _views_in(insp, "get_materialized_view_names", s) if k not in found]
    return out


def _view(insp, key, clf) -> dict | None:
    """The columns of a view, by name only. It shows data of the tables, so nothing in it is read or counted again."""
    try:
        built = insp.get_columns(key[1], schema=key[0])
    except Exception:  # it points at a table that is gone, or may not be looked at
        return None
    out = []
    for c in built:
        kind = clf.classify(c["name"], key[1])
        category = categories.of_column(c["name"], kind, c.get("comment") or "")[0]
        ty = structure.plain_type(dialects.type_name(c["type"]))
        out.append({"name": c["name"], "data_type": ty, "type": kind, "category": category})
    return {"name": ".".join(filter(None, key)), "columns": out} if out else None


def _not_listed(views: list, unlisted: list) -> list[str]:
    """What the list of every column leaves out, in words: views (they show data of the tables) and tables over the
    limit whose columns could not be listed."""
    names = lambda x: ", ".join(x[:20]) + (f" and {len(x) - 20} more" if len(x) > 20 else "")
    out = []
    if views:
        out.append(f"{len(views)} view{'s were' if len(views) != 1 else ' was'} not read: {names(sorted(views))}")
    if unlisted:
        plain = sorted(".".join(filter(None, k)) for k in unlisted)
        out.append(
            f"{len(plain)} table{'s' if len(plain) != 1 else ''} over the limit {'are' if len(plain) != 1 else 'is'} "
            f"not listed below: {names(plain)}"
        )
    return out


def scan_database(
    url: str,
    progress=lambda m: None,
    stop: threading.Event | None = None,
    max_values: int = MAX_VALUES,
    max_cells: int | None = None,
    time_budget_s: int | None = None,
    policy: dict | None = None,
    locate=None,
    only: str = "",
) -> dict:
    """max_values 0 is Quick mode: schema and metadata only, no row value is read (spec DB-02, T10).

    policy (organisation scans only): {"retention_days": {CATEGORY: days}, "consent_links": [...]} from the data
    register, the DPDP questionnaire and the saved connection. Used for aggregate COUNT checks; no values are fetched.

    locate: optional callback that receives the primary keys of rows to fix. They are never part of the result. The app
    passes it only for an In-depth scan of an organisation source (storage.locators_wanted).

    only: read this one table (as a result names it) and nothing else, to check it again after a fix."""
    if not mongo.is_address(url):
        return _scan(url, progress, stop, max_values, max_cells, time_budget_s, policy, locate, only)
    stop, began = stop or threading.Event(), time.monotonic()
    budget = min(TIME_BUDGET_S, time_budget_s or DEFAULT_BUDGET_S)
    progress("Connecting to database")
    pol = policy or {}
    source = mongo.Source(
        url,
        progress,
        stop,
        budget / 2,
        bool(max_values),
        only,
        MAX_TABLES,
        pol.get("line"),
        chosen.leaves_out(pol.get("tables")),
    )
    try:
        left = max(1, int(budget - (time.monotonic() - began)))
        return _scan(url, progress, stop, max_values, max_cells, left, policy, locate, only, source)
    finally:
        source.close()


def _scan(
    url: str,
    progress=lambda m: None,
    stop: threading.Event | None = None,
    max_values: int = MAX_VALUES,
    max_cells: int | None = None,
    time_budget_s: int | None = None,
    policy: dict | None = None,
    locate=None,
    only: str = "",
    source=None,
) -> dict:
    """source: a copy in memory of a database that has no SQL (mongo.py)."""
    policy = policy or {}
    tiers = policy.get("protection") or {}  # stricter tiers the organisation chose; never looser than the default
    test_copy = bool(policy.get("non_production"))
    declared = None if policy.get("declared") is None else set(policy["declared"])
    from .. import live

    live_cb = live.current()  # sampling runs in worker threads: pass the callback explicitly
    from sqlalchemy import inspect, text

    stop = stop or threading.Event()
    t0 = time.monotonic()
    errors, signals = [], []
    custom = policy.get("custom_types") or []  # the organisation's own types: listed or Needs review, never Failed
    review = linkage.review_types()  # caste, religion, salary, pregnancy, mental health: never Failed (stage A)
    clf = datatypes.ColumnClassifier(custom)
    meta = datatypes.categories(custom)
    own_patterns = datatypes.own_patterns(custom)
    progress("Connecting to database")
    how = policy.get("line")
    eng, backend = (source.engine, "sqlite") if source else _engine(url, how) if how else _engine(url)
    errors += source.errors if source else []
    label = safe_label(url)
    try:
        with eng.connect() as conn:
            progress("Reading database structure")
            insp = inspect(conn)
            schemas = dialects.user_schemas(conn, backend, insp)
            tables, views, unlisted, view_lists = [], [], [], []
            listed: set = set()  # columns whose type is a list of allowed values
            notes: dict = {}  # what the database says about a column: read for its category, never kept or shown
            for s in schemas:
                tables += tables_in(insp, [s])
                for k in _views_in(insp, "get_view_names", s) if not only else ():
                    listed_ = _view(insp, k, clf) if len(view_lists) < MAX_LISTED else None
                    view_lists.append(listed_) if listed_ else views.append(".".join(filter(None, k)))
            if only:
                tables = [k for k in tables if only in (k[1], ".".join(filter(None, k)))]
                views = []
            leaves, name_of = chosen.leaves_out(policy.get("tables")), lambda k: ".".join(filter(None, k))
            left_out = (
                getattr(source, "left_out", []) if source else sorted(name_of(k) for k in tables if leaves(name_of(k)))
            )
            tables = [k for k in tables if not leaves(name_of(k))]
            skipped_tables = max(0, len(tables) - MAX_TABLES)
            over_limit: dict = {}  # tables left out by the limit: their columns are listed as not checked
            if skipped_tables:  # over the limit: leave out the tables whose names say least about people
                keep = set(sorted(tables, key=lambda k: not _about_people(k[1]))[:MAX_TABLES])
                rest = [k for k in tables if k not in keep]
                unlisted = rest[MAX_LISTED:]
                for s_, t_ in rest[:MAX_LISTED]:
                    try:
                        built = insp.get_columns(t_, schema=s_)
                        over_limit[(s_, t_)] = [(c["name"], dialects.type_name(c["type"])) for c in built]
                        notes |= {((s_, t_), c["name"]): c["comment"] for c in built if c.get("comment")}
                    except Exception:
                        unlisted.append((s_, t_))
                tables = [k for k in tables if k in keep]
            cols, keys, declared_links = {}, {}, {}
            of_a_table: list[str] = []  # errors that speak about one table: what was read of the others still counts
            for s, t in tables:
                try:
                    built = insp.get_columns(t, schema=s)
                    cols[(s, t)] = [(c["name"], dialects.type_name(c["type"])) for c in built]
                    if source:  # the types of the documents, which the copy only imitates
                        cols[(s, t)] = [(c, f.sql_type) for c, f in source.tables[t].fields.items()]
                    notes |= {((s, t), c["name"]): c["comment"] for c in built if c.get("comment")}
                    listed |= {(".".join(filter(None, (s, t))), c["name"]) for c in built if _is_list(c["type"])}
                except Exception as e:
                    errors.append(f"Could not read columns of {t}: {type(e).__name__}")
                    of_a_table.append(errors[-1])
            # Foreign keys are schema evidence, never proof of identity or a violation.
            for schema, table in cols:
                try:
                    keys[(schema, table)] = (
                        insp.get_pk_constraint(table, schema=schema).get("constrained_columns") or []
                    )
                    for fk in insp.get_foreign_keys(table, schema=schema):
                        parent = (fk.get("referred_schema") or schema, fk.get("referred_table"))
                        for col in fk["constrained_columns"]:
                            declared_links[((schema, table), col)] = parent
                except Exception as e:  # without its keys a table can look as if it led to nobody
                    errors.append(f"Could not read the keys of {table}: {type(e).__name__}")
            person = {k for k, cl in cols.items() if {clf.classify(c, k[1]) for c, _ in cl} & linkage.PERSON_TYPES}
            links = linkage.paths(linkage.edges(cols, declared_links, keys), person)
            est = _row_estimates(conn, backend, insp, tables) if max_values else {}
            if source:
                views = source.views
                unlisted += [(None, n) for n in source.beyond]
                est = {(None, t): x.count for t, x in source.tables.items()} if max_values else {}
                keys = {(None, t): ["_id"] for t in source.tables}
            ruled: set = set()  # tables where the database hides rows from this account: only a part of them is read
            rules_unseen = False
            if max_values:
                try:
                    ruled = access.row_rules(conn, backend) & set(tables)
                    rules_unseen = access.rules_unseen(conn, backend)
                except access.CannotTell:
                    errors.append(
                        "The database did not say whether a row rule (row level security) hides rows from this account, "
                        "so nothing is taken as proven"
                    )
            readers = access.who_can_read(conn, backend, tables)
        q = eng.dialect.identifier_preparer.quote

        progress("Sampling columns" if max_values else "Reading metadata only (Quick mode)")

        counts, methods, files, rows_read = {}, {}, {}, {}
        budget_s = min(TIME_BUDGET_S, time_budget_s or DEFAULT_BUDGET_S)
        cells = {"used": 0, "capped": False}
        cut_short: set = set()  # tables with columns that the limit left out

        reserve = threading.Lock()
        row_cap = max(1, int(os.getenv("DPDP_DB_SAMPLE_ROWS", str(max_values))))

        # A limit on values is shared by all columns: every table is looked at before any table is read deeply. Fewer
        # rows than the mode promises are no ground for a pass, so the limit counts as reached.
        share = min(row_cap, max_values)
        if max_values and max_cells is not None:
            wide = sum(_is_read(c, ty, clf.classify(c, k[1]), backend) for k, cl in cols.items() for c, ty in cl)
            thin = max(FEWEST_ROWS, max_cells // max(1, wide))
            if thin < share:
                share, cells["capped"] = thin, True

        children: dict = {}  # {table: what the sample shows about people under 18}

        def thing(key, column, category, inside):
            """Why a value may belong to a machine, a company or an animal, or "": only the names can say it."""
            names = [c for c, _ in cols.get(key) or []]
            return proof.THING if not inside and proof.about_a_thing(category, key[1], column, names) else ""

        def sample(key):
            s, t = key
            if not max_values:
                return key, {}, "metadata"
            if max_cells is not None and cells["used"] >= max_cells:
                cells["capped"] = True
                return key, {}, "cells"
            if stop.is_set() or time.monotonic() - t0 > budget_s:
                return key, None, "budget"
            cl = cols.get(key) or []
            types_by_name = {c: clf.classify(c, t) for c, _ in cl}
            text_cols = [c for c, ty in cl if _is_read(c, ty, types_by_name[c], backend)]
            bank_table = any("ifsc" in c.lower() for c, _ in cl)  # an account number next to an IFSC is a bank account
            if source and not source.tables[t].read:
                return key, None, "its documents could not be read"
            blobs = [
                c
                for c, ty in cl
                if any(w in ty.upper() for w in BINARY_TYPES) and not is_credential(c, types_by_name[c])
            ]
            if blobs:  # stored files: only the first bytes of a few rows
                with eng.connect() as c2:
                    files.update({(key, c): _file_types(c2, backend, _fq(q, key), q(c)) for c in blobs})
            if not text_cols:
                return key, {}, None
            text_cols.sort(key=lambda c: not types_by_name[c])  # personal-looking columns first if the limit cuts in
            # Reserve before SELECT, including NULLs. No second fetch outside the budget.
            nrows = share
            with reserve:
                if max_cells is not None:
                    remaining = max_cells - cells["used"]
                    if remaining < nrows * len(text_cols):
                        cells["capped"] = True
                        if len(text_cols) > remaining:
                            cut_short.add(key)
                        text_cols = text_cols[:remaining]
                        if not text_cols:
                            return key, {}, "cells"
                        nrows = remaining // len(text_cols)
                cells["used"] += nrows * len(text_cols)
            try:
                with eng.connect() as c2:
                    pk = keys.get(key) or []
                    jump = q(pk[0]) if len(pk) == 1 and not source else "rowid" if backend == "sqlite" else None
                    rows, methods[key] = sampling.fetch(
                        c2, backend, _fq(q, key), [q(c) for c in text_cols], est.get(key, 0), nrows, jump
                    )
                with reserve:
                    cells["used"] -= (nrows - len(rows)) * len(text_cols)
            except Exception as e:
                return key, None, type(e).__name__
            found = {}
            children[key] = db_children.in_sample(t, cl, types_by_name, text_cols, rows) | {
                "all": methods[key] == "all"
            }
            rows_read[key] = len(rows)
            counts[key] = 0
            for i, col in enumerate(text_cols):
                named = types_by_name[col]
                values = [r[i] for r in rows[:max_values]]
                got = read_column(
                    col,
                    named,
                    values,
                    context_words(col) + (["ifsc"] if bank_table else []),  # the column name helps read each value
                    clf,
                    own_patterns,
                    free_text=not named and not gazetteer.reads_as_place_or_thing(col, t),
                    expired=lambda: stop.is_set() or time.monotonic() - t0 > budget_s,
                    table=t,
                    test_copy=test_copy,
                )
                if got is None:
                    return key, None, "budget"
                for cat, h in got["hits"].items():
                    if not h.get("doubt") and (why := thing(key, col, cat, h["inside"] * 2 > h["count"])):
                        h["doubt"] = why
                got["dated"] = db_dates.gives_age(col, dict(cl)[col], backend, values)
                got["facts"] = linkage.value_facts(values)  # counts and kinds only (file 16, C1)
                got["start"] = value_links.common_start(values)  # in memory only, to rule out a comparison
                counts[key] += got["sampled"]
                found[col] = got
                elsewhere = protection.place(t) != "app"
                if got["hits"] and (elsewhere or any(protection.tier(c, tiers) != "C" for c in got["hits"])):
                    live.emit(
                        "DB-SEC-003" if elsewhere else "DB-SEC-001",
                        f"{t}.{col}: {matched_rows(got)} of {got['sampled']} sampled values",
                        "database",
                        cb=live_cb,
                        confirmed=not protection.place_is_ambiguous(t)
                        and any(_is_sure(k, v, t) for k, v in got["hits"].items()),
                    )
            return key, found, None

        row_search: dict = {"tables": 0, "left": 0}

        def search_every_row():
            """Values that are too rare for a sample (every_row.py), in the columns where the sample showed none."""
            todo: dict = {}
            for key, (found, _) in sampled.items():
                if methods.get(key) == "all":
                    continue  # the sample was every row already
                types_ = dict(cols.get(key) or [])
                for c, d in (found or {}).items():
                    proven = any(k in every_row.NUMBERS and _is_sure(k, v, key[1]) for k, v in d["hits"].items())
                    if not proven and every_row.can_hold(types_.get(c, ""), backend):
                        todo.setdefault(key, []).append(c)

            def ask(key, columns, cats, seconds, most):
                if source and source.is_part(key[1]):
                    return source.search(key[1], columns, cats, most, seconds)
                with eng.connect() as c2:
                    return sampling.search(
                        c2,
                        backend,
                        _fq(q, key),
                        [q(c) for c in columns],
                        every_row.in_database(cats),
                        most,
                        seconds,
                        worded.in_database(),
                        every_row.pieces(backend, cats),
                        [w for w in (dialects.searchable(backend, q(c), dict(cols[key])[c]) for c in columns) if w],
                    )

            finds, said = every_row.search(
                ask,
                reading_order(list(todo), cols, clf),
                todo,
                lambda key: protection.place(key[1]) != "app" or test_copy,
                lambda key, c: context_words(c),
                (budget_s - (time.monotonic() - t0)) / 3,
                SEARCH_SECONDS,
                stop,
                0 if max_values >= 1000 else SEARCH_ROWS,
                lambda key: est.get(key, 0),
            )
            row_search.update(said)
            for (key, c), types_ in finds.items():
                d = sampled[key][0][c]
                for cat, f in types_.items():
                    before = d["hits"].get(cat)
                    if f.get("nothing") and not (before and _is_sure(cat, before, key[1])):
                        d["hits"].pop(cat, None)  # one random number in ten passes a check digit: these did no better
                        continue
                    if before and cat in worded.OFFICIAL and f["exact"] and f["exact"] >= before["count"]:
                        before["exact"] = f["exact"]  # the sample met some of them: the search counted them all
                    if before and cat in worded.OFFICIAL and not _is_sure(cat, before, key[1]):
                        before["word"] = True  # the same explanation, whether the sample met the row or not
                    if (before and (_is_sure(cat, before, key[1]) or not f["sure"])) or not column_supports(c, cat):
                        continue
                    d["hits"][cat] = {
                        "count": f["rows"],
                        "inside": f["inside"],
                        "several": f["different"] > 1,
                        "named": False,
                        "searched": True,
                        "sure": f["sure"],
                        "different": f["different"],
                        "same": f["same"],
                        "exact": f["exact"],
                        "word": cat in worded.OFFICIAL,
                        "unsaid": f.get("unsaid", False),
                        "doubt": f.get("doubt") or thing(key, c, cat, f["inside"] * 2 > f["rows"]),
                    }
                    d["states"]["readable"] = d["states"].get("readable", 0) + f["rows"]

        def count_exactly():
            """Ask the database how many rows of each flagged column match, within a quarter of the time left."""
            end = time.monotonic() + max(0, t0 + budget_s - time.monotonic()) / 4
            flagged = [(k, c, d) for k, (f, _) in sampled.items() for c, d in (f or {}).items() if d["hits"]]
            for key, col, d in flagged[:MAX_COUNTED]:
                for cat, hit in d["hits"].items():
                    if methods.get(key) == "all":
                        hit["exact"] = hit["count"]  # every row was read
                        continue
                    if hit.get("exact") or (cat in worded.OFFICIAL and hit["inside"]):
                        continue  # counted while every row was searched; by its form alone an order code would count too
                    left = min(end - time.monotonic(), STATEMENT_TIMEOUT_MS / 1000)
                    if stop.is_set() or left <= 0:
                        return
                    if source and source.is_part(key[1]):
                        n = source.count(key[1], col, cat, left)
                    else:
                        with eng.connect() as c2:
                            n = sampling.exact_count(c2, backend, _fq(q, key), q(col), cat, left)
                    hit["exact"] = n if n is not None and n >= hit["count"] else None

        def count_children():
            """How many people under 18 have no parent's yes, counted by the database for every row."""
            for key, cl in cols.items():
                asked = db_children.count_sql(key, cols, {c: clf.classify(c, key[1]) for c, _ in cl}, backend, q, _fq)
                if source and source.is_part(key[1]):
                    continue  # the copy is not the whole collection: the sample speaks for it
                if not asked or stop.is_set() or time.monotonic() - t0 > budget_s:
                    continue
                try:
                    with eng.connect() as c2:
                        got = c2.execute(text(asked[0]), asked[1]).one()
                    young[key] = dict(zip(("rows", "minors", "missing", "unreadable"), map(int, got), strict=True))
                except Exception:
                    continue  # the sample still speaks for this table

        def prove_repairs() -> dict:
            """{table: what repaired.search says}: of which types nothing is left in any row. Last of all, so that no other
            step loses its time."""
            out: dict = {}
            if not repaired.can(backend) or (source and source.name != "files"):
                return out
            end = time.monotonic() + max(0.0, t0 + budget_s - time.monotonic()) / 2
            for key in reading_order(list(sampled), cols, clf):
                found, err = sampled[key]
                left = min(repaired.SECONDS, end - time.monotonic())
                if stop.is_set() or left <= 0:
                    break
                if err or not found or key in ruled or not rows_read.get(key):
                    continue
                if max_values < 1000 and est.get(key, 0) > SEARCH_ROWS:
                    continue  # as large as the search for rare numbers allows in this mode
                types_, wanted = dict(cols[key]), {}
                here = repaired.types_for(tiers, protection.place(key[1]) != "app" or test_copy)
                for c, d in found.items():
                    cats = () if set(here) & set(d["hits"]) else tuple(here)  # what was found is not gone
                    if cats and repaired.searchable(types_.get(c, ""), backend):
                        wanted[c] = (q(c), cats)
                with eng.connect() as c2:
                    if got := repaired.search(c2, backend, _fq(q, key), wanted, left, context_words):
                        out[key] = got
            return out

        young: dict = {}
        with ThreadPoolExecutor(max_workers=1 if backend == "sqlite" else CONCURRENCY) as ex:
            sampled = {k: (f, err) for k, f, err in ex.map(sample, reading_order(tables, cols, clf))}
        if max_values and not stop.is_set():
            progress("Searching every row for rare numbers")
            search_every_row()
            progress("Counting matching rows")
            count_exactly()
            count_children()
        aggregates, proven = None, {}
        if max_values and not stop.is_set():  # Quick mode reads metadata only: no aggregate either
            progress("Comparing consent withdrawals and retention periods")
            seen = {k: {kind for d in (f or {}).values() for kind in d["hits"]} for k, (f, _) in sampled.items()}
            aggregates = _aggregates(eng, backend, cols, clf, policy, q, t0 + budget_s, stop, source, seen)
            progress("Checking what was repaired")
            proven = prove_repairs()
    finally:
        eng.dispose()

    progress("Checking database findings")
    inv_tables, pii_cols, budget_hit = [], 0, False
    child_results: dict = {}
    for key in tables:
        s, t = key
        name = f"{s}.{t}" if s else t
        found, err = sampled.get(key, ({}, None))
        if err == "budget":
            budget_hit = True
        elif err in ("metadata", "cells"):
            pass  # the mode's advertised scope: recorded in stats, not an error
        elif err:
            errors.append(f"Could not sample {name}: {err}")
            of_a_table.append(errors[-1])
        cl = cols.get(key, [])
        place = protection.place(t)
        by_name = {c: clf.classify(c, t) for c, _ in cl}
        parents = db_children.consent_table(key, cols)
        child = db_children.judge(t, cl, by_name, children.get(key), young.get(key), parents)
        if child["state"] in ("none", "adults", "agreed") and key in person:
            hidden = [(c, d["births"]) for c, d in (found or {}).items() if d.get("births")]
            child = db_children.hidden(t, hidden) if hidden else child
        own_yes = db_children.decisions(cl)
        if left_out and child["state"] == "missing" and not (own_yes["yes"] or own_yes["dates"]) and not parents:
            # nobody can say that a yes is missing while tables that may hold it were left out
            text_ = f"{child['text'].split('. For ')[0]}. The parents' answers may be in a table that you left out"
            child = {"state": "ask", "text": f"{text_}: {access.names(left_out)}", "count": 0}
        child_results[key] = child
        if child["state"] in ("missing", "ask"):
            signals.append(
                {
                    "rule_id": "DB-CHD-001",
                    "confidence": "Possible",
                    "evidence": {
                        "file": f"{label}/{name}",
                        "table": name,
                        "categories": ["CHILD"],
                        "weak": True,
                        "reason": "A parent or guardian must agree before a child's data is used, unless an exemption applies "
                        "(Rule 12: clinics, schools and a few others).",
                        "snippet": child["text"],
                        **({"count": child["count"]} if child["count"] else {}),
                    },
                }
            )
        columns = []
        for c, ty in cl:
            cat_n = by_name.get(c)
            vh = (found or {}).get(c, {}).get("hits", {})
            n_vid = (found or {}).get(c, {}).get("virtual_ids", 0)
            if n_vid:
                why = f"{c}: {n_vid} of {rows_read[key]} values read have the format of an Aadhaar Virtual ID, which must not be stored"
                signals.append(
                    {
                        "rule_id": "DB-UID-001",
                        "confidence": "Possible",
                        "evidence": {
                            "file": f"{label}/{name}",
                            "table": name,
                            "column": c,
                            "categories": [],
                            "count": n_vid,
                            "weak": True,
                            "snippet": why,
                            "reason": "The format alone does not prove that it is a Virtual ID.",
                        },
                    }
                )
            link = links.get(((s, t), c)) or {}
            related = " → ".join(".".join(filter(None, k)) for k in link.get("path", []))
            extra = (found or {}).get(c, {}).get("inventory", {})
            if not cat_n and issued_identifier(c, ty):
                cat_n = "ISSUED_ID"  # Rule 14(5): issued to the person, so personal data; inventory only
            if not cat_n:
                cat_n = next((k for k in extra if k in own_patterns), None)  # one of your own types, by its pattern
            possible = dict((found or {}).get(c, {}).get("possible", {}))
            stats = (found or {}).get(c, {}).get("profile", {})
            n_sampled = (found or {}).get(c, {}).get("sampled", 0)
            kinds = files.get((key, c)) or {}
            about_a_person = key in person or any(k[0] == key and len(v["path"]) == 1 for k, v in links.items())
            if (
                not (cat_n or vh or extra or possible or related)
                and about_a_person
                and c not in keys.get(key, [])
                and not {"hashed", "encrypted", "token", "masked"} & set((found or {}).get(c, {}).get("states", {}))
                and linkage.possible_identifier(c, ty, stats, n_sampled)
            ):
                possible["IDENTIFIER"] = n_sampled
            if kinds and (about_a_person or related or FILE_COLUMN.search(c)):
                possible["FILE"] = sum(kinds.values())
            if not cat_n and not vh and not related and not extra and not possible:
                continue
            protected = any(h in c.lower().split("_") or c.lower().endswith(h) for h in ENCRYPTED_HINTS)
            columns.append(
                {
                    "name": c,
                    "type": ty,
                    "related": related or None,
                    "link_declared": bool(link.get("declared")),
                    "profile": stats,  # statistics only: percentages, lengths and a shape such as "2 letters, 4 digits"
                    "observed": extra,
                    "category": cat_n,
                    "label": meta.get(cat_n, {}).get("label") if cat_n else None,
                    "sensitive": bool(cat_n and meta[cat_n].get("sensitive")),
                    "child": bool(cat_n and meta[cat_n].get("child")),
                    # counts only, never values; exact is None when the database could not count in time
                    "values": {
                        k: {"count": v["count"], "exact": v.get("exact"), "sure": _is_sure(k, v, t)}
                        | (
                            {
                                k: v[k]
                                for k in ("searched", "luck", "different", "same", "word", "unsaid", "doubt")
                                if v.get(k)
                            }
                            if v.get("searched") or v.get("luck") or v.get("word") or v.get("unsaid") or v.get("doubt")
                            else {}
                        )
                        for k, v in vh.items()
                    },
                    "json": (found or {}).get(c, {}).get("json", {}),  # field paths and types only
                    "files": kinds,
                    "inside": sum(v["inside"] for v in vh.values()),
                    "sampled": (found or {}).get(c, {}).get("sampled", 0),
                    "states": (found or {}).get(c, {}).get("states", {}),
                    "possible": possible,
                    "minors": (found or {}).get(c, {}).get("minors", 0),
                    "guarded": child["state"] != "missing",
                    "protected": protected,
                }
            )
            columns[-1]["protection"] = protection.verdict(
                columns[-1], place, protection.place_is_ambiguous(t), test_copy, tiers, declared, meta
            )
            if n_sampled and n_sampled == (found or {}).get(c, {}).get("branches"):  # every value is an IFSC
                columns[-1]["branch"] = True
                columns[-1]["protection"] |= {"state": "ok", "reason": "Names a branch of a bank, not a person"}
        if not columns:
            continue
        pii_cols += len(columns)
        rows = est.get(key, 0)
        inv_tables.append(
            {
                "name": name,
                "rows_estimate": rows,
                "rows_read": rows_read.get(key, 0),
                "columns": columns,
                "place": place,
                "sampling": sampling.METHODS.get(methods.get(key, ""), ""),
                "access": readers.get(key),  # how many accounts can read it, never their names
            }
        )
        where = {"file": f"{label}/{name}", "table": name}
        kinds = sorted({c["category"] for c in columns if c.get("category")} - {"ISSUED_ID", "DEVICE_ID"})
        if (readers.get(key) or {}).get("everyone") and (len(kinds) > 1 or set(kinds) - {"NAME", "LOCATION", "DOB"}):
            signals.append(
                {
                    "rule_id": "DB-SEC-006",
                    "confidence": "Possible",
                    "evidence": {
                        **where,
                        "column": next(c["name"] for c in columns if c.get("category") in kinds),
                        "categories": kinds,
                        "where": [name],
                        "snippet": f"{name}: the right to read was given to every account (PUBLIC)",
                        "weak": True,
                        "reason": "The right is a fact. Whether the database has accounts that should not read it, a person "
                        "knows.",
                    },
                }
            )
        issued = [c["name"] for c in columns if c["category"] == "ISSUED_ID"]
        if issued:
            signals.append(
                {
                    "rule_id": "DB-INV-002",
                    "evidence": {
                        **where,
                        "column": issued[0],
                        "snippet": f"{name}: {', '.join(issued[:4])} identif{'ies' if len(issued) == 1 else 'y'} people "
                        "(an identifier issued by you, Rule 14(5))",
                        "categories": ["ISSUED_ID"],
                    },
                }
            )
        for c in columns:
            for cat, n in c["possible"].items():
                kind = CLUES.get(cat) or (None if cat in ("FILE", "IDENTIFIER") else f"a {meta[cat]['label'].lower()}")
                stored = " and ".join(sorted(f"{k}s" for k in c["files"]))
                signals.append(
                    {
                        "rule_id": "DB-INV-003",
                        "confidence": "Possible",
                        "evidence": {
                            **where,
                            "weak": True,
                            "reason": "This is a clue, not proof: there is no format to check it against.",
                            "column": c["name"],
                            "snippet": f"{c['name']} stores {stored}, which may be scans of ID documents. Files are never opened"
                            if cat == "FILE"
                            else f"{c['name']}: {n} of {c['sampled']} sampled values seem to contain {kind}"
                            if kind
                            else f"{c['name']}: {c['profile']['unique']}% of {n} sampled values are different and share one "
                            f"shape ({c['profile']['shape']}), in a table about people: it may identify a person",
                            "categories": [cat],
                        },
                    }
                )
        together = linkage.combination(columns)
        inv_tables[-1]["combination"] = together
        if together:
            signals.append(
                {
                    "rule_id": "DB-INV-003",
                    "evidence": {
                        **where,
                        "snippet": f"{name}: {' + '.join(together)} are kept together and can single out one person",
                        "categories": sorted(
                            {c["category"] for c in columns if c["name"] in together and c["category"]}
                        ),
                        "why": "Each field alone is ordinary, but together they can point to one person even without a name "
                        "or an ID number, so a person must confirm that all of them are needed.",
                    },
                }
            )
        clues = [c for c in columns if c["possible"].keys() - {"FILE", "IDENTIFIER"}]
        if clues and not any(c["values"] for c in columns):
            kinds = sorted({k for c in clues for k in c["possible"]} - {"FILE", "IDENTIFIER"})
            for rid, applies in (("DB-SEC-003", place != "app"), ("DB-SEC-004", test_copy)):
                if applies:
                    seen_as = ", ".join(CLUES.get(k) or meta[k]["label"].lower() for k in kinds)
                    signals.append(
                        {
                            "rule_id": rid,
                            "confidence": "Possible",
                            "evidence": {
                                **where,
                                "column": clues[0]["name"],
                                "weak": True,
                                "reason": "This is a clue, not proof: there is no format to check it against.",
                                "snippet": f"{name}: the text seems to contain {seen_as}",
                                "categories": kinds,
                            },
                        }
                    )
        if not any((c["category"] and c["category"] != "ISSUED_ID") or c["values"] for c in columns):
            continue  # inventory-only additions never create retention or exposure findings
        # Rule: identifiers that must be protected are stored readable (values validated in the sample). Tier C types
        # (a phone number, a name) may be readable in an application table: they are judged by place below.
        for col in columns:
            for cat, v in col["values"].items():
                tier = protection.tier(cat, tiers)
                if v["count"] and tier != "C":  # a column name cannot outweigh observed readable values
                    signals.append(
                        {
                            "rule_id": "DB-SEC-001",
                            "confidence": "Confirmed" if v["sure"] else "Possible",
                            "severity": protection.severity(tier),
                            "evidence": {
                                **where,
                                "column": col["name"],
                                **(
                                    {}
                                    if v["sure"]
                                    else {
                                        "weak": True,
                                        "reason": _why_not_sure(v, col),
                                    }
                                ),
                                "snippet": f"{col['name']}: "
                                + (
                                    f"{v.get('exact') or v['count']:,} rows, found by searching every row,"
                                    if v.get("searched")
                                    else f"{v['count']} of {col['sampled']} sampled values"
                                )
                                + f" look like a valid {meta.get(cat, {}).get('label', cat.title())}",
                                "categories": [cat],
                            },
                        }
                    )
        # Rule: sensitive-by-name column, no protection hint, but no readable value was confirmed
        for col in columns:
            must_protect = col["sensitive"] or (
                col["category"] not in (None, "CHILD", *review) and protection.tier(col["category"], tiers) != "C"
            )
            looks = protection.dominant(col["states"])  # what the sampled values themselves show
            weak = must_protect and (
                protection.weak(col["category"], looks)
                or (looks == "none" and protection.weak(col["category"], "hashed") and "hash" in col["name"].lower())
            )
            shown = looks in protection.PROTECTED and not col["states"].get("unclear")
            if col.get("branch"):
                continue  # still listed as bank data, but there is nothing to protect in the name of a branch
            strong = [
                k for k in col["values"] if k == col["category"] or protection.tier(k, tiers) != "C"
            ]  # DB-SEC-001 names it
            if must_protect and not strong and col["category"] != "CREDENTIAL" and (weak or not shown):
                signals.append(
                    {
                        "rule_id": "DB-SEC-002",
                        "evidence": {
                            **where,
                            "column": col["name"],
                            "weak": True,
                            "reason": "A column name is a claim, and a plain hash of a short number can be reversed.",
                            "snippet": f"{col['name']} ({col['label']}) is stored as a plain hash. A short number can be found again by trying every number: use a vault token or encryption"
                            if weak
                            else f"{col['name']} ({col['label']}) needs review. The column name cannot establish protection",
                            "categories": [col["category"]],
                        },
                    }
                )
            if col["category"] == "CREDENTIAL" and not col["protected"]:
                signals.append(
                    {
                        "rule_id": "DB-SEC-002",
                        "evidence": {
                            **where,
                            "column": col["name"],
                            "weak": True,
                            "reason": "Sign-in secrets are never read, so only a person can confirm how they are kept.",
                            "snippet": f"{col['name']} may contain credentials. Values were not inspected",
                            "categories": ["CREDENTIAL"],
                        },
                    }
                )

        # Rules by place: personal data readable in a log, audit, error or analytics table (DB-SEC-003), or anywhere in
        # a copy marked non-production (DB-SEC-004). Recognised values are Confirmed; a column name alone needs a person.
        def plain_label(k):
            return meta.get(k, {}).get("label") or k.replace("_", " ").lower()

        for rid, on, what in (
            ("DB-SEC-003", place != "app", f"{'Log-like' if place == 'log' else place.title()} table {name}"),
            ("DB-SEC-004", test_copy, f"Non-production table {name}"),
        ):
            if not on:
                continue
            here = {
                c["name"]: {
                    k
                    for k, v in c["values"].items()
                    if v["count"] and (rid == "DB-SEC-004" or not protection.expected_in(k, place))
                }
                for c in columns
            }
            read = [c for c in columns if here[c["name"]]]
            named = [c for c in columns if c not in read and protection.readable_by_name(c, place, rid == "DB-SEC-004")]
            if read:
                kinds = sorted({k for c in read for k in here[c["name"]]})
                # "events" can be a list of courses: a phone number filling the cell of a plain column needs a person
                sure = any(c["values"][k]["sure"] for c in read for k in here[c["name"]])
                unsure = not sure or (
                    rid == "DB-SEC-003"
                    and protection.place_is_ambiguous(t)
                    and all(protection.tier(k, tiers) == "C" for k in kinds)
                )
                signals.append(
                    {
                        "rule_id": rid,
                        "confidence": "Likely" if unsure else "Confirmed",
                        "evidence": {
                            **where,
                            **(
                                {
                                    "weak": True,
                                    "reason": UNSAID
                                    if any(c["values"][k].get("unsaid") for c in read for k in here[c["name"]])
                                    else "The table may not be a log, or the only value may be the organisation's own.",
                                }
                                if unsure
                                else {}
                            ),
                            "snippet": f"{what} holds readable personal identifiers",
                            "categories": kinds,
                        },
                    }
                )
            elif named:
                kinds = sorted({c["category"] for c in named})
                signals.append(
                    {
                        "rule_id": rid,
                        "confidence": "Possible",
                        "evidence": {
                            **where,
                            "weak": True,
                            "reason": "Only the column names say so: these values have no format to check.",
                            "column": named[0]["name"] if len(named) == 1 else "",
                            "snippet": f"{what} has columns named like {', '.join(plain_label(k).lower() for k in kinds)}, "
                            "with values that are not masked",
                            "categories": kinds,
                        },
                    }
                )
        # Rule: no timestamp -> retention and erasure cannot be applied
        has_date = any(
            found[c]["dated"] if rows_read.get(key) and c in (found or {}) else _dated_by_name(c, ty, backend)
            for c, ty in cl
        )
        if not has_date:
            signals.append(
                {
                    "rule_id": "DB-RET-001",
                    "evidence": {
                        **where,
                        "weak": True,
                        "reason": "Without a date nobody can tell when a row must be erased. The date may be kept in another table.",
                        "snippet": f"{name} has personal data indicators but no recognised retention timestamp",
                        "categories": sorted(
                            {col["category"] for col in columns if col["category"] and col["category"] != "ISSUED_ID"}
                        ),
                    },
                }
            )
    if aggregates:  # a failed COUNT leaves its check Not tested; it does not make the whole scan partial
        for link in aggregates["withdrawal"]:
            if link["count"]:
                ptab, ctab = link["processing"][1], link["consent"][1]
                signals.append(
                    {
                        "rule_id": "DB-CON-001",
                        "confidence": "Confirmed" if link["confirmed"] else "Likely",
                        "evidence": {
                            **(
                                {}
                                if link["confirmed"]
                                else {
                                    "weak": True,
                                    "reason": "The tables were matched by name, or another law may require this purpose (s.6(6)). A person must confirm."
                                    if link["proven"]
                                    else "The use was on the day of the withdrawal, or a status or a date does not say enough to be sure. A person must confirm.",
                                }
                            ),
                            "file": f"{label}/{ptab}",
                            "table": ptab,
                            "column": link["time"],
                            "count": link["count"],
                            "snippet": f"{link['count']:,} rows in {ptab} are dated after the person withdrew consent"
                            + (" for the same purpose" if link["purpose"] else "")
                            + f" ({ctab}.{link['withdrawn_at']} < {ptab}.{link['time']})"
                            + (
                                ""
                                if link["configured"]
                                else ". Link detected automatically: confirm it on the saved connection"
                            ),
                            "categories": [],
                        },
                    }
                )
        for r in aggregates["retention"]:
            if r["count"]:
                tname, young = r["table"][1], bool(r.get("under_a_year"))
                uses = f" {r['uses']}" if r.get("uses") else ""
                several, for_law = bool(r.get("several_uses")), bool(r.get("for_law"))
                about = f"{r['days']} days for {', '.join(r['categories'])} (by {r['column']})"
                what = "the shorter limit" if several else "your own limit" if for_law else "the declared retention"
                said = f"{r['count']:,} rows in {tname} are older than {what} of {about}" + ("." if uses else "")
                if young:
                    said = f"{r['count']:,} rows in {tname}, {', '.join(r['categories'])} (by {r['column']}). "
                    said += UNDER_A_YEAR.format(r["days"])
                if r.get("hold"):
                    said += f"{'' if said.endswith('.') else '.'} {ON_HOLD.format(r['hold'])}"
                signals.append(
                    {
                        "rule_id": "DB-RET-002",
                        "evidence": {
                            "file": f"{label}/{tname}",
                            "table": tname,
                            "column": r["column"],
                            "count": r["count"],
                            "snippet": said + uses,
                            "weak": True,
                            **({"under_a_year": True, "why": UNDER_A_YEAR.format(r["days"])} if young else {}),
                            **({"several_uses": True, "why": OF_ONE_USE} if several else {}),
                            **({"for_law": True, "why": FOR_A_LAW} if for_law else {}),
                            **({"hold": True, "why": ON_HOLD.format(r["hold"])} if r.get("hold") else {}),
                            "reason": "Check first whether the purpose has ended and whether Rule 8(3) or another law requires you to keep them.",
                            "categories": r["categories"],
                        },
                    }
                )
    if budget_hit:
        errors.append(
            "Stopped by user; some tables were not sampled"
            if stop.is_set()
            else f"Time budget of {budget_s}s reached; some tables were not sampled"
        )
    if skipped_tables:
        errors.append(f"Table budget reached: {skipped_tables} tables were not scanned (limit {MAX_TABLES})")
    # Account for every column (file 16, C1): a state and a reason each; open questions keep DB-INV-003 in review
    unread_tables = {
        key: {"budget": "the scan ran out of time", "cells": "the mode's limit on values read was reached"}.get(
            sampled.get(key, ({}, None))[1], f"the table could not be read ({sampled.get(key, ({}, None))[1]})"
        )
        for key in tables
        if sampled.get(key, ({}, None))[1] not in (None, "metadata")
    }
    unread_tables |= dict.fromkeys(over_limit, f"over the limit of {MAX_TABLES} tables a scan reads")
    every = {**cols, **over_limit}
    facts_of = {k: (sampled.get(k, ({}, None))[0] or {}) for k in every}
    for (_, t), read_here in facts_of.items():
        for f in read_here.values():
            for cat, h in f["hits"].items():
                h["proven"] = _is_sure(cat, h, t)
    known = (
        every,
        keys,
        linkage.edges(every, declared_links, keys),
        {(k, c): clf.classify(c, k[1]) for k, cl in every.items() for c, _ in cl},
        facts_of,
        unread_tables,
        policy.get("column_answers"),
    )
    accounted = linkage.account(*known, has_values=bool(max_values), notes=notes)
    matched: dict = {"stats": {"compared": 0, "found": 0, "left": 0}}
    if (
        max_values and not stop.is_set()
    ):  # a link that no key and no name shows (file 16, C2): counts only, never a value
        progress("Looking for links between tables")
        try:
            matched = value_links.find(
                cols,
                keys,
                _unique_columns(eng, cols, keys, facts_of, est),
                facts_of,
                accounted["tables"],
                _first_row(eng),
                q,
                _fq,
                stop,
                (budget_s - (time.monotonic() - t0)) / 2,
                backend,
            )
        finally:
            eng.dispose()  # used again after the reading ended: no session stays open on the database
        if source:  # links to and from a copy that is not whole stay open
            matched["stats"]["left"] += sum(source.is_part(t) for t in source.tables)
        if matched["links"] or matched["mentions"] or matched["hints"]:
            accounted = linkage.account(*known, has_values=True, matched=matched, notes=notes)
    # Caste, religion, salary, pregnancy and mental health are known by a name or a word list only: they are listed where
    # the table is about people, and the rest of the time the table's question covers them (feat/more-checks, stage A)
    state_of = {(x["table"], x["column"]): x for x in accounted["columns"]}
    type_of = {(".".join(filter(None, k)), c): ty for k, cl in every.items() for c, ty in cl}
    for x in accounted["columns"]:
        at = (x["table"], x["column"])
        x["data_type"] = structure.plain_type("ENUM" if at in listed else type_of.get(at, ""))
    for tb in inv_tables:
        kept = []
        for col in tb["columns"]:
            x = state_of.get((tb["name"], col["name"])) or {}
            if col["category"] in review and x.get("type") != col["category"]:
                col["category"] = col["label"] = None
                if not (col["values"] or col["related"] or col["observed"] or col.get("possible") or col["files"]):
                    continue
            kept.append(col)
        tb["columns"] = kept
    inv_tables[:] = [tb for tb in inv_tables if tb["columns"]]
    # Inventory only
    for tb in inv_tables:
        signals.append(
            {
                "rule_id": "DB-INV-001",
                "evidence": {
                    "file": f"{label}/{tb['name']}",
                    "table": tb["name"],
                    "snippet": f"{tb['name']}: {len(tb['columns'])} personal-data columns, about {tb['rows_estimate']:,} rows",
                    "categories": sorted({c["category"] or next(iter(c["values"]), "") for c in tb["columns"]}),
                },
            }
        )
    care = {}  # table -> [(column, type)] of the types that need extra care, in tables about people
    for x in accounted["columns"]:
        if x["type"] in review and x["state"] in (linkage.STATE_LIKELY, linkage.STATE_PROVEN):
            care.setdefault(x["table"], []).append((x["column"], x["type"]))
    if care and "DB-INV-004" in rulepack.load()["rules"]:  # proposed check: on once the reviewer adds it to rules.yaml
        for t, found_here in sorted(care.items()):
            signals.append(
                {
                    "rule_id": "DB-INV-004",
                    "confidence": "Possible",
                    "evidence": {
                        "file": f"{label}/{t}",
                        "table": t,
                        "categories": sorted({k for _, k in found_here}),
                        "where": [f"{t}.{c}" for c, _ in found_here][:10],
                        "snippet": f"{t}: "
                        + ", ".join(f"{c} ({meta[k]['label'].lower()})" for c, k in found_here[:6])
                        + ". Please check that you need them, say why in your notice and limit who can read them.",
                        "weak": True,
                        "reason": "Found by a column name or a short word list, never by a format: a person decides.",
                    },
                }
            )
    asked_templates = False
    for key, (found, _) in sampled.items():
        for col, f in (found or {}).items():
            if not (m := f.get("messages")):
                continue
            asked_templates = True
            t = ".".join(filter(None, key))
            said = ", ".join((meta.get(k, {}).get("label") or k).lower() for k in m["kinds"])
            signals.append(
                {
                    "rule_id": "DB-SEC-005",
                    "confidence": "Possible",
                    "evidence": {
                        "file": f"{label}/{t}",
                        "table": t,
                        "column": col,
                        "categories": m["kinds"],
                        "count": m["count"],
                        "where": [f"{t}.{col}"],
                        "snippet": f"{col}: {m['count']} message template{'s put' if m['count'] != 1 else ' puts'} a private "
                        f"detail into the message: {said} (field{'s' if len(m['names']) != 1 else ''} "
                        f"{', '.join(m['names'])}). The texts were read in memory and not kept.",
                        "weak": True,
                        "reason": "Only the names of the fields in the text were read: whether the message needs them is "
                        "for a person.",
                    },
                }
            )
    # A table we could not place waits for its own answer: DB-INV-003 needs review (file 16, contract 3). Tables in the
    # list of "things" and columns about people with no known type block a clean pass, nothing more (set below).
    own_q = [q for q in accounted["questions"] if q["kind"] == "table"]
    in_list = sum(len(q["tables"]) for q in accounted["questions"] if q["kind"] == "bulk")
    unnamed = accounted["totals"]["type_not_known"]
    c1_open = None
    if in_list or unnamed:
        c1_open = (
            "; ".join(
                x
                for x in (
                    f"{in_list} table{'s' if in_list != 1 else ''} that look like things wait for one confirmation"
                    if in_list
                    else "",
                    f"{unnamed} column{'s' if unnamed != 1 else ''} about people have no known type" if unnamed else "",
                )
                if x
            ).capitalize()
            + ". Every column is listed in the Personal data tab"
        )
    if own_q:
        said = [
            f"{len(own_q)} table{'s' if len(own_q) != 1 else ''} wait for your answer: we could not tell whether "
            f"{'they are' if len(own_q) != 1 else 'it is'} about people"
        ]
        signals.append(
            {
                "rule_id": "DB-INV-003",
                "confidence": "Possible",
                "evidence": {
                    "file": f"{label}/(every column)",
                    "weak": True,
                    "snippet": accounted["totals"]["line"],
                    "reason": "; ".join(said).capitalize()
                    + ". A person must answer or name them; until then this cannot pass, and nothing here can fail.",
                    "categories": [],
                    "more_places": sorted(x["table"] for x in own_q),
                },
            }
        )
    full = lambda keys: sorted(".".join(filter(None, k)) for k in keys)
    part = full(ruled)
    if part:
        errors.append(f"{access.hidden_rows(part)}. {access.HOW}")
        of_a_table.append(errors[-1])
    # tables that the database lists, and that this account could not read
    unread_err = lambda k: sampled.get(k, ({}, None))[1] not in (None, "metadata", "cells", "budget")
    refused = full(k for k in tables if k not in cols or unread_err(k))
    # nothing else went wrong: then each table is decided by itself
    only_tables = bool(max_values) and not stop.is_set() and not cells["capped"] and set(errors) <= set(of_a_table)
    elapsed = round(time.monotonic() - t0, 2)
    executed = {}
    if (
        sum(counts.values()) and not errors and not cells["capped"]
    ):  # a bounded sample: "no matches in N inspected values", never "safe"
        n_values = sum(counts.values())
        allowed = sorted(
            {k for tb in inv_tables if tb["place"] == "app" for c in tb["columns"] for k, v in c["values"].items() if v}
        )
        executed["DB-SEC-001"] = (
            f"No identifier that needs protection is readable in {n_values} sampled values. Readable "
            f"{', '.join((meta.get(k, {}).get('label') or k).lower() for k in allowed)} is allowed in application "
            "tables with access controls"
            if allowed
            else f"No validated identifiers in {n_values} sampled values"
        )
        logs = sum(n for (_, t), n in counts.items() if protection.place(t) != "app")
        if logs:
            executed["DB-SEC-003"] = f"No validated identifiers in {logs} log-table values"
        executed["DB-INV-003"] = f"Every column with personal data in {n_values} sampled values has a clear type"
        if test_copy:
            executed["DB-SEC-004"] = f"No validated identifiers in {n_values} sampled values of this test copy"
    skipped = (
        set() if max_values else {"DB-INV-003", "DB-SEC-001", "DB-SEC-003", "DB-SEC-004", "DB-CON-001", "DB-RET-002"}
    )
    inapplicable, inapplicable_reasons = set(), {}
    if not test_copy:
        skipped.add("DB-SEC-004")
        inapplicable.add("DB-SEC-004")
        inapplicable_reasons["DB-SEC-004"] = "This source is not marked as a non-production copy."
    if not policy.get("retention_days"):
        skipped.add("DB-RET-002")  # retention periods come from the data register (organisation scans)
    if aggregates is not None and not aggregates["links"]:
        skipped.add("DB-CON-001")  # no consent table with a withdrawal time: nothing to compare
    if aggregates is not None:
        n = len(aggregates["withdrawal"])
        if n and "DB-CON-001" not in aggregates["open"]:
            executed["DB-CON-001"] = (
                f"No rows dated after a consent withdrawal in {n} consent-to-processing link{'s' if n != 1 else ''}"
            )
        if aggregates["retention"] and "DB-RET-002" not in aggregates["open"]:
            executed["DB-RET-002"] = (
                f"No rows older than the declared retention in {len(aggregates['retention'])} tables"
            )
            if uses := " ".join(dict.fromkeys(r["uses"] for r in aggregates["retention"] if r.get("uses"))):
                executed["DB-RET-002"] += f". {uses}"
    # A table-level rule that ran on every table with personal data and raised nothing has passed; say so rather than
    # leave it "Not tested". Only when the whole catalogue was read (no budget stop, no table limit).
    fired = {s["rule_id"] for s in signals}
    if (
        inv_tables and not errors and sum(counts.values()) and not cells["capped"]
    ):  # only when values were really read: an empty table proves nothing
        n_tab = len(inv_tables)
        if "DB-RET-001" not in fired:
            executed["DB-RET-001"] = (
                f"Every one of the {n_tab} tables with personal data has a date to apply retention to"
            )
        if "DB-SEC-002" not in fired and max_values:
            executed["DB-SEC-002"] = (
                f"Every value in a column named as sensitive is masked, encrypted or a token, in {n_tab} tables"
            )
    states = {r["state"] for r in child_results.values()}
    n_young = sum(r["count"] for r in child_results.values() if r["state"] == "agreed")
    if n_young and not states & {"missing", "ask", "unknown"}:
        executed["DB-CHD-001"] = f"All {n_young:,} people under 18 have a parent's or guardian's yes"
    elif not states & {"missing", "ask", "unknown"} and not errors:
        skipped.add("DB-CHD-001")
        inapplicable.add("DB-CHD-001")
        inapplicable_reasons["DB-CHD-001"] = (
            "Every date of birth and age was read, and nobody is under 18."
            if "adults" in states
            else f"No table about children, and no date of birth or age, in {len(tables)} tables."
        )
    virtual = [f"{t}.{c}" for (_, t), cl in cols.items() for c, _ in cl if _VIRTUAL_ID.fullmatch(c)]
    if not virtual and not errors:
        skipped.add("DB-UID-001")
        inapplicable.add("DB-UID-001")
        inapplicable_reasons["DB-UID-001"] = (
            "No column is named like an Aadhaar Virtual ID. One kept under another name is not recognised."
        )
    unproven, by_table = _left_open(
        cols,
        clf,
        sampled,
        methods,
        rows_read,
        est,
        inv_tables,
        child_results,
        aggregates,
        policy,
        test_copy,
        fired,
    )
    if not max_values:
        unproven = {}  # Quick mode reads no values: these checks are simply not part of it
    if virtual:
        by_table["DB-UID-001"] |= {k for k, cl in cols.items() if any(_VIRTUAL_ID.fullmatch(c) for c, _ in cl)}
    if c1_open:
        by_table.pop("DB-INV-003")  # what is open there is not told by table
    if virtual and "DB-UID-001" not in fired:
        unproven["DB-UID-001"] = (
            f"{virtual[0]} is named like a Virtual ID, but its values do not show whether it is one"
        )
    if cells["capped"] or errors:
        for rid in ("DB-SEC-001", "DB-SEC-002", "DB-SEC-003", "DB-INV-003", *(["DB-SEC-004"] if test_copy else [])):
            unproven.setdefault(
                rid,
                access.not_whole(part, refused) if only_tables else "The scan stopped before every table was read",
            ) if rid not in fired and max_values else None
    if c1_open and max_values and "DB-INV-003" not in fired:
        unproven.setdefault("DB-INV-003", c1_open)
    nothing_to_ask = []
    if not care and "DB-INV-004" in rulepack.load()["rules"]:
        unproven["DB-INV-004"] = (
            "No column for caste, religion, income, pregnancy or mental health was seen in a table about people. "
            "This is not proof that there is none."
        )
        nothing_to_ask.append("DB-INV-004")
    if not asked_templates:
        unproven["DB-SEC-005"] = (
            "No message template with a private detail was seen in the values we read."
            if max_values
            else "Values are not read in this mode, so message templates were not looked at."
        )
        nothing_to_ask.append("DB-SEC-005")
    if "DB-SEC-006" not in {s["rule_id"] for s in signals}:
        unproven["DB-SEC-006"] = (
            "No table with personal data is open to every account."
            if readers
            else "This account may not see who can read the tables."
        )
        nothing_to_ask.append("DB-SEC-006")
    if part or refused:  # these rows can hold anything: nothing passes or "does not apply". What failed stays failed
        asked = {"DB-SEC-004": test_copy, "DB-RET-002": bool(policy.get("retention_days"))}
        asked["DB-CON-001"] = "DB-CON-001" not in skipped
        for rid in access.ABOUT_ROWS:
            if max_values and rid not in fired and asked.get(rid, True):
                unproven[rid] = access.not_whole(part, refused)
                skipped.discard(rid)
                inapplicable.discard(rid)
                inapplicable_reasons.pop(rid, None)
    if left_out:  # a person chose what to read: no sentence may speak about the whole database
        only_these = chosen.words(left_out)
        for rid in inapplicable - {"DB-SEC-004"}:
            unproven[rid] = inapplicable_reasons.pop(rid)
            skipped.discard(rid)
        inapplicable &= {"DB-SEC-004"}
        executed = {rid: f"{said}. {only_these}" for rid, said in executed.items()}
        unproven = {rid: f"{said.rstrip('.')}. {only_these}" for rid, said in unproven.items()}
    executed = {rid: said for rid, said in executed.items() if rid not in fired and rid not in unproven}
    # what this scan can say about each table later: a gap closes only when its place was read again (record.py)
    not_read = [k for k in tables if k not in cols or k in cut_short]
    not_read += [k for k, (_, err) in sampled.items() if err not in (None, "metadata")] + list(over_limit) + unlisted
    looked = {
        "all": dialects.lists_every_table(source.name if source else backend),
        "unread": sorted({*full(not_read), *left_out}),
        "empty": full(k for k, n in rows_read.items() if not n),
        "part": part,
        "refused": refused,
    }
    if only_tables:
        # {check: the tables that it did not see completely}. A gap in the other tables can close (record.py)
        never = {*not_read, *ruled}
        looked["held"] = {rid: sorted({*full({*at, *never}), *left_out}) for rid, at in by_table.items()}
    looked["sampled"] = full(k for k, how in methods.items() if how != "all")
    if proven:
        looked["proof"] = {full([k])[0]: v for k, v in proven.items()}
    signals = explain(signals, label, inv_tables, meta)
    if locate and max_values and not stop.is_set():  # the caller decides which scans: see locate above
        progress("Listing rows to fix")
        items = _rows_to_fix(signals, inv_tables, tables, (aggregates or {}).get("withdrawal", []), q)

        def is_personal(name, value):
            if clf.classify(name) not in (None, "", "ISSUED_ID"):
                return True
            return any(
                ok and column_supports(name, c, value, raw)
                for c, raw, _s, _e, _n, ok in detect_all(value, context_words(name))
            )

        try:
            left = t0 + budget_s - time.monotonic()
            locate(rowlocators.collect(eng, backend, q, items, keys, is_personal, stop, left))
        except Exception as e:
            if aggregates is not None:  # a missing list never makes the scan partial
                aggregates["errors"].append(f"Rows to fix could not be listed: {type(e).__name__}")
        finally:
            eng.dispose()
    return {
        "executed": executed,
        "unproven": unproven,
        "nothing_to_ask": nothing_to_ask,
        "signals": signals,
        "errors": errors,
        "skipped": skipped,
        "inapplicable": inapplicable,
        "inapplicable_reasons": inapplicable_reasons,
        "inventory": {
            "label": label,
            "backend": source.name if source else backend,
            "tables": inv_tables,
            "types": {t["key"]: t["name"] for t in custom},  # names of your own types, for the report
            "personal_data_found": personal_data_found(signals, inv_tables, meta),
            # every column of every table, with a state and a reason (file 16, C1); names only, never a value
            "columns": accounted["columns"],
            "unknown": accounted["unknown"],
            "questions": accounted["questions"],
            "totals": accounted["totals"],
            "structure": structure.describe(known[2], declared_links, matched, keys, accounted["tables"]),
            "looked": looked,
            **({"chosen": {"left": left_out, "new": chosen.new(policy["tables"], left_out)}} if left_out else {}),
            **({"row_rules_unseen": access.UNSURE} if rules_unseen else {}),
            **({"views": sorted(view_lists, key=lambda v: v["name"])} if view_lists else {}),
            **({"not_listed": beyond} if (beyond := _not_listed(views, unlisted)) else {}),
        },
        "stats": {
            "mode_values_per_column": max_values,
            "sampling": "metadata only" if not max_values else "bounded sample",
            "sampling_methods": {
                label: n for m, label in sampling.METHODS.items() if (n := sum(1 for x in methods.values() if x == m))
            },
            # what was looked at, for the coverage box: "nothing found" is not "not looked at"
            "columns_total": sum(len(cl) for cl in cols.values()),
            "columns_read": sum(1 for f, _ in sampled.values() for d in (f or {}).values() if d["sampled"]),
            "columns_unread": sum(is_credential(c, clf.classify(c, t)) for (_, t), cl in cols.items() for c, _ in cl),
            "free_text_columns": sum(d["free_text"] for f, _ in sampled.values() for d in (f or {}).values()),
            "json_columns": sum(d["is_json"] for f, _ in sampled.values() for d in (f or {}).values()),
            "linked_columns": sum(1 for t in inv_tables for c in t["columns"] if c.get("related")),
            "tables_skipped": skipped_tables,
            "binary_columns": len(files),
            "file_columns": sum(1 for k in files.values() if k),
            "cells_limit": max_cells,
            "every_row": row_search,
            "value_links": matched["stats"],
            "rows_for_each_column": share if max_values else 0,
            "cells_capped": cells["capped"],
            "tables_unsampled": sum(1 for _, err in sampled.values() if err == "cells"),
            "scope_hash": digest(
                [
                    "tiers-v2",
                    [[t["key"], t.get("pattern"), t.get("words")] for t in custom],
                    sorted(tiers.items()),
                    test_copy,
                    row_cap,
                    max_values,
                    max_cells,
                    sorted((s or "", t, cols.get((s, t), [])) for s, t in tables),
                ]
            ),
            "values_sampled": sum(counts.values()),
            "tables_scanned": len(tables),
            "tables_with_personal_data": len(inv_tables),
            "personal_data_columns": pii_cols,
            "seconds": elapsed,
            "complete": not errors,
            "consent_links": [
                {
                    "consent": l["consent"][1],
                    "processing": l["processing"][1],
                    "configured": l["configured"],
                    "rows_after_withdrawal": l["count"],
                }
                for l in (aggregates or {}).get("withdrawal", [])
            ],
            "aggregate_notes": (aggregates or {}).get("errors", []),
        },
    }


UNDER_A_YEAR = "These rows are older than your own limit of {} days, but younger than one year. Rule 8(3) may ask you to keep them."
OF_ONE_USE = "These rows are older than the limit of one use of this data, but not of another."
FOR_A_LAW = "These rows are older than your own limit. Only a law still keeps them, and for its own purpose only."
ON_HOLD = "A legal hold keeps this data: {}."
WHY = {
    "DB-SEC-001": "Values that look like a valid {what} are stored readable, so anyone who can read the table can read them.",
    "DB-SEC-002": "The column name suggests {what} and nothing shows it is encrypted or masked, so a person must confirm.",
    "DB-SEC-003": "A log-like table holds readable personal identifiers, and logs are copied and kept widely.",
    "DB-SEC-004": "Test and development copies are seen by more people and protected less, so {what} should be masked there.",
    "DB-RET-001": "The table has no readable date, so nobody can tell when its personal data must be erased.",
    "DB-RET-002": "These rows are older than the retention period declared for this data.",
    "DB-CHD-001": "The scan found no parent's or guardian's yes for these children.",
    "DB-CON-001": "These rows were processed after the person withdrew consent.",
    "DB-INV-003": "This looks like {what}, but there is no format to prove it, so a person must confirm and declare it.",
    "DB-INV-001": "Listed for your data inventory; this is not a failed check.",
    "DB-INV-002": "An identifier you issue to people is personal data; listed for your data inventory.",
}


def _rows_to_fix(signals, inv_tables, tables, withdrawals, q) -> list[dict]:
    """The flagged columns whose values were read, and the rows processed after consent was withdrawn."""
    by_name = {(f"{s}.{t}" if s else t): (s, t) for s, t in tables}
    items, seen = [], set()
    for sig in signals:
        if sig["rule_id"] not in ("DB-SEC-001", "DB-SEC-003", "DB-SEC-004"):
            continue
        ev = sig.get("evidence") or {}
        for tb in inv_tables:
            for c in tb["columns"]:
                place = f"{tb['name']}.{c['name']}"
                flagged = c["values"] and c["protection"]["state"] in ("failed", "review")
                if (
                    not flagged
                    or place in seen
                    or not (place in (ev.get("where") or []) or ev.get("table") == tb["name"] and not ev.get("column"))
                ):
                    continue
                seen.add(place)
                items.append(
                    {
                        "key": by_name[tb["name"]],
                        "table": tb["name"],
                        "column": c["name"],
                        "categories": list(c["values"]),
                        "check": sig["rule_id"],
                    }
                )
    for link in withdrawals:
        if link["count"]:
            rows_of = functools.partial(
                *(db_consent.used_after_withdrawal, link, q, _fq),
                **{"types": link["types"], "backend": link["backend"], "proven": link["proven"]},
            )
            _, params = rows_of()
            s, t = link["processing"]
            items.append(
                {
                    "key": (s, t),
                    "table": f"{s}.{t}" if s else t,
                    "column": link["time"],
                    "categories": [],
                    "check": "DB-CON-001",
                    "sql": lambda select, rows_of=rows_of: rows_of(select=select)[0],
                    "params": params,
                }
            )
    return items


def explain(signals: list, label: str, inv_tables: list, meta: dict) -> list:
    """v3 (brief 2.7): each database finding says what was found, where (database and table.column), how much
    (counts only) and why it is not passed, in plain words. Never a value: only labels, names and counts."""
    by_table = {t["name"]: t for t in inv_tables}
    for t in inv_tables:  # short names too: some evidence carries the table without its schema
        by_table.setdefault(t["name"].split(".")[-1], t)

    def plain(cat):
        return (meta.get(cat) or {}).get("label") or str(cat).replace("_", " ").lower()

    for sig in signals:
        ev = sig.get("evidence") or {}
        rid, table, column = sig.get("rule_id", ""), ev.get("table") or "", ev.get("column") or ""
        tb = by_table.get(table) or {}
        cats = [c for c in ev.get("categories") or [] if c]
        cols = [
            c
            for c in tb.get("columns", [])
            if not cats or c.get("category") in cats or set(c.get("values") or {}) & set(cats)
        ]
        if column:
            where = [f"{table}.{column}"]
        elif cols:
            where = [f"{table}.{c['name']}" for c in cols[:12]]
            if cols[12:]:  # the page shows twelve; whether a gap is closed needs them all (record.py)
                ev["more_places"] = [f"{table}.{c['name']}" for c in cols[12:]]
        else:
            where = [table] if table else []
        what = ", ".join(dict.fromkeys(plain(c) for c in cats if c not in ("IDENTIFIER", "FILE"))) or (
            {"IDENTIFIER": "an identifier", "FILE": "documents or images"}.get(cats[0]) if cats else "personal data"
        )
        rows = tb.get("rows_estimate") or 0
        if ev.get("count") is not None:
            how = f"{int(ev['count']):,} row{'s' if int(ev['count']) != 1 else ''}"
        elif rid == "DB-SEC-001":
            col = next((c for c in tb.get("columns", []) if c["name"] == column), {})
            n = matched_rows(col, cats)
            how = f"{n:,} of {col.get('sampled', 0):,} sampled values matched"
            rare = [v for k, v in (col.get("values") or {}).items() if v.get("searched") and (not cats or k in cats)]
            if rare:  # too rare for the sample
                how = f"{max(v.get('exact') or v['count'] for v in rare):,} rows, found by searching every row"
                ev["how_much"] = how
            exact = [
                v["exact"] for k, v in (col.get("values") or {}).items() if v.get("exact") and (not cats or k in cats)
            ]
            if exact and not rare and tb.get("sampling") != sampling.METHODS["all"]:
                how += f"; {max(exact):,} rows in the whole table have this format"
        elif rid == "DB-INV-001":
            how = f"{len(tb.get('columns', []))} personal-data columns, about {rows:,} rows"
        else:
            how = f"about {rows:,} rows" if rows else "row count not known"
        if rows > tb.get("rows_read", rows) and rid not in ("DB-CON-001", "DB-RET-002", "DB-INV-001"):
            how += f" ({tb['rows_read']:,} of {rows:,} rows read)"
        if "CARD" in cats and rid != "DB-INV-001":  # RBI, 27 November 2026: encrypting the number is not enough
            ev["why"] = (
                "For online payments only card issuers and networks may keep the full card number. Remove it, and keep a token "
                "or the last four digits."
            )
        ev.update(
            database=label,
            what=what,
            where=where,
            how_much=how,
            why=ev.get("why") or WHY.get(rid, "This check did not pass on the evidence found.").format(what=what),
        )
    return signals


def personal_data_found(signals: list, inv_tables: list, meta: dict) -> list:
    """The "Personal data found" table (v3): type, table.column, count and the checks that used it. Counts only."""
    used: dict[str, list[str]] = {}
    for sig in signals:
        for w in (sig.get("evidence") or {}).get("where") or []:
            rid = sig.get("rule_id", "")
            if rid not in used.setdefault(w, []):
                used[w].append(rid)
    rows = []
    for t in inv_tables:
        for c in t["columns"]:
            where = f"{t['name']}.{c['name']}"
            types = [c["label"]] if c.get("label") else []
            types += [(meta.get(k) or {}).get("label") or k.replace("_", " ").lower() for k in c.get("values") or {}]
            matched = sum(v.get("count", 0) for v in (c.get("values") or {}).values())
            if c.get("sampled"):
                count = f"{matched:,} of {c['sampled']:,} sampled values matched"
                if rare := [v for v in (c.get("values") or {}).values() if v.get("searched")]:
                    count = f"{max(v.get('exact') or v['count'] for v in rare):,} rows, found by searching every row"
            else:
                count = f"about {t.get('rows_estimate') or 0:,} rows (column name only, no values sampled)"
            rows.append(
                {
                    "type": ", ".join(dict.fromkeys(x for x in types if x)) or "personal data",
                    "where": where,
                    "count": count,
                    "checks": sorted(used.get(where, [])),
                }
            )
    return rows
