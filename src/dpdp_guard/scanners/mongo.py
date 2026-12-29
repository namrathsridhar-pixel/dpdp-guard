"""MongoDB, read so that every check works on it as on a database with tables: a collection is a table, a document a row,
a field a column. A field inside another is written "contact > email".

1. The structure: the server lists the names and types of the fields, never a value. A sign-in secret (password, one-time
   code, token) is left out from here on: no request mentions it.
2. A copy in memory, never on disk: the whole collection up to WHOLE documents, a random sample of a larger one.
3. What a sample cannot answer for a large collection is asked on the server itself: the search of every document, the
   exact counts and the age of the documents.

Only find, aggregate, count and list commands are sent: nothing that could change a document."""

from __future__ import annotations

import json
import re
import sqlite3
import time
import unicodedata
import uuid
from datetime import datetime
from urllib.parse import unquote, urlsplit

from . import every_row, sampling, worded

WHOLE = 100_000  # documents of one collection that are copied in full, so that every number is exact
WHOLE_BYTES = 60_000_000  # the same, by size
PART = 20_000  # documents of a larger collection
ALL_BYTES = 400_000_000  # for all collections together: the copy lives in memory
CELL = 65_537  # one character more than is searched, so that a longer text is reported as read in part
DEEP = 4  # objects inside objects that become columns; deeper ones are read as one JSON text
KEYS = 100  # more different keys than this: the keys are data (one for each person), not names
COLUMNS = 500
BETWEEN = " > "
TYPES = {
    "string": "TEXT",
    "int": "INTEGER",
    "long": "INTEGER",
    "double": "NUMERIC",
    "decimal": "NUMERIC",
    "bool": "BOOLEAN",
    "date": "DATETIME",
    "timestamp": "DATETIME",
    "objectId": "OBJECTID CHAR(24)",
    "binData": "BLOB",
    "array": "JSON",
    "object": "JSON",
}
NUMBERS = {"int", "long", "double", "decimal"}
SIZES = {  # sampling.FORMATS for a field that holds numbers, not text
    "AADHAAR": [(2 * 10**11, 10**12)],
    "CARD": [(3 * 10**n, 7 * 10**n) for n in range(11, 19)],
    "HEALTH": [(10**13, 10**14)],
    "PHONE": [(6 * 10**9, 10**10), (916 * 10**9, 92 * 10**10)],
    "BANK": [(10**8, 10**18)],
}
SOME = r"[0-9]([ ./-]?[0-9]){3}|@"  # every format has four digits or an @: this quick test comes first


def is_address(url: str) -> bool:
    return (url or "").startswith(("mongodb://", "mongodb+srv://"))


def _is_name(key: str) -> bool:
    """A field name in any script, not a value used as a key such as a phone number or an email address."""
    kinds = [unicodedata.category(c)[0] for c in key]  # letters, marks (the vowel signs of Indian scripts), numbers
    ok = all(k in "LMN" or c in "_- " for k, c in zip(kinds, key, strict=True))
    return ok and "L" in kinds and len(key) <= 64 and not re.search(r"\d{6}", key)


def _is_secret(path: str) -> bool:
    from .database import is_credential

    return is_credential(path.rpartition(".")[2], None) or is_credential(path.replace(".", "_"), None)


def client(url: str, seconds: float = 30, how: dict | None = None):
    """A connection that is encrypted when the server can. The certificate is checked in MongoDB's own cloud, and when it is
    asked for (how: line.py); elsewhere it is usually one that the server made for itself. The account may live in this
    database or in "admin"."""
    from pymongo import ReadPreference

    from . import line

    given, cloud = urlsplit(url).query, url.startswith("mongodb+srv://")
    common = {
        "read_preference": ReadPreference.SECONDARY_PREFERRED,  # where there is a copy, the main server is left in peace
        "socketTimeoutMS": int(seconds * 1000),
        "connectTimeoutMS": 8000,
        "appname": "dpdp-guard",
        "uuidRepresentation": "standard",
        "datetime_conversion": "DATETIME_AUTO",
        "retryWrites": False,
    }
    lines = (
        [{}] if cloud or "tls" in given or "ssl" in given else [{"tls": True, "tlsAllowInvalidCertificates": True}, {}]
    )
    mode = (how or {}).get("mode", "auto")
    if mode == "required" and not cloud:
        lines = lines[:1]
    with line.as_file((how or {}).get("ca") or "") as trusted:
        if cloud or mode == "checked":
            lines = [{"tls": True, "tlsCAFile": trusted}]
        return _first_that_opens(url, lines, common, given, cloud)


def _first_that_opens(url, lines, common, given, cloud):
    from pymongo import MongoClient
    from pymongo.errors import ConfigurationError, OperationFailure, PyMongoError

    if not cloud and "," not in urlsplit(url).netloc and "directConnection" not in given:
        common["directConnection"] = True  # only the host that was allowed, not the others that it names
    homes = [{}] if "authSource" in given or "@" not in url else [{}, {"authSource": "admin"}]
    last: Exception = ConfigurationError("no address")
    refused = None
    for n, one in enumerate(lines):
        for home in homes:
            wait = 3000 if n + 1 < len(lines) else 10_000
            c = MongoClient(url, serverSelectionTimeoutMS=wait, **common, **one, **home)
            try:
                c[database_of(url)].command("listCollections", nameOnly=True)
                return c
            except OperationFailure as e:  # the server answered: it refuses this account
                c.close()
                last = refused = e
            except PyMongoError as e:  # no encryption there, or no server at all
                c.close()
                last = e
                break
        if refused:
            raise refused
    raise last


def database_of(url: str) -> str:
    name = unquote(urlsplit(url).path.strip("/"))
    if not name:
        raise ValueError("Name the database at the end of the address: mongodb://user:password@host:27017/database")
    return name


def may_write(url: str, how: dict | None = None) -> bool:
    """Can this account change data? True as well when the server asks nobody to sign in."""
    c = client(url, how=how)
    try:
        auth = c[database_of(url)].command("connectionStatus", showPrivileges=True)["authInfo"]
        if not auth["authenticatedUsers"]:
            return True
        here = database_of(url)
        return any(
            {"insert", "update", "remove"} & set(p["actions"])
            for p in auth.get("authenticatedUserPrivileges", [])
            if p["resource"].get("db") in ("", here) or p["resource"].get("anyResource")
        )
    finally:
        c.close()


class Field:
    """One column: where it is in a document, and what is inside it when it is a list."""

    def __init__(self, path: str, types: dict, inside=None):
        self.path, self.types = path, set(types) - {"null", "undefined"}
        self.many = sum(t["n"] for k, t in types.items() if k not in ("null", "undefined"))
        self.longest = max((t["most"] for t in types.values()), default=0)
        self.bytes = sum(t["all"] for t in types.values())
        self.inside: list[tuple[str, set]] = inside if inside is not None else [(path, self.types)]

    @property
    def sql_type(self) -> str:
        kinds = {TYPES.get(t, "TEXT") for t in self.types}
        if self.types == {"binData"} and self.longest == 29 and self.bytes == 29 * self.many:
            return "UUID"  # sixteen bytes each
        if "JSON" in kinds:
            return "JSON"
        if kinds == {"INTEGER", "NUMERIC"}:
            return "NUMERIC"
        return kinds.pop() if len(kinds) == 1 else "TEXT" if kinds else "NULL"


class Table:
    def __init__(self, name: str, count: int):
        self.name, self.count = name, count
        self.fields: dict[str, Field] = {}
        self.whole = True  # every document is in the copy
        self.read = False
        self.seen: set = set()


def cell(v):
    """A value as the copy keeps it."""
    if v is None or isinstance(v, int | float):
        return int(v) if isinstance(v, bool) else v
    if isinstance(v, str):
        return v[:CELL]
    if isinstance(v, bytes):
        return bytes(v[:64])
    if isinstance(v, datetime):
        return v.isoformat(" ", "seconds")[:19]
    if isinstance(v, dict | list):
        return json.dumps(_without_secrets(v), default=lambda x: str(cell(x)), ensure_ascii=False)[: CELL * 4]
    return str(v)[:CELL]


def _without_secrets(v):
    if isinstance(v, dict):
        return {k: _without_secrets(x) for k, x in v.items() if not _is_secret(str(k))}
    return [_without_secrets(x) for x in v] if isinstance(v, list) else v


def _at(doc, path: str):
    for part in path.split("."):
        doc = doc.get(part) if isinstance(doc, dict) else None
    return doc


class Source:
    """The copy, and the server behind it."""

    name = "mongodb"

    def __init__(
        self,
        url: str,
        progress,
        stop,
        seconds: float,
        values: bool = True,
        only: str = "",
        most: int = 200,
        how: dict | None = None,
        leaves_out=lambda name: False,
    ):
        from sqlalchemy import create_engine, event

        self.client = client(url, how=how)
        self.leaves_out, self.left_out = leaves_out, []
        self.db = self.client[database_of(url)]
        self.stop, self.end = stop, time.monotonic() + seconds
        self.tables: dict[str, Table] = {}
        self.views: list[str] = []
        self.errors: list[str] = []
        self.beyond: list[str] = []
        address = f"file:dpdp-{uuid.uuid4().hex}?mode=memory&cache=shared"
        self.keep = sqlite3.connect(address, uri=True, check_same_thread=False)
        self.keep.execute("PRAGMA temp_store = MEMORY")
        self.engine = create_engine(
            "sqlite://", creator=lambda: sqlite3.connect(address, uri=True, check_same_thread=False), pool_size=2
        )

        @event.listens_for(self.engine, "connect")
        def _in_memory(raw, _):
            raw.execute("PRAGMA temp_store = MEMORY")  # a large sort must not write values to a file either
            raw.execute("PRAGMA query_only = 1")

        try:
            self._read(progress, values, only, most)
        except BaseException:
            self.close()
            raise

    def close(self):
        self.engine.dispose()
        self.keep.close()
        self.client.close()

    # ------------------------------------------------------------ the structure
    def _read(self, progress, values, only, most):
        from .database import _about_people

        names = []
        for c in self.db.list_collections():
            if c["name"].startswith("system."):
                continue
            (self.views if c.get("type") == "view" else names).append(c["name"])
        if only:
            names, self.views = [n for n in names if n == only], []
        self.left_out = sorted(n for n in names if self.leaves_out(n))
        names = [n for n in names if not self.leaves_out(n)]
        names.sort(key=lambda n: (not _about_people(n), n))
        names, self.beyond = names[:most], names[most:]
        used: set = set()
        for name in names:
            shown = _free(name, used)
            t = self.tables[shown] = Table(name, 0)
            if self._late():
                self.errors.append(f"The time ran out before {name} was read")
                continue
            progress(f"Reading the structure of {name}")
            try:
                t.count = self.db[name].estimated_document_count(maxTimeMS=5000)
                self._structure(t)
            except Exception as e:
                self.errors.append(f"Could not read the structure of {name}: {type(e).__name__}")
        self._create()
        spent = 0
        for shown, t in self.tables.items() if values else ():
            if self._late() or not t.fields:
                t.whole = t.read = not t.fields and not t.count
                continue
            progress(f"Copying {t.name} into memory")
            try:
                spent += self._copy(shown, t, ALL_BYTES - spent)
                t.read = True
            except Exception as e:
                t.whole = False
                self.errors.append(f"Could not read {t.name}: {type(e).__name__}")

    def _late(self) -> bool:
        return self.stop.is_set() or time.monotonic() > self.end

    def _ms(self, most: float = 30) -> int:
        return max(1, int(min(most, self.end - time.monotonic()) * 1000))

    def _level(self, t: Table, path: str, lists: tuple, many: int) -> dict:
        """{key: {type: {"n", "most", "all"}}} of the objects at a path; {"": ...} is what a list holds beside objects."""
        first: list[dict] = [{"$match": {path: {"$exists": True}}}] if path else []
        if many > WHOLE and path:
            first.append({"$match": {"$expr": {"$lt": [{"$rand": {}}, PART / many]}}})
        first += [{"$unwind": f"${x}"} for x in lists]
        at = f"${path}" if path else "$$ROOT"
        pairs = {"$cond": [{"$eq": [{"$type": at}, "object"]}, {"$objectToArray": at}, [{"k": "", "v": at}]]}
        size = {"$bsonSize": {"a": "$p.v"}}
        steps = [
            {"$project": {"_id": 0, "p": pairs}},
            {"$unwind": "$p"},
            {
                "$group": {
                    "_id": {"k": "$p.k", "t": {"$type": "$p.v"}},
                    "n": {"$sum": 1},
                    "most": {"$max": size},
                    "all": {"$sum": size},
                }
            },
            {"$limit": 5000},
        ]
        try:
            rows = list(self.db[t.name].aggregate([*first, *steps], maxTimeMS=self._ms(20), allowDiskUse=False))
        except Exception:
            if path:
                raise
            some = [{"$sample": {"size": 2000}}]  # too large to list in time: the names that a sample shows
            rows = list(self.db[t.name].aggregate([*some, *steps], maxTimeMS=self._ms(20), allowDiskUse=False))
            self.errors.append(f"The field names of {t.name} come from a sample: a rare field may be missing")
        out: dict = {}
        for r in rows:
            out.setdefault(r["_id"]["k"], {})[r["_id"]["t"]] = r
        return out

    def _structure(self, t: Table):
        odd = 0
        todo = [("", (), self._level(t, "", (), t.count), 1)]
        while todo:
            path, _, keys, deep = todo.pop(0)
            for key, types in sorted(keys.items(), key=lambda x: -sum(v["n"] for v in x[1].values())):
                at = f"{path}.{key}" if path else key
                if not _is_name(key):
                    odd += 1
                    continue
                real = set(types) - {"null", "undefined"}
                inner = None
                if not _is_secret(at):
                    many = sum(v["n"] for k, v in types.items() if k == "object")
                    if real == {"object"} and deep < DEEP and not self._late():
                        below = self._level(t, at, (), many)
                        below.pop("", None)
                        if below and len(below) <= KEYS and all(map(_is_name, below)):
                            todo.append((at, (), below, deep + 1))
                            continue
                    elif "array" in real:
                        inner = self._inside(t, at, (at,), sum(v["n"] for v in types.values()), deep)
                if len(t.fields) < COLUMNS:
                    t.fields[_free(at.replace(".", BETWEEN), {f.lower() for f in t.fields})] = Field(at, types, inner)
                else:
                    odd += 1
        if odd:
            self.errors.append(f"{odd} fields of {t.name} were not read: their names are not usual field names")

    def _inside(self, t: Table, path: str, lists: tuple, many: int, deep: int) -> list | None:
        """The places inside a list, without the secrets; None when they are not known."""
        if self._late() or deep >= DEEP:
            return [(path, set())]
        keys = self._level(t, path, lists, many)
        out = [(path, set(keys.pop("")))] if "" in keys else []
        if len(keys) > KEYS or not all(map(_is_name, keys)):
            return [(path, set())]
        for key, types in keys.items():
            at = f"{path}.{key}"
            if _is_secret(at):
                continue
            if "array" in types:
                out += self._inside(t, at, (*lists, at), sum(v["n"] for v in types.values()), deep + 1) or []
            else:
                out.append((at, set(types)))
        return out

    # ------------------------------------------------------------ the copy
    def _create(self):
        for shown, t in self.tables.items():
            cols = ", ".join(f"{_q(c)} {f.sql_type}" for c, f in t.fields.items()) or '"(no fields)" NULL'
            self.keep.execute(f"CREATE TABLE {_q(shown)} ({cols})")
        self.keep.commit()

    def _wanted(self, t: Table, columns=None) -> dict:
        """The projection: the fields to read by name. What is not named is not sent."""
        out: dict = {}
        for c, f in t.fields.items():
            if (columns is not None and c not in columns) or _is_secret(f.path) or f.types == {"binData"}:
                continue
            if f.longest > CELL and f.types == {"string"}:
                out[f.path] = {"$substrCP": [{"$ifNull": [f"${f.path}", ""]}, 0, CELL]}
                continue
            for path, _ in f.inside:
                out[path] = 1
        paths = set(out)  # a list that holds both texts and objects is asked for once, as a whole
        out = {p: v for p, v in out.items() if not any(p.startswith(o + ".") for o in paths)}
        return {"_id": 1} | out

    def _rows(self, t: Table, docs):
        for d in docs:
            yield tuple(cell(_at(d, f.path)) for f in t.fields.values())

    def _add(self, shown: str, t: Table, docs) -> int:
        n, marks = 0, ", ".join("?" * len(t.fields))
        batch: list = []
        sql = f"INSERT INTO {_q(shown)} VALUES ({marks})"
        for d in docs:
            if not t.whole:  # a rare field can bring a document that the sample has already
                key = str(d.get("_id"))
                if key in t.seen:
                    continue
                t.seen.add(key)
            batch.append(d)
            n += 1
            if len(batch) >= 1000:
                self.keep.executemany(sql, self._rows(t, batch))
                batch = []
                if self._late():
                    raise TimeoutError
        self.keep.executemany(sql, self._rows(t, batch))
        self.keep.commit()
        return n

    def _copy(self, shown: str, t: Table, room: int) -> int:
        coll = self.db[t.name]
        bytes_ = sum(min(f.bytes, f.many * CELL) for f in t.fields.values() if "binData" not in f.types)
        t.whole = t.count <= WHOLE and bytes_ <= min(WHOLE_BYTES, room)
        size = max(1, bytes_ // max(1, t.count))  # bytes of one document
        part = t.count if t.whole else max(200, min(PART, min(WHOLE_BYTES, room) // size))
        first: list[dict] = []
        if not t.whole:
            few = part < t.count / 20  # the server jumps to random places; above that it would sort everything
            first = (
                [{"$sample": {"size": part}}]
                if few
                else [{"$match": {"$expr": {"$lt": [{"$rand": {}}, part / t.count]}}}]
            )
        want = {"$project": self._wanted(t)}
        n = self._add(
            shown, t, coll.aggregate([*first, want], maxTimeMS=self._ms(60), batchSize=1000, allowDiskUse=False)
        )
        if t.whole:
            t.count = n
        else:
            rare = [f for f in t.fields.values() if f.many * part / max(1, t.count) < 5]
            for f in rare[:50]:
                if self._late():
                    break
                docs = coll.aggregate(
                    [{"$match": {f.path: {"$exists": True}}}, {"$limit": 100}, want], maxTimeMS=self._ms(10)
                )
                self._add(shown, t, docs)
        for c, f in t.fields.items():
            if f.types == {"binData"}:  # stored files: the first bytes of a few
                docs = coll.find({f.path: {"$exists": True}}, {f.path: 1, "_id": 0}).limit(20).max_time_ms(self._ms(10))
                self.keep.executemany(
                    f"UPDATE {_q(shown)} SET {_q(c)} = ? WHERE rowid = ?",
                    [(cell(_at(d, f.path)), i + 1) for i, d in enumerate(docs)],
                )
        self.keep.commit()
        return n * size

    # ------------------------------------------------------------ asked on the server, for a large collection
    def is_part(self, table: str) -> bool:
        return table in self.tables and not self.tables[table].whole

    def _fits(self, f: Field, patterns: list[str], cats) -> list[dict]:
        """The documents in which this field matches every pattern (a text) or has the size of one of these types (a
        number: turning each into text first would take thirty times longer)."""
        out: list[dict] = []
        sizes = [r for c in cats for r in SIZES.get(c, ())]
        for path, types in f.inside:
            if sizes and (not types or types & NUMBERS):
                out += [{path: {"$gte": low, "$lt": high}} for low, high in sizes]
            if not types or types - NUMBERS - {"date", "bool", "objectId", "null", "timestamp"}:
                out.append({"$and": [{path: {"$regex": p}} for p in patterns]})
        return out

    def search(self, table: str, columns: list[str], cats, rows: int, seconds: float) -> list | None:
        """As sampling.search, on every document; None when the server could not finish in time."""
        t = self.tables[table]
        fields = [t.fields[c] for c in columns]
        tests = [x for f in fields for x in self._fits(f, [SOME, every_row.in_database(cats)], cats)]
        tests += [x for f in fields for x in self._fits(f, list(worded.in_database()), ())]
        if not tests:
            return []
        try:
            docs = list(
                self.db[t.name].aggregate(
                    [{"$match": {"$or": tests}}, {"$limit": rows}, {"$project": self._wanted(t)}],
                    maxTimeMS=max(1, int(seconds * 1000)),
                )
            )
        except Exception:
            return None
        self._add(table, t, docs)  # so that the rows to fix can be named
        return [tuple(cell(_at(d, f.path)) for f in fields) for d in docs]

    def count(self, table: str, column: str, category: str, seconds: float) -> int | None:
        """As sampling.exact_count, on every document."""
        t, rx = self.tables[table], sampling.pattern(category)
        if not rx or seconds <= 0:
            return None
        try:
            tests = self._fits(t.fields[column], [rx], [category])
            return self.db[t.name].count_documents({"$or": tests}, maxTimeMS=int(seconds * 1000)) if tests else None
        except Exception:
            return None

    def older(self, table: str, column: str, cut, seconds: float = 20) -> tuple[int, int] | None:
        """(documents dated before a day, documents without a date), or None when the field does not hold dates."""
        t = self.tables[table]
        f = t.fields.get(column)
        if not f or f.types != {"date"}:
            return None
        ms, coll = int(seconds * 1000), self.db[t.name]
        n = coll.count_documents({f.path: {"$lt": datetime(cut.year, cut.month, cut.day)}}, maxTimeMS=ms)
        return n, coll.count_documents({f.path: {"$not": {"$type": "date"}}}, maxTimeMS=ms)


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _free(name: str, used: set) -> str:
    """A name that the copy can hold beside the others: there, Email and email are the same."""
    out, n = name, 2
    while out.lower() in used or out.lower().startswith("sqlite_"):
        out, n = f"{name} ({n})", n + 1
    used.add(out.lower())
    return out
