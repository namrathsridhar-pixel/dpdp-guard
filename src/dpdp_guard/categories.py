"""The 16 categories of personal data (rulepack/dictionaries/categories.yaml): what a column about a person is about,
also when its exact type is not known.

A category is a label. It never passes or fails a check: that needs a type and its proof."""

from __future__ import annotations

import re
from functools import lru_cache

from . import rulepack

TYPE, NAME, NOTE = "type", "name", "note"
HOW = {TYPE: "", NAME: "by its name", NOTE: "by the note in the database"}
LONGEST = 4  # words in the longest term
READ = 14  # words of a note: the first sentence says what a column is
_TOP, _STRONG, _HEAD, _WORD, _WEAK = 4, 3, 2, 1, 0
_LEVELS = (
    ("first", _TOP),
    ("last", _TOP),
    ("strong", _STRONG),
    ("runs", _STRONG),
    ("heads", _HEAD),
    ("words", _WORD),
    ("weak", _WEAK),
)
_OF_A_PERSON = {"id", "number", "code", "card", "uid", "identifier", "ref", "reference"}


@lru_cache(maxsize=1)
def _data() -> dict:
    pack = rulepack.load()
    raw = pack["categories16"]
    terms: dict[tuple, list] = {}
    tables: dict[tuple, str] = {}
    for c in raw["categories"]:
        for kind, level in _LEVELS:
            for w in c.get(kind) or []:
                terms.setdefault(tuple(str(w).split()), []).append((level, kind, c["key"]))
        for w in c.get("tables") or []:
            tables[tuple(str(w).split("_"))] = c["key"]
    people = {str(w) for w in pack["columns"]["person_tables"]} | set(raw["people"])
    bones: dict[str, set] = {}
    for w in {w for run in terms for w in run} | people:
        if len(w) > 3:
            bones.setdefault(_bones(w), set()).add(w)
    return {
        "all": {c["key"]: c for c in raw["categories"]},
        "terms": terms,
        "tables": tables,
        "bones": bones,
        "people": people,
        "short": {str(k): v for k, v in raw["short"].items()},
        "of_type": {t: c["key"] for c in raw["categories"] for t in c.get("types") or []},
    }


def every() -> list[dict]:
    """[{key, label, group, holds, care}] in the order the screens show them."""
    keep = ("key", "label", "group", "holds")
    return [{**{k: c[k] for k in keep}, "care": bool(c.get("care"))} for c in _data()["all"].values()]


def label(key: str | None) -> str:
    return (_data()["all"].get(key or "") or {}).get("label", "")


def needs_care(key: str | None) -> bool:
    return bool((_data()["all"].get(key or "") or {}).get("care"))


def of_type(kind: str | None) -> str | None:
    """The category of a type we know: AADHAAR -> ID_NUMBERS. None for the organisation's own types."""
    return _data()["of_type"].get(kind or "")


def _bones(word: str) -> str:
    """A word without its vowels and doubled letters: religion and religon -> rlgn, income and incm -> incm."""
    kept = word[:1] + re.sub(r"[aeiou]", "", word[1:])
    return re.sub(r"(.)\1+", r"\1", kept)


def _slip(a: str, b: str) -> bool:
    """One letter missing, extra, wrong or swapped with its neighbour."""
    if abs(len(a) - len(b)) > 1:
        return False
    n = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
    x, y = a[n:], b[n:]
    return x[1:] == y[1:] or x[1:] == y or x == y[1:] or (x[:2] == y[:2][::-1] and x[2:] == y[2:])


def _by_bones(word: str) -> str:
    """The one word that this short form (srch) or typing error (religon) stands for, or the word itself. "slot" is
    neither: it has its vowel, and is too short to be a slip of the hand."""
    d, bones = _data(), _bones(word)
    if len(word) < 3 or len(bones) < 3 or word in d["bones"].get(bones, ()):
        return word
    few = len(word) > 4 and len(re.findall("[aeiou]", word[1:])) < 2  # membrshp
    found = {
        w
        for w in d["bones"].get(bones, ())
        if word == bones or (few and len(w) - len(word) > 1) or (len(word) > 4 and _slip(word, w))
    }
    means = {frozenset(k for _, _, k in d["terms"].get((w,), ())) or w for w in found}
    return min(found, key=lambda w: (abs(len(w) - len(word)), w)) if len(means) == 1 else word


def _words(name: str) -> list[str]:
    from .scanners.repo import split_ident

    short = _data()["short"]
    parts = split_ident(re.sub(r"[^A-Za-z0-9\u0900-\u0DFF]+", "_", name or ""))
    bare = [re.sub(r"\d+$", "", p.lower()) or p for p in parts]
    return [short.get(w) or _by_bones(w) for w in bare if w and not w.isdigit()]


def _forms(run: tuple) -> list[tuple]:
    """A run as it stands, and with its last word in the singular: enrolments -> enrolment."""
    last = run[-1]
    if last.endswith("ss") or not last.endswith("s") or len(last) < 4:
        return [run]
    return [run, (*run[:-1], last[:-3] + "y" if last.endswith("ies") else last[:-1])]


def _found(words: list[str]):
    """(level, size, position, category) for every term in these words."""
    d = _data()
    end = len(words)
    for i, w in enumerate(words[1:], 1):
        if i == end - 1 and w in _OF_A_PERSON and _forms((words[i - 1],))[-1][0] in d["people"]:
            yield _STRONG, 2, i - 1, "ID_NUMBERS"  # rider_code, member_no
        if i == end - 1 and w == "name" and _forms((words[i - 1],))[-1][0] in d["people"]:
            yield _STRONG, 2, i - 1, "PERSONAL_DETAILS"  # patient_name is no health data
    for size in range(min(LONGEST, end), 0, -1):
        for i in range(end - size + 1):
            form = next((f for f in _forms(tuple(words[i : i + size])) if f in d["terms"]), None)
            for level, kind, key in d["terms"].get(form, ()) if form else ():
                last = i + size == end
                if kind in ("last", "heads") and not last:
                    level = _WEAK if kind == "heads" else _WORD
                yield level, size, i, key


def read(name: str) -> tuple[str | None, int]:
    """(category, how strong) from the words of a name. A stronger word wins, then a longer run, and of two equals the
    last one, as in English: a school_fee is a fee."""
    best = max(_found(_words(name)[:READ]), default=None, key=lambda f: f[:3])
    return (best[3], best[0]) if best else (None, _WEAK)


def read_note(note: str) -> tuple[str | None, int]:
    """The same for a sentence: what it names first is what the column holds ("weight in kg taken at triage")."""
    found = [f for f in _found(_words(note)[:READ]) if f[0] > _WORD or (f[0] == _WORD and f[2] < 4)]
    best = min(found, default=None, key=lambda f: (f[2], -f[1], -f[0]))
    return (best[3], best[0]) if best else (None, _WEAK)


def of_table(name: str) -> str | None:
    """What a whole table is about, by its name: hiv_clinic_visits -> health. A category that needs care wins."""
    words = _words((name or "").rpartition(".")[2])
    found = []
    for size in (3, 2, 1):
        for i in range(len(words) - size + 1):
            key = next((k for f in _forms(tuple(words[i : i + size])) if (k := _data()["tables"].get(f))), None)
            if key:
                found.append((needs_care(key), size, -i, key))
    return max(found)[3] if found else None


def of_column(column: str, kind: str | None = None, note: str = "") -> tuple[str | None, str]:
    """(category, where it comes from) of a column about a person. kind: its type, when one is known; note: what the
    database itself says about the column."""
    named, strength = read(column)
    known = of_type(kind)
    if known and not (named and strength > _WEAK and (named == "MESSAGES" or kind == "CHILD")):
        return known, TYPE  # a phone number inside a note is found in the note: the column still holds notes
    if named and strength > _WEAK:
        return named, NAME
    noted, _ = read_note(note) if note else (None, 0)
    if noted:
        return noted, NOTE
    return (named, NAME) if named else (None, "")
