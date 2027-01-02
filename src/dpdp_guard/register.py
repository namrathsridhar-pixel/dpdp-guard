"""Data register: what the organisation declares, compared with what its scans found (specs/08-criteria.md §4).

Finding personal data is never a violation by itself. It becomes a gap when it is undeclared, or declared without
a purpose, a legal basis or a retention period. Only organisation scans are compared: a public check of someone
else's website says nothing about this organisation's register.

Nothing here reads or stores personal values: only categories, field names, page or file locations, and service names.
"""

from __future__ import annotations

import re
from typing import Any

from . import datatypes, ownwords, places_files, points, rulepack
from .declared import is_nothing, period_days, under_a_year
from .scanners import access, chosen

# Website form categories (website_v1.yaml) -> register categories (pii_fields.yaml).
WEB_CATEGORY = datatypes.WEB_CATEGORY
NOT_REGISTERED = {"CREDENTIAL"}  # sign-in secrets are a security matter, not a purpose to declare
BASES = [
    *("Consent (s.6)", "Legitimate use (s.7)", "Legal obligation (s.7)", "Employment (s.7(i))"),
    "Exempt purpose (s.17(1))",  # a legal claim, a court, an offence, a foreign contract, a merger, a loan default
    "Research or statistics (s.17(2)(b))",  # only with the standards of the Second Schedule (Rule 16)
]

ASK = "The Act does not name this basis. Ask a lawyer which one fits."


def basis_explained(row: dict) -> str:
    """The person's own words about the legal basis, or "". They count only while no basis of the Act is chosen."""
    text = str(row.get("basis_note") or "").strip()
    return "" if is_nothing(text) or not is_nothing(row.get("basis")) else text


CHECKS = {
    "REG-001": {
        "title": "Every type of personal data found is declared in the data register",
        "severity": "MAJOR",
        "issue": "Personal data collected but not declared",
        "ref": ["s.5(1)", "s.6(1)", "Rule 3(b)"],
        "remediation": "Declare each type of personal data in the data register with its purpose, legal basis "
        "and retention period, or stop collecting it.",
        "reason": "The Act does not ask for a register. This record helps you show that every kind of data has a purpose, "
        "is named in the notice and is erased in time.",
    },
    "REG-002": {
        "title": "Each declared type has a purpose, a legal basis and a retention period",
        "severity": "MINOR",
        "issue": "Declared data is missing its purpose, legal basis or retention",
        "ref": ["s.5(1)(i)", "s.8(7)", "Rule 3(b)", "Rule 8"],
        "remediation": "Complete the purpose, legal basis and retention period for each row of the data register.",
        "reason": "This record helps you show why you may use the data and when it must be erased (s.8(7), Rule 8). "
        "Rule 8(3) also sets a minimum: data and logs of the processing are kept for one year.",
    },
    "REG-003": {
        "title": "Every third-party service receiving data is declared",
        "severity": "MAJOR",
        "issue": "Third-party services not declared",
        "ref": ["s.8(2)", "s.6(1)"],
        "remediation": "Add each analytics, advertising or processing service to 'Shared with' for the data "
        "it receives, with a vendor contract, or remove the service.",
        "reason": "A vendor (Data Processor) may work for you only under a valid contract (s.8(2)), and a person can ask you for the "
        "names of everyone who received their data (s.11(1)(b)). This record helps you answer.",
    },
}


def options(custom=()):
    """Register categories, in a stable order, with labels. custom: the organisation's own types."""
    cats = datatypes.categories(custom)
    return [(k, v["label"], bool(v.get("sensitive"))) for k, v in cats.items() if k not in NOT_REGISTERED]


def name_of(category: str, labels: dict) -> str:
    """The name of an entry's data type on the page. An entry kept as text has only its name; a removed type is still named
    in the history."""
    if category.startswith(datatypes.TEXT):
        return category[len(datatypes.TEXT) :]
    gone = category.removeprefix(datatypes.CUSTOM).replace("_", " ").capitalize()
    return labels.get(category) or (gone if category.startswith(datatypes.CUSTOM) else category)


def plain(purpose) -> str:
    """A purpose as it is compared: capital letters and spaces make no second use."""
    return " ".join(str(purpose or "").lower().split())


def same_use(rows, category: str, purpose, but: str = "") -> dict | None:
    """The entry of this type with this purpose, or None. but: the ID of an entry that does not count."""
    said = plain(purpose)
    same = lambda r: r["category"] == category and r.get("id") != but and plain(r.get("purpose")) == said
    return next((r for r in rows if same(r)), None) if said else None


def names_of_uses(rows, labels: dict) -> list[str]:
    """The name of each entry: "Phone number", and "Phone number (Advertising)" when the type is recorded more than once."""
    n: dict[str, int] = {}
    for r in rows:
        n[r["category"]] = n.get(r["category"], 0) + 1
    why = lambda r: f" ({str(r.get('purpose') or 'no purpose written').strip()[:60]})" if n[r["category"]] > 1 else ""
    return [name_of(r["category"], labels) + why(r) for r in rows]


def kept_as_text(rows, name: str = "") -> dict[str, str]:
    """{name in small letters: category} of the entries whose type was removed; with name: only that one."""
    out = {name_of(r["category"], {}).lower(): r["category"] for r in rows if r["category"].startswith(datatypes.TEXT)}
    return {k: v for k, v in out.items() if not name or k == " ".join(name.lower().split())}


def observed(report):
    """Categories and services the scan saw, with where. Never values."""
    cats: dict[str, Any] = {}
    services: dict[str, Any] = {}

    def add(cat, where):
        if cat in NOT_REGISTERED:
            return
        cats.setdefault(cat, [])
        if where not in cats[cat] and len(cats[cat]) < 6:
            cats[cat].append(where)

    inv = report.get("inventory") or {}
    web = inv.get("website") or {}
    for f in web.get("forms") or []:
        exact = set(f.get("types") or [])  # each field in the shared list of types; absent in older reports
        for t in sorted(exact):
            add(t, "Website form · " + _short(f.get("url", "")))
        for c in f.get("pii") or []:
            group = WEB_CATEGORY.get(c)
            if group and not exact & set(
                group
            ):  # a form asking for "government ID" is declared if any ID type is declared
                add(group[0] if len(group) == 1 else "|".join(group), "Website form · " + _short(f.get("url", "")))
    for t in web.get("trackers") or []:
        services.setdefault(t["name"], "Website · " + (t.get("host") or ""))
    repo = inv.get("repo") or {}
    for f in repo.get("pii_fields") or []:
        add(f["category"], "Code · " + ", ".join(sorted(f.get("files") or [])[:2]))
    for s in repo.get("sdks") or []:
        services.setdefault(s["name"], "Code · " + s.get("manifest", ""))
    db, files = inv.get("database") or {}, places_files.by_table(report)
    for t in db.get("tables") or []:
        for c in t.get("columns") or []:
            # the column name, and identifiers found in sampled values (category names only, never the values)
            for cat in ([c["category"]] if c.get("category") else []) + sorted(c.get("values") or {}):
                at = f"{t['name']}.{c['name']}"
                add(
                    cat,
                    f"{places_files.words()['label']} · {places_files.said_at(files, at)}"
                    if files
                    else f"Database · {at}",
                )
    return cats, services


def _short(url):
    return url.split("?")[0].split("#")[0].replace("https://", "").replace("http://", "")


# ---------------------------------------------------------------- is a service declared?
_GENERIC = {"sdk", "pixel", "tag", "insight", "api", "js", "ads", "analytics", "for", "web"}
_COMPANY = {
    "ltd",
    "limited",
    "pvt",
    "private",
    "inc",
    "llc",
    "llp",
    "gmbh",
    "corp",
    "corporation",
    "co",
    "india",
    "plc",
    "the",
}
_NOT_NOW = re.compile(r"\b(?:not|no|never|stopped|removed|former|formerly|earlier|old|without|except|instead)\b")


def _name(text: str) -> tuple:
    words = (w.strip(".") for w in re.findall(r"[a-z0-9.]+", text.lower()))
    return tuple(w for w in words if w and w not in _COMPANY)


def names_of(service: str) -> set[tuple]:
    """The names a service is known by: "Google Analytics (react-ga)" is also Google Analytics, GA4 and Google."""
    inside = re.findall(r"\(([^)]*)\)", service)
    outside = re.sub(r"\([^)]*\)", " ", service)
    found = {_name(part) for part in [*outside.split("/"), *inside] if _name(part)}
    known = rulepack.load()["website_v1"].get("service_names") or {}
    for name, others in known.items():
        if _name(name) in found:
            found |= {_name(o) for o in others}
    short = {n[:-1] for n in found if len(n) > 1 and n[-1] in _GENERIC} | {
        n[:-2] for n in found if len(n) > 2 and n[-2] in _GENERIC
    }
    return {n for n in found | short if n and not set(n) <= _GENERIC}


def is_declared(service: str, rows, processors=()) -> bool:
    """True when the service is named among the recipients or the vendors. Whole names only: "Cheap Hosting" is not Heap,
    and "we stopped using Hotjar" does not declare Hotjar."""
    texts = [r.get("shared_with") or "" for r in rows or []] + list(processors)
    entries = [e for t in texts for e in re.split(r"[,;|/&+\n()]| and ", t) if e.strip()]
    known, plain = names_of(service), set(rulepack.load()["website_v1"].get("everyday_words") or [])
    for entry in entries:
        words = _name(entry)
        if not words or _NOT_NOW.search(entry.lower()):
            continue
        for n in known:
            if words == n:
                return True
            if n[0] in plain and len(n) == 1:
                continue  # "Branch offices" is not the service Branch
            if len(words) <= len(n) + 3 and any(words[i : i + len(n)] == n for i in range(len(words) - len(n) + 1)):
                return True
    return False


# ---------------------------------------------------------------- is a type recorded for this system?
def says_where(row: dict) -> bool:
    """Whether an entry says in which systems its data is. An older entry never does, and an activity may not say it yet."""
    return bool(row.get("systems") or row.get("nowhere"))


def recorded(kind: str, rows, system: str = "") -> str:
    """Whether a type of data that a scan found is in the records: "no", "which" (only some of "PAN or Aadhaar"), "here"
    (for this system), "open" (the entry does not say for which system) or "elsewhere" (only for other systems). system: the
    ID of the system that was scanned. Without it nobody can ask for a system, and the type alone is compared."""
    names = set(kind.split("|"))
    mine = [r for r in rows if r["category"] in names]
    if not mine:
        return "no"
    if {r["category"] for r in mine} != names:
        return "which"
    if not system:
        return "here"
    states = set()
    for c in names:
        own = [r for r in mine if r["category"] == c]
        states.add(
            "here"
            if any(system in r.get("systems", ()) for r in own)
            else "open"
            if not all(map(says_where, own))
            else "elsewhere"
        )
    return next(s for s in ("elsewhere", "open", "here") if s in states)


OLDER = (
    "older"  # the question about all older entries together: they become activities first, and then say their systems
)


def asks_where(found: dict[str, Any], rows, labels: dict) -> dict[str, dict]:
    """The question "Which systems is this used in?", once for each activity and once for all older entries together, however
    many types of data they hold. found: {type: where} that no entry records for the system. {ID: {"text", "types"}}."""
    out: dict[str, dict] = {}
    for kind in found:
        for r in rows:
            if r["category"] in kind.split("|") and not says_where(r):
                key = r.get("activity") or OLDER
                q = out.setdefault(key, {"name": r.get("activity_name") or "", "types": []})
                if (name := labels.get(kind, kind)) not in q["types"]:
                    q["types"].append(name)
    for key, q in out.items():
        q["text"] = (
            "Your older entries do not say in which systems the data is"
            if key == OLDER
            else f"{q['name']}: which systems is this used in?"
        )
    return out


def for_system(rows, system: str) -> tuple[list[dict], set[str]]:
    """(the entries whose period counts in this system, the types that are recorded for other systems only). A type keeps
    the periods of the activities of this system, and of those that do not say where they happen. Where only other systems
    are named, every period stays in the comparison, so old rows are still found, but nothing can pass."""
    if not system:
        return list(rows), set()
    kinds: dict[str, list[dict]] = {}
    for r in rows:
        kinds.setdefault(r["category"], []).append(r)
    near = {c: [r for r in own if system in r.get("systems", ()) or not says_where(r)] for c, own in kinds.items()}
    return [r for r in rows if r in (near[r["category"]] or kinds[r["category"]])], {c for c in kinds if not near[c]}


def compare(report, rows, processors=(), custom=(), system: str = ""):
    """Data-register checks for one organisation scan, in the shape of points.control items.

    processors: names from the DPDP questionnaire; a service named there counts as declared (REG-003). system: the ID of
    the system that was scanned: then a type must be recorded for this system (recorded)."""
    meta = report.get("meta") or {}
    if meta.get("scan_type") == "public" or rows is None:
        return []
    labels = {k: v for k, v, _ in options(custom)}
    labels.update(
        {
            "|".join(g): n
            for n, g in (
                ("Government ID", WEB_CATEGORY["government_id"]),
                ("Financial details", WEB_CATEGORY["financial"]),
            )
        }
    )
    cats, services = observed(report)
    looked = ((report.get("inventory") or {}).get("database") or {}).get("looked") or {}
    left = (((report.get("inventory") or {}).get("database") or {}).get("chosen") or {}).get("left") or []
    declared = {r["category"] for r in rows}
    state = {k: recorded(k, rows, system) for k in cats}
    out = []

    def item(rid, outcome, evidence, own=0):
        c = CHECKS[rid]
        it = points.control(
            rid,
            "register",
            outcome,
            c["severity"],
            title=c["title"],
            issue=c["issue"],
            ref=c["ref"],
            remediation=c["remediation"],
            reason=c["reason"],
            evidence=evidence,
        )
        it["key"], it["count"], it["decision"] = f"register:{rid}", 0, None
        if own:
            it["explained"] = own  # legal bases in the person's own words: they neither pass nor fail
        return it

    if cats:
        missing = [k for k in cats if state[k] == "no"]
        which = [k for k in cats if state[k] == "which"]
        elsewhere = [k for k in cats if state[k] == "elsewhere"]
        unsaid = asks_where({k: cats[k] for k in cats if state[k] == "open"}, rows, labels)
        if missing:
            it = item(
                "REG-001",
                "Failed",
                [f"{labels.get(k, k)} found but not declared · {'; '.join(cats[k])}" for k in missing],
            )
            it["declare"] = [{"key": k, "label": labels.get(k, k), "focus": k.split("|")[0]} for k in missing]
            out.append(it)
        elif which or elsewhere or unsaid:  # a form asks for "government ID" and only PAN is declared
            said = [
                f"{labels.get(k, k)}: which ones? Declared: "
                + ", ".join(sorted(labels.get(x, x) for x in set(k.split("|")) & declared))
                + f" · {'; '.join(cats[k])}"
                for k in which
            ]
            said += [
                f"{labels.get(k, k)} is recorded, but not for this system · {'; '.join(cats[k])}" for k in elsewhere
            ]
            said += [f"{q['text']} · {', '.join(q['types'])}" for q in unsaid.values()]
            out.append(item("REG-001", "Needs Review", said))
        elif why := access.not_whole(looked.get("part"), looked.get("refused")):
            out.append(item("REG-001", "Not Tested", [f"{why}, so more types of data may be there"]))
        else:
            said = [f"{labels.get(k, k)} declared · found at {cats[k][0]}" for k in cats]
            out.append(item("REG-001", "Passed", said + ([only_these] if (only_these := chosen.words(left)) else [])))
    if rows:
        named = {id(r): name for r, name in zip(rows, names_of_uses(rows, labels), strict=True)}
        label = lambda r: named[id(r)]
        fields = (("purpose", "purpose"), ("legal basis", "basis"), ("retention", "retention"))
        empty = lambda r, k: is_nothing(r.get(k)) and not (k == "basis" and basis_explained(r))
        gaps = {r["id"] if "id" in r else i: [n for n, k in fields if empty(r, k)] for i, r in enumerate(rows)}
        incomplete = [(r, g) for r, g in zip(rows, gaps.values(), strict=True) if g]
        own = [
            f"{ownwords.SAID}: {label(r)}, legal basis: \u201c{text}\u201d. {ASK}"
            for r in rows
            if (text := basis_explained(r))
        ]
        open_ = []
        for r in rows:
            days = period_days(r.get("retention"))
            if is_nothing(r.get("retention")):
                continue
            if not days:
                open_.append(f"{label(r)}: '{r['retention']}' is not one number and one unit, so nobody can check it")
            elif under_a_year(r["retention"]):
                open_.append(
                    f"{label(r)}: kept {r['retention']}, but Rule 8(3) asks for at least one year. Is this right?"
                )
        open_ += _longer(rows)
        if incomplete:
            gone = [f"{label(r)}: missing {', '.join(g)}" for r, g in incomplete]
            out.append(item("REG-002", "Failed", gone + open_ + own, len(own)))
        elif open_ or own:
            out.append(item("REG-002", "Needs Review", open_ + own, len(own)))
        else:
            said = [f"{label(r)}: {r['purpose']} · {r['basis']} · kept {r['retention']}" for r in rows[:8]]
            out.append(item("REG-002", "Passed", said))
    if services:
        undeclared = [n for n in services if not is_declared(n, rows, processors)]
        if undeclared:
            out.append(
                item(
                    "REG-003", "Failed", [f"{n} receives data but is not declared · {services[n]}" for n in undeclared]
                )
            )
        else:
            out.append(item("REG-003", "Passed", [f"{n} declared · seen at {services[n]}" for n in services]))
    return out


def _longer(rows) -> list[str]:
    """What is open about a longer period, once for each activity: a law without its period, and a legal hold that is over."""
    from .activities import held, hold_said

    out = []
    for r in {r["activity"]: r for r in rows if r.get("activity")}.values():
        if r.get("law") and not period_days(r.get("law_keep")):
            out.append(f"{r['activity_name']}: a law asks you to keep it longer, but how long is not said")
        if held(r.get("hold")) == "over":
            out.append(
                f"{r['activity_name']}: the legal hold is over ({hold_said(r['hold'])}). Delete what is too old now"
            )
    return out


# ---------------------------------------------------------------- import from a record of processing (brief §9)
COLUMNS = {
    "category": ("category", "type of personal data", "data category", "personal data", "data"),
    "purpose": ("purpose", "purposes", "why"),
    "basis": ("legal basis", "basis", "lawful basis"),
    "basis_note": ("legal basis: note", "legal basis note", "basis note"),
    "retention": ("retention", "retention period", "how long", "kept for"),
    "shared_with": ("shared with", "recipients", "processors", "third parties"),
    "collected_at": ("where collected", "collected at", "source", "collection point"),
}
SYNONYMS = {
    "email address": "EMAIL",
    "e-mail": "EMAIL",
    "mobile number": "PHONE",
    "phone": "PHONE",
    "mobile": "PHONE",
    "full name": "NAME",
    "name": "NAME",
    "aadhaar": "AADHAAR",
    "pan": "PAN",
    "date of birth": "DOB",
    "dob": "DOB",
    "address": "ADDRESS",
    "ip address": "DEVICE_ID",
    "device id": "DEVICE_ID",
    "bank account": "BANK",
    "card number": "CARD",
    "employee code": "ISSUED_ID",
    "enrolment id": "ISSUED_ID",
    "location": "LOCATION",
    "health": "HEALTH",
    "gender": "GENDER",
    "upi": "UPI",
    "passport": "PASSPORT",
    "ration card": "GOV_ID",
}


_ALSO = {  # usual other names in plain words, for the search in the list and for "Do you mean ...?"
    "ISSUED_ID": "employee number, employee id, staff number, staff id, payroll number, enrolment number, enrollment id, "
    "admission number, roll number, student id, student number, member id, membership number, customer id, customer number, "
    "client number, patient id, user id, registration number",
    "PHONE": "telephone, cell number, contact number, whatsapp number",
    "ADDRESS": "home address, postal address, pin code, postcode",
    "DOB": "birthday, birth date, age",
    "NAME": "first name, last name, surname, customer name",
    "CHILD": "parent, guardian, student age, minor",
    "HEALTH": "medical record, blood group, prescription, disability",
    "BIOMETRIC": "fingerprint, face scan, iris",
    "GOV_ID": "job card, ration card, government id",
    "DEVICE_ID": "cookie, advertising id, browser fingerprint",
    "LOCATION": "gps, live location",
    "INCOME": "salary, wages, pay slip",
    "BANK": "account number, ifsc, bank details",
    "CARD": "credit card, debit card",
    "DRIVING_LICENSE": "driver licence, driving license",
}
_ENDS = {"no", "nr", "num", "number", "id", "code"}  # "employee code", "employee no" and "employee number" are one name


def other_names(custom=()) -> dict[str, list[str]]:
    """{type: its other names in plain words}: the words in brackets, the usual other names and the names that scans know."""
    pack = rulepack.load()
    out: dict[str, list[str]] = {}
    for key, label, _ in options(custom):
        own = next((t.get("words") or [] for t in custom or () if t["key"] == key), [])
        inside = re.findall(r"\(([^)]*)\)", label)
        names = [x for part in [*inside, _ALSO.get(key, "")] for x in part.split(",")]
        names += [w for w, k in SYNONYMS.items() if k == key]
        names += (pack["pii"]["categories"].get(key) or {}).get("terms") or []
        names += [*(pack["columns"]["terms"].get(key) or []), *own]
        out[key] = list(dict.fromkeys(" ".join(n.lower().replace("_", " ").split()) for n in names if n.strip()))
    return out


def near(name: str, custom=()) -> tuple[str, str] | None:
    """(type, label) that a new name probably means, or None. Only a question for the person, never decided here."""

    def bare(text):
        words = re.findall(r"\w+", str(text or "").lower())
        return " ".join(words[:-1] if len(words) > 1 and words[-1] in _ENDS else words)

    said, labels = bare(name), {k: v for k, v, _ in options(custom)}
    if not said:
        return None
    for key, names in other_names(custom).items():
        if said in {bare(n) for n in [re.sub(r"\(.*?\)", "", labels[key]), labels[key], *names]}:
            return key, labels[key]
    return None


MAX_ROWS = 1000  # of one imported file; a longer file is refused as a whole, never cut
_BASIS_WORDS = {  # what a record may call each basis of the Act; anything else is asked about, never converted
    BASES[0]: ("consent", "explicit consent", "consent of the data principal", "s.6", "section 6", "s6"),
    BASES[1]: ("legitimate use", "legitimate uses", "certain legitimate uses", "s.7", "section 7", "s7"),
    BASES[2]: ("legal obligation", "legal obligation to disclose to the state", "s.7(d)", "section 7(d)"),
    BASES[3]: ("employment", "employment purposes", "s.7(i)", "section 7(i)"),
    BASES[4]: ("exempt purpose", "exemption", "legal claim", "s.17", "s.17(1)", "section 17", "section 17(1)"),
    BASES[5]: ("research", "statistics", "archiving", "s.17(2)", "s.17(2)(b)", "section 17(2)", "section 17(2)(b)"),
}


def _basis(text):
    """The basis of the Act that a text names, or "". "Legitimate interests" is not one, and "without consent" is not
    consent."""
    t = re.sub(r"\s+", " ", (text or "").strip().lower())
    for basis, words in _BASIS_WORDS.items():
        if t == basis.lower() or t in words or any(t == f"{w} ({x})" for w in words for x in words):
            return basis
    return ""


def parse_rows(table: list[list[str]], custom=(), have=(), unknown: list | None = None):
    """A record of processing as rows of cells (CSV or the first sheet of an .xlsx). Returns (rows, problems).

    A row holds only what the file says: an empty cell and a missing column are left out, so they change nothing. Unknown
    types, bases that the Act does not have and a second row for the same type and purpose are reported, never guessed.
    have: the entries of the register; one that was kept as text is known by its name. unknown: a list that receives the
    rows of types that are not in the list, {"name", ...fields}, so that the page can ask; without it they are problems."""
    if not table:
        return [], ["The file is empty"]
    if len(table) - 1 > MAX_ROWS:
        return [], [f"The file has more than {MAX_ROWS:,} rows. Nothing was read. Split it into smaller files"]
    head = [str(h or "").strip().lower() for h in table[0]]
    idx = {}
    for field, names in COLUMNS.items():
        for i, h in enumerate(head):
            if h in names:
                idx[field] = i
                break
    if "category" not in idx:
        return [], [
            "No 'Category' column found. Use the headings: Category, Purpose, Legal basis, Retention, Shared with"
        ]
    labels = {label.lower(): k for k, label, _ in options(custom)}
    keys = {k for k, _, _ in options(custom)}
    texts = kept_as_text(have)
    rows: dict[tuple[str, str], dict] = {}
    problems = []
    for n, row in enumerate(table[1:], start=2):
        cell = lambda f: str(row[idx[f]] or "").strip() if f in idx and idx[f] < len(row) else ""
        raw = cell("category")
        if not raw:
            if any(str(c or "").strip() for c in row):
                problems.append(f"Row {n}: no data type is given")
            continue
        kind = ownwords.personal(raw)
        if kind:  # somebody chose a file with data of people instead of a list of types
            problems.append(f"Row {n}: this looks like a real {kind}. A register holds types of data, never the data")
            continue
        cat = raw.upper() if raw.upper() in keys else labels.get(raw.lower()) or SYNONYMS.get(raw.lower())
        cat, name = cat or texts.get(" ".join(raw.lower().split())), ""
        if not cat:
            added, faults_ = datatypes.own_type_faults({"name": raw, "search": "no"}, custom)
            if unknown is None or faults_:
                why = f". {faults_[0][1]}" if unknown is not None else ""
                problems.append(f"Row {n}: '{raw[:40]}' is not a known data type{why}")
                continue
            cat, name = str(added["key"]), str(added["name"])
        rec = {"category": cat, **({"name": name} if name else {})}
        for field, size in FIELD_SIZE.items():
            text = cell(field)
            if wrong := ownwords.text_fault(text, size if field != "basis" else 300, strict=False):
                problems.append(f"Row {n}, {FIELD_WORDS[field]}: {wrong} This cell was not read")
                continue
            if field == "basis" and text:
                if not _basis(text):
                    own = (
                        "" if ownwords.fault(text) else " It is kept as your explanation, where no basis is chosen yet."
                    )
                    problems.append(
                        f"Row {n}: '{text[:40]}' is not a legal basis of the DPDP Act. Choose one: {', '.join(BASES)}.{own}"
                    )
                    if own:
                        rec["basis_note"] = text
                text = _basis(text)
            if field == "basis_note" and text:
                if rec.get("basis"):
                    problems.append(f"Row {n}: a legal basis is given, so the note about it was not read")
                    continue
                if wrong := ownwords.fault(text):
                    problems.append(f"Row {n}, {FIELD_WORDS[field]}: {wrong} This cell was not read")
                    continue
                if not cell("basis"):
                    rec["basis"] = ""  # "Other, please explain": the file says that none of the five fits
            if text:
                rec[field] = text
        use = (cat, plain(rec.get("purpose")))
        if use in rows:
            problems.append(
                f"Row {n}: '{raw[:40]}' with this purpose is in the file twice. Only the first row was read"
            )
            continue
        rows[use] = rec
    if unknown is not None:
        unknown += [r for r in rows.values() if "name" in r]
    return [r for r in rows.values() if "name" not in r], problems


FIELD_SIZE = {"purpose": 300, "basis": 60, "basis_note": 300, "retention": 120, "shared_with": 300, "collected_at": 300}
FIELD_WORDS = {
    "purpose": "purpose",
    "basis": "legal basis",
    "basis_note": "legal basis: note",
    "retention": "how long",
    "shared_with": "shared with",
    "collected_at": "where collected",
}


def faults(rec: dict) -> dict[str, tuple[str, str]]:
    """{field: (its name, what to correct)} before an entry is saved. rec["basis"] may be "other", as the form sends it."""
    out = {}
    for field, size in FIELD_SIZE.items():
        text = str(rec.get(field) or "").strip()
        if field == "basis":
            wrong = "" if text in ("", ownwords.OTHER, *BASES) else "Choose a legal basis from the list."
        elif field == "basis_note":
            wrong = ownwords.fault(text) if rec.get("basis") == ownwords.OTHER else ""
        else:
            wrong = ownwords.text_fault(text, size, strict=False)
        if wrong:
            out[field] = (FIELD_WORDS["basis" if field == "basis_note" else field], wrong)  # one choice on the page
    return out


def import_plan(found: list[dict], rows: list[dict], custom=()) -> list[dict]:
    """What an import would do, one item for each row of the file: {"category", "label", "state": new | changed |
    unchanged, "changes": [(field, now, then)], "given", "id": the entry it changes, "ask"}. Nothing is saved here.

    An entry is known by its type and its purpose. ask: the entries that the row may change, when only a person can say
    whether it is a change or another use; "file" then holds the row as it was read, for another use."""
    labels = {k: v for k, v, _ in options(custom)}
    out: list[dict] = []
    for category in dict.fromkeys(r["category"] for r in found):
        file, have = ([r for r in xs if r["category"] == category] for xs in (found, rows))
        known = [same_use(have, category, r.get("purpose")) for r in file]
        free = [r for r in have if not any(r is k for k in known)]
        for rec, entry in zip(file, known, strict=True):
            given, ask = {k: v for k, v in rec.items() if k in FIELD_SIZE}, []
            if entry is None and have:
                purpose = plain(rec.get("purpose"))
                if (
                    not purpose
                    and len(have) == 1
                    or (len(free) == 1 == known.count(None) and not plain(free[0].get("purpose")))
                ):
                    entry = (
                        have[0] if not purpose else free[0]
                    )  # nothing to decide: there is one, or it has no purpose yet
                elif free or not purpose:
                    ask = free or have
            old = entry or (ask[0] if len(ask) == 1 else {})
            fits = _fit(given, old)
            changes = [(k, old.get(k) or "", v) for k, v in fits.items() if (old.get(k) or "") != v]
            state = "new" if not old and not ask else "changed" if changes or ask else "unchanged"
            item = {"category": category, "label": name_of(category, labels), "state": state, "changes": changes}
            item |= {"given": fits, "id": old.get("id") or "", "another": bool(have) and not entry and not ask}
            if ask:
                item |= {"ask": [{"id": r["id"], "purpose": r.get("purpose") or ""} for r in ask], "file": given}
                item["other"] = bool(plain(rec.get("purpose")))  # another use needs its own purpose
            out.append(item)
    return out


def _fit(given: dict, old: dict) -> dict:
    """The fields of a row as they would change this entry."""
    given = dict(given)
    if "basis" not in given and old.get("basis"):
        given.pop("basis_note", None)  # an unknown word in the file never replaces a basis that was chosen
    if given.get("basis") and old.get("basis_note"):
        given["basis_note"] = ""  # a fixed basis takes the explanation away
    return given


def import_answer(item: dict, answer: str, rows: list[dict]) -> tuple[str, dict, str] | None:
    """(type, fields, ID of the entry it changes or "") for one row of the plan and what the person said about it: the ID
    of an entry, "another" or "leave". None: the row is left out. ValueError when the answer does not fit the row."""
    category, given = str(item["category"]), {k: str(v) for k, v in item["given"].items() if k in FIELD_SIZE}
    if not item.get("ask"):
        return category, given, str(item.get("id") or "")
    if answer == "leave":
        return None
    row = {k: str(v) for k, v in item["file"].items() if k in FIELD_SIZE}
    if answer == "another":
        if not plain(row.get("purpose")):
            return None
        return category, row, ""
    answer = answer or str(item.get("id") or "")
    entry = next((r for r in rows if r["id"] == answer and r["category"] == category), None)
    if not entry:
        raise ValueError("an entry that is not in the register")
    return category, _fit(row, entry), answer


def import_questions(unknown: list[dict], found: list[dict], rows: list[dict], custom=()) -> list[dict]:
    """The questions of an import, one for each type that is not in the list: {"name", "given", "near", "free"}. near: the
    type of the list that the name probably means; free: it has no entry yet, so the row can become its entry."""
    taken = {r["category"] for r in [*found, *rows]}
    named: dict[str, set] = {}
    out = []
    for r in unknown:
        near_, given = near(r["name"], custom), {k: v for k, v in r.items() if k in FIELD_SIZE}
        free = near_ is not None and (near_[0] not in taken or near_[0] in named.get(r["name"].lower(), ()))
        if near_ and free:
            named.setdefault(r["name"].lower(), set()).add(near_[0])  # two rows of one name are two uses
        taken |= {near_[0]} if near_ else set()
        out.append({"name": r["name"], "given": given, "near": near_, "free": free})
    return out


def read_table(filename: str, data: bytes):
    """CSV (UTF-8, with or without BOM) or Excel .xlsx: the first sheet, up to one row more than parse_rows accepts.
    Formulas are read as stored values."""
    name = (filename or "").lower()
    if name.endswith(".xlsx"):
        import io

        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        return [list(r) for r in ws.iter_rows(values_only=True, max_row=MAX_ROWS + 2)]
    import csv
    import io

    text = data.decode("utf-8-sig", errors="replace")
    plain = lambda v: v[1:] if v[:1] == "'" and v[1:2] in ("=", "+", "-", "@") else v  # as our own export writes it
    return [[plain(v) for v in r] for r, _ in zip(csv.reader(io.StringIO(text)), range(MAX_ROWS + 2), strict=False)]


def suggest_purposes(report) -> dict:
    """Purpose wording from the website's own privacy notice, per category (brief §9: 'suggest purposes').
    Only sentences the scan already kept as evidence; a suggestion is pre-filled for a person to confirm."""
    words = {
        "EMAIL": ("email",),
        "PHONE": ("phone", "mobile"),
        "NAME": ("name",),
        "ADDRESS": ("address",),
        "DOB": ("date of birth", "age"),
        "AADHAAR": ("aadhaar",),
        "PAN": ("pan ",),
    }
    rules = ((report or {}).get("website") or {}).get("rules") or {}
    sentences = []
    for inst in (rules.get("WEB-NOT-002") or {}).get("instances") or []:
        ev = inst.get("evidence")
        for e in [ev] if isinstance(ev, str) else ev or []:
            sentences += [
                x.strip()
                for x in str(e).replace("“", "").replace("”", "").split(".")
                if "purpose" in x.lower() or " to " in x.lower()
            ]
    out = {}
    for cat, ws in words.items():
        hit = next((x for x in sentences if any(w in x.lower() for w in ws)), None)
        if hit:
            out[cat] = hit[:200]
    return out
