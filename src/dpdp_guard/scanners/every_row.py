"""Rare values. A sample of 100 rows misses a number that is in 2% of the rows about one time in eight, and in a large
database, read more thinly, one time in two. So the database itself searches every row for the formats of ID, card, UPI and
health numbers, and gives back only the rows that match. They are judged here, in memory, and never kept.

A search of every row also meets every accident: one random 12-digit number in ten passes the Aadhaar check digit. A find
may therefore fail a check only when luck is ruled out: the numbers of the same shape in that column pass far more often
than random ones would (less than one chance in a million), or the word for it stands right before the number."""

from __future__ import annotations

import re
import time
from math import exp, lgamma, log

from ..validators import UPI_HANDLES, detect_all, luhn_ok, verhoeff_ok
from . import dialects, proof, sampling, worded

NUMBERS = ("AADHAAR", "PAN", "CARD", "UPI", "HEALTH")
WORDED = worded.OFFICIAL  # passport, voter ID, licence, bank account: only where a word names the number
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
PLAIN_LUCK, ENOUGH = 0.05, 10  # ten numbers or more, and no more of them pass than random ones do: nothing was found
BACK = 300  # matching rows that come back for one table
MANY = 3000  # and for one column, when a table has more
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


def pieces(backend: str, cats) -> tuple:
    """The same search in parts, for a database that has no regular expressions or allows only short ones."""
    if backend == "mssql":
        return (cats, worded.names())
    if backend == "oracle":
        return ({c: _short(c) for c in cats}, worded.in_short_patterns())
    return ()


def _short(cat: str) -> list[str]:
    if cat != "UPI":
        return [in_database((cat,))]
    return dialects.chunks(sorted(UPI_HANDLES), "[A-Za-z0-9._-]@", sampling._END)


def by_luck(n: int, fits: int, luck: float) -> float:
    """The chance that at least "fits" of n random numbers pass."""
    one = lambda k: (  # with logarithms: the plain numbers are too large from about a thousand on  # noqa: E731
        lgamma(n + 1) - lgamma(k + 1) - lgamma(n - k + 1) + k * log(luck) + (n - k) * log(1 - luck)
    )
    return min(1.0, sum(exp(one(k)) for k in range(fits, n + 1)))


def can_hold(coltype: str, backend: str) -> bool:
    """False for a column type that is too small for any of these numbers."""
    ty = (coltype or "").upper()
    if any(w in ty for w in ("BOOL", "DATE", "TIME", "REAL", "FLOAT", "DOUBLE", "SMALLINT", "TINYINT", "MEDIUMINT")):
        return False
    if re.match(r"(INT|INTEGER|SERIAL)\b", ty):
        return backend == "sqlite"  # up to 10 digits, except in SQLite, which says INTEGER for every size
    size = re.search(r"CHAR\((\d+)\)", ty)
    return not size or int(size[1]) >= SHORTEST


def judge_worded(values: list[str]) -> dict:
    """{type: what the rows say}: numbers that a word names. Two different ones are proof; a single one may be the
    organisation's own."""
    found: dict[str, dict] = {}
    for v in values:
        seen = {(k, re.sub(r"[\s/.-]", "", x).casefold()) for k, x, _, _ in worded.find(v) if k in WORDED}
        for k, bare in seen:
            found.setdefault(k, {"rows": 0, "values": set()})["values"].add(bare)
        for k in {k for k, _ in seen}:
            found[k]["rows"] += 1
    return {
        k: {
            "rows": f["rows"],
            "different": len(f["values"]),
            "same": len(f["values"]),
            "sure": len(f["values"]) > 1,
            "inside": f["rows"],
            "named": True,
        }
        for k, f in found.items()
    }


def _may_pass(cat: str, value: str) -> bool:
    """False when the check digit of this value is wrong. Everything else needs the full test."""
    check = {"AADHAAR": verhoeff_ok, "CARD": luhn_ok}.get(cat)
    return not check or check(re.sub(r"\D", "", value))


def judge(values: list[str], cat: str, context: list[str], column: str = "") -> dict | None:
    """What the matching rows say about one type: {"rows", "different", "sure", "inside", "doubt"}, or None. A word that
    names the type right before a number makes it certain, and the name of the column helps to read a bare number."""
    shape = re.compile(sampling._START + "(?P<v>" + SHAPES[cat] + ")" + sampling._END)
    same, good, named, rows, inside = set(), set(), set(), 0, 0
    counts: dict = {}  # {match: rows}
    received = 0
    for v in values:
        shaped = list(shape.finditer(v))
        same |= {re.sub(r"[\s-]", "", m["v"]).casefold() for m in shaped}
        if not any(_may_pass(cat, m["v"]) for m in shaped):
            continue  # nine of ten random numbers end here: the full test takes a hundred times longer
        accepted, company = set(), set()
        for kind, raw, s, e, _entity, certain in detect_all(v, context):
            if kind != cat or not certain or (cat == "EMAIL" and proof.of_a_machine(raw, v, s, e, column)):
                continue
            company_or_test = proof.not_personal(cat, raw, v, s, e)
            (company if company_or_test else accepted).add(re.sub(r"[\s-]", "", raw).casefold())
        if cat == "PAN":
            good |= company  # they are PANs: this column does hold PANs, so the few of persons are no accident
        for m in shaped:
            bare = re.sub(r"[\s-]", "", m["v"]).casefold()
            if bare in accepted and (
                worded.says_phone(v, m.start("v")) if cat == "PHONE" else proof.before(cat, v, m.start("v"))
            ):
                named.add(bare)
        rows += bool(accepted)
        inside += bool(accepted) and re.sub(r"[\s-]", "", v).casefold() not in accepted
        good |= accepted
        received += cat == "PHONE" and any(worded.is_receiver(v, m.start("v")) for m in shaped)
        for a in accepted:
            counts[a] = counts.get(a, 0) + 1
    if not counts:
        return None
    persons = set(counts) if cat == "PAN" else set()  # the fourth letter of a person's PAN is P
    chance = by_luck(len(same | good), len(good), LUCK[cat])
    if persons:
        chance = min(chance, by_luck(len(same), len(persons), 1 / 26))
    # a phone number in a sentence needs a word for it (an order number has the same form); two addresses are never luck
    alone = cat != "PHONE" or (inside * 2 <= rows and proof.called_phone("", column))
    fits = len(good) / len(same | good)
    said = len(named) >= 2 and (cat not in ("AADHAAR", "CARD") or fits >= 0.5 or chance < CERTAIN)
    sure = said or (len(counts) >= 2 and (chance < CERTAIN or cat == "EMAIL") and alone)
    why = proof.doubt(cat, column, proof.in_name(cat, column) or received * 2 > rows, counts, inside * 2 > rows)
    return {
        "rows": rows,
        "different": len(counts),
        "same": len(same | good),
        "fits": fits,
        "sure": sure and not why,
        "doubt": why,
        "inside": inside,
        "named": bool(named),
        "unsaid": not sure and not alone,
        "nothing": not sure and not named and cat != "UPI" and len(same | good) >= ENOUGH and chance > PLAIN_LUCK,
    }


def search(ask, tables: list, todo: dict, elsewhere, context, seconds: float, each: float, stop, most: int, size):
    """({(table, column): {type: judge(...) | {"exact": rows or None}}}, {"tables", "left", "single"}).

    ask(table, columns, cats, seconds, most rows) -> rows, or None when the database could not finish. todo: {table:
    [columns]}; size(table) -> rows, 0 when not known; most: the largest table to search, 0 for no limit. A column with
    more matching rows than may come back was not searched to its end: it counts as left, unless something was found."""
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
        rows = ask(key, columns, cats, left, BACK)
        if rows is None:
            said["left"] += 1
            continue
        said["tables"] += 1
        full = dict.fromkeys(columns, rows)
        limit = BACK
        if len(rows) >= BACK:  # one column with many look-alikes may hide the others: one by one, and more of them
            limit = MANY
            for c in columns:
                left = min(each, end - time.monotonic())
                got = ask(key, [c], cats, left, MANY) if left > 0 and not stop.is_set() else None
                if got is None:
                    said["left"] += 1
                    break
                full[c] = got
        rx, cut = re.compile(pattern(cats)), False
        for i, c in enumerate(columns):
            cells = [
                str(r[0] if full[c] is not rows else r[i])
                for r in full[c]
                if (r[0] if full[c] is not rows else r[i]) is not None
            ]
            finds = judge_worded(cells)
            cells = [v for v in cells if rx.search(v)]
            finds |= {cat: f for cat in (cats if cells else ()) if (f := judge(cells, cat, context(key, c), c))}
            for cat, found in finds.items():
                found["exact"] = found["rows"] if len(full[c]) < limit else None
                out.setdefault((key, c), {})[cat] = found
            cut |= limit <= len(full[c]) and not any(f["sure"] for f in finds.values())
        said["left"] += cut
    return out, said
