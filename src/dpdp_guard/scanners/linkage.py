"""Personal data with no pattern of its own: links to a person, column statistics and combinations of fields.

  links          order_items -> orders -> customers: an order line is about a customer. Declared foreign keys first,
                 then a column named after a table (customer_id -> customers). Up to three steps, safe with cycles.
  statistics     how many values differ, how many are empty, their length and shape ("2 letters, -, 4 digits"). Never a value.
  combinations   date of birth + address + gender can single out one person even with no name or ID number.

Everything here is a hint: it lists a column or asks a person to look, and can never fail a check."""

from __future__ import annotations

import re
from collections import Counter, deque

from .repo import split_ident

MAX_HOPS = 3
PERSON_TYPES = {"NAME", "EMAIL", "PHONE", "AADHAAR", "PAN", "PASSPORT", "VOTER_ID"}
_KEY_WORDS = {"id", "no", "num", "number", "code", "ref", "key"}
# "Who edited this row" links the row to staff, not to the person it is about: it never carries a longer path.
_EDITOR = re.compile(
    r"(created|updated|modified|approved|deleted|assigned|reviewed|uploaded)_?by|^(owner|author|editor)_id", re.I
)
_TABLE_NOISE = {"tbl", "table", "master", "mst", "data", "info", "details", "detail", "records", "record", "list"}


def _singular(word: str) -> str:
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    return word[:-1] if word.endswith("s") and not word.endswith("ss") else word


def _stem(words: list[str]) -> str:
    kept = [w for w in words if w not in _TABLE_NOISE] or words
    return "_".join([*kept[:-1], _singular(kept[-1])]) if kept else ""


def edges(cols: dict, declared: dict, keys: dict) -> dict:
    """{table: {column: (parent table, declared?)}}.

    cols: {(schema, table): [(column, type)]}; declared: {(table key, column): parent key}; keys: {table key: [pk columns]}."""
    by_stem: dict = {}
    for key in cols:
        by_stem.setdefault((key[0], _stem(split_ident(key[1]))), []).append(key)
    by_pk: dict = {}
    for key, pk in keys.items():
        if len(pk) == 1 and pk[0].lower() not in ("id", "uuid", "pk"):
            by_pk.setdefault((key[0], pk[0].lower()), []).append(key)
    out: dict = {key: {} for key in cols}
    for (key, column), parent in declared.items():
        if parent in cols and parent != key and key in out:
            out[key][column] = (parent, True)
    for key, columns in cols.items():
        for column, _ in columns:
            if column in out[key]:
                continue
            words = split_ident(column)
            if len(words) < 2 or words[-1] not in _KEY_WORDS:
                continue
            found = by_stem.get((key[0], _stem(words[:-1])), []) or [
                k for k in by_pk.get((key[0], column.lower()), []) if [column] != keys.get(key)
            ]
            found = [k for k in found if k != key]
            if len(found) == 1:  # an ambiguous name links nothing
                out[key][column] = (found[0], False)
    return out


def paths(links: dict, person: set) -> dict:
    """{(table key, column): {"path": [table names], "declared": bool}}: the shortest way from a column to a person."""
    out = {}
    for start, columns in links.items():
        for column, (parent, declared) in columns.items():
            queue, seen = deque([([parent], declared)]), {start, parent}
            while queue:
                path, sure = queue.popleft()
                if path[-1] in person:
                    out[(start, column)] = {"path": path, "declared": sure}
                    break
                if len(path) >= MAX_HOPS or _EDITOR.search(column):
                    continue
                for onward, (nxt, d) in links.get(path[-1], {}).items():
                    if nxt not in seen and not _EDITOR.search(onward):
                        seen.add(nxt)
                        queue.append(([*path, nxt], sure and d))
    return out


def shape_of(value: str) -> str:
    """The character shape of a value, for comparing values: AB12-x -> AA99-a. Never store it: the shape of 9999999999
    is 9999999999. Store shape_in_words, which can never equal a value."""
    return "".join(
        "9" if c.isdigit() else "A" if c.isupper() else "a" if c.isalpha() else c if c in "-/_. :" else "?"
        for c in value
    )


def shape_in_words(shape: str) -> str:
    """AA-9999 -> "2 letters, -, 4 digits"."""
    names = {"9": "digit", "A": "letter", "a": "small letter", " ": "space", "?": "other character"}
    parts = []
    for run in re.finditer(r"(.)\1*", shape):
        kind, n = names.get(run.group(1)), len(run.group())
        parts.append(f"{n} {kind}{'s' if n > 1 else ''}" if kind else run.group())
    return ", ".join(parts)


def profile(values: list, total: int) -> dict:
    """Statistics of one sampled column: percent different, percent empty, length range and common shape."""
    if not total:
        return {}
    texts = [str(v) for v in values]
    out = {
        "unique": round(100 * len(set(texts)) / len(texts)) if texts else 0,
        "empty": round(100 * (total - len(texts)) / total),
    }
    if texts:
        out["length"] = [min(map(len, texts)), max(map(len, texts))]
        shape, n = Counter(shape_of(t[:40]) for t in texts).most_common(1)[0]
        same = n >= 0.9 * len(texts) and len(shape) <= 24
        out["shape"] = shape_in_words(shape) if same else "mixed"
        out["digits"] = shape.count("9") if same else 0
    return out


_NOT_AN_ID = re.compile(
    r"(url|uri|link|slug|path|file|hash|checksum|token|uuid|guid|amount|price|total|paise|rupee|balance|date|time|_at$|_on$|"
    r"status|version|order|invoice|txn|transaction|sku|product|item|ticket|tracking|batch|voucher|coupon|booking|"
    r"shipment|receipt|payment|session|request|trace|event|course|note|description|comment|message|title|color|colour)",
    re.I,
)


def possible_identifier(column: str, coltype: str, stats: dict, sampled: int) -> bool:
    """A column of a table about a person whose values are nearly all different and share one short shape: it may be an
    identifier nobody named. Business references, amounts, dates and long text are left out."""
    if sampled < 20 or stats.get("unique", 0) < 95 or _NOT_AN_ID.search(column or ""):
        return False
    shape, (low, high) = stats.get("shape", ""), stats.get("length", (0, 0))
    if shape == "mixed" or not 5 <= low <= high <= 20 or stats.get("digits", 0) < 3 or "space" in shape or ":" in shape:
        return False
    numeric = not any(w in (coltype or "").upper() for w in ("CHAR", "TEXT", "CLOB", "STRING"))
    return not numeric or split_ident(column)[-1:][0] in _KEY_WORDS


COMBINATIONS = (("DOB", "ADDRESS", "GENDER"), ("NAME", "DOB"))


def combination(columns: list[dict]) -> list[str]:
    """The columns of one table that together can single out a person, or an empty list."""
    held: dict = {}
    for c in columns:
        for kind in [c.get("category"), *(c.get("values") or {}), *(c.get("observed") or {})]:
            if kind and not c.get("protected"):
                held.setdefault(kind, c["name"])
    best = max((combo for combo in COMBINATIONS if all(k in held for k in combo)), key=len, default=())
    return [held[k] for k in best]
