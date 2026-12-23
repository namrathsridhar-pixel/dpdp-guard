"""Children in a table, and whether a parent or guardian said yes for each of them (s.9(1), Rule 10).

Only a parent's or guardian's own decision counts. A cookie consent, a guardian's name or another child's record does not,
and "no", "pending" or an empty cell is not a yes. Rows are counted; no value is kept."""

from __future__ import annotations

import re
from datetime import date

from .. import datatypes
from . import db_dates
from .repo import split_ident

ADULT = 18
YES = ("yes", "y", "true", "t", "1", "given", "granted", "approved", "accepted", "agreed", "verified", "obtained")
_PARENT = {"parent", "parents", "parental", "guardian", "guardians", "abhibhavak"}
_DECISION = {
    "consent",
    "consents",
    "consented",
    "permission",
    "approval",
    "approved",
    "authorised",
    "authorized",
    "verified",
}
_ENDED = {"withdrawn", "revoked", "refused", "denied", "declined", "expired", "requested", "sent"}
_REFERENCE = {"id", "ref", "reference", "uuid", "key", "no", "number"}
_CHILDREN = {
    *(
        "child",
        "children",
        "kid",
        "kids",
        "pupil",
        "pupils",
        "minor",
        "minors",
        "toddler",
        "toddlers",
        "infant",
        "infants",
    ),
    *("schoolchild", "schoolchildren"),
}
_LEARNERS = {"student", "students", "learner", "learners"}
_SCHOOL_CLASS = {"grade", "class", "standard", "std", "roll", "school", "section"}
_TABLE_NOISE = {
    *(
        "tbl",
        "table",
        "master",
        "data",
        "info",
        "details",
        "detail",
        "record",
        "records",
        "list",
        "profile",
        "profiles",
    ),
    *("account", "accounts", "user", "users"),
}


def _words(name: str) -> list[str]:
    return split_ident(re.sub(r"[^A-Za-z0-9]+", "_", name or ""))


def about_children(table: str, columns: list) -> bool:
    """True when each row of the table is a child: "pupils", "kid_profiles". "children_books" holds books."""
    words = [w for w in _words(table) if w not in _TABLE_NOISE]
    if not words:
        return False
    if words[-1] in _CHILDREN:
        return True
    return words[-1] in _LEARNERS and any(set(_words(c)) & _SCHOOL_CLASS for c, _ in columns)


def birth_columns(columns: list, types: dict) -> list:
    """The columns that show an age: a birth date or an age, not "dob_verified_at"."""
    return [c for c, _ in columns if types.get(c) == "DOB" and not set(_words(c)) & datatypes.NOT_BIRTH]


def decisions(columns: list) -> dict:
    """The columns that hold a parent's decision: {"yes": [...], "dates": [...], "ended": [...], "refs": [...]}."""
    out: dict = {"yes": [], "dates": [], "ended": [], "refs": []}
    for name, _ in columns:
        words = _words(name)
        if not set(words) & _PARENT or not set(words) & _DECISION:
            continue
        if set(words) & _ENDED:
            out["ended"].append(name)
        elif words[-1] in _REFERENCE:
            out["refs"].append(name)
        elif words[-1] in ("at", "on", "date", "time"):
            out["dates"].append(name)
        else:
            out["yes"].append(name)
    return out


def _said_yes(row: dict, d: dict) -> bool:
    if any(str(row.get(c) or "").strip() for c in d["ended"]):
        return False
    if d["yes"]:
        return all(str(row.get(c)).strip().lower() in YES for c in d["yes"])
    return bool(d["dates"]) and all(db_dates.read(row.get(c), c) for c in d["dates"])


def _whole_table(table: str, columns: list, birth: list) -> bool:
    """True when every row is a child: a table of pupils without ages, but with a column for the parent's answer."""
    d = decisions(columns)
    return not birth and about_children(table, columns) and bool(d["yes"] or d["dates"])


def in_sample(table: str, columns: list, types: dict, read: list, rows: list) -> dict:
    """What the sampled rows show: how many are under 18, how many of those have no parent's yes, and how many ages could
    not be read. types: {column: type}; read: the sampled columns, in the order of each row."""
    birth, d = birth_columns(columns, types), decisions(columns)
    everyone = _whole_table(table, columns, birth)
    minors = missing = unreadable = 0
    for values in rows:
        row = dict(zip(read, values, strict=False))
        ages = [datatypes.age_shown(c, row[c]) for c in birth if row.get(c) is not None and str(row[c]).strip()]
        young = everyone or any(a is not None and a < ADULT for a in ages)
        unreadable += not young and (not ages or None in ages)
        if young:
            minors += 1
            missing += not _said_yes(row, d)
    return {"rows": len(rows), "minors": minors, "missing": missing, "unreadable": unreadable if birth else 0}


def consent_table(key, cols: dict) -> dict | None:
    """The table that holds the parents' decisions for the children in key, and how to join it:
    {"table", "ref", "own", "yes", "dates", "ended"}. None when there is none."""
    schema, table = key
    mine = {c.lower(): c for c, _ in cols.get(key, [])}
    ref = "_".join([*_words(table)[:-1], re.sub(r"(ren|s)$", "", (_words(table) or [""])[-1]), "id"])
    for other, columns in cols.items():
        if other == key or other[0] != schema:
            continue
        names = {c.lower(): c for c, _ in columns}
        words = set(_words(other[1])) | {w for c in names for w in _words(c)}
        if not words & _PARENT or not words & (_DECISION | {"verification"}):
            continue
        # inside a guardian-consent table "status" or "verified_at" is the parent's own answer
        yes, dates, ended = [], [], []
        for c, _ in columns:
            w = _words(c)
            if set(w) & _ENDED:
                ended.append(c)
            elif w[-1:] in (["at"], ["on"], ["date"]) and set(w) & (_DECISION | {"given", "signed", "agreed"}):
                dates.append(c)
            elif w in (
                ["decision"],
                ["status"],
                ["consent"],
                ["consent", "status"],
                ["consent", "given"],
                ["approved"],
            ):
                yes.append(c)
        if ref in names and "id" in mine:
            join = (names[ref], mine["id"])
        else:
            shared = next((c for c in names if c.endswith("_id") and c in mine), None)
            if not shared:
                continue
            join = (names[shared], mine[shared])
        return {"table": other, "ref": join[0], "own": join[1], "yes": yes, "dates": dates, "ended": ended}
    return None


def count_sql(key, cols: dict, types: dict, backend: str, q, fq):
    """One statement for the whole table: rows, rows under 18, those without a parent's yes, and unreadable ages.
    None when this database cannot tell an age or a decision, so only the sample speaks. Returns (sql, params)."""
    columns = cols[key]
    birth, stored = birth_columns(columns, types), {c: (t or "").upper() for c, t in columns}
    text_type = "CHAR" if backend in ("mysql", "mariadb") else "TEXT"
    today = date.today()
    cut = date(today.year - ADULT, today.month, 28 if (today.month, today.day) == (2, 29) else today.day)
    params: dict = {"cut": cut.isoformat() if backend == "sqlite" else cut}
    young, unread = [], []
    for c in birth:
        col = f"c.{q(c)}"
        if set(_words(c)) & {"age", "umar", "umra", "aayu"}:
            if not any(w in stored[c] for w in ("INT", "NUMERIC", "DECIMAL")):
                return None
            young.append(f"({col} >= 0 AND {col} < {ADULT})")
            unread.append(f"({col} IS NULL OR {col} < 0 OR {col} > 120)")
        else:
            sql = db_dates.as_date_sql(col, stored[c], backend)
            if not sql:
                return None
            young.append(f"({sql}) > :cut")
            unread.append(f"({sql}) IS NULL")
    if not young and _whole_table(key[1], columns, birth):
        young, unread = ["1=1"], ["0=1"]
    if not young:
        return None

    def yes(d, alias):
        cell = lambda c: f"LOWER(TRIM(CAST({alias}.{q(c)} AS {text_type})))"
        parts = [f"({cell(c)} IS NULL OR {cell(c)} = '')" for c in d["ended"]]
        if d["yes"]:
            marks = ", ".join(f":y{i}" for i in range(len(YES)))
            parts += [f"COALESCE({cell(c)}, '') IN ({marks})" for c in d["yes"]]
            params.update({f"y{i}": v for i, v in enumerate(YES)})
        elif d["dates"]:
            parts += [f"NULLIF({cell(c)}, '') IS NOT NULL" for c in d["dates"]]
        else:
            return None
        return " AND ".join(parts)

    own, other = decisions(columns), consent_table(key, cols)
    agreed = yes(own, "c")
    if not agreed and other:
        inner = yes(other, "g")
        if inner:
            agreed = f"EXISTS (SELECT 1 FROM {fq(q, other['table'])} g WHERE g.{q(other['ref'])} = c.{q(other['own'])} AND {inner})"
    if not agreed and (own["refs"] or other):
        return None  # a record exists, but nothing here says what the parent answered
    is_young, ok = " OR ".join(f"COALESCE({y}, 0=1)" for y in young), agreed or "0=1"
    sql = (
        f"SELECT COUNT(*), COUNT(CASE WHEN {is_young} THEN 1 END), "
        f"COUNT(CASE WHEN ({is_young}) AND NOT ({ok}) THEN 1 END), "
        f"COUNT(CASE WHEN NOT ({is_young}) AND ({' OR '.join(unread)}) THEN 1 END) FROM {fq(q, key)} c"
    )
    return sql, params


def judge(table: str, columns: list, types: dict, sample: dict | None, whole: dict | None, linked: dict | None) -> dict:
    """The result for one table: {"state", "text", "count"}.

    none     no child data here
    adults   every age was read and nobody is under 18
    agreed   every child has a parent's yes (count: the children)
    missing  children without one (count)
    ask      a table of children whose ages the scan cannot see
    unknown  ages or answers could not be read, or not all of them"""
    birth, d = birth_columns(columns, types), decisions(columns)
    sample = sample or {"rows": 0, "minors": 0, "missing": 0, "unreadable": 0, "all": False}
    best = whole or sample

    def say(state, text="", count=0):
        return {"state": state, "text": text, "count": count}

    if not birth and not _whole_table(table, columns, birth):
        about_a_child = any(k == "CHILD" for k in types.values()) and not d["yes"]
        words = {w for name in (table, *(c for c, _ in columns)) for w in _words(name)}
        records = words & _PARENT and words & _DECISION  # the consent records themselves
        if about_children(table, columns) or (about_a_child and not records):
            return say(
                "ask", f"{table} looks like data about children, but it shows no age and no parent's or guardian's yes"
            )
        return say("none")
    if sample["all"] and not best["rows"]:
        return say("none")
    recorded = not whole and not (d["yes"] or d["dates"]) and bool(d["refs"] or linked)
    if best["missing"] and not recorded:
        n, name = best["missing"], next(iter(birth), table)
        if sample["minors"] and birth:
            text = f"{name}: {sample['minors']} of {sample['rows']} sampled dates of birth or ages are under 18"
        else:
            text = f"{best['minors']:,} of {best['rows']:,} rows of {table} are about people under 18"
        where = "in the whole table " if whole and not sample["all"] else ""
        return say("missing", f"{text}. For {n:,} {where}there is no parent's or guardian's yes", n)
    if best["minors"] and recorded:
        return say(
            "unknown", f"A parental-consent record is linked to {table}, but the parent's answer could not be read"
        )
    if best["unreadable"]:
        return say(
            "unknown", f"{best['unreadable']:,} dates of birth or ages in {table} are empty or could not be read"
        )
    if not whole and not sample["all"]:
        return say("unknown", f"Only {sample['rows']:,} rows of {table} were read for dates of birth and ages")
    return say("agreed", count=best["minors"]) if best["minors"] else say("adults")
