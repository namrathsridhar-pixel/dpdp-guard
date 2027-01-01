"""One catalogue of personal-data types for every scanner, plus the organisation's own types.

Built-in types come from the rule pack (dictionaries/pii_fields.yaml, columns.yaml). An organisation can add its own in
Data register > Record data we hold > Not in the list? Add a data type: a name and, when scans should search for it, usual
column names and a pattern. The pattern is checked against made-up examples when it is saved; the examples are never stored. An own type is listed or needs review: it never fails
a check, because nobody has measured its false alarms.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, datetime

from . import rulepack
from .scanners.repo import Classifier, split_ident

CUSTOM = "CUSTOM_"
WEB_CATEGORY = {  # the website checks' own groups -> the types they stand for
    "email": ["EMAIL"],
    "phone": ["PHONE"],
    "name": ["NAME"],
    "address": ["ADDRESS"],
    "date_of_birth": ["DOB"],
    "government_id": ["AADHAAR", "PAN", "PASSPORT", "VOTER_ID", "DRIVING_LICENSE"],
    "financial": ["BANK", "CARD", "UPI"],
}
MAX_TYPES, MAX_PATTERN, MAX_SCANNED = 30, 200, 512
MAX_NAME, MAX_WORDS = 60, 20
TEXT = "TEXT:"  # the category of a register entry whose type was removed: only the name is left ("TEXT:Loan reference")


def categories(custom=()) -> dict:
    """Every type by key: label, sensitive, child. custom: the organisation's own types."""
    own = {t["key"]: {"label": t["name"], "sensitive": bool(t.get("sensitive")), "terms": []} for t in custom or ()}
    return {**rulepack.load()["pii"]["categories"], **own}


class ColumnClassifier(Classifier):
    """Names of database columns and form fields -> type. Adds short forms, Hindi and regional words, and the
    organisation's own types to the names used for source code."""

    def __init__(self, custom=()):
        pack = rulepack.load()
        extra, own = pack["columns"]["terms"], {t["key"]: t.get("words") or [] for t in custom or ()}
        cats = {
            k: {**v, "terms": [*v.get("terms", []), *extra.get(k, []), *own.get(k, [])]}
            for k, v in categories(custom).items()
        }
        super().__init__({**pack["pii"], "categories": cats})
        self.exact = pack["columns"]["exact"]
        self.own_exact = {w: k for k, words in own.items() for w in words}  # the owner named it: always wins
        self.person_tables, self.person_name = (set(pack["columns"][k]) for k in ("person_tables", "person_name"))
        self.thing_tables, self.health_words = (set(pack["columns"][k]) for k in ("thing_tables", "health_words"))

    def classify(self, tok: str, table: str = ""):
        """The type a column name shows, or None. table: lets a plain "name" count in a table about people."""
        joined = "_".join(split_ident(re.sub(r"[^A-Za-z0-9]+", "_", tok or "")))
        bare = re.sub(r"_?\d+$", "", joined)  # address1, mobile_2
        if joined in self.health_words and joined not in self.own_exact:
            words = {w for p in split_ident(table or "") for w in (p, p.rstrip("s"))}
            if words & self.thing_tables and not words & self.person_tables:
                return None  # products.medicines, icd_codes.icd_code
        found = self.own_exact.get(joined) or self.exact.get(joined) or super().classify(joined)
        found = found or self.exact.get(bare) or (super().classify(bare) if bare and bare != joined else None)
        if not found and bare in self.person_name:
            words = {w for p in split_ident(table or "") for w in (p, p.rstrip("s"))}
            found = "NAME" if words & self.person_tables else None
        return found


def _when_it_fails(tier: str, logs_ok: bool) -> str:
    """Where a readable value of this tier fails a check, in plain words."""
    if tier != "C":
        return "Yes, when readable"
    return "Only in analytics or test copies" if logs_ok else "Only in logs, analytics or test copies"


def catalogue() -> list[dict]:
    """Every built-in type: how it is found, what protection it needs and whether it can fail a check. For the DPDP
    controls page, the coverage box and the documentation, so all three always say what the scanner really does."""
    pack = rulepack.load()
    data, extra = pack["protection"], pack["columns"]["terms"]
    out = []
    for key, c in pack["pii"]["categories"].items():
        by, tier = data["found_by"].get(key) or {}, (data["types"].get(key) or {}).get("tier", "C")
        out.append(
            {
                "key": key,
                "label": c["label"],
                "how": by.get("how", ""),
                "value": by.get("text", ""),
                "names": len(c["terms"]) + len(extra.get(key, [])),
                "tier": tier,
                "tier_label": data["tiers"][tier]["label"],
                "fails": bool(by) and by["how"] != "list",
                "when": _when_it_fails(tier, bool(data["types"].get(key, {}).get("logs_ok"))),
                "read": key != "CREDENTIAL",
            }
        )
    return out


class CodeClassifier(Classifier):
    """The extra names (Hindi, short forms) for source code: names of two words or more only, because single words such
    as addr or ling mean other things there. custom: the organisation's own types, by the names it gave."""

    def __init__(self, custom=(), built_in=True):
        pack = rulepack.load()
        skip = set(pack["columns"]["not_in_code"])
        extra = pack["columns"]["terms"] if built_in else {}
        own = {t["key"]: t.get("words") or [] for t in custom or ()}
        cats = {
            k: {**v, "terms": [t for t in extra.get(k, []) if "_" in t and t not in skip] + own.get(k, [])}
            for k, v in categories(custom).items()
        }
        super().__init__({**pack["pii"], "categories": cats})


def field_type(name: str, autocomplete: str, label: str, names: ColumnClassifier) -> str | None:
    """The type a form field asks for, from its autocomplete token, its name, then its label. Never its value."""
    tokens = rulepack.load()["columns"]["autocomplete"]
    for word in reversed((autocomplete or "").lower().split()):
        if word in tokens:
            return tokens[word]
    found = names.classify((name or "")[:60])
    if found:
        return found
    words = [w for w in split_ident(re.sub(r"[^A-Za-z0-9]+", "_", (label or "")[:80])) if w not in _POLITE]
    return names.classify("_".join(words[:5])) if words else None


_POLITE = {
    "enter",
    "your",
    "please",
    "the",
    "a",
    "an",
    "optional",
    "required",
    "type",
    "provide",
    "in",
    "full",
    "as",
    "per",
}


# ---------------------------------------------------------------- date of birth and age by value
_DATES = (
    *("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d", "%Y%m%d"),
    *("%d %b %Y", "%d-%b-%Y", "%d %B %Y", "%d/%m/%y", "%d-%m-%y", "%m/%d/%Y"),
)
NOT_BIRTH = {
    "updated",
    "verified",
    "created",
    "modified",
    "changed",
    "added",
    "captured",
    "at",
    "status",
    "proof",
    "doc",
}
_AGE_WORDS = {"age", "umar", "umra", "aayu"}


def age_shown(column: str, value: str, today: date | None = None) -> int | None:
    """The age a date-of-birth or age column shows, 0 to 120; None when the value is not one."""
    words = set(split_ident(column or ""))
    if words & NOT_BIRTH:
        return None
    v, today = str(value or "").strip(), today or date.today()
    if words & _AGE_WORDS and re.fullmatch(r"\d{1,3}(?:\.0)?", v):
        years = int(float(v))
    else:
        v = re.split(r"[T ]\d{1,2}:", v)[0].strip()
        if not 6 <= len(v) <= 20:
            return None
        for f in _DATES:
            try:
                born = datetime.strptime(v, f).date()
            except ValueError:
                continue
            if "%y" in f and born > today:  # 05/03/61 is 1961, not 2061
                born = born.replace(year=born.year - 100)
            break
        else:
            return None
        years = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
        if born > today:
            return None
    return years if 0 <= years <= 120 else None


# ---------------------------------------------------------------- the organisation's own types
_ORDINARY = (  # everyday cell values: a pattern that matches several of these would match nearly everything
    *(
        "yes",
        "no",
        "Active",
        "Bengaluru",
        "2026-01-31",
        "12",
        "199.00",
        "ORD-10023",
        "Course updates",
        "true",
        "hello world",
    ),
    *("https://example.in/a", "INV/2026/0001", "Pending", "asha", "A", "2026-01-31 10:22:05", "Rs. 500", "-", "0"),
)


def _slow(pattern: str) -> bool:
    """True for patterns whose matching time can explode (a repeat inside a repeat, or many open repeats)."""
    from re import _parser  # the standard library's own parser: reads the pattern without running it

    opened = 0

    def walk(items, inside):
        nonlocal opened
        for op, arg in items:
            name = str(op)
            if name in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT"):
                _lo, hi, body = arg
                wide = int(hi) > 20
                opened += wide
                if (inside and int(hi) > 1) or walk(body, inside or int(hi) > 1):
                    return True
            elif name == "BRANCH":
                if inside or any(walk(b, inside) for b in arg[1]):
                    return True
            elif name == "SUBPATTERN":
                if walk(arg[-1], inside):
                    return True
            elif name in ("GROUPREF", "GROUPREF_EXISTS", "ASSERT", "ASSERT_NOT"):
                return True
        return False

    return walk(_parser.parse(pattern), False) or opened > 3


def own_slug(name: str) -> str:
    """The name of an added type as it stands in its key: "Loan reference" -> LOAN_REFERENCE."""
    return re.sub(r"[^A-Z0-9]+", "_", str(name).upper()).strip("_")[:40]


def searched_by_both(before: dict, now: dict) -> tuple[Callable[[str], bool], list[str]]:
    """(test for a type, names left out) for comparing two reports: an added type counts only when both scans searched for
    it. A type that was switched off, or removed, must never read as "the data is gone"."""
    a, b = ((r.get("meta") or {}).get("own_types") or {} for r in (before, now))
    names = {**a, **b}
    return lambda k: not str(k).startswith(CUSTOM) or (k in a and k in b), sorted(names[k] for k in set(a) ^ set(b))


def check_own_type(form: dict, existing=(), changing: dict | None = None) -> tuple[dict, list[str]]:
    """own_type_faults() with the texts only: (record, problems)."""
    rec, faults = own_type_faults(form, existing, changing)
    return rec, [text for _, text in faults]


def own_type_faults(form: dict, existing=(), changing: dict | None = None) -> tuple[dict, list[tuple[str, str]]]:
    """Validate a type before it is saved: (record, [(field, what to correct)]). A text names the example's position,
    never its value.
    changing: the stored type that is being edited; it keeps its key, and an unchanged pattern needs no new examples.
    form["search"] "no": no scan searches for it, so it needs no column name and no pattern; what was stored stays."""
    from . import ownwords

    existing = [t for t in existing if not changing or t["key"] != changing["key"]]
    problems: list[tuple[str, str]] = []
    add = lambda field, text: problems.append((field, text))
    name = re.sub(r"\s+", " ", str(form.get("name") or "")).strip()
    slug = own_slug(name)
    key = CUSTOM + slug
    if wrong := ownwords.text_fault(name, MAX_NAME):
        add("name", wrong)
    elif not slug:
        say = "Write the name with Latin letters" if name else "Give the type a name"
        add("name", f"{say}, for example Loan reference.")
    elif name.lower() in {v["label"].lower() for v in rulepack.load()["pii"]["categories"].values()}:
        add("name", f"{name} is already a built-in type.")
    elif any(t["key"] == key or t["name"].lower() == name.lower() for t in existing):
        add("name", f"You already have a type called {name}. Use Edit to change it.")
    elif len(list(existing)) >= MAX_TYPES:
        add("name", f"You can add up to {MAX_TYPES} types.")
    was = changing or {}
    search = form["search"] == "yes" if form.get("search") else bool(was.get("search", True))
    words, pattern = list(was.get("words") or []), str(was.get("pattern") or "")
    if search:
        words, pattern = _how_it_is_found(form, changing, add)
    key = changing["key"] if changing else key
    rec = {"key": key, "name": name, "sensitive": bool(form.get("sensitive")), "pattern": pattern, "words": words}
    return {**rec, "search": search}, problems


def _how_it_is_found(form: dict, changing: dict | None, add) -> tuple[list[str], str]:
    """The column names and the pattern of a type that scans search for, checked."""
    from . import ownwords

    given = str(form.get("words") or "")
    if kind := ownwords.personal(given):
        add("words", ownwords.refused(kind))
    words = [
        "_".join(split_ident(re.sub(r"[^A-Za-z0-9]+", "_", w.strip()))) for w in re.split(r"[,\n]", given) if w.strip()
    ]
    words = list(dict.fromkeys(w for w in words if len(w) >= 3))
    if len(words) > MAX_WORDS:
        add("words", f"At most {MAX_WORDS} column names.")
    pattern = str(form.get("pattern") or "").strip()
    examples = [x.strip() for x in str(form.get("examples") or "").splitlines() if x.strip()][:20]
    if not words and not pattern:
        add("words", "Add at least one column name or a pattern, so that scans can recognise the type.")
    if kind := ownwords.personal(pattern):
        add("pattern", ownwords.refused(kind))
    elif pattern:
        rx = None
        try:
            if len(pattern) > MAX_PATTERN:
                add("pattern", f"Keep the pattern under {MAX_PATTERN} characters.")
            elif _slow(pattern):
                add("pattern", "This pattern could run very slowly (a repeat inside a repeat). Use a simpler one.")
            else:
                rx = re.compile(pattern)
        except re.error as e:
            add("pattern", f"The pattern is not valid: {e.msg}.")
        if rx:
            if len(examples) < 2 and not (changing and changing.get("pattern") == pattern):
                add("examples", "Add at least two made-up examples, so that the pattern can be checked.")
            bad = [str(i) for i, x in enumerate(examples, 1) if not own_match(rx, x[:MAX_SCANNED])]
            if bad:
                add("examples", f"The pattern does not match example {', '.join(bad)}.")
            if sum(1 for x in _ORDINARY if own_match(rx, x)) > 1:
                add("pattern", "This pattern is too broad: it also matches ordinary words, dates or amounts.")
    for i, x in enumerate(examples, 1):  # never stored, but a real number has no place in a form like this
        if kind := ownwords.personal(x[:MAX_SCANNED], strict=False):
            add("examples", f"Example {i} looks like a real {kind}. Please make one up.")
    return words, pattern


def own_match(rx: re.Pattern, value: str) -> bool:
    """True when the pattern matches a whole word or cell (not the middle of a longer word)."""
    m = rx.search(value[:MAX_SCANNED])
    if not m or not m.group():
        return False
    before, after = value[: m.start()][-1:], value[m.end() :][:1]
    return not (before.isalnum() and m.group()[0].isalnum()) and not (after.isalnum() and m.group()[-1].isalnum())


def own_patterns(custom) -> dict[str, re.Pattern]:
    """Compiled patterns by type key; a pattern that no longer passes the safety check is left out."""
    out = {}
    for t in custom or ():
        try:
            if t.get("pattern") and not _slow(t["pattern"]):
                out[t["key"]] = re.compile(t["pattern"])
        except re.error:
            continue
    return out
