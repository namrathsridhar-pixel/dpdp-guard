"""Links that no key and no name shows: the values of a column are the key of a table about people (file 16, stage C2).

    fld_t9.f1 holds "K7Q2M9XLA", and that is a customer's loyalty code: a row of fld_t9 is about a customer.

The database compares and answers with counts only; no value is read for this or sent back to it. A match must be too good
for chance: at least five different values, 95% of them found, each belonging to one row there. Small numbers, and numbers
without gaps, are found in any numbered table, so they prove nothing: when the names agree too, they become a hint in the
question about the table. A link found here lists columns. It can never fail a check."""

from __future__ import annotations

import re
import time
from functools import lru_cache

from . import dialects, linkage
from .db_secrets import is_secret

ENOUGH, SHARE = 5, 0.95  # different values, and how many of them must be found
SMALL = 100_000  # numbers up to five digits
CHANCE = 0.1  # at most one number in ten of a key's range may be taken, or a match can be chance
ROWS, VALUES = 2000, 200  # how much of a column is compared
MOST, SECONDS = 20_000, 60  # comparisons in one scan, and the time for all of them
LONGEST = 64  # a longer text is not a key


def kind_of(coltype: str) -> str:
    """number, text, uuid, or "" for a type that is no key."""
    ty = (coltype or "").upper()
    if "UUID" in ty or "UNIQUEIDENTIFIER" in ty:
        return "uuid"
    if re.match(r"(BIG|SMALL|MEDIUM|TINY)?(INT|SERIAL)", ty):
        return "number"
    return "text" if re.match(r"(N?VAR)?CHAR|N?CHAR|TEXT|STRING|CITEXT", ty) else ""


@lru_cache(maxsize=200_000)
def names_agree(column: str, table: str, key: str) -> bool:
    """cust_ref and customers: a word of the column is the start of a word of the table or of its key."""
    noise = linkage._KEY_WORDS | linkage._TABLE_NOISE | {"id", "uuid", "fk", "pk"}
    mine = [w for w in linkage._words(column.lower()) if w not in noise and len(w) >= 3]
    theirs = [w for x in (table, key) for w in linkage._words(x.lower()) if w not in noise and len(w) >= 3]
    return any(a.startswith(b[: max(3, len(a))]) or b.startswith(a) for a in mine for b in theirs)


def common_start(values: list) -> str:
    """The letters that all values begin with ("SHG" of SHG204311). Used while the scan runs and never kept."""
    texts = {str(v).strip() for v in values if v is not None and str(v).strip()}
    if len(texts) < ENOUGH:
        return ""
    low, high = min(texts), max(texts)
    return low[: next((i for i, (x, y) in enumerate(zip(low, high, strict=False)) if x != y), min(len(low), len(high)))]


def _could_match(one: dict, other: dict) -> bool:
    """False when the lengths, the shapes or the first letters of the values already rule a match out."""
    begin, start = one.get("start") or "", other.get("start") or ""
    if not (begin.startswith(start) or start.startswith(begin)):
        return False
    mine, theirs = one.get("profile") or {}, other.get("profile") or {}
    a, b = mine.get("length"), theirs.get("length")
    if a and b and (a[1] < b[0] or b[1] < a[0]):
        return False
    x, y = mine.get("shape"), theirs.get("shape")
    return not (x and y and "mixed" not in (x, y) and x != y)


def _sample(q, fq, child, column, backend: str = "") -> str:
    c = q(column)
    some = dialects.limit(backend, f"SELECT {c} AS x FROM {fq(q, child)} WHERE {c} IS NOT NULL", ROWS)
    return f"({dialects.limit(backend, f'SELECT DISTINCT x FROM ({some}) few', VALUES)})"


def compare(run, q, fq, child, column, parent, key, number: bool, backend: str = "") -> tuple[str, int, int]:
    """("link" | "possible" | "", different values, found). run: executes a statement and returns its first row."""
    some, k, table = _sample(q, fq, child, column, backend), f"p.{q(key)}", fq(q, parent)
    small = f", SUM(CASE WHEN {k} < {SMALL} THEN 1 ELSE 0 END)" if number else ", 0"
    n, hit, rows, low = run(
        f"SELECT COUNT(DISTINCT s.x), COUNT(DISTINCT {k}), COUNT({k}){small} FROM {some} s LEFT JOIN {table} p ON {k} = s.x"
    )
    n, hit = int(n or 0), int(hit or 0)
    if n < ENOUGH or hit < SHARE * n or int(rows or 0) > hit:  # too few, too different, or a value with several rows
        return "", n, hit
    if number and (int(low or 0) or _dense(run, q, table, key, some)):
        return "possible", n, hit
    return "link", n, hit


def _dense(run, q, table, key, some) -> bool:
    """True when so many numbers of the range are taken that any number would be found: in the whole key, or in the part
    of it where the compared values lie."""
    k = q(key)
    taken, span = run(f"SELECT COUNT({k}), MAX({k}) - MIN({k}) FROM {table}")
    if int(taken or 0) > CHANCE * (int(span or 0) + 1):
        return True
    near = f"SELECT MIN(x) AS lo, MAX(x) AS hi FROM {some} v"
    taken, span = run(
        f"SELECT COUNT(p.{k}), MAX(r.hi) - MAX(r.lo) FROM ({near}) r LEFT JOIN {table} p ON p.{k} BETWEEN r.lo AND r.hi"
    )
    return int(taken or 0) > CHANCE * (int(span or 0) + 1)


def find(
    cols: dict, keys: dict, unique, found: dict, tables: dict, run, q, fq, stop, seconds: float, backend: str = ""
) -> dict:
    """{"links": {(table, column): {...}}, "mentions": the same for tables about things, "hints": {table: words},
    "stats": {"compared", "found", "left"}}.

    unique(table) -> its columns with one row for each value. found: what the sample showed of each column that may be
    read. tables: {table: {"about": steps to a person or None, "thing", "settled": a person answered or it was not read}}."""
    end = time.monotonic() + max(0.0, min(SECONDS, seconds))
    out: dict = {"links": {}, "mentions": {}, "hints": {}, "stats": {"compared": 0, "found": 0, "left": 0}}
    steps = {k: t["about"] for k, t in tables.items() if t["about"] is not None}
    open_ = {k for k, t in tables.items() if t["about"] is None and not t["settled"]}
    fresh = [k for k in steps if steps[k] < linkage.MAX_HOPS]
    may_point: dict = {}  # {(table, kind): its columns that can hold somebody else's key}, the same for every parent
    while fresh:
        todo = []
        for parent in fresh:
            for key in unique(parent):
                if _names_a_thing(key):
                    continue  # one governor for each state: the state's code is still not a person
                kind = kind_of(dict(cols[parent]).get(key, ""))
                theirs = (found.get(parent) or {}).get(key) or {}
                for child in open_ if kind else ():
                    if (child, kind) not in may_point:
                        read = found.get(child) or {}
                        may_point[child, kind] = [
                            (c, read.get(c) or {})
                            for c, ty in cols[child]
                            if kind_of(ty) == kind and _is_key_like(c, read.get(c) or {}, kind)
                        ]
                    for column, f in may_point[child, kind]:
                        agree = names_agree(column, parent[1], key)
                        longest = ((f.get("profile") or {}).get("length") or [0, 0])[1]
                        if kind == "number" and longest <= 5 and not agree:
                            continue  # small numbers are found everywhere
                        if _could_match(f, theirs):
                            todo.append((not agree, kind == "number", steps[parent], child, column, parent, key))
        todo.sort(key=lambda x: (*x[:3], str(x[3:])))
        reached = []
        for n, (_, number, _, child, column, parent, key) in enumerate(todo):
            if child not in open_ or (child, column) in out["mentions"]:
                continue
            if out["stats"]["compared"] >= MOST or time.monotonic() > end or stop.is_set():
                out["stats"]["left"] += len({x[3:] for x in todo[n:] if x[3] in open_})
                return out
            out["stats"]["compared"] += 1
            try:
                verdict, values, hit = compare(run, q, fq, child, column, parent, key, number, backend)
            except Exception:  # not comparable, or too slow: the table keeps its question
                continue
            if verdict == "possible" and names_agree(column, parent[1], key):
                out["hints"].setdefault(
                    child, f"Its column {column} may point at {parent[1]}, but small or running numbers are no proof."
                )
            if verdict != "link":
                continue
            out["stats"]["found"] += 1
            what = {"to": parent, "key": key, "values": values, "found": hit}
            if tables[child]["thing"]:
                out["mentions"][(child, column)] = what  # a product with its last buyer is still a product
                continue
            out["links"][(child, column)] = what
            steps[child] = steps[parent] + 1
            open_.discard(child)
            if steps[child] < linkage.MAX_HOPS:
                reached.append(child)
        fresh = reached
    return out


_PLACES = {
    "region",
    "zone",
    "block",
    "village",
    "taluk",
    "tehsil",
    "mandal",
    "school",
    "clinic",
    "hospital",
    "class",
    "section",
}


def _names_a_thing(key: str) -> bool:
    """state_code, branch_id, sku: the key of a place or a product, even in a table about people."""
    words = [linkage._sing(w.lower()) for w in linkage._words(key) if w.lower() not in linkage._KEY_WORDS]
    return bool(words) and words[-1] in linkage.THING_WORDS | _PLACES


def _is_key_like(column: str, f: dict, kind: str) -> bool:
    """True for a column that can hold somebody else's key. A UUID column is not sampled, and needs no sample: its type
    says enough. Any other column that was not read is left alone, so a password is never compared."""
    facts, stats = f.get("facts") or {}, f.get("profile") or {}
    if linkage._EDITOR.search(column) or linkage.WRITE_TIME.search(column) or is_secret(column):
        return False
    if kind != "uuid" and facts.get("distinct", 0) < ENOUGH:
        return False
    return kind != "text" or 3 <= (stats.get("length") or [0, 999])[1] <= LONGEST
