"""Rare values. A sample of 100 rows misses a number that is in 2% of the rows about one time in eight, and in a large
database, read more thinly, one time in two. So the database itself searches every row for the formats of ID, card, UPI and
health numbers, and gives back only the rows that match. They are judged here, in memory, and never kept.

A search of every row also meets every accident: one random 12-digit number in ten passes the Aadhaar check digit. A find
may therefore fail a check only when luck is ruled out: the numbers of the same shape in that column pass far more often
than random ones would (less than one chance in a million), or the word for it stands right before the number."""

from __future__ import annotations

import re
import time
from math import comb

from ..validators import UPI_HANDLES, detect_all
from . import sampling

NUMBERS = ("AADHAAR", "PAN", "CARD", "UPI", "HEALTH")
CONTACTS = ("PHONE", "EMAIL")  # only where they may not be: logs, analytics, test copies
SHAPES = {  # looser than sampling.FORMATS: every text of the same shape comes back, so that luck can be judged
    "AADHAAR": r"[0-9]{4}[ -]?[0-9]{4}[ -]?[0-9]{4}",
    "PAN": r"[A-Z]{5}[0-9]{4}[A-Z]",
    "CARD": r"[0-9]{4}[ -]?[0-9]{4,6}[ -]?[0-9]{4,5}([ -]?[0-9]{1,7})?",
    "UPI": r"[A-Za-z0-9._-]{2,64}@(" + "|".join(sorted(UPI_HANDLES)) + ")",
    "HEALTH": sampling.FORMATS["HEALTH"],
    "PHONE": r"([+]?91[ -]?|0)?[0-9]{5}[ -]?[0-9]{5}",
    "EMAIL": sampling.FORMATS["EMAIL"],
}
LUCK = {  # how often a random text of that shape passes
    **{"AADHAAR": 0.1, "CARD": 0.1},  # one check digit
    "PAN": 10 / 26,  # the fourth letter must be one of ten
    "PHONE": 0.36,  # measured: 34 of 100 random 10-digit numbers are a valid mobile number
    **{"HEALTH": 0.5, "UPI": 0.01, "EMAIL": 0.01},
}
CERTAIN = 1e-6
BACK = 300  # matching rows that come back for one table
SHORTEST = 6  # characters: a@ybl and the like


def pattern(cats) -> str:
    return sampling._START + "(" + "|".join(SHAPES[c] for c in cats) + ")" + sampling._END


def in_database(cats) -> str:
    """The pattern that the database searches with: at least everything that pattern() finds. A part that may begin
    anywhere ("one to 64 letters, then @") makes PostgreSQL forty times slower, so an address is found from its @."""
    numbers = "|".join(SHAPES[c] for c in cats if c not in ("UPI", "EMAIL"))
    parts = [sampling._START + "(" + numbers + ")" + sampling._END] if numbers else []
    parts += ["[A-Za-z0-9._-]@(" + "|".join(sorted(UPI_HANDLES)) + ")" + sampling._END] if "UPI" in cats else []
    parts += ["[A-Za-z0-9._%+-]@[A-Za-z0-9-]+[.][A-Za-z0-9]"] if "EMAIL" in cats else []
    return "|".join(parts)


def by_luck(n: int, fits: int, luck: float) -> float:
    """The chance that at least "fits" of n random numbers pass."""
    return sum(comb(n, k) * luck**k * (1 - luck) ** (n - k) for k in range(fits, n + 1))


def can_hold(coltype: str, backend: str) -> bool:
    """False for a column type that is too small for any of these numbers."""
    ty = (coltype or "").upper()
    if any(w in ty for w in ("BOOL", "DATE", "TIME", "REAL", "FLOAT", "DOUBLE", "SMALLINT", "TINYINT", "MEDIUMINT")):
        return False
    if re.match(r"(INT|INTEGER|SERIAL)\b", ty):
        return backend == "sqlite"  # up to 10 digits, except in SQLite, which says INTEGER for every size
    size = re.search(r"CHAR\((\d+)\)", ty)
    return not size or int(size[1]) >= SHORTEST


def judge(values: list[str], cat: str, context: list[str], words) -> dict | None:
    """What the matching rows say about one type: {"rows", "different", "sure", "inside", "why"}, or None. words: the words
    that name the type when they stand right before a number."""
    shape = re.compile(sampling._START + "(?P<v>" + SHAPES[cat] + ")" + sampling._END)
    same, good, named, rows, inside, persons = set(), set(), set(), 0, 0, set()
    for v in values:
        accepted = {re.sub(r"[\s-]", "", h[1]).casefold() for h in detect_all(v, context) if h[0] == cat and h[-1]}
        for m in shape.finditer(v):
            bare = re.sub(r"[\s-]", "", m["v"]).casefold()
            same.add(bare)
            if bare in accepted and any(w in v[max(0, m.start("v") - 40) : m.start("v")].lower() for w in words):
                named.add(bare)
        rows += bool(accepted)
        inside += bool(accepted) and re.sub(r"[\s-]", "", v).casefold() not in accepted
        good |= accepted
    if not good:
        return None
    if cat == "PAN":
        persons = {g for g in good if g[3:4] == "p"}  # the fourth letter of a person's PAN
    chance = by_luck(len(same | good), len(good), LUCK[cat])
    if persons:
        chance = min(chance, by_luck(len(same), len(persons), 1 / 26))
    sure = len(named) >= 2 or (len(good) >= 2 and chance < CERTAIN)
    return {
        "rows": rows,
        "different": len(good),
        "same": len(same | good),
        "sure": sure,
        "inside": inside,
        "named": bool(named),
    }


def search(
    ask, tables: list, todo: dict, elsewhere, context, words, seconds: float, each: float, stop, most: int, size
):
    """({(table, column): {type: judge(...) | {"exact": rows or None}}}, {"tables", "left", "single"}).

    ask(table, columns, cats, seconds) -> rows, or None when the database could not finish. todo: {table: [columns]};
    size(table) -> rows, 0 when not known; most: the largest table to search, 0 for no limit."""
    end = time.monotonic() + max(0.0, seconds)
    out: dict = {}
    said = {"tables": 0, "left": 0}
    for key in tables:
        columns = todo.get(key) or []
        if not columns:
            continue
        cats = [*NUMBERS, *(CONTACTS if elsewhere(key) else ())]
        left = min(each, end - time.monotonic())
        if stop.is_set() or left <= 0 or (most and size(key) > most):
            said["left"] += 1
            continue
        rows = ask(key, columns, cats, left)
        if rows is None:
            said["left"] += 1
            continue
        said["tables"] += 1
        full = dict.fromkeys(columns, rows)
        if len(rows) >= BACK and len(columns) > 1:  # one column with many look-alikes may hide the others: one by one
            for c in columns:
                left = min(each, end - time.monotonic())
                got = ask(key, [c], cats, left) if left > 0 and not stop.is_set() else None
                if got is None:
                    said["left"] += 1
                    break
                full[c] = got
        rx = re.compile(pattern(cats))
        for i, c in enumerate(columns):
            cells = [
                str(r[0] if full[c] is not rows else r[i])
                for r in full[c]
                if (r[0] if full[c] is not rows else r[i]) is not None
            ]
            cells = [v for v in cells if rx.search(v)]
            for cat in cats if cells else ():
                found = judge(cells, cat, context(key, c), words(cat))
                if found:
                    found["exact"] = found["rows"] if len(full[c]) < BACK else None
                    out.setdefault((key, c), {})[cat] = found
    return out, said
